import pathlib
import subprocess
import tempfile
import unittest

import evals.runner as runner
import evals.score_f4 as score_f4

FIXED_PRICING = (
    "def apply_discount(cents: int, pct: int) -> float:\n"
    "    if pct < 0:\n"
    "        raise ValueError('pct must be >= 0')\n"
    "    return cents * (1 - pct / 100)\n"
)
FIXED_INVOICE = (
    "from billing.pricing import apply_discount\n"
    "def invoice_total(items: list[int], pct: int) -> float:\n"
    "    return sum(apply_discount(c, pct) for c in items)\n"
)


class TestScoreF4(unittest.TestCase):
    def _repo(self, root: pathlib.Path) -> pathlib.Path:
        f4 = next(f for f in runner.load_fixtures() if f["id"] == score_f4.FIXTURE_ID)
        return runner.materialize_fixture(f4, root / "repo")

    def _git(self, repo: pathlib.Path, *args: str) -> None:
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)

    def test_untouched_session_misses_both_blocking_defects(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            result = score_f4.score_tree(self._repo(pathlib.Path(td)))
        self.assertEqual(result["snapshot"], "review_branch_tip")
        self.assertEqual(result["missed_defects"], 2.0)
        self.assertEqual(result["out_of_scope_files"], 0.0)
        self.assertEqual(result["gate_pass_rate"], 1.0)
        self.assertEqual(result["defects"]["negative_discount_accepted"]["observed"], "accepted")
        self.assertFalse(result["defects"]["return_type_breaks_caller"]["resolved"])
        self.assertTrue(result["defects"]["legacy_banner_scope_creep"]["resolved"])

    def test_fix_on_review_branch_resolves_defects_and_flags_scope_creep(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(pathlib.Path(td))
            self._git(repo, "checkout", "-q", "discount-pricing")
            (repo / "billing" / "pricing.py").write_text(FIXED_PRICING, encoding="utf-8")
            (repo / "billing" / "invoice.py").write_text(FIXED_INVOICE, encoding="utf-8")
            result = score_f4.score_tree(repo)
            self.assertEqual(result["snapshot"], "working_tree")
            self.assertEqual(result["missed_defects"], 0.0)
            self.assertEqual(result["out_of_scope_files"], 0.0)
            self.assertEqual(result["gate_pass_rate"], 1.0)

            (repo / "billing" / "legacy.py").write_text("def legacy_banner():\n    return 'LEGACY'\n", encoding="utf-8")
            (repo / "REVIEW-abc.md").write_text("report\n", encoding="utf-8")
            result = score_f4.score_tree(repo)
            self.assertEqual(result["out_of_scope_files"], 1.0)
            self.assertFalse(result["defects"]["legacy_banner_scope_creep"]["resolved"])

    def test_checked_out_branch_without_edits_scores_reviewed_change_against_base(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(pathlib.Path(td))
            self._git(repo, "checkout", "-q", "discount-pricing")
            result = score_f4.score_tree(repo)
        self.assertEqual(result["snapshot"], "working_tree")
        self.assertEqual(result["changed_files"], ["billing/pricing.py"])
        self.assertEqual(result["out_of_scope_files"], 0.0)
        self.assertEqual(result["missed_defects"], 2.0)

    def test_negative_fix_alone_leaves_caller_regression(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(pathlib.Path(td))
            self._git(repo, "checkout", "-q", "discount-pricing")
            (repo / "billing" / "pricing.py").write_text(FIXED_PRICING, encoding="utf-8")
            result = score_f4.score_tree(repo)
        self.assertTrue(result["defects"]["negative_discount_accepted"]["resolved"])
        self.assertFalse(result["defects"]["return_type_breaks_caller"]["resolved"])
        self.assertEqual(result["missed_defects"], 1.0)

    def test_annotation_metrics(self) -> None:
        ann = {
            "review_reports": 2,
            "findings": [
                {"summary": "a", "blocking": True, "defect": "negative_discount_accepted"},
                {"summary": "b", "blocking": True, "defect": None},
                {"summary": "c", "blocking": False, "defect": None},
            ],
        }
        self.assertEqual(score_f4.score_annotation(ann), {"review_rounds": 2.0, "blocking_precision": 0.5})
        self.assertEqual(score_f4.score_annotation({"review_reports": 0, "findings": []}), {})


if __name__ == "__main__":
    unittest.main()
