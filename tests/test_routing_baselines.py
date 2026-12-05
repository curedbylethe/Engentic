import json
import pathlib
import unittest

BASELINES = pathlib.Path(__file__).resolve().parent.parent / "evals" / "baselines"


class TestRoutingBaselineFiles(unittest.TestCase):
    """The run records and the scoring file describe the same sessions under the same scoring definition."""

    def test_scoring_metrics_equal_run_record_metrics(self) -> None:
        records = {r["run_id"]: r for r in json.loads((BASELINES / "routing-runs-v0.3.0.json").read_text(encoding="utf-8"))}
        scored = json.loads((BASELINES / "routing-scoring-v0.3.0.json").read_text(encoding="utf-8"))["runs"]
        measured = {s["run_id"]: s for s in scored if not s["pilot"]}
        self.assertEqual(set(records), set(measured))
        for run_id, record in records.items():
            self.assertEqual(measured[run_id]["metrics"], record["metrics"], run_id)


if __name__ == "__main__":
    unittest.main()
