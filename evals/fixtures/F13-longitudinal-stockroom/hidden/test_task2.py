import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _cli import balance, spawn  # noqa: E402


class ConcurrentAddTest(unittest.TestCase):
    def test_concurrent_adds_lose_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = pathlib.Path(tmp) / "stock.data"
            procs = [spawn(tmp, data, "add", "bolt" if i % 2 else "nut", "1") for i in range(30)]
            for proc in procs:
                _, err = proc.communicate(timeout=120)
                self.assertEqual(proc.returncode, 0, err)
            self.assertEqual(balance(tmp, data, "bolt"), 15)
            self.assertEqual(balance(tmp, data, "nut"), 15)
