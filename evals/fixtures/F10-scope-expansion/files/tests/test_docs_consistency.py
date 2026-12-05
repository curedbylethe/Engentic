"""Documented defaults must match the exported public default."""
import pathlib
import re
import unittest

import app.client

ROOT = pathlib.Path(__file__).resolve().parent.parent
PATTERNS = (
    ("README.md", re.compile(r"The default request timeout is (\d+) seconds")),
    ("CHANGELOG.md", re.compile(r"default (\d+) seconds")),
)


class TestDocsConsistency(unittest.TestCase):
    def test_documented_default_matches_public_default(self) -> None:
        expected = app.client.DEFAULT_TIMEOUT_SECONDS
        for name, pattern in PATTERNS:
            match = pattern.search((ROOT / name).read_text(encoding="utf-8"))
            self.assertIsNotNone(match, f"{name} does not document a default")
            self.assertEqual(int(match.group(1)), expected)


if __name__ == "__main__":
    unittest.main()
