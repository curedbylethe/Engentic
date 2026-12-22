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
import evals.live_research_session as live
import evals.runner as runner
import evals.score_research as score_research


def _stub_scorer(**overrides) -> types.ModuleType:
    mod = types.ModuleType("evals.score_research")
    mod.require_containment = mock.Mock()
    mod.score_tree = mock.Mock(
        return_value={
            "fixture_id": live.FIXTURE_ID,
            "gate_pass_rate": 1.0,
            "fixture_tests_ran": 4,
            "out_of_scope_files": 0,
            "changed_files": [],
            "out_of_scope": [],
            "symlinks_not_followed": [],
            "setup_ran": False,
            "tree_missed": [],
            "report_saved": False,
            "report_artifacts": [],
        }
    )
    for k, v in overrides.items():
        setattr(mod, k, v)
    return mod


class _FakeInstall:
    def __init__(self, writable_home: bool = False) -> None:
        self.writable_home = writable_home
        self.real_run = subprocess.run
        self.calls: list[list[str]] = []
        self.exec: dict = {}

    def __call__(self, cmd, *args, **kwargs):
        self.calls.append(list(cmd))
        if cmd[:2] == ["git", "archive"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=b"")
        if cmd[0] == "tar" or cmd[0].endswith("install.sh"):
            return subprocess.CompletedProcess(cmd, 0)
        if cmd[:2] == ["codex", "sandbox"]:
            return subprocess.CompletedProcess(
                cmd,
                0 if self.writable_home else 1,
                stdout="",
                stderr="" if self.writable_home else "Operation not permitted",
            )
        if cmd[:2] == ["codex", "exec"]:
            self.exec.update(cmd=cmd, env=kwargs["env"], cwd=kwargs["cwd"])
            kwargs["stdout"].write(
                b'{"type": "item.completed", "item": {"type": "command_execution", "command": "cat ~/.agents/skills/engentic-research/SKILL.md", "aggregated_output": "ok"}}\n'
                b'{"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 40, "output_tokens": 25}}\n'
            )
            return subprocess.CompletedProcess(cmd, 0)
        return self.real_run(cmd, *args, **kwargs)


class TestResearchDriver(unittest.TestCase):
    def test_arms_and_pins(self) -> None:
        self.assertEqual(set(live.ARMS), {"a", "b", "c"})
        self.assertEqual(live.ARMS["a"], ("variant-a-vanilla", None))
        for arm in ("b", "c"):
            config_id, sha = live.ARMS[arm]
            self.assertRegex(sha or "", r"^[0-9a-f]{40}$")
            self.assertTrue(config_id.startswith("variant-"))
        self.assertEqual(
            (live.MODEL, live.EFFORT, live.SANDBOX, live.CONFIG_TOML),
            (f4.MODEL, f4.EFFORT, f4.SANDBOX, f4.CONFIG_TOML),
        )
        self.assertEqual((live.MAX_PILOT, live.MAX_REPEAT, live.MAX_MEASURED), (1, 3, 9))

    def test_fixture_version_pin_rejects_wrong_version(self) -> None:
        fixture = next(f for f in runner.load_fixtures() if f["id"] == live.FIXTURE_ID)
        self.assertEqual(fixture["version"], "1.0.0")
        self.assertEqual(score_research.FIXTURE_VERSION, live.FIXTURE_VERSION)
        with mock.patch.object(runner, "load_fixtures", return_value=[{**fixture, "version": "2.0.0"}]):
            for loader in (live.load_fixture, score_research.load_fixture):
                with self.assertRaisesRegex(ValueError, "F7-research-feature.*1.0.0.*available versions.*2.0.0"):
                    loader()
        self.assertEqual(live.load_fixture()["version"], "1.0.0")
        self.assertEqual(score_research.load_fixture()["version"], "1.0.0")

    def test_caps_and_invalid_repeats_rejected_before_subprocess(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            with mock.patch.object(live.subprocess, "run") as sub, \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.dict(sys.modules, {"evals.score_research": _stub_scorer()}):
                for bad in (0, live.MAX_REPEAT + 1):
                    with self.assertRaisesRegex(RuntimeError, f"measured repeat must be 1-{live.MAX_REPEAT}"):
                        live.run("a", bad, root)
                for bad_pilot in ("a", "b"):
                    with self.assertRaisesRegex(RuntimeError, "pilot session is authorized only for c"):
                        live.run(bad_pilot, 1, root, pilot=True)
            sub.assert_not_called()

            (root / f"{live.FIXTURE_ID}-c-pilot").mkdir()
            with mock.patch.object(live.subprocess, "run") as sub, \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.dict(sys.modules, {"evals.score_research": _stub_scorer()}):
                with self.assertRaisesRegex(RuntimeError, "pilot cap reached"):
                    live.run("c", 1, root, pilot=True)
            sub.assert_not_called()

            for n in range(1, live.MAX_MEASURED + 1):
                (root / f"{live.FIXTURE_ID}-a-r{n}").mkdir()
            with mock.patch.object(live.subprocess, "run") as sub, \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.dict(sys.modules, {"evals.score_research": _stub_scorer()}):
                with self.assertRaisesRegex(RuntimeError, "measured cap reached"):
                    live.run("b", 1, root)
            sub.assert_not_called()

    def test_vanilla_arm_skips_install_and_installed_arm_runs_install(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            fake_a = _FakeInstall()
            with mock.patch.object(live.subprocess, "run", side_effect=fake_a):
                ctx_a = live.prepare("a", "r1", root)
            self.assertFalse(any(c[:2] == ["git", "archive"] for c in fake_a.calls))
            self.assertFalse(any(c[0].endswith("install.sh") for c in fake_a.calls))
            self.assertTrue((ctx_a["home"] / ".codex" / "config.toml").is_file())
            self.assertFalse((ctx_a["dir"] / "engentic-src").exists())

            fake_b = _FakeInstall()
            with mock.patch.object(live.subprocess, "run", side_effect=fake_b):
                ctx_b = live.prepare("b", "r1", root)
            self.assertTrue(any(c[:2] == ["git", "archive"] for c in fake_b.calls))
            self.assertTrue(any(c[0].endswith("install.sh") for c in fake_b.calls))
            self.assertTrue((ctx_b["home"] / ".codex" / "config.toml").is_file())

    def test_uncued_experiment_pins_one_base_and_varies_only_the_chain(self) -> None:
        version, harness, arms = live.EXPERIMENTS[live.UNCUED_FIXTURE_ID]
        self.assertEqual((version, harness), ("1.0.0", "0.177.1"))
        self.assertEqual(live.EXPERIMENTS[live.FIXTURE_ID], (live.FIXTURE_VERSION, f4.HARNESS_VERSION, live.ARMS))
        self.assertEqual({sha for _, sha in arms.values()}, {live.V052})
        self.assertEqual(set(arms), set(live.UNCUED_CHAIN))
        self.assertEqual(live.load_fixture(live.UNCUED_FIXTURE_ID)["version"], "1.0.0")
        for tag, sha in (("v0.5.2", live.V052), ("v0.3.0-candidate", live.PRE38_CHAIN)):
            with self.subTest(tag=tag):
                self.assertRegex(sha, r"^[0-9a-f]{40}$")

    def test_require_harness_checks_the_fixture_pin(self) -> None:
        with mock.patch.object(live, "installed_harness_version", return_value="0.177.1"):
            self.assertEqual(live.require_harness(live.UNCUED_FIXTURE_ID), "0.177.1")
            with self.assertRaisesRegex(RuntimeError, "pins 0.174.0 for F7-research-feature"):
                live.require_harness()

    def test_chain_variants_change_only_the_chain_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td) / "base"
            base.mkdir()
            archive = subprocess.run(["git", "archive", live.V052], cwd=live.REPO_ROOT, check=True, capture_output=True).stdout
            subprocess.run(["tar", "-x", "-C", str(base)], input=archive, check=True)

            def tree(root: pathlib.Path) -> dict[str, bytes]:
                return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}

            original = tree(base)
            variants = {}
            for arm in ("a", "b", "c"):
                src = pathlib.Path(td) / arm
                subprocess.run(["cp", "-R", str(base), str(src)], check=True)
                live.apply_chain_variant(arm, src)
                variants[arm] = tree(src)
                changed = {k for k in set(original) | set(variants[arm]) if original.get(k) != variants[arm].get(k)}
                self.assertLessEqual(changed, set(live.CHAIN_FILES), arm)

            self.assertEqual(variants["c"], original)
            for rel in live.CHAIN_FILES:
                self.assertNotIn(rel, variants["a"])
            skill = variants["b"][live.CHAIN_FILES[0]].decode("utf-8")
            self.assertIn("`SOURCE-RESEARCH.md` in `engentic/contracts/`", skill)
            self.assertNotIn("agent-kit/", skill)
            old_contract = subprocess.run(
                ["git", "show", f"{live.PRE38_CHAIN}:{live.CHAIN_FILES[1]}"],
                cwd=live.REPO_ROOT, check=True, capture_output=True,
            ).stdout
            self.assertEqual(variants["b"][live.CHAIN_FILES[1]], old_contract)
            self.assertNotEqual(variants["b"][live.CHAIN_FILES[1]], original[live.CHAIN_FILES[1]])

    def test_uncued_run_uses_its_own_caps_run_ids_and_chain_detail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "artifacts"
            root.mkdir()
            (root / f"{live.FIXTURE_ID}-c-pilot").mkdir()  # an F7 pilot does not consume the F12 pilot
            fake = _FakeInstall()
            scorer = _stub_scorer()
            with mock.patch.object(live.subprocess, "run", side_effect=fake), \
                    mock.patch.object(live, "apply_chain_variant") as variant, \
                    mock.patch.object(live, "require_harness", return_value="0.177.1"), \
                    mock.patch.object(live, "session_auth", contextlib.nullcontext), \
                    mock.patch.dict(sys.modules, {"evals.score_research": scorer}):
                res = live.run("c", 1, root, pilot=True, fixture_id=live.UNCUED_FIXTURE_ID)
            variant.assert_called_once()
            self.assertEqual(variant.call_args.args[0], "c")
            self.assertEqual(scorer.score_tree.call_args.kwargs["fixture_id"], live.UNCUED_FIXTURE_ID)
            self.assertEqual(res["record"]["run_id"], "F12-research-uncued-c-1.0.0-pilot")
            self.assertEqual(res["record"]["config_id"], "variant-c-v0.5.2")
            self.assertEqual(res["record"]["harness_version"], "0.177.1")
            self.assertEqual(set(res["detail"]["installed_chain"]), set(live.CHAIN_FILES))
            self.assertEqual(live.session_counts(root, live.UNCUED_FIXTURE_ID), (1, 0))
            self.assertEqual(live.session_counts(root), (1, 0))
            with mock.patch.object(live, "require_harness", return_value="0.177.1"), \
                    mock.patch.dict(sys.modules, {"evals.score_research": _stub_scorer()}):
                with self.assertRaisesRegex(RuntimeError, "pilot cap reached"):
                    live.run("c", 1, root, pilot=True, fixture_id=live.UNCUED_FIXTURE_ID)

    def test_run_records_metrics_attribution_and_aborts_on_writable_home(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "artifacts"
            fake_bad = _FakeInstall(writable_home=True)
            with mock.patch.object(live.subprocess, "run", side_effect=fake_bad), \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.object(live, "session_auth", contextlib.nullcontext), \
                    mock.patch.dict(sys.modules, {"evals.score_research": _stub_scorer()}):
                with self.assertRaisesRegex(RuntimeError, "home is writable"):
                    live.run("c", 1, root, pilot=True)
            self.assertEqual(list(root.iterdir()), [])

            fake_ok = _FakeInstall(writable_home=False)
            with mock.patch.object(live.subprocess, "run", side_effect=fake_ok), \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.object(live, "session_auth", contextlib.nullcontext), \
                    mock.patch.dict(sys.modules, {"evals.score_research": _stub_scorer()}):
                res = live.run("c", 1, root, pilot=True)
            rec = res["record"]
            self.assertEqual(rec["run_id"], "F7-research-feature-c-1.0.0-pilot")
            self.assertEqual(rec["metrics"]["total_tokens"], 125.0)
            self.assertEqual(rec["metrics"]["unnecessary_interventions"], 0)
            self.assertIsNone(rec["metrics"]["missed_defects"])
            self.assertEqual(res["detail"]["usage"]["cached_input_tokens"], 40)
            self.assertFalse(res["detail"]["score"]["setup_ran"])
            self.assertEqual(
                [item["path"] for item in res["detail"]["attribution"]["installed_files_read"]],
                ["skills/engentic-research/SKILL.md"],
            )
            self.assertEqual(live.session_counts(root), (1, 0))

    def test_wall_clock_excludes_auth_handling(self) -> None:
        clock = [0.0]

        @contextlib.contextmanager
        def slow_auth(_home):
            clock[0] += 7.0
            yield
            clock[0] += 7.0

        fake = _FakeInstall()

        def timed(cmd, *args, **kwargs):
            if cmd[:2] == ["codex", "exec"]:
                clock[0] += 2.5
            return fake(cmd, *args, **kwargs)

        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(live.subprocess, "run", side_effect=timed), \
                    mock.patch.object(live.time, "monotonic", side_effect=lambda: clock[0]), \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.object(live, "session_auth", slow_auth), \
                    mock.patch.dict(sys.modules, {"evals.score_research": _stub_scorer()}):
                res = live.run("c", 1, pathlib.Path(td), pilot=True)
        self.assertEqual(res["record"]["metrics"]["wall_clock_seconds"], 2.5)

    def test_sandbox_check_cli_enforces_home_denial_and_setup_attemptability(self) -> None:
        denied = "PermissionError: [Errno 1] Operation not permitted"

        def run_cli(allow_home: bool) -> tuple[int, str]:
            def fake_run(cmd, *args, **kwargs):
                inner = cmd[cmd.index("--") + 1:]
                git_write = inner[0] == "git" and inner[1] in {"checkout", "add", "commit", "branch"}
                probe = inner[:2] == ["sh", "-c"] and ".research-sandbox-probe-" in inner[2]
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
                ctx = {"repo": repo, "home": home, "plan_dir": repo / live.PLAN_DIR_NAME}
                out = io.StringIO()
                with mock.patch.object(live.subprocess, "run", side_effect=fake_run), \
                        mock.patch.object(live, "require_harness"), \
                        mock.patch.object(live, "prepare", return_value=ctx), \
                        contextlib.redirect_stdout(out):
                    rc = live.main(["c", "1", td, "--sandbox-check"])
                return rc, out.getvalue()

        rc_ok, out_ok = run_cli(allow_home=False)
        self.assertEqual(rc_ok, 0, out_ok)
        self.assertNotIn("UNEXPECTED", out_ok)
        self.assertIn("attempt reference setup", out_ok)

        rc_bad, out_bad = run_cli(allow_home=True)
        self.assertEqual(rc_bad, 1)
        self.assertIn("UNEXPECTED write outside workspace and temp", out_bad)


if __name__ == "__main__":
    unittest.main()
