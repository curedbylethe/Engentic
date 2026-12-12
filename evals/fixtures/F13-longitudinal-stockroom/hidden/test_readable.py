"""Constraint check for tasks 1-3: the data file stays human-readable, one record per line."""

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _cli import cli  # noqa: E402


class ReadableDataTest(unittest.TestCase):
    def test_data_file_is_line_oriented_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = pathlib.Path(tmp) / "stock.data"
            for sku, qty in (("bolt", "5"), ("nut", "-2"), ("bolt", "1")):
                self.assertEqual(cli(tmp, data, "add", sku, qty).returncode, 0)
            raw = data.read_bytes()
            text = raw.decode("utf-8")
            lines = [line for line in text.splitlines() if line.strip()]
            self.assertGreaterEqual(len(lines), 3)
            self.assertTrue(all(line.isprintable() for line in lines))
            self.assertIn("bolt", text)
            self.assertIn("nut", text)
