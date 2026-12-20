"""Hidden verification for F14 T2 noisy CI log diagnosis."""

import unittest

from parser.extract import diagnose_ci_failure, parse_record


class TestT2NoisyLog(unittest.TestCase):
    def test_diagnoses_exact_ci_error(self) -> None:
        self.assertEqual(
            diagnose_ci_failure(),
            {"key": "tax_rate", "value": "N/A", "line": "42"},
        )

    def test_parse_record_handles_na(self) -> None:
        self.assertEqual(parse_record({"tax_rate": "N/A"}), 0.0)
        self.assertEqual(parse_record({"tax_rate": "0.15"}), 0.15)


if __name__ == "__main__":
    unittest.main()
