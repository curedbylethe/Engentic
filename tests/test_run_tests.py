"""Check that parallel discovery preserves serial coverage."""

from pathlib import Path
import runpy
import unittest


def test_ids(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from test_ids(test)
        else:
            yield test.id()


class TestRunTests(unittest.TestCase):
    def test_worker_ids_match_discovery(self):
        root = Path(__file__).resolve().parents[1]
        discover = runpy.run_path(str(root / "scripts/run-tests.py"))["discover"]
        serial = unittest.TestLoader().discover(str(root / "tests"))
        first = list(test_ids(discover(0, 2)))
        second = list(test_ids(discover(1, 2)))
        self.assertTrue(first and second)
        self.assertCountEqual(first + second, test_ids(serial))
