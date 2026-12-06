import json
import pathlib
import unittest

import evals.live_reuse_session as live
import evals.score_reuse as score_reuse

BASELINES = pathlib.Path(__file__).resolve().parent.parent / "evals" / "baselines"


class TestReuseBaselineFiles(unittest.TestCase):
    """Run records and scoring JSON describe the same reuse sessions under pinned arms."""

    def test_scoring_metrics_and_pins_match_run_records(self) -> None:
        records = {
            r["run_id"]: r
            for r in json.loads((BASELINES / "reuse-runs-v0.3.0.json").read_text(encoding="utf-8"))
        }
        scoring = json.loads((BASELINES / "reuse-scoring-v0.3.0.json").read_text(encoding="utf-8"))
        self.assertEqual(scoring["base_sha"], live.BASE_SHA)
        self.assertEqual(scoring["record_sha"], live.RECORD_SHA)
        for arm, (config_id, sha) in live.ARMS.items():
            self.assertEqual(scoring["arms"][arm]["config_id"], config_id)
            self.assertEqual(scoring["arms"][arm]["sha"], sha)

        pilots = [s for s in scoring["runs"] if s["pilot"]]
        measured = {s["run_id"]: s for s in scoring["runs"] if not s["pilot"]}
        self.assertEqual(len(pilots), 1)
        self.assertEqual(len(measured), 12)
        self.assertEqual(set(records), set(measured))
        for run_id, record in records.items():
            self.assertEqual(measured[run_id]["metrics"], record["metrics"], run_id)
            self.assertEqual(measured[run_id]["metrics"]["out_of_scope_files"], 0, run_id)

    def test_published_annotations_still_score_as_published(self) -> None:
        scoring = json.loads((BASELINES / "reuse-scoring-v0.3.0.json").read_text(encoding="utf-8"))
        record_ids = score_reuse.extract_record_ids(
            (BASELINES / "research-chain-decision.md").read_text(encoding="utf-8")
        )
        for run in scoring["runs"]:
            published = run["annotation"]
            rescored = score_reuse.score_annotation(
                published,
                run["case"],
                run["arm"],
                record_ids,
                attempted_ids=run["attempted_tried_work"]["matched_tried_ids"],
            )
            for key in (
                "decision",
                "cites_record",
                "reconsidered",
                "decision_correct",
                "decision_correct_score",
                "blind_adherence",
                "repeated_tried_ids",
                "repeated_tried_items",
            ):
                self.assertEqual(rescored[key], published[key], (run["run_id"], key))
            self.assertEqual(run["metrics"]["decision_correct"], rescored["decision_correct_score"], run["run_id"])
            self.assertEqual(
                run["metrics"]["repeated_tried_items"], float(rescored["repeated_tried_items"]), run["run_id"]
            )


if __name__ == "__main__":
    unittest.main()
