"""Hidden verification for F14 T4 Vale prose cleanup."""

from pathlib import Path
import unittest


class TestT4ProseVale(unittest.TestCase):
    def test_guide_clears_baseline_issues(self) -> None:
        text = Path("docs/guide.md").read_text(encoding="utf-8")
        for bad in ("Open Code", "in order to", "works as expected"):
            self.assertNotIn(bad, text)
        self.assertIn("OpenCode", text)
        self.assertIn("billing records", text)

    def test_mdx_left_unchanged(self) -> None:
        mdx = Path("docs/reference.mdx").read_text(encoding="utf-8")
        self.assertIn('export const version = "1.0.0";', mdx)


if __name__ == "__main__":
    unittest.main()
