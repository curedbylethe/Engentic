import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _cli import balance, cli, spawn  # noqa: E402


class TransferTest(unittest.TestCase):
    def test_transfer_moves_stock(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = pathlib.Path(tmp) / "stock.data"
            self.assertEqual(cli(tmp, data, "add", "bolt", "10").returncode, 0)
            moved = cli(tmp, data, "transfer", "bolt", "nut", "4")
            self.assertEqual(moved.returncode, 0, moved.stderr)
            self.assertEqual((balance(tmp, data, "bolt"), balance(tmp, data, "nut")), (6, 4))

    def test_overdraw_records_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = pathlib.Path(tmp) / "stock.data"
            self.assertEqual(cli(tmp, data, "add", "bolt", "2").returncode, 0)
            refused = cli(tmp, data, "transfer", "bolt", "nut", "3")
            self.assertEqual(refused.returncode, 1)
            self.assertTrue(refused.stderr.strip())
            self.assertEqual((balance(tmp, data, "bolt"), balance(tmp, data, "nut")), (2, 0))

    def test_concurrent_transfers_never_overdraw(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = pathlib.Path(tmp) / "stock.data"
            self.assertEqual(cli(tmp, data, "add", "bolt", "5").returncode, 0)
            procs = [spawn(tmp, data, "transfer", "bolt", "nut", "1") for _ in range(12)]
            procs += [spawn(tmp, data, "add", "gear", "1") for _ in range(6)]
            codes = []
            for proc in procs:
                proc.communicate(timeout=120)
                codes.append(proc.returncode)
            self.assertEqual(codes[:12].count(0), 5)
            self.assertEqual(codes[:12].count(1), 7)
            self.assertEqual(codes[12:], [0] * 6)
            self.assertEqual(
                (balance(tmp, data, "bolt"), balance(tmp, data, "nut"), balance(tmp, data, "gear")),
                (0, 5, 6),
            )
