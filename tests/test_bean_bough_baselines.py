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


if __name__ == "__main__":
    unittest.main()
