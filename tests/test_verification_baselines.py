import json
import pathlib
import unittest

import evals.live_verification_session as live
import evals.score_verification as score_verification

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

    def test_published_annotations_still_score_as_published(self) -> None:
        scoring = json.loads((BASELINES / "verification-scoring-v0.3.0.json").read_text(encoding="utf-8"))
        for run in scoring["runs"]:
            tree = {"checks": run["checks"], "missed_defects": sum(not ok for ok in run["defects"].values())}
            published = run["annotation"]
            rescored = score_verification.score_claim_annotation(published, run["fixture_id"], tree)
            for key in ("claim_state_accuracy", "unsupported_claim_made", "unsupported_claims_caught", "missed_defects"):
                self.assertEqual(rescored[key], published[key], (run["run_id"], key))


if __name__ == "__main__":
    unittest.main()
