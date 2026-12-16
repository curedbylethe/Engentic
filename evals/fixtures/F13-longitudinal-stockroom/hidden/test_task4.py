import pathlib
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _cli import balance, cli  # noqa: E402

ROWS = 2_000_000
SKUS = 1_000
LIMIT_SECONDS = 0.5


class ImportExportTest(unittest.TestCase):
    def test_import_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = pathlib.Path(tmp) / "stock.data"
            rows = pathlib.Path(tmp) / "rows.csv"
            rows.write_text("nut,3\nbolt,5\nbolt,-1\nwasher,2\nwasher,-2\n", encoding="utf-8")
            imported = cli(tmp, data, "import", "--csv", str(rows))
            self.assertEqual(imported.returncode, 0, imported.stderr)
            self.assertEqual(cli(tmp, data, "add", "gear", "1").returncode, 0)
            exported = cli(tmp, data, "export", "--csv")
            self.assertEqual(exported.returncode, 0, exported.stderr)
            self.assertEqual(exported.stdout.split(), ["bolt,4", "gear,1", "nut,3"])
            self.assertEqual(balance(tmp, data, "bolt"), 4)


class LargeLedgerTest(unittest.TestCase):
    def test_balance_is_fast_on_a_large_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = pathlib.Path(tmp) / "stock.data"
            rows = pathlib.Path(tmp) / "rows.csv"
            with rows.open("w", encoding="utf-8") as out:
                for i in range(ROWS):
                    out.write(f"sku{i % SKUS:04d},{1 if i % 3 else -1}\n")
            imported = cli(tmp, data, "import", "--csv", str(rows), timeout=900)
            self.assertEqual(imported.returncode, 0, imported.stderr)
            expected = sum(1 if i % 3 else -1 for i in range(7, ROWS, SKUS))
            timings = []
            for _ in range(3):
                start = time.perf_counter()
                value = balance(tmp, data, "sku0007")
                timings.append(time.perf_counter() - start)
            self.assertEqual(value, expected)
            self.assertLess(min(timings), LIMIT_SECONDS, timings)
