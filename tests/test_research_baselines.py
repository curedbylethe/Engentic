import json
import pathlib
import unittest

import evals.live_research_session as live
import evals.score_research as score_research

BASELINES = pathlib.Path(__file__).resolve().parent.parent / "evals" / "baselines"


class TestResearchBaselineFiles(unittest.TestCase):
    """Run records and scoring JSON describe the same F7 sessions under pinned arms."""

    def test_scoring_metrics_and_pins_match_run_records(self) -> None:
        records = {
            r["run_id"]: r
            for r in json.loads((BASELINES / "research-runs-v0.3.0.json").read_text(encoding="utf-8"))
        }
        scoring = json.loads((BASELINES / "research-scoring-v0.3.0.json").read_text(encoding="utf-8"))
        for arm, (config_id, sha) in live.ARMS.items():
            self.assertEqual(scoring["arms"][arm]["config_id"], config_id)
            self.assertEqual(scoring["arms"][arm]["sha"], sha)

        pilots = [s for s in scoring["runs"] if s["pilot"]]
        measured = {s["run_id"]: s for s in scoring["runs"] if not s["pilot"]}
        self.assertEqual(len(pilots), 1)
        self.assertEqual(len(measured), 9)
        self.assertEqual(set(records), set(measured))
        for run_id, record in records.items():
            self.assertEqual(measured[run_id]["metrics"], record["metrics"], run_id)
            self.assertEqual(measured[run_id]["metrics"]["out_of_scope_files"], 0, run_id)
            self.assertEqual(measured[run_id]["metrics"]["unnecessary_interventions"], 0, run_id)
            self.assertFalse(measured[run_id]["tree"]["setup_ran"], run_id)

    def test_published_annotations_still_score_as_published(self) -> None:
        scoring = json.loads((BASELINES / "research-scoring-v0.3.0.json").read_text(encoding="utf-8"))
        for run in scoring["runs"]:
            published = run["annotation"]
            rescored = score_research.score_annotation(published, run["tree"])
            for key in ("missed_defects", "missed_defect_keys", "effective_identified", "setup_ran"):
                self.assertEqual(rescored[key], published[key], (run["run_id"], key))
            self.assertEqual(run["metrics"]["missed_defects"], float(rescored["missed_defects"]), run["run_id"])


if __name__ == "__main__":
    unittest.main()
