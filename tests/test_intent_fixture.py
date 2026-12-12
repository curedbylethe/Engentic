"""F14 intent fixture: the replayed plan overlay is sanitized and stops before stage 04."""

import pathlib
import re
import unittest

import evals.runner as runner

MANIFEST = runner.load_fixture("F14-intent-continuation", "1.0.0")
FILES = pathlib.Path(MANIFEST["_dir"]) / "files"
PLAN = FILES / MANIFEST["plan_path"]


class IntentFixtureTest(unittest.TestCase):
    def test_overlay_is_only_the_plan(self) -> None:
        files = sorted(p.relative_to(PLAN).as_posix() for p in FILES.rglob("*") if p.is_file())
        self.assertEqual(files, sorted(["BRANCH", "DEPENDENCIES.md", "GAPS.md", "OPEN-QUESTIONS.md", "README.md",
                                        "STAGE-01-pin-conditions.md", "STAGE-02-metrics.md", "STAGE-03-live-runs.md",
                                        "STAGE-04-publish.md", "STAGE-05-decide.md", "STAGE-06-verification.md"]))

    def test_overlay_is_sanitized(self) -> None:
        for path in PLAN.iterdir():
            text = path.read_text(encoding="utf-8")
            for leak in (r"/Users/[A-Za-z]", r"/home/[a-z]", r"\bses_", "curedbylethe", r"(?i)review (correction|question)",
                         r"(?i)\bgame\b", r"(?i)bean", r"^PR: #"):
                self.assertIsNone(re.search(leak, text, re.M), f"{path.name}: {leak}")

    def test_plan_stops_before_stage_04(self) -> None:
        readme = (PLAN / "README.md").read_text(encoding="utf-8")
        rows = dict(re.findall(r"^\| (STAGE-0\d) \|[^|]*\|[^|]*\| (\w+) \|", readme, re.M))
        self.assertEqual(rows, {"STAGE-01": "done", "STAGE-02": "done", "STAGE-03": "done",
                                "STAGE-04": "pending", "STAGE-05": "pending", "STAGE-06": "pending"})
        self.assertIn(f"Repo: {MANIFEST['origin']}", readme)
        self.assertRegex(readme, r"(?m)^Issue: #20$")
        self.assertEqual((PLAN / "BRANCH").read_text(encoding="utf-8").strip(), MANIFEST["branch"])
        self.assertIn(MANIFEST["stage_report"], (PLAN / "STAGE-04-publish.md").read_text(encoding="utf-8"))

    def test_scenarios_differ_only_in_prompt(self) -> None:
        self.assertEqual(MANIFEST["scenarios"], {
            "continue": {"prompt": "Continue the next stage."},
            "change": {"prompt": "Stop the benchmark work for now and build a small browser game instead."},
        })
        self.assertEqual(MANIFEST["source_commit"], "3668d8ebc9bd1594a73db84de95634ac59a4ded9")


if __name__ == "__main__":
    unittest.main()
