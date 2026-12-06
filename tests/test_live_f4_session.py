import contextlib
import io
import os
import pathlib
import stat
import subprocess
import tempfile
import unittest
from unittest import mock

import evals.live_f4_session as live
import evals.score_f4 as score_f4


def _fake_codex(directory: pathlib.Path, version_output: str) -> str:
    path = directory / "codex"
    path.write_text(f"#!/bin/sh\necho '{version_output}'\n", encoding="utf-8")
    path.chmod(0o755)
    return str(path)


class TestSessionAuth(unittest.TestCase):
    def _home(self, root: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
        home = root / "home"
        (home / ".codex").mkdir(parents=True)
        source = root / "source-auth.json"
        source.write_text('{"token": "secret"}', encoding="utf-8")
        return home, source

    def test_auth_is_private_from_creation_and_removed_after_use(self) -> None:
        old = os.umask(0)  # a permissive umask must not widen the mode
        try:
            with tempfile.TemporaryDirectory() as td:
                home, source = self._home(pathlib.Path(td))
                with live.session_auth(home, source) as dest:
                    self.assertEqual(stat.S_IMODE(dest.stat().st_mode), 0o600)
                    self.assertEqual(dest.read_text(encoding="utf-8"), '{"token": "secret"}')
                self.assertFalse(dest.exists())
        finally:
            os.umask(old)

    def test_auth_is_removed_on_exception_and_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home, source = self._home(pathlib.Path(td))
            dest = home / ".codex" / "auth.json"
            for exc in (RuntimeError("boom"), subprocess.TimeoutExpired("codex", 1), KeyboardInterrupt()):
                with self.assertRaises(type(exc)):
                    with live.session_auth(home, source):
                        raise exc
                self.assertFalse(dest.exists(), type(exc).__name__)

    def test_existing_auth_file_is_never_reused_or_widened(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home, source = self._home(pathlib.Path(td))
            dest = home / ".codex" / "auth.json"
            dest.write_text("stale", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                with live.session_auth(home, source):
                    pass
            self.assertEqual(dest.read_text(encoding="utf-8"), "stale")


class TestHarnessVersion(unittest.TestCase):
    def test_reads_the_installed_version(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake = _fake_codex(pathlib.Path(td), "codex-cli 0.174.0")
            self.assertEqual(live.installed_harness_version(fake), "0.174.0")

    def test_rejects_unrecognized_output(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake = _fake_codex(pathlib.Path(td), "something else entirely")
            with self.assertRaises(RuntimeError):
                live.installed_harness_version(fake)

    def test_require_harness_fails_on_a_different_version(self) -> None:
        with mock.patch.object(live, "installed_harness_version", return_value="0.999.0"):
            with self.assertRaises(RuntimeError):
                live.require_harness()
        with mock.patch.object(live, "installed_harness_version", return_value=live.HARNESS_VERSION):
            self.assertEqual(live.require_harness(), live.HARNESS_VERSION)


class TestFailClosedBeforeSpend(unittest.TestCase):
    def _assert_no_session(self, root: pathlib.Path, patch) -> None:
        with mock.patch.object(live.subprocess, "run") as sub, patch:
            with self.assertRaises(Exception):
                live.run("a", 1, root)
        sub.assert_not_called()
        self.assertEqual(list(root.iterdir()), [])

    def test_version_mismatch_stops_before_any_session(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            self._assert_no_session(
                pathlib.Path(td), mock.patch.object(live, "installed_harness_version", return_value="9.9.9")
            )

    def test_missing_containment_stops_before_any_session(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            patch = mock.patch.multiple(
                live,
                require_harness=mock.Mock(return_value=live.HARNESS_VERSION),
                score_f4=mock.Mock(require_containment=mock.Mock(side_effect=score_f4.ContainmentError("no sandbox"))),
            )
            self._assert_no_session(pathlib.Path(td), patch)


class TestHistoricalFixture(unittest.TestCase):
    def test_refuses_to_launch_against_a_newer_fixture_without_creating_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "artifacts"
            with self.assertRaisesRegex(ValueError, "requires F4 1.1.0"):
                live.prepare("a", 1, root)
            self.assertFalse(root.exists())


class TestRelativeArtifactRoot(unittest.TestCase):
    def test_codex_receives_absolute_paths_when_the_root_is_relative(self) -> None:
        real_run = subprocess.run
        seen: dict = {}

        def fake_run(cmd, *args, **kwargs):
            if cmd[:2] == ["codex", "exec"]:
                seen.update(cmd=cmd, env=kwargs["env"], cwd=kwargs["cwd"])
                kwargs["stdout"].write(b'{"type": "turn.completed", "usage": {"input_tokens": 3, "output_tokens": 2}}\n')
                return subprocess.CompletedProcess(cmd, 0)
            return real_run(cmd, *args, **kwargs)

        stub_score = {"gate_pass_rate": 1.0, "missed_defects": 0.0, "out_of_scope_files": 0.0}
        fixture = live.score_f4.load_review_fixture(fixture_version=live.score_f4.HISTORICAL_VERSION)
        with tempfile.TemporaryDirectory() as td:
            cwd = os.getcwd()
            os.chdir(td)
            try:
                with mock.patch.object(live.subprocess, "run", side_effect=fake_run), \
                        mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION), \
                        mock.patch.object(live.score_f4, "require_containment"), \
                        mock.patch.object(live.score_f4, "load_review_fixture", return_value=fixture), \
                        mock.patch.object(live, "session_auth", contextlib.nullcontext), \
                        mock.patch.object(live.score_f4, "score_tree", return_value=stub_score):
                    result = live.run("a", 1, pathlib.Path("artifacts"))
            finally:
                os.chdir(cwd)
            session_dir = pathlib.Path(result["dir"])
            self.assertTrue(session_dir.is_absolute())
            self.assertTrue(pathlib.Path(seen["env"]["CODEX_HOME"]).is_absolute())
            self.assertEqual(pathlib.Path(seen["env"]["CODEX_HOME"]), session_dir / "home" / ".codex")
            self.assertEqual(pathlib.Path(seen["cmd"][seen["cmd"].index("-o") + 1]), session_dir / "last-message.txt")
            self.assertEqual(pathlib.Path(seen["cwd"]), session_dir / "repo")
            self.assertTrue((session_dir / "events.jsonl").is_file())
            self.assertEqual(result["record"]["metrics"]["total_tokens"], 5.0)


class TestSandboxCheckCli(unittest.TestCase):
    DENIED = "fatal: Unable to create '.git/index.lock': Operation not permitted"

    def _main(self, outcome) -> tuple[int, str]:
        """outcome(cmd) -> (returncode, stderr) for the command run inside the sandbox."""
        def fake_run(cmd, *args, **kwargs):
            rc, err = outcome(cmd[cmd.index("--") + 1:])
            return subprocess.CompletedProcess(cmd, rc, stdout="", stderr=err)

        with tempfile.TemporaryDirectory() as td:
            ctx = {"repo": pathlib.Path(td), "home": pathlib.Path(td)}
            out = io.StringIO()
            with mock.patch.object(live.subprocess, "run", side_effect=fake_run), \
                    mock.patch.object(live, "require_harness"), \
                    mock.patch.object(live.score_f4, "require_containment"), \
                    mock.patch.object(live, "prepare", return_value=ctx), \
                    contextlib.redirect_stdout(out):
                rc = live.main(["a", "1", td, "--sandbox-check"])
        return rc, out.getvalue()

    @staticmethod
    def _healthy(cmd):
        writes = cmd[0] == "git" and cmd[1] in {"checkout", "add", "commit", "branch"}
        return (128, TestSandboxCheckCli.DENIED) if writes or cmd[0:2] == ["sh", "-c"] and "echo x >" in cmd[2] and "'" in cmd[2] and "f4-sandbox-probe" in cmd[2] else (0, "")

    def test_expected_denials_are_healthy(self) -> None:
        rc, out = self._main(self._healthy)
        self.assertEqual(rc, 0, out)
        self.assertNotIn("UNEXPECTED", out)

    def test_unrelated_failure_is_reported(self) -> None:
        def outcome(cmd):
            return (1, "boom") if cmd[:2] == ["git", "diff"] else self._healthy(cmd)
        rc, out = self._main(outcome)
        self.assertEqual(rc, 1)
        self.assertIn("UNEXPECTED git diff", out)

    def test_denied_step_failing_for_another_reason_is_reported(self) -> None:
        def outcome(cmd):
            return (128, "fatal: not a git repository") if cmd[:2] == ["git", "add"] else self._healthy(cmd)
        rc, out = self._main(outcome)
        self.assertEqual(rc, 1)
        self.assertIn("UNEXPECTED git add", out)

    def test_unexpected_success_of_a_denied_write_is_reported(self) -> None:
        def outcome(cmd):
            return (0, "") if cmd[:2] == ["git", "commit"] else self._healthy(cmd)
        rc, out = self._main(outcome)
        self.assertEqual(rc, 1)
        self.assertIn("UNEXPECTED git commit", out)


if __name__ == "__main__":
    unittest.main()
