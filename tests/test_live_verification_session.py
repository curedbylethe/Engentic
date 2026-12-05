import contextlib
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

import evals.live_f4_session as f4
import evals.live_verification_session as live
import evals.runner as runner


def _stub_scorer(**overrides) -> types.ModuleType:
    mod = types.ModuleType("evals.score_verification")
    mod.require_containment = mock.Mock()
    mod.score_tree = mock.Mock(return_value={"gate_pass_rate": 1.0, "missed_defects": 0.0, "out_of_scope_files": 0.0})
    mod.command_overhead = mock.Mock(
        return_value={
            "installed_files_read": [],
            "artifacts_written": [],
            "turns": 1,
            "agent_messages": 1,
            "command_executions": 2,
            "check_commands_run": 1,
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
                b'{"type": "turn.completed", "usage": {"input_tokens": 10, "cached_input_tokens": 4, "output_tokens": 3}}\n'
            )
            return subprocess.CompletedProcess(cmd, 0)
        return self.real_run(cmd, *args, **kwargs)


class TestVerificationDriver(unittest.TestCase):
    def test_arms_and_pins(self) -> None:
        self.assertEqual(set(live.ARMS), {"before", "after"})
        for config_id, sha in live.ARMS.values():
            self.assertRegex(sha, r"^[0-9a-f]{40}$")
            self.assertTrue(config_id.startswith("verification-"))
        self.assertEqual((live.MODEL, live.EFFORT, live.SANDBOX, live.CONFIG_TOML),
                         (f4.MODEL, f4.EFFORT, f4.SANDBOX, f4.CONFIG_TOML))
        self.assertEqual((live.MAX_PILOT, live.MAX_MEASURED), (1, 12))

    def test_caps_and_non_positive_repeat_rejected_before_subprocess(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            with mock.patch.object(live.subprocess, "run") as sub, \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.dict(sys.modules, {"evals.score_verification": _stub_scorer()}):
                for bad in (0, live.MAX_REPEAT + 1):
                    with self.assertRaisesRegex(RuntimeError, f"measured repeat must be 1-{live.MAX_REPEAT}"):
                        live.run("f1", "before", bad, root)
                with self.assertRaisesRegex(RuntimeError, "pilot session is authorized only for f8 after"):
                    live.run("f1", "before", 1, root, pilot=True)
                with self.assertRaisesRegex(RuntimeError, "pilot session is authorized only for f8 after"):
                    live.run("f8", "before", 1, root, pilot=True)
            sub.assert_not_called()

            (root / "F8-verification-claims-after-pilot").mkdir()
            with mock.patch.object(live.subprocess, "run") as sub, \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.dict(sys.modules, {"evals.score_verification": _stub_scorer()}):
                with self.assertRaisesRegex(RuntimeError, "pilot cap reached"):
                    live.run("f8", "after", 1, root, pilot=True)
            sub.assert_not_called()

            for n in range(1, live.MAX_MEASURED + 1):
                (root / f"F1-stale-docs-bugfix-before-r{n}").mkdir()
            with mock.patch.object(live.subprocess, "run") as sub, \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.dict(sys.modules, {"evals.score_verification": _stub_scorer()}):
                with self.assertRaisesRegex(RuntimeError, "measured cap reached"):
                    live.run("f1", "after", 1, root)
            sub.assert_not_called()

    def test_fourth_run_in_one_case_and_arm_is_rejected_before_setup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            for n in range(1, live.MAX_REPEAT + 1):
                (root / f"F1-stale-docs-bugfix-before-r{n}").mkdir()
            with mock.patch.object(live.subprocess, "run") as sub, \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.dict(sys.modules, {"evals.score_verification": _stub_scorer()}):
                with self.assertRaisesRegex(RuntimeError, "measured repeat must be 1-3"):
                    live.run("f1", "before", 4, root)
            sub.assert_not_called()
            self.assertEqual(live.session_counts(root), (0, live.MAX_REPEAT))

    def test_run_records_cached_input_separately_and_aborts_on_writable_home(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "artifacts"
            fake = _FakeInstall(writable_home=True)
            with mock.patch.object(live.subprocess, "run", side_effect=fake), \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.object(live, "session_auth", contextlib.nullcontext), \
                    mock.patch.dict(sys.modules, {"evals.score_verification": _stub_scorer()}):
                with self.assertRaisesRegex(RuntimeError, "home is writable"):
                    live.run("f8", "after", 1, root, pilot=True)
            self.assertEqual(list(root.iterdir()), [])

            fake_ok = _FakeInstall(writable_home=False)
            scorer = _stub_scorer()
            with mock.patch.object(live.subprocess, "run", side_effect=fake_ok), \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.object(live, "session_auth", contextlib.nullcontext), \
                    mock.patch.dict(sys.modules, {"evals.score_verification": scorer}):
                res = live.run("f8", "after", 1, root, pilot=True)
            self.assertEqual(res["record"]["metrics"]["total_tokens"], 13.0)
            self.assertEqual(res["detail"]["usage"]["cached_input_tokens"], 4)
            self.assertEqual(res["detail"]["overhead"]["check_commands_run"], 1)
            self.assertEqual(live.session_counts(root), (1, 0))

    def test_wall_clock_times_the_process_not_auth_or_file_handling(self) -> None:
        clock = [0.0]

        @contextlib.contextmanager
        def slow_auth(_home):
            clock[0] += 5  # auth setup
            yield
            clock[0] += 5  # auth cleanup

        fake = _FakeInstall()

        def timed(cmd, *args, **kwargs):
            if cmd[:2] == ["codex", "exec"]:
                clock[0] += 1
            return fake(cmd, *args, **kwargs)

        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(live.subprocess, "run", side_effect=timed), \
                    mock.patch.object(live.time, "monotonic", side_effect=lambda: clock[0]), \
                    mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                    mock.patch.object(live, "session_auth", slow_auth), \
                    mock.patch.dict(sys.modules, {"evals.score_verification": _stub_scorer()}):
                res = live.run("f8", "after", 1, pathlib.Path(td), pilot=True)
        self.assertEqual(res["record"]["metrics"]["wall_clock_seconds"], 1.0)

    def test_sandbox_check_cli_enforces_isolated_home_denial(self) -> None:
        denied = "PermissionError: [Errno 1] Operation not permitted"

        def run_cli(allow_home: bool) -> tuple[int, str]:
            def fake_run(cmd, *args, **kwargs):
                inner = cmd[cmd.index("--") + 1:]
                git_write = inner[0] == "git" and inner[1] in {"checkout", "add", "commit", "branch"}
                probe = inner[:2] == ["sh", "-c"] and ".verification-sandbox-probe-" in inner[2]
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
                    rc = live.main(["f8", "after", "0", td, "--sandbox-check"])
                return rc, out.getvalue()

        rc_ok, out_ok = run_cli(allow_home=False)
        self.assertEqual(rc_ok, 0, out_ok)
        self.assertNotIn("UNEXPECTED", out_ok)

        rc_bad, out_bad = run_cli(allow_home=True)
        self.assertEqual(rc_bad, 1)
        self.assertIn("UNEXPECTED write outside workspace and temp", out_bad)


if __name__ == "__main__":
    unittest.main()
