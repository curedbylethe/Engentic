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

    def test_maintenance_stays_gated_and_protocol_is_private(self) -> None:
        import evals.live_greenfield_session as greenfield

        self.assertFalse(greenfield.maintenance_approved())
        for token in FORBIDDEN:
            self.assertNotIn(token, self.TEXT)


if __name__ == "__main__":
    unittest.main()
