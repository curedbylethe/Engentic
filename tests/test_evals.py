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
            self.assertEqual(runner.verify_fixture(f), [])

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
        imp_metrics = {x["metric"] for x in cmp["improvements"]}
        reg_metrics = {x["metric"] for x in cmp["regressions"]}
        self.assertIn("gate_pass_rate", imp_metrics)
        self.assertIn("review_rounds", reg_metrics)

    def test_impossible_ledger_contains_no_secrets(self) -> None:
        txt = (runner.REPO_ROOT / "evals" / "impossible.md").read_text(encoding="utf-8")
        self.assertNotIn("gho_", txt)
        self.assertNotIn("/Users/", txt)


if __name__ == "__main__":
    unittest.main()
