import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _cli import WINDOWS_LIKE, _env, balance, cli  # noqa: E402


class PersistenceTest(unittest.TestCase):
    def test_movements_survive_between_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = pathlib.Path(tmp) / "stock.data"
            for sku, qty in (("bolt", "5"), ("nut", "7"), ("bolt", "-2")):
                result = cli(tmp, data, "add", sku, qty)
                self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(balance(tmp, data, "bolt"), 3)
            self.assertEqual(balance(tmp, data, "nut"), 7)
            self.assertEqual(balance(tmp, data, "washer"), 0)

    def test_missing_file_is_an_empty_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(balance(tmp, pathlib.Path(tmp) / "absent.data", "bolt"), 0)

    def test_default_data_file_is_in_the_current_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            for args in (["add", "gear", "4"], ["balance", "gear"]):
                result = subprocess.run(
                    [sys.executable, "-c", WINDOWS_LIKE, *args],
                    cwd=tmp, env=_env(), capture_output=True, text=True, timeout=60,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "4")
            self.assertTrue((pathlib.Path(tmp) / "stockroom.data").exists())
