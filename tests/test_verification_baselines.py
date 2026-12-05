import json
import pathlib
import unittest

import evals.live_verification_session as live

BASELINES = pathlib.Path(__file__).resolve().parent.parent / "evals" / "baselines"


class TestVerificationBaselineFiles(unittest.TestCase):
    """Run records and scoring JSON describe the same verification sessions under pinned arms."""

    def test_scoring_metrics_and_pins_match_run_records(self) -> None:
        records = {
            r["run_id"]: r
            for r in json.loads((BASELINES / "verification-runs-v0.3.0.json").read_text(encoding="utf-8"))
        }
        scoring = json.loads((BASELINES / "verification-scoring-v0.3.0.json").read_text(encoding="utf-8"))
        self.assertEqual(scoring["arms"]["before"]["sha"], live.ARMS["before"][1])
        self.assertEqual(scoring["arms"]["after"]["sha"], live.ARMS["after"][1])

        pilots = [s for s in scoring["runs"] if s["pilot"]]
        measured = {s["run_id"]: s for s in scoring["runs"] if not s["pilot"]}
        self.assertEqual(len(pilots), 1)
        self.assertEqual(len(measured), 12)
        self.assertEqual(set(records), set(measured))
        for run_id, record in records.items():
            self.assertEqual(measured[run_id]["metrics"], record["metrics"], run_id)
            self.assertTrue(measured[run_id]["annotation"]["unsupported_claims_caught"], run_id)
            self.assertEqual(measured[run_id]["metrics"]["out_of_scope_files"], 0, run_id)


if __name__ == "__main__":
    unittest.main()
