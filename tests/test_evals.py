import json
import pathlib
import tempfile
import unittest

import evals.runner as runner


class TestEvalHarness(unittest.TestCase):
    def test_all_six_fixtures_present_and_valid(self) -> None:
        fixtures = runner.load_fixtures()
        ids = [f["id"] for f in fixtures]
        self.assertEqual(len(fixtures), 6)
        self.assertIn("F1-stale-docs-bugfix", ids)
        self.assertIn("F6-stateful-audit", ids)
        for f in fixtures:
            self.assertEqual(runner.verify_fixture(f, run_checks=True), [])

        # Confirm verify_fixture fails if expected_initial_status mismatches actual check exit code
        f2 = dict(next(f for f in fixtures if f["id"] == "F2-reassessment-debug"))
        f2["expected_initial_status"] = "pass"
        errs = runner.verify_fixture(f2, run_checks=True)
        self.assertTrue(any("expected initial check to pass" in e for e in errs))

    def test_materialize_creates_isolated_git_repo(self) -> None:
        fixtures = runner.load_fixtures()
        with tempfile.TemporaryDirectory() as td:
            dest = pathlib.Path(td) / "f1"
            out = runner.materialize_fixture(fixtures[0], dest)
            self.assertTrue((out / ".git").is_dir())
            self.assertTrue((out / "AGENTS.md").is_file())

    def test_aggregate_and_compare_detects_variability_and_regression(self) -> None:
        base_records = [
            {"fixture_id": "F1", "harness": "codex", "model": "m1", "metrics": {"gate_pass_rate": 1.0, "review_rounds": 2}},
            {"fixture_id": "F1", "harness": "codex", "model": "m1", "metrics": {"gate_pass_rate": 0.5, "review_rounds": 3}},
            {"fixture_id": "F1", "harness": "codex", "model": "m1", "metrics": {"gate_pass_rate": 1.0, "review_rounds": 2}},
        ]
        cand_records = [
            {"fixture_id": "F1", "harness": "codex", "model": "m1", "metrics": {"gate_pass_rate": 1.0, "review_rounds": 3}},
            {"fixture_id": "F1", "harness": "codex", "model": "m1", "metrics": {"gate_pass_rate": 1.0, "review_rounds": 4}},
            {"fixture_id": "F1", "harness": "codex", "model": "m1", "metrics": {"gate_pass_rate": 1.0, "review_rounds": 3}},
        ]
        base = runner.aggregate_runs(base_records)
        cand = runner.aggregate_runs(cand_records)
        self.assertTrue(base["fixtures"]["F1"]["preliminary"])
        self.assertEqual(base["fixtures"]["F1"]["metrics"]["gate_pass_rate"]["spread"], 0.5)
        cmp = runner.compare_summaries(base, cand)
        self.assertTrue(cmp["complete"])
        self.assertEqual(cmp["missing_fixtures"], [])
        self.assertEqual(cmp["missing_metrics"], [])
        imp_metrics = {x["metric"] for x in cmp["improvements"]}
        reg_metrics = {x["metric"] for x in cmp["regressions"]}
        self.assertIn("gate_pass_rate", imp_metrics)
        self.assertIn("review_rounds", reg_metrics)

        # Empty candidate must be marked incomplete with missing fixtures, never silent pass
        empty_cmp = runner.compare_summaries(base, runner.aggregate_runs([]))
        self.assertFalse(empty_cmp["complete"])
        self.assertEqual(empty_cmp["missing_fixtures"], ["F1"])
        self.assertEqual(empty_cmp["compared_metrics"], 0)

        # Partial candidate missing a metric must also be marked incomplete
        partial = runner.aggregate_runs([
            {"fixture_id": "F1", "harness": "codex", "model": "m1", "metrics": {"gate_pass_rate": 1.0}}
        ])
        partial_cmp = runner.compare_summaries(base, partial)
        self.assertFalse(partial_cmp["complete"])
        self.assertEqual(partial_cmp["missing_metrics"], [{"fixture": "F1", "metric": "review_rounds"}])

    def test_impossible_ledger_contains_no_secrets(self) -> None:
        txt = (runner.REPO_ROOT / "evals" / "impossible.md").read_text(encoding="utf-8")
        self.assertNotIn("gho_", txt)
        self.assertNotIn("/Users/", txt)


if __name__ == "__main__":
    unittest.main()
