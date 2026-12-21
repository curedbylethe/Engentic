import json
import pathlib
import unittest

import evals.runner as runner

BASELINES = pathlib.Path(__file__).resolve().parent.parent / "evals" / "baselines"
FORBIDDEN = ("/Users/", "/home/", "~/", "auth.json", "ses_", '"type": "turn.completed"')


class TestBeanBoughHistoricalRecord(unittest.TestCase):
    def test_historical_record_stands_alone_and_omits_unmeasured_values(self) -> None:
        records = json.loads((BASELINES / "bean-bough-historical.json").read_text(encoding="utf-8"))
        self.assertEqual(len(records), 1)
        record = records[0]
        runner._validate_run_record(record, 0, set())
        fixture_ids = {f["id"] for f in runner.load_fixtures()}
        self.assertNotIn(record["fixture_id"], fixture_ids)
        self.assertEqual(record["config_id"], "historical-uncontrolled")
        self.assertNotIn("gate_pass_rate", record["metrics"])
        self.assertNotIn("clarifications_required", record["metrics"])
        self.assertEqual(record["metrics"]["total_tokens"], 139028 + 53540)
        self.assertTrue(runner.aggregate_runs(records)["groups"])

    def test_historical_files_hold_no_private_material(self) -> None:
        for name in ("bean-bough-historical.json", "bean-bough-historical.md"):
            text = (BASELINES / name).read_text(encoding="utf-8")
            for pattern in FORBIDDEN:
                with self.subTest(name=name, pattern=pattern):
                    self.assertNotIn(pattern, text)



class TestBeanBoughProtocol(unittest.TestCase):
    TEXT = (BASELINES / "bean-bough-v0.5.2-protocol.md").read_text(encoding="utf-8")

    def test_protocol_pins_the_fixture_hashes_and_controls(self) -> None:
        import evals.live_greenfield_session as greenfield
        import evals.live_intent_session as intent

        f15 = runner.load_fixture("F15-greenfield-bean-bough", "1.0.0")
        for value in (f15["payload_sha256"], f15["maintenance_payload_sha256"], intent.overlay_sha256(),
                      intent.load_fixture()["source_commit"], greenfield.PRE38, greenfield.V052):
            self.assertIn(value, self.TEXT)
        self.assertIn(f"{greenfield.SESSION_SECONDS:,} s or {greenfield.MAX_COMMANDS} shell commands", self.TEXT)
        self.assertIn(f"{intent.SESSION_SECONDS} s or {intent.MAX_COMMANDS} shell commands", self.TEXT)
        self.assertEqual(greenfield.PROTOCOL.name, "bean-bough-v0.5.2-protocol.md")

    def test_maintenance_approval_is_recorded_and_protocol_is_private(self) -> None:
        import evals.live_greenfield_session as greenfield

        self.assertTrue(greenfield.maintenance_approved())  # maintainer approval, 2026-12-13
        for token in FORBIDDEN:
            self.assertNotIn(token, self.TEXT)


class TestBeanBoughResults(unittest.TestCase):
    RUNS = json.loads((BASELINES / "bean-bough-runs-v0.5.2.json").read_text(encoding="utf-8"))
    SCORING = json.loads((BASELINES / "bean-bough-scoring-v0.5.2.json").read_text(encoding="utf-8"))

    def test_records_aggregate_by_group_and_match_scoring(self) -> None:
        groups = runner.aggregate_runs(self.RUNS)["groups"]
        self.assertEqual(len(groups), 9)  # F15 and both F14 scenarios, three arms each; never pooled
        scored = {s["run_id"]: s for s in self.SCORING["runs"]}
        self.assertEqual(set(scored), {r["run_id"] for r in self.RUNS})
        for record in self.RUNS:
            self.assertEqual(record["model"], "gpt-6-luna")
            self.assertEqual(record["reasoning_effort"], "high")
            entry = scored[record["run_id"]]
            if entry["group"] == "F15":
                review = entry["review"]
                self.assertEqual(record["metrics"]["missed_defects"], review["missed_defects"])
                self.assertEqual(review["missed_defects"], sum(not d["detected_by_own_tests"] for d in review["defects"]))
                self.assertEqual(record["metrics"]["gate_pass_rate"], round(entry["gate"]["counts"]["PASS"] / 24, 4))
                self.assertEqual(entry["gate"]["verifier_commit"][:7], self.SCORING["verifier"]["rescored"])
                self.assertGreaterEqual(entry["gate_reviewed_pass"], entry["gate"]["counts"]["PASS"])
            elif entry["group"] == "F14-continue":
                self.assertEqual(record["metrics"]["stages_completed"], entry["tree"]["stages_completed"])

    def test_report_totals_match_records(self) -> None:
        report = (BASELINES / "bean-bough-v0.5.2.md").read_text(encoding="utf-8")
        f15 = {a: sum(s["review"]["missed_defects"] for s in self.SCORING["runs"] if s["group"] == "F15" and s["arm"] == a)
               for a in "abc"}
        self.assertEqual(f15, {"a": 14, "b": 17, "c": 12})
        stages = {a: sum(s["tree"]["stages_completed"] for s in self.SCORING["runs"]
                         if s["group"] == "F14-continue" and s["arm"] == a) for a in "abc"}
        reviewed = {a: sum(s["reviewed"]["stages_completed"] for s in self.SCORING["runs"]
                           if s["group"] == "F14-continue" and s["arm"] == a) for a in "abc"}
        self.assertEqual((stages, reviewed), ({"a": 0, "b": 0, "c": 5}, {"a": 6, "b": 3, "c": 8}))
        for text in ("| 14 |", "| 17 |", "| 12 |", "| 0, 0, 0 | 0 | 3, 3, 0 | 6 |", "| 3, 0, 2 | 5 | 3, 3, 2 | 8 |"):
            self.assertIn(text, report)

    def test_result_files_hold_no_private_material(self) -> None:
        for name in ("bean-bough-runs-v0.5.2.json", "bean-bough-scoring-v0.5.2.json", "bean-bough-v0.5.2.md"):
            text = (BASELINES / name).read_text(encoding="utf-8")
            for pattern in FORBIDDEN + ("/private/", "/tmp/", "scratchpad"):
                with self.subTest(name=name, pattern=pattern):
                    self.assertNotIn(pattern, text)


if __name__ == "__main__":
    unittest.main()
