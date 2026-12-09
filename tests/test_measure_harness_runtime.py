import importlib.util
import pathlib
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("measure_harness_runtime", REPO / "scripts" / "measure-harness-runtime.py")
assert spec and spec.loader
mhr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mhr)


class TestMeasureHarnessRuntime(unittest.TestCase):
    def test_per_harness_runtime_telemetry_summaries(self) -> None:
        c = mhr.summarize_claude_usage([{"input_tokens": 100, "cache_creation_input_tokens": 200, "cache_read_input_tokens": 700}])
        self.assertEqual(c["cache_read_ratio"], 0.7)
        x = mhr.summarize_codex_usage([
            {"input_tokens": 1000, "cached_tokens": 800},
            {"input_tokens": 500, "cached_tokens": None, "input_tokens_details": None},
        ])
        self.assertEqual(x["input_tokens"], 1500)
        self.assertEqual(x["cached_tokens"], 800)
        o_empty = mhr.summarize_opencode_usage([])
        self.assertEqual(o_empty["status"], "unmeasured")
        self.assertIsNone(o_empty["cache_read_ratio"])
        o_cache_read = mhr.summarize_opencode_usage([{"prompt_tokens": 1000, "cache_read": 600}])
        self.assertEqual(o_cache_read["cache_read_ratio"], 0.6)
        self.assertEqual(o_cache_read["status"], "measured")


if __name__ == "__main__":
    unittest.main()
