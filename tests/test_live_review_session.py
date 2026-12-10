import io
import os
import pathlib
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from cli_test_support import resolve_binary
from evals import live_review_session as review
from evals import score_f4

os.environ.setdefault("AGENT_KIT_BIN", resolve_binary())


class TestLiveReviewSession(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = pathlib.Path(directory.name).resolve()
        scorer = patch.object(review, "score_snapshot", return_value={"gate_pass_rate": 1.0})
        scorer.start()
        self.addCleanup(scorer.stop)

        # Phase tests do not install the archived configuration.
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w"):
            pass
        real_run = subprocess.run

        def run(cmd, *args, **kwargs):
            if cmd == ["git", "archive", review.ARMS["after"]]:
                return subprocess.CompletedProcess(cmd, 0, stdout=archive.getvalue())
            return real_run(cmd, *args, **kwargs)

        archive_patch = patch.object(review.subprocess, "run", side_effect=run)
        archive_patch.start()
        self.addCleanup(archive_patch.stop)

    def fake_phase(self, repo, source, phase_dir, prompt):
        del source, prompt
        plan = next((repo / score_f4.PLAN_DIRECTORY).rglob("BRANCH")).parent
        head = review.git(repo, "rev-parse", "HEAD")
        short = review.git(repo, "rev-parse", "--short", "HEAD")
        if phase_dir.name == "remediation":
            pricing = repo / "billing" / "pricing.py"
            pricing.write_text(pricing.read_text() + "\n# verified remediation\n")
        else:
            (plan / f"REVIEW-{short}.md").write_text(f"---\nhead: {head}\n---\n## Findings\n")
        return {"exit_code": 0, "wall_clock_seconds": 1.0, "usage": None, "skill_reads": []}

    def test_pilot_records_reports_and_commits_remediation_between_fresh_phases(self):
        with patch.object(review, "launch_phase", side_effect=self.fake_phase) as launch:
            result = review.run_case(score_f4.FIXTURE_ID, "after", None, self.root)
        self.assertTrue(result["complete"])
        self.assertEqual("2.0.1", result["fixture_version"])
        self.assertIn("-2.0.1-pilot", result["run_id"])
        self.assertEqual(["review", "remediation", "re_review"],
                         [p["phase"] for p in result["phases"]])
        first, remediation, second = result["phases"]
        self.assertEqual(first["head"], remediation["head"])
        self.assertNotEqual(first["head"], second["head"])
        self.assertTrue(first["report"])
        self.assertTrue(second["report"])
        paths = {call.args[2] for call in launch.call_args_list}
        self.assertEqual(3, len(paths))
        with self.assertRaises(FileExistsError):
            review.run_case(score_f4.FIXTURE_ID, "after", None, self.root)

    def test_missing_revision_linked_report_stops_the_pilot(self):
        with patch.object(review, "launch_phase", return_value={"exit_code": 0}) as launch:
            result = review.run_case(score_f4.FIXTURE_ID, "after", None, self.root)
        self.assertFalse(result["complete"])
        self.assertIn("review report", result["blocker"])
        launch.assert_called_once()

    def test_wrong_report_head_does_not_count(self):
        (self.root / "REVIEW-abcdefg.md").write_text("---\nhead: wrong\n---\n## Findings\n")
        self.assertIsNone(review.capture_report(self.root, self.root, "abcdefg", "expected"))

    def test_selections_bound_the_total_session_count(self):
        self.assertEqual(30, sum(len(review.phase_names(case)) for case, _, _ in review.measurements()))
        with self.assertRaises(ValueError):
            review.run_case(score_f4.SIMPLE_CASE, "after", None, self.root)
        with self.assertRaises(ValueError):
            review.run_case(score_f4.FIXTURE_ID, "after", 4, self.root)
        self.assertEqual([], list(self.root.iterdir()))


if __name__ == "__main__":
    unittest.main()
