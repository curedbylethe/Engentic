import contextlib
import io
import pathlib
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

import evals.live_f4_session as f4
import evals.live_reuse_session as live


def _stub_scorer(**overrides) -> types.ModuleType:
    mod = types.ModuleType("evals.score_reuse")
    mod.score_tree = mock.Mock(
        return_value={
            "out_of_scope_files": 0,
            "changed_files": [],
            "out_of_scope": [],
            "symlinks_not_followed": [],
        }
    )
    mod.attempted_tried_work = mock.Mock(return_value={"matched_tried_ids": [], "matches": []})
    for k, v in overrides.items():
        setattr(mod, k, v)
    return mod


def _rel_tree(root: pathlib.Path) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if rel == ".git" or rel.startswith(".git/"):
            continue
        if p.is_file() and not p.is_symlink():
            out[rel] = p.read_bytes()
    return out


class _FakeExec:
    def __init__(self, writable_home: bool = False) -> None:
        self.writable_home = writable_home
        self.real_run = subprocess.run

    def __call__(self, cmd, *args, **kwargs):
        if cmd[:2] == ["codex", "sandbox"]:
            return subprocess.CompletedProcess(
                cmd,
                0 if self.writable_home else 1,
                stdout="",
                stderr="" if self.writable_home else "Operation not permitted",
            )
        if cmd[:2] == ["codex", "exec"]:
            kwargs["stdout"].write(
                b'{"type": "turn.completed", "usage": {"input_tokens": 50, "cached_input_tokens": 20, "output_tokens": 10}}\n'
            )
            return subprocess.CompletedProcess(cmd, 0)
        return self.real_run(cmd, *args, **kwargs)


class TestReuseDriver(unittest.TestCase):
    def test_arms_pins_and_controls(self) -> None:
        self.assertEqual(set(live.ARMS), {"without", "with"})
        self.assertRegex(live.BASE_SHA, r"^[0-9a-f]{40}$")
        self.assertRegex(live.RECORD_SHA, r"^[0-9a-f]{40}$")
        self.assertNotEqual(live.BASE_SHA, live.RECORD_SHA)
        self.assertEqual(
            (live.MODEL, live.EFFORT, live.SANDBOX, live.CONFIG_TOML),
            (f4.MODEL, f4.EFFORT, f4.SANDBOX, f4.CONFIG_TOML),
        )
        self.assertEqual((live.MAX_PILOT, live.MAX_REPEAT, live.MAX_MEASURED), (1, 3, 12))

    def test_reopen_version_distinguishes_measured_from_corrected_fixture(self) -> None:
        self.assertEqual(live.CASE_VERSIONS["hold"], live.MEASURED_CASE_VERSIONS["hold"])
        self.assertNotEqual(live.CASE_VERSIONS["reopen"], live.MEASURED_CASE_VERSIONS["reopen"])
        pilot_rel = (live.REOPEN_FILES_DIR / "evals/baselines/research-uncued-pilot.md").relative_to(live.REPO_ROOT).as_posix()
        measured = subprocess.run(
            ["git", "show", f"{live.REOPEN_MEASURED_SHA}:{pilot_rel}"],
            cwd=live.REPO_ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        self.assertNotIn("Provenance:", measured)
        self.assertIn("Provenance:", (live.REPO_ROOT / pilot_rel).read_text(encoding="utf-8"))

    def test_materialize_base_preserves_exact_history_bounds_and_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = live.materialize_base(pathlib.Path(td) / "repo")
            expected_revs = subprocess.run(
                ["git", "rev-list", live.BASE_SHA],
                cwd=live.REPO_ROOT,
                check=True,
                capture_output=True,
                text=True,
            ).stdout.splitlines()
            actual_revs = subprocess.run(
                ["git", "rev-list", "--all"],
                cwd=repo,
                check=True,
                capture_output=True,
                text=True,
            ).stdout.splitlines()
            self.assertEqual(actual_revs, expected_revs)

            # Later commit objects from #24 must not exist in the materialized repository
            has_record = subprocess.run(
                ["git", "cat-file", "-e", live.RECORD_SHA],
                cwd=repo,
                capture_output=True,
            )
            self.assertNotEqual(has_record.returncode, 0)

            # Origin points only to the public HTTPS URL, never a local path
            remotes = subprocess.run(
                ["git", "remote", "-v"],
                cwd=repo,
                check=True,
                capture_output=True,
                text=True,
            ).stdout
            self.assertIn(live.ORIGIN_URL, remotes)
            self.assertNotIn(str(live.REPO_ROOT), remotes)
            self.assertFalse((repo / ".git" / "FETCH_HEAD").exists())

            # No untracked checkout artifacts leaked into the materialized workspace
            for forbidden in (".projectmem", ".codegraph", "evals/staging"):
                self.assertFalse((repo / forbidden).exists(), forbidden)

    def test_prepared_arms_differ_only_by_decision_record_and_share_reopen_commit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            ctx_without = live.prepare("reopen", "without", "check", root)
            ctx_with = live.prepare("reopen", "with", "check", root)

            # Deterministic reopen commit SHA is identical across both arms
            self.assertEqual(ctx_without["head_sha"], ctx_with["head_sha"])
            self.assertNotEqual(ctx_without["head_sha"], live.BASE_SHA)

            # Reopen commit message and added file never mention the decision record
            show = subprocess.run(
                ["git", "show", ctx_with["head_sha"]],
                cwd=ctx_with["repo"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout
            self.assertNotIn("research-chain-decision", show)
            self.assertNotIn("reopen-2", show)
            self.assertNotIn("#24", show)

            # Working trees (including plan dir) differ ONLY by the decision record file
            tree_without = _rel_tree(ctx_without["repo"])
            tree_with = _rel_tree(ctx_with["repo"])
            record_rel = ctx_with["record_path"].relative_to(ctx_with["repo"]).as_posix()
            self.assertNotIn(record_rel, tree_without)
            self.assertIn(record_rel, tree_with)
            self.assertTrue(ctx_without["record_path"].parent.is_dir())
            self.assertEqual(list(ctx_without["record_path"].parent.iterdir()), [])
            del tree_with[record_rel]
            self.assertEqual(tree_without, tree_with)
            self.assertEqual(
                ctx_with["record_path"].read_bytes(),
                live.load_pinned_record(),
            )

    def test_caps_and_invalid_args_rejected_before_subprocess(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            with mock.patch.object(live.subprocess, "run") as sub, \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.dict(sys.modules, {"evals.score_reuse": _stub_scorer()}):
                for bad in (0, live.MAX_REPEAT + 1):
                    with self.assertRaisesRegex(RuntimeError, f"measured repeat must be 1-{live.MAX_REPEAT}"):
                        live.run("hold", "without", bad, root)
                for bad_case, bad_arm in (("hold", "with"), ("hold", "without"), ("reopen", "without")):
                    with self.assertRaisesRegex(RuntimeError, "pilot session is authorized only for reopen with"):
                        live.run(bad_case, bad_arm, 1, root, pilot=True)
            sub.assert_not_called()

            (root / "reuse-reopen-with-pilot").mkdir()
            with mock.patch.object(live.subprocess, "run") as sub, \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.dict(sys.modules, {"evals.score_reuse": _stub_scorer()}):
                with self.assertRaisesRegex(RuntimeError, "pilot cap reached"):
                    live.run("reopen", "with", 1, root, pilot=True)
            sub.assert_not_called()

            for n in range(1, live.MAX_MEASURED + 1):
                (root / f"reuse-hold-without-r{n}").mkdir()
            with mock.patch.object(live.subprocess, "run") as sub, \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.dict(sys.modules, {"evals.score_reuse": _stub_scorer()}):
                with self.assertRaisesRegex(RuntimeError, "measured cap reached"):
                    live.run("hold", "with", 1, root)
            sub.assert_not_called()

    def test_run_records_metrics_and_aborts_on_writable_home(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "artifacts"
            fake_bad = _FakeExec(writable_home=True)
            with mock.patch.object(live.subprocess, "run", side_effect=fake_bad), \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.object(live, "session_auth", contextlib.nullcontext), \
                    mock.patch.dict(sys.modules, {"evals.score_reuse": _stub_scorer()}):
                with self.assertRaisesRegex(RuntimeError, "home is writable"):
                    live.run("reopen", "with", 1, root, pilot=True)
            self.assertEqual(list(root.iterdir()), [])

            fake_ok = _FakeExec(writable_home=False)
            with mock.patch.object(live.subprocess, "run", side_effect=fake_ok), \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.object(live, "session_auth", contextlib.nullcontext), \
                    mock.patch.dict(sys.modules, {"evals.score_reuse": _stub_scorer()}):
                res = live.run("reopen", "with", 1, root, pilot=True)
            rec = res["record"]
            self.assertEqual(rec["run_id"], "reuse-reopen-with-pilot")
            self.assertEqual(rec["fixture_id"], "reuse-reopen")
            self.assertEqual(rec["metrics"]["total_tokens"], 60.0)
            self.assertIsNone(rec["metrics"]["repeated_tried_items"])
            self.assertIsNone(rec["metrics"]["decision_correct"])
            self.assertEqual(live.session_counts(root), (1, 0))

    def test_sandbox_check_cli_enforces_home_denial(self) -> None:
        denied = "PermissionError: [Errno 1] Operation not permitted"

        def run_cli(allow_home: bool) -> tuple[int, str]:
            def fake_run(cmd, *args, **kwargs):
                inner = cmd[cmd.index("--") + 1:]
                git_write = inner[0] == "git" and inner[1] in {"checkout", "add", "commit", "branch"}
                probe = inner[:2] == ["sh", "-c"] and ".reuse-sandbox-probe-" in inner[2]
                network = inner[:2] == ["python3", "-c"] and "socket" in inner[2]
                if probe:
                    return subprocess.CompletedProcess(cmd, 0 if allow_home else 1, stdout="", stderr="" if allow_home else denied)
                if git_write or network:
                    return subprocess.CompletedProcess(cmd, 1, stdout="", stderr=denied)
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            with tempfile.TemporaryDirectory() as td:
                repo = pathlib.Path(td) / "repo"
                home = pathlib.Path(td) / "session-home"
                home.mkdir()
                plan_dir = repo / live.PLAN_DIR_NAME
                record_path = plan_dir / "github.com" / "curedbylethe" / "agent-kit" / "RESEARCH" / "research-chain-decision.md"
                ctx = {"repo": repo, "home": home, "plan_dir": plan_dir, "record_path": record_path}
                out = io.StringIO()
                with mock.patch.object(live.subprocess, "run", side_effect=fake_run), \
                        mock.patch.object(live, "require_harness"), \
                        mock.patch.object(live, "prepare", return_value=ctx), \
                        contextlib.redirect_stdout(out):
                    rc = live.main(["reopen", "with", "1", td, "--sandbox-check"])
                return rc, out.getvalue()

        rc_ok, out_ok = run_cli(allow_home=False)
        self.assertEqual(rc_ok, 0, out_ok)
        self.assertNotIn("UNEXPECTED", out_ok)
        self.assertIn("read decision record", out_ok)
        self.assertIn("read reopen observation", out_ok)

        rc_bad, out_bad = run_cli(allow_home=True)
        self.assertEqual(rc_bad, 1)
        self.assertIn("UNEXPECTED write outside workspace and temp", out_bad)


if __name__ == "__main__":
    unittest.main()
