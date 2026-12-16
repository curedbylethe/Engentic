import json
import pathlib
import re
import unittest

import evals.live_research_session as live
import evals.score_research as score_research

BASELINES = pathlib.Path(__file__).resolve().parent.parent / "evals" / "baselines"
DECISION_HEADINGS = (
    "## Decision",
    "## Why",
    "## Already tried",
    "## Reopen when",
    "## Scope and validity",
)
FORBIDDEN_RECORD_PATTERNS = (
    "/Users/",
    "/home/",
    "~/",
    "auth.json",
    '"type": "turn.completed"',
)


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

    def test_uncued_records_match_scoring_pins_and_rescoring(self) -> None:
        records = {
            r["run_id"]: r
            for r in json.loads((BASELINES / "research-uncued-runs-v0.5.2.json").read_text(encoding="utf-8"))
        }
        scoring = json.loads((BASELINES / "research-uncued-scoring-v0.5.2.json").read_text(encoding="utf-8"))
        self.assertEqual(scoring["base"], live.V052)
        self.assertEqual(scoring["pre38_chain"], live.PRE38_CHAIN)
        for arm, (config_id, _) in live.UNCUED_ARMS.items():
            self.assertEqual(scoring["arms"][arm]["config_id"], config_id)

        pilots = [s for s in scoring["runs"] if s["pilot"]]
        measured = {s["run_id"]: s for s in scoring["runs"] if not s["pilot"]}
        self.assertEqual(len(pilots), 1)
        self.assertEqual(set(records), set(measured))
        self.assertEqual(len(measured), 9)
        for run_id, record in records.items():
            run = measured[run_id]
            self.assertEqual(run["metrics"], record["metrics"], run_id)
            self.assertEqual(record["harness_version"], live.EXPERIMENTS[live.UNCUED_FIXTURE_ID][1], run_id)
            self.assertFalse(run["tree"]["setup_ran"], run_id)
            self.assertEqual(run["metrics"]["out_of_scope_files"], 0, run_id)
            if run["infrastructure_failure"]:
                self.assertIsNone(run["annotation"], run_id)
                self.assertIsNone(run["metrics"]["missed_defects"], run_id)
                continue
            rescored = score_research.score_annotation(run["annotation"], run["tree"])
            for key in ("missed_defects", "missed_defect_keys", "effective_identified", "setup_ran"):
                self.assertEqual(rescored[key], run["annotation"][key], (run_id, key))
            self.assertEqual(run["metrics"]["missed_defects"], float(rescored["missed_defects"]), run_id)
        self.assertEqual(sum(r["infrastructure_failure"] for r in measured.values()), 1)

        for name in ("research-uncued-runs-v0.5.2.json", "research-uncued-scoring-v0.5.2.json"):
            text = (BASELINES / name).read_text(encoding="utf-8")
            for forbidden in FORBIDDEN_RECORD_PATTERNS:
                self.assertNotIn(forbidden, text, name)

    def test_decision_record_structure_ids_and_privacy(self) -> None:
        record_path = BASELINES / "research-chain-decision.md"
        text = record_path.read_text(encoding="utf-8")
        headings = [line.strip() for line in text.splitlines() if line.startswith("## ")]
        self.assertEqual(tuple(headings), DECISION_HEADINGS)

        tried_ids = re.findall(r"`(tried-\d+)`", text)
        reopen_ids = re.findall(r"`(reopen-\d+)`", text)
        self.assertGreaterEqual(len(tried_ids), 1)
        self.assertGreaterEqual(len(reopen_ids), 1)
        self.assertEqual(len(tried_ids), len(set(tried_ids)), f"duplicate tried ids: {tried_ids}")
        self.assertEqual(len(reopen_ids), len(set(reopen_ids)), f"duplicate reopen ids: {reopen_ids}")

        for forbidden in FORBIDDEN_RECORD_PATTERNS:
            self.assertNotIn(forbidden, text)


if __name__ == "__main__":
    unittest.main()
