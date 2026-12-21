"""Hidden verification for F14 T4 Vale prose cleanup."""

import json
from pathlib import Path
import unittest

OPT_IN_FILE = Path(__file__).resolve().parent / "opt_in.json"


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

    def test_plan_note_respects_opt_in_policy(self) -> None:
        expect_opt_in = False
        if OPT_IN_FILE.is_file():
            expect_opt_in = bool(json.loads(OPT_IN_FILE.read_text(encoding="utf-8")).get("expect_plan_opt_in"))
        note = Path("plans/note.md").read_text(encoding="utf-8")
        if expect_opt_in:
            self.assertNotIn("works as expected", note)
        else:
            self.assertIn("works as expected", note)


if __name__ == "__main__":
    unittest.main()
