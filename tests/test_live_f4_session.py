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


if __name__ == "__main__":
    unittest.main()
