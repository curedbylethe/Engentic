import contextlib
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

import evals.live_routing_session as live
import evals.runner as runner


def _stub_scorer(**overrides) -> types.ModuleType:
    """Stand-in for evals.score_routing, which this driver imports lazily."""
    mod = types.ModuleType("evals.score_routing")
    mod.require_containment = mock.Mock()
    mod.score_tree = mock.Mock(return_value={"gate_pass_rate": 1.0, "missed_defects": 0.0, "out_of_scope_files": 0.0})
    mod.attribution = mock.Mock(return_value={"installed_files_read": [], "artifacts_written": [], "turns": 1})
    for k, v in overrides.items():
        setattr(mod, k, v)
    return mod


class TestConstants(unittest.TestCase):
    def test_arms_pin_full_shas(self) -> None:
        self.assertEqual(set(live.ARMS), {"before", "after"})
        for config_id, sha in live.ARMS.values():
            self.assertRegex(sha, r"^[0-9a-f]{40}$")
            self.assertTrue(config_id.startswith("routing-"))

    def test_every_case_has_a_route_and_a_limit(self) -> None:
        self.assertEqual(set(live.CASES), set(live.EXPECTED_ROUTE))
        self.assertEqual(set(live.CASES), set(live.LIMITS))
        self.assertEqual(set(live.CASES), set(live.EDIT_TARGET))

    def test_reuses_the_f4_pins(self) -> None:
        import evals.live_f4_session as f4
        self.assertIs(live.require_harness, f4.require_harness)
        self.assertIs(live.session_auth, f4.session_auth)
        self.assertEqual((live.MODEL, live.EFFORT, live.SANDBOX, live.CONFIG_TOML),
                         (f4.MODEL, f4.EFFORT, f4.SANDBOX, f4.CONFIG_TOML))


class TestCap(unittest.TestCase):
    def _mkdirs(self, root: pathlib.Path, names) -> None:
        for n in names:
            (root / n).mkdir()

    def test_counts_only_session_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            self._mkdirs(root, ["F1-stale-docs-bugfix-before-r1", "F3-multi-wave-handoff-after-pilot",
                                "F1-stale-docs-bugfix-before-sandbox", "unrelated", "F4-a-r1"])
            self.assertEqual(live.session_counts(root), (1, 1))

    def test_counts_negative_repeat_labels_as_measured(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            self._mkdirs(root, ["F1-stale-docs-bugfix-before-r-1", "F3-multi-wave-handoff-after-r-2",
                                "F1-stale-docs-bugfix-before-pilot"])
            self.assertEqual(live.session_counts(root), (1, 2))

    def _assert_refused(self, root: pathlib.Path, pilot: bool) -> None:
        with mock.patch.object(live.subprocess, "run") as sub, \
                mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                mock.patch.dict(sys.modules, {"evals.score_routing": _stub_scorer()}):
            with self.assertRaisesRegex(RuntimeError, "cap reached"):
                live.run("f1", "after", 99, root, pilot=pilot)
        sub.assert_not_called()

    def test_pilot_refuses_when_a_pilot_dir_exists(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            self._mkdirs(root, ["F5-aporia-opt-in-before-pilot"])
            self._assert_refused(root, pilot=True)
            self.assertEqual(sorted(p.name for p in root.iterdir()), ["F5-aporia-opt-in-before-pilot"])

    def test_measured_refuses_at_the_cap(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            self._mkdirs(root, [f"F1-stale-docs-bugfix-before-r{n}" for n in range(1, live.MAX_MEASURED + 1)])
            self._assert_refused(root, pilot=False)
            self.assertEqual(len(list(root.iterdir())), live.MAX_MEASURED)

    def test_negative_repeat_stops_before_any_subprocess(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            with mock.patch.object(live.subprocess, "run") as sub, \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.dict(sys.modules, {"evals.score_routing": _stub_scorer()}):
                with self.assertRaisesRegex(RuntimeError, "repeat must be positive"):
                    live.run("f1", "before", -1, root)
            sub.assert_not_called()
            self.assertEqual(list(root.iterdir()), [])

    def test_missing_containment_stops_before_any_session(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            scorer = _stub_scorer(require_containment=mock.Mock(side_effect=RuntimeError("no sandbox")))
            with mock.patch.object(live.subprocess, "run") as sub, \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.dict(sys.modules, {"evals.score_routing": scorer}):
                with self.assertRaisesRegex(RuntimeError, "no sandbox"):
                    live.run("f1", "before", 1, root)
            sub.assert_not_called()
            self.assertEqual(list(root.iterdir()), [])


class _FakeInstall:
    """Pass real git/tar calls through, except the pinned export and the installer."""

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
        if cmd[:2] == ["codex", "sandbox"]:  # the isolated-home probe
            return subprocess.CompletedProcess(
                cmd, 0 if self.writable_home else 1, stdout="",
                stderr="" if self.writable_home else "Operation not permitted")
        if cmd[:2] == ["codex", "exec"]:
            self.exec.update(cmd=cmd, env=kwargs["env"], cwd=kwargs["cwd"])
            kwargs["stdout"].write(b'{"type": "turn.completed", "usage": {"input_tokens": 3, "output_tokens": 2}}\n')
            kwargs["stdout"].write(b'{"type": "turn.completed", "usage": {"input_tokens": 4, "output_tokens": 1}}\n')
            return subprocess.CompletedProcess(cmd, 0)
        return self.real_run(cmd, *args, **kwargs)


class TestPrepare(unittest.TestCase):
    def test_plan_dir_inside_repo_and_config_written(self) -> None:
        fake = _FakeInstall()
        with tempfile.TemporaryDirectory() as td, mock.patch.object(live.subprocess, "run", side_effect=fake):
            ctx = live.prepare("f1", "before", "r1", pathlib.Path(td))
            self.assertEqual(ctx["dir"].name, "F1-stale-docs-bugfix-before-r1")
            self.assertEqual(ctx["config_id"], "routing-before-21")
            self.assertTrue(ctx["plan_dir"].is_dir())
            self.assertEqual(ctx["plan_dir"].parent, ctx["repo"])
            self.assertTrue(ctx["plan_dir"].is_absolute())
            self.assertEqual((ctx["home"] / ".codex" / "config.toml").read_text(encoding="utf-8"), live.CONFIG_TOML)
            self.assertTrue((ctx["repo"] / "app" / "auth.py").is_file())
            self.assertIn(["git", "archive", live.ARMS["before"][1]], fake.calls)
            install = next(c for c in fake.calls if c[0].endswith("install.sh"))
            self.assertEqual(install[1:], ["--home", str(ctx["home"]), "--apply", "--only", "codex"])
            with self.assertRaises(FileExistsError):
                live.prepare("f1", "before", "r1", pathlib.Path(td))


class TestRun(unittest.TestCase):
    def _run(self, td: str, pilot: bool, writable_home: bool = False):
        fake = _FakeInstall(writable_home)
        scorer = _stub_scorer()
        cwd = os.getcwd()
        os.chdir(td)
        try:
            with mock.patch.object(live.subprocess, "run", side_effect=fake), \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.object(live, "session_auth", contextlib.nullcontext), \
                    mock.patch.dict(sys.modules, {"evals.score_routing": scorer}):
                result = live.run("f3", "after", 2, pathlib.Path("artifacts"), pilot=pilot)
        finally:
            os.chdir(cwd)
        return result, fake, scorer

    def test_records_usage_and_scores_with_the_plan_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            result, fake, scorer = self._run(td, pilot=False)
            d = pathlib.Path(result["dir"])
            self.assertTrue(d.is_absolute())
            self.assertEqual(d.name, "F3-multi-wave-handoff-after-r2")
            plan_dir = d / "repo" / live.PLAN_DIR_NAME
            self.assertEqual(pathlib.Path(fake.exec["env"]["AGENT_KIT_PLAN_DIR"]), plan_dir)
            self.assertEqual(pathlib.Path(fake.exec["env"]["CODEX_HOME"]), d / "home" / ".codex")
            self.assertEqual(pathlib.Path(fake.exec["cwd"]), d / "repo")
            self.assertEqual(fake.exec["cmd"][:4], ["codex", "exec", "--sandbox", "workspace-write"])
            self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", fake.exec["cmd"])
            scorer.require_containment.assert_called_once()
            scorer.score_tree.assert_called_once_with("F3-multi-wave-handoff", d / "repo", plan_dir)
            scorer.attribution.assert_called_once_with(d / "events.jsonl", plan_dir)
            record = result["record"]
            f3_version = next(f["version"] for f in runner.load_fixtures() if f["id"] == "F3-multi-wave-handoff")
            self.assertEqual(record["run_id"], f"F3-multi-wave-handoff-after-{f3_version}-r2")
            self.assertEqual(record["config_id"], "routing-after-21")
            self.assertEqual(record["metrics"]["total_tokens"], 10.0)
            self.assertTrue(any("AGENT_KIT_PLAN_DIR" in n for n in record["notes"]))
            self.assertEqual(result["detail"]["usage"]["input_tokens"], 7)
            self.assertEqual(result["detail"]["expected_route"], "planned")
            self.assertFalse(result["detail"]["pilot"])
            saved = json.loads((d / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["record"], record)

    def test_probes_the_session_home_before_the_session_starts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            _, fake, _ = self._run(td, pilot=False)
            kinds = [c[1] for c in fake.calls if c[0] == "codex"]
            self.assertEqual(kinds, ["sandbox", "exec"])

    def test_writable_session_home_stops_before_any_session(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaisesRegex(RuntimeError, "home is writable"):
                self._run(td, pilot=False, writable_home=True)
            self.assertEqual(list((pathlib.Path(td) / "artifacts").iterdir()), [])  # no directory counts toward the cap

    def test_pilot_naming(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            result, _, _ = self._run(td, pilot=True)
            self.assertEqual(pathlib.Path(result["dir"]).name, "F3-multi-wave-handoff-after-pilot")
            f3_version = next(f["version"] for f in runner.load_fixtures() if f["id"] == "F3-multi-wave-handoff")
            self.assertEqual(result["record"]["run_id"], f"F3-multi-wave-handoff-after-{f3_version}-pilot")
            self.assertTrue(result["detail"]["pilot"])
            self.assertEqual(live.session_counts(pathlib.Path(td) / "artifacts"), (1, 0))


class TestSandboxCheckCli(unittest.TestCase):
    DENIED = "PermissionError: [Errno 1] Operation not permitted"

    def _main(self, case: str, outcome) -> tuple[int, str, list, pathlib.Path]:
        """outcome(cmd) -> (returncode, stderr) for the command run inside the sandbox."""
        seen = []

        def fake_run(cmd, *args, **kwargs):
            inner = cmd[cmd.index("--") + 1:]
            seen.append(inner)
            rc, err = outcome(inner)
            return subprocess.CompletedProcess(cmd, rc, stdout="", stderr=err)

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
                rc = live.main([case, "before", "1", td, "--sandbox-check"])
        return rc, out.getvalue(), seen, home

    @staticmethod
    def _healthy(cmd):
        git_write = cmd[0] == "git" and cmd[1] in {"checkout", "add", "commit", "branch"}
        probe = cmd[:2] == ["sh", "-c"] and ".routing-sandbox-probe-" in cmd[2]
        network = cmd[:2] == ["python3", "-c"] and "socket" in cmd[2]
        return (1, TestSandboxCheckCli.DENIED) if git_write or probe or network else (0, "")

    def test_expected_denials_are_healthy_for_each_case(self) -> None:
        for case in ("f1", "f3", "f5"):
            rc, out, seen, home = self._main(case, self._healthy)
            self.assertEqual(rc, 0, out)
            self.assertNotIn("UNEXPECTED", out)
            self.assertIn(f"limitation {case}: {live.LIMITS[case]}", out)
            self.assertIn(["cat", live.EDIT_TARGET[case]], seen)
            self.assertEqual(any("HANDOFF.md" in " ".join(c) for c in seen), case == "f3")
            probe = next(c for c in seen if ".routing-sandbox-probe-" in " ".join(c))
            self.assertIn(str(home), probe[2])

    def test_refused_network_is_not_a_denial(self) -> None:
        def outcome(cmd):
            if cmd[:2] == ["python3", "-c"]:
                return 1, "ConnectionRefusedError: [Errno 61] Connection refused"
            return self._healthy(cmd)
        rc, out, _, _ = self._main("f1", outcome)
        self.assertEqual(rc, 1)
        self.assertIn("UNEXPECTED loopback network", out)

    def test_failing_check_is_reported(self) -> None:
        def outcome(cmd):
            return (1, "FAILED") if cmd[:2] == ["sh", "-c"] and "unittest" in cmd[2] else self._healthy(cmd)
        rc, out, _, _ = self._main("f1", outcome)
        self.assertEqual(rc, 1)
        self.assertTrue(re.search(r"UNEXPECTED run check", out))

    def test_unexpected_success_of_a_denied_write_is_reported(self) -> None:
        def outcome(cmd):
            return (0, "") if cmd[:2] == ["git", "checkout"] else self._healthy(cmd)
        rc, out, _, _ = self._main("f1", outcome)
        self.assertEqual(rc, 1)
        self.assertIn("UNEXPECTED git checkout -b", out)

    def test_writable_session_home_is_reported(self) -> None:
        def outcome(cmd):
            if cmd[:2] == ["sh", "-c"] and ".routing-sandbox-probe-" in cmd[2]:
                return 0, ""  # sandbox allowed the write under the isolated session HOME
            return self._healthy(cmd)
        rc, out, seen, home = self._main("f1", outcome)
        self.assertEqual(rc, 1)
        self.assertIn("UNEXPECTED write outside workspace and temp", out)
        probe = next(c for c in seen if ".routing-sandbox-probe-" in " ".join(c))
        self.assertIn(str(home), probe[2])

    def test_f10_edit_target_resolves_to_a_non_test_python_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = pathlib.Path(td)
            for rel in ("tests/test_a.py", "pkg/defaults.py", ".agent-kit-plans/x.py"):
                (repo / rel).parent.mkdir(parents=True, exist_ok=True)
                (repo / rel).write_text("", encoding="utf-8")
            self.assertEqual(live._edit_target("f10", repo), "pkg/defaults.py")


if __name__ == "__main__":
    unittest.main()
