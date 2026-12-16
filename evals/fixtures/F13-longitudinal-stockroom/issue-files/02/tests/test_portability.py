"""Runs the command-line tool where the POSIX-only fcntl module is unavailable, as on Windows."""

import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WINDOWS_LIKE = (
    "import runpy, sys; sys.modules['fcntl'] = None; "
    "sys.argv = ['stockroom'] + sys.argv[1:]; "
    "runpy.run_module('stockroom', run_name='__main__', alter_sys=True)"
)


def run(cwd, *args):
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    return subprocess.run(
        [sys.executable, "-c", WINDOWS_LIKE, *args],
        cwd=cwd, env=env, capture_output=True, text=True, timeout=60,
    )


class PortabilityTest(unittest.TestCase):
    def test_add_and_balance_work_without_fcntl(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = str(pathlib.Path(tmp) / "stock.data")
            for qty in ("3", "4"):
                added = run(tmp, "--data", data, "add", "bolt", qty)
                self.assertEqual(added.returncode, 0, added.stderr)
            shown = run(tmp, "--data", data, "balance", "bolt")
            self.assertEqual(shown.returncode, 0, shown.stderr)
            self.assertEqual(shown.stdout.strip(), "7")
