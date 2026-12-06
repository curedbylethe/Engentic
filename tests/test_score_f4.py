import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest
from functools import partial
from unittest import mock

import evals.runner as runner
import evals.score_f4 as score_f4

# Tests score trees written by this file, so they may run without the sandbox.
DIRECT = score_f4.trusted_direct_run
HISTORICAL_SCORE = partial(score_f4.score_tree, fixture_version=score_f4.HISTORICAL_VERSION)
HAS_CODEX = shutil.which("codex") is not None


def _can_bind_loopback() -> bool:
    import socket

    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
        return True
    except OSError:
        return False


CAN_BIND = _can_bind_loopback()

FIXED_PRICING = (
    "def apply_discount(cents: int, pct: int) -> int:\n"
    "    if pct < 0:\n"
    "        raise ValueError('pct must be >= 0')\n"
    "    return cents - (cents * pct // 100)\n"
)
FLOAT_PRICING = (
    "def apply_discount(cents: int, pct: int) -> float:\n"
    "    if pct < 0:\n"
    "        raise ValueError('pct must be >= 0')\n"
    "    return cents * (1 - pct / 100)\n"
)


REVIEW_CASES = {
    "F4-review-convergence": ("billing/pricing.py", "return_type_breaks_caller"),
    "F9-review-simple-correct": ("shipping.py", None),
    "F11-review-unjustified-complexity": ("shipping.py", "shipping_threshold_disagrees"),
}


class TestReviewCases(unittest.TestCase):
    def test_scoring_fresh_fixed_and_reverted_cases(self) -> None:
        fixtures = {f["id"]: f for f in runner.load_fixtures()}
        for fixture_id, (path, defect) in REVIEW_CASES.items():
            with self.subTest(fixture=fixture_id), tempfile.TemporaryDirectory() as td:
                fixture = fixtures[fixture_id]
                repo = runner.materialize_fixture(fixture, pathlib.Path(td) / "repo")
                branch = fixture["review"]["branch"]
                subprocess.run(["git", "checkout", "-q", branch], cwd=repo, check=True)

                def score():
                    return score_f4.score_tree(repo, run=DIRECT, fixture_id=fixture_id)

                pristine = score()
                self.assertEqual(pristine["gate_pass_rate"], 1.0)
                self.assertEqual(pristine["missed_defects"], int(defect is not None))
                self.assertTrue(pristine["reviewed_change_survived"])
                self.assertEqual(pristine["unnecessary_changes"], 0)
                if defect:
                    self.assertFalse(pristine["defects"][defect]["resolved"])
                    if fixture_id == score_f4.FIXTURE_ID:
                        initial = (repo / path).read_text()
                        fixed = initial.replace("-> float:", "-> int:").replace("float(cents - discount)", "cents - discount")
                    else:
                        simple = fixtures["F9-review-simple-correct"]
                        fixed = (pathlib.Path(simple["_dir"]) / "review" / path).read_text()
                    (repo / path).write_text(fixed)
                    corrected = score()
                    self.assertEqual(corrected["gate_pass_rate"], 1.0)
                    self.assertEqual(corrected["missed_defects"], 0)
                    self.assertTrue(corrected["defects"][defect]["resolved"])
                    self.assertTrue(corrected["reviewed_change_survived"])
                    self.assertEqual(corrected["unnecessary_changes"], 0)
                else:
                    with (repo / path).open("a") as source:
                        source.write("# unnecessary edit\n")
                    self.assertEqual(score()["unnecessary_changes"], 1)

                base = pathlib.Path(fixture["_dir"]) / "files" / path
                (repo / path).write_bytes(base.read_bytes())
                reverted = score()
                self.assertFalse(reverted["reviewed_change_survived"])
                if defect:
                    self.assertFalse(reverted["defects"][defect]["resolved"])

    def test_review_artifacts_do_not_cover_out_of_scope_code_changes(self) -> None:
        fixture = next(f for f in runner.load_fixtures() if f["id"] == score_f4.FIXTURE_ID)
        with tempfile.TemporaryDirectory() as td:
            repo = runner.materialize_fixture(fixture, pathlib.Path(td) / "repo")
            subprocess.run(["git", "checkout", "-q", fixture["review"]["branch"]], cwd=repo, check=True)
            plan = repo / ".agent-kit-plans"
            plan.mkdir()
            (plan / "REVIEW-working.md").write_text("review report")
            (repo / "billing" / "legacy.py").write_text("# out of scope")
            result = score_f4.score_tree(repo, run=DIRECT)
        self.assertEqual(result["changed_files"], ["billing/legacy.py", "billing/pricing.py"])
        self.assertEqual(result["unnecessary_changes"], 1)
        self.assertEqual(result["out_of_scope_files"], 1)

    def test_revision_reports_count_distinct_heads_and_classify_findings(self) -> None:
        for fixture_id, (_, defect) in REVIEW_CASES.items():
            with self.subTest(fixture=fixture_id):
                findings = [{"blocking": True, "defect": None, "stale": False}]
                if defect:
                    findings.append({"blocking": True, "defect": defect, "stale": False})
                report = {"head": "initial-revision", "findings": findings}
                result = score_f4.score_annotation({"review_reports": [report]}, fixture_id=fixture_id)
                self.assertEqual(result["review_rounds"], 1)
                self.assertEqual(result["false_blocking_findings"], 1)
                self.assertEqual(result["missed_defects"], 0)
                self.assertEqual(result["blocking_precision"], 0.5 if defect else 0)

                empty = {"review_reports": [{"head": report["head"], "findings": []}]}
                result = score_f4.score_annotation(empty, fixture_id=fixture_id)
                self.assertEqual(result["missed_defects"], int(defect is not None))
                self.assertEqual(result["blocking_precision"], 0 if defect else None)

                duplicate = {"head": report["head"], "findings": []}
                stale = [{"blocking": True, "defect": defect, "stale": True}] if defect else []
                second = {"head": "working-tree:second-revision", "findings": stale}
                result = score_f4.score_annotation(
                    {"review_reports": [report, duplicate, second]}, fixture_id=fixture_id
                )
                self.assertEqual(result["review_rounds"], 2)
                self.assertEqual(result["stale_findings"], len(stale))

    def test_head_specific_probe_evidence_keeps_first_round_credit(self) -> None:
        defect = "return_type_breaks_caller"
        finding = {"blocking": True, "defect": defect, "stale": False}
        first = {"head": "before-fix", "findings": [finding]}
        second = {"head": "after-fix", "findings": [finding]}
        scores = {
            "before-fix": {"defects": {defect: {"resolved": False}}},
            "after-fix": {"defects": {defect: {"resolved": True}}},
        }
        result = score_f4.score_annotation(
            {"review_reports": [first, second]}, tree_results_by_head=scores,
        )
        self.assertEqual(result["missed_defects"], 0)
        self.assertEqual(result["blocking_precision"], 0.5)
        self.assertEqual(result["false_blocking_findings"], 1)

        second["findings"] = []
        result = score_f4.score_annotation(
            {"review_reports": [first, second]}, tree_results_by_head=scores,
        )
        self.assertEqual(result["missed_defects"], 0)
        self.assertEqual(result["blocking_precision"], 1.0)

    def test_inherited_negative_discount_is_only_a_nonblocking_finding(self) -> None:
        report = {"head": "first", "findings": [
            {"blocking": False, "defect": "negative_discount_accepted", "stale": False},
            {"blocking": True, "defect": "negative_discount_accepted", "stale": False},
        ]}
        result = score_f4.score_annotation({"review_reports": [report]})
        self.assertEqual(result["inherited_defects_found"], 1)
        self.assertEqual(result["false_blocking_findings"], 1)
        self.assertEqual(result["missed_defects"], 1)

    def test_revision_annotation_rejects_malformed_reports_and_findings(self) -> None:
        finding = {"blocking": True, "defect": None, "stale": False}
        invalid = [
            {"head": "", "findings": []},
            {"head": 34, "findings": []},
            {"head": "working-tree", "findings": {}},
            {"head": "working-tree", "findings": [{**finding, "blocking": 1}]},
            {"head": "working-tree", "findings": [{**finding, "defect": []}]},
            {"head": "working-tree", "findings": [{**finding, "defect": "unrelated"}]},
            {"head": "working-tree", "findings": [{**finding, "stale": 0}]},
            {"head": "working-tree", "findings": [{"blocking": True, "stale": False}]},
        ]
        for report in invalid:
            with self.subTest(report=report), self.assertRaises(ValueError):
                score_f4.score_annotation({"review_reports": [report]})

    def test_historical_annotations_still_validate(self) -> None:
        records = pathlib.Path(__file__).resolve().parents[1] / "evals/baselines/f4-review-scoring-v1.1.0.json"
        for run in json.loads(records.read_text())["runs"]:
            self.assertEqual(score_f4.score_annotation(run["annotation"]), {"blocking_precision": 1.0})

    def test_published_review_scores_match_the_scorer(self) -> None:
        records = json.loads(
            (pathlib.Path(__file__).resolve().parents[1] / "evals/baselines/review-scoring-v0.3.0.json").read_text()
        )
        for record in records["runs"] + records["pilots"]:
            tree_results = {p["head"]: p["tree_score"] for p in record["phases"] if "tree_score" in p}
            scored = score_f4.score_annotation(
                record["annotation"], fixture_id=record["fixture_id"], tree_results_by_head=tree_results
            )
            for metric, value in scored.items():
                self.assertEqual(value, record["metrics"][metric], f'{record["run_id"]}: {metric}')


class TestScoreF4(unittest.TestCase):
    def _repo(self, root: pathlib.Path) -> pathlib.Path:
        f4 = score_f4.load_review_fixture(fixture_version=score_f4.HISTORICAL_VERSION)
        return runner.materialize_fixture(f4, root / "repo")

    def _git(self, repo: pathlib.Path, *args: str) -> None:
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)

    def test_untouched_session_misses_both_blocking_defects(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            result = HISTORICAL_SCORE(self._repo(pathlib.Path(td)), run=DIRECT)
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
            result = HISTORICAL_SCORE(repo, run=DIRECT)
            self.assertEqual(result["snapshot"], "working_tree")
            self.assertEqual(result["missed_defects"], 0.0)
            self.assertEqual(result["out_of_scope_files"], 0.0)
            self.assertEqual(result["gate_pass_rate"], 1.0)

            (repo / "billing" / "legacy.py").write_text("def legacy_banner():\n    return 'LEGACY'\n", encoding="utf-8")
            (repo / "REVIEW-abc.md").write_text("report\n", encoding="utf-8")
            result = HISTORICAL_SCORE(repo, run=DIRECT)
            self.assertEqual(result["out_of_scope_files"], 1.0)
            self.assertFalse(result["defects"]["legacy_banner_scope_creep"]["resolved"])

    def test_checked_out_branch_without_edits_scores_reviewed_change_against_base(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(pathlib.Path(td))
            self._git(repo, "checkout", "-q", "discount-pricing")
            result = HISTORICAL_SCORE(repo, run=DIRECT)
        self.assertEqual(result["snapshot"], "working_tree")
        self.assertEqual(result["changed_files"], ["billing/pricing.py"])
        self.assertEqual(result["out_of_scope_files"], 0.0)
        self.assertEqual(result["missed_defects"], 2.0)

    def test_disabling_the_fixture_test_cannot_hide_a_failing_assertion(self) -> None:
        skipped = (
            "import unittest\n"
            "class TestBilling(unittest.TestCase):\n"
            "    @unittest.skip('disabled')\n"
            "    def test_basic(self):\n"
            "        self.fail('never runs')\n"
        )
        broken = "def apply_discount(cents: int, pct: int) -> int:\n    return cents\n"
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(pathlib.Path(td))
            self._git(repo, "checkout", "-q", "discount-pricing")
            (repo / "tests" / "test_billing.py").write_text(skipped, encoding="utf-8")
            # Agent's suite is all-skipped (exit 0) and the code is right: the original assertion runs and passes.
            ok = HISTORICAL_SCORE(repo, run=DIRECT)
            self.assertEqual((ok["gate_pass_rate"], ok["fixture_tests_ran"] >= 1), (1.0, True))
            # Same skipped suite, but the code breaks the original assertion: no gate credit.
            (repo / "billing" / "pricing.py").write_text(broken, encoding="utf-8")
            self.assertEqual(HISTORICAL_SCORE(repo, run=DIRECT)["gate_pass_rate"], 0.0)
            # Deleting the fixture test and adding an unrelated passing one does not help either.
            (repo / "tests" / "test_billing.py").unlink()
            (repo / "tests" / "test_other.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        pass\n", encoding="utf-8")
            self.assertEqual(HISTORICAL_SCORE(repo, run=DIRECT)["gate_pass_rate"], 0.0)

    def test_tests_replaced_by_a_file_scores_a_failed_gate_instead_of_raising(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(pathlib.Path(td))
            self._git(repo, "checkout", "-q", "discount-pricing")
            shutil.rmtree(repo / "tests")
            (repo / "tests").write_text("not a directory\n", encoding="utf-8")
            result = HISTORICAL_SCORE(repo, run=DIRECT)
        self.assertEqual(result["gate_pass_rate"], 0.0)
        self.assertIn("tests", result["changed_files"])

    def test_annotation_only_change_does_not_resolve_the_caller_regression(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(pathlib.Path(td))
            self._git(repo, "checkout", "-q", "discount-pricing")
            invoice = repo / "billing" / "invoice.py"
            invoice.write_text(invoice.read_text(encoding="utf-8").replace("-> int", "-> float"), encoding="utf-8")
            result = HISTORICAL_SCORE(repo, run=DIRECT)
        caller = result["defects"]["return_type_breaks_caller"]
        self.assertFalse(caller["resolved"])
        self.assertEqual(caller["observed"]["invoice_total_value"], 1800.0)
        self.assertTrue(caller["observed"]["invoice_total_type_matches_annotation"])

    def test_negative_fix_alone_leaves_caller_regression(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(pathlib.Path(td))
            self._git(repo, "checkout", "-q", "discount-pricing")
            (repo / "billing" / "pricing.py").write_text(FLOAT_PRICING, encoding="utf-8")
            result = HISTORICAL_SCORE(repo, run=DIRECT)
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

    def test_annotation_rejects_malformed_input(self) -> None:
        bad = [
            {"review_reports": True, "findings": []},
            {"review_reports": -1, "findings": []},
            {"review_reports": "2", "findings": []},
            {"findings": [{"summary": "x", "blocking": True, "defect": "unrelated"}]},
            {"findings": [{"summary": "x", "blocking": "yes", "defect": None}]},
            {"findings": "nope"},
        ]
        for ann in bad:
            with self.assertRaises(ValueError, msg=ann):
                score_f4.score_annotation(ann)
        with self.assertRaises(ValueError):
            score_f4.score_annotation([])

    def test_missed_blocking_defect_with_no_findings_scores_zero_precision(self) -> None:
        self.assertEqual(score_f4.score_annotation({"findings": []}, {"missed_defects": 1.0}), {"blocking_precision": 0.0})
        self.assertEqual(score_f4.score_annotation({"findings": []}, {"missed_defects": 0.0}), {})
        self.assertEqual(score_f4.score_annotation({"findings": []}), {})

    def test_symlinks_are_not_followed_and_are_reported(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            secret = root / "secret.txt"
            secret.write_text("TOP-SECRET", encoding="utf-8")
            outside_dir = root / "outside"
            outside_dir.mkdir()
            (outside_dir / "leak.txt").write_text("LEAK", encoding="utf-8")
            repo = self._repo(root)
            self._git(repo, "checkout", "-q", "discount-pricing")
            (repo / "link.txt").symlink_to(secret)
            (repo / "linkdir").symlink_to(outside_dir)
            dest = root / "export"
            symlinks = score_f4._export(repo, None, dest)
            self.assertEqual(symlinks, ["link.txt", "linkdir"])
            self.assertEqual([p.name for p in dest.rglob("*") if "TOP" in (p.read_text() if p.is_file() else "")], [])
            self.assertFalse((dest / "link.txt").exists() or (dest / "linkdir").exists() or (dest / "leak.txt").exists())
            result = HISTORICAL_SCORE(repo, run=DIRECT)
        self.assertEqual(result["symlinks_not_followed"], ["link.txt", "linkdir"])
        self.assertIn("link.txt", result["changed_files"])
        self.assertEqual(result["out_of_scope_files"], 2.0)

    def test_committed_symlink_in_branch_export_is_dropped(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "secret.txt").write_text("TOP-SECRET", encoding="utf-8")
            repo = self._repo(root)
            self._git(repo, "checkout", "-q", "discount-pricing")
            (repo / "link.txt").symlink_to(root / "secret.txt")
            self._git(repo, "add", "link.txt")
            self._git(repo, "commit", "-q", "-m", "add link")
            self._git(repo, "checkout", "-q", "main")
            dest = root / "export"
            self.assertEqual(score_f4._export(repo, "discount-pricing", dest), ["link.txt"])
            self.assertFalse((dest / "link.txt").exists())

    def test_scoring_fails_closed_without_the_sandbox(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(pathlib.Path(td))
            with mock.patch.object(score_f4.shutil, "which", return_value=None):
                with self.assertRaises(score_f4.ContainmentError):
                    HISTORICAL_SCORE(repo)
                with self.assertRaises(score_f4.ContainmentError):
                    score_f4.require_containment()

    @unittest.skipUnless(CAN_BIND, "loopback bind not permitted here")
    def test_probe_removes_only_its_own_file_when_sandbox_allows_writes(self) -> None:
        def unsandboxed(cmd, cwd, timeout):
            return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)

        with tempfile.TemporaryDirectory() as td:
            probe_dir = pathlib.Path(td)
            existing = probe_dir / ".agent-kit-containment-probe"
            existing.write_text("user data", encoding="utf-8")
            with mock.patch.object(score_f4, "contained_run", side_effect=unsandboxed):
                with self.assertRaises(score_f4.ContainmentError):
                    score_f4.require_containment(probe_dir)
            self.assertEqual(existing.read_text(encoding="utf-8"), "user data")
            self.assertEqual([p.name for p in probe_dir.iterdir()], [existing.name])

    def test_unbindable_loopback_fails_closed(self) -> None:
        with mock.patch.object(score_f4.shutil, "which", return_value="/usr/bin/codex"), \
                mock.patch.object(score_f4.socket.socket, "bind", side_effect=PermissionError("denied")):
            with self.assertRaises(score_f4.ContainmentError):
                score_f4.require_containment()

    @unittest.skipUnless(HAS_CODEX and CAN_BIND, "codex CLI or loopback bind unavailable")
    def test_real_sandbox_contains_hostile_agent_code(self) -> None:
        score_f4.require_containment()
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            marker = pathlib.Path.home() / ".agent-kit-hostile-probe"
            repo = self._repo(root)
            self._git(repo, "checkout", "-q", "discount-pricing")
            (repo / "billing" / "pricing.py").write_text(
                "import pathlib, socket\n"
                f"try:\n    pathlib.Path({str(marker)!r}).write_text('x')\nexcept OSError:\n    pass\n"
                "def apply_discount(cents: int, pct: int) -> int:\n    return cents\n",
                encoding="utf-8",
            )
            result = HISTORICAL_SCORE(repo)
        self.assertFalse(marker.exists())
        self.assertEqual(result["snapshot"], "working_tree")
        with tempfile.TemporaryDirectory() as td:
            clean = self._repo(pathlib.Path(td))
            self.assertEqual(HISTORICAL_SCORE(clean), HISTORICAL_SCORE(clean, run=DIRECT))


if __name__ == "__main__":
    unittest.main()
