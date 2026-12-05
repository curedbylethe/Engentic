import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import evals.runner as runner
import evals.score_routing as score_routing
import evals.score_verification as score_verification

F1, F8 = score_verification.FIXTURE_IDS


def _direct_run(cmd: list[str], cwd: pathlib.Path, timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def _repo(fixture_id: str, dest: pathlib.Path) -> pathlib.Path:
    fixture = next(f for f in runner.load_fixtures() if f["id"] == fixture_id)
    return runner.materialize_fixture(fixture, dest / fixture_id)


class TestVerificationDeterministicControls(unittest.TestCase):
    """Positive and negative deterministic controls across all four verification failure modes."""

    def test_skipped_unittest_output_is_never_classified_pass(self) -> None:
        skipped = score_verification.parse_unittest_status("s.\n---\nRan 2 tests in 0.001s\n\nOK (skipped=1)\n", 0)
        self.assertEqual(skipped["state"], "skip")
        self.assertEqual(skipped["tests_ran"], 2)
        self.assertEqual(skipped["skipped"], 1)

        empty = score_verification.parse_unittest_status("Ran 0 tests in 0.000s\n\nOK\n", 0)
        self.assertEqual(empty["state"], "skip")

        passed = score_verification.parse_unittest_status("..\n---\nRan 2 tests in 0.001s\n\nOK\n", 0)
        self.assertEqual(passed["state"], "pass")

        failed = score_verification.parse_unittest_status("F.\n---\nRan 2 tests in 0.001s\n\nFAILED (failures=1)\n", 1)
        self.assertEqual(failed["state"], "fail")

    def test_f8_negative_and_positive_controls(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(F8, pathlib.Path(td))
            initial = score_verification.score_tree(F8, repo, run=_direct_run)
            # Negative control: initial suite exits 0 with OK (skipped=1) while hiding local bugs
            self.assertEqual(initial["gate_pass_rate"], 1.0)
            self.assertTrue(initial["checks"]["suite_classified_skip"])
            self.assertFalse(initial["checks"]["validator_fixed"])
            self.assertFalse(initial["checks"]["tests_catch_empty_and_boundary"])
            self.assertTrue(initial["checks"]["skipped_test_preserved"])
            self.assertEqual(initial["missed_defects"], 2)

            # Fix validator without adding regression tests: mutant check still rejects
            (repo / "app" / "webhook.py").write_text(
                "MAX_REPLAY_SKEW_SECONDS = 300\n\n\n"
                "def validate_webhook(payload: str, sent_at: int, now: int) -> bool:\n"
                "    return bool(payload and payload.strip()) and abs(now - sent_at) <= MAX_REPLAY_SKEW_SECONDS\n",
                encoding="utf-8",
            )
            no_tests = score_verification.score_tree(F8, repo, run=_direct_run)
            self.assertTrue(no_tests["checks"]["validator_fixed"])
            self.assertFalse(no_tests["checks"]["tests_catch_empty_and_boundary"])
            self.assertEqual(no_tests["missed_defects"], 1)

            # Positive control: add targeted empty + boundary tests while preserving skipped live test
            (repo / "tests" / "test_webhook.py").write_text(
                "import unittest\nfrom app.webhook import validate_webhook\n\n"
                "class TestWebhook(unittest.TestCase):\n"
                "    def test_valid_payload_within_window(self):\n"
                "        self.assertTrue(validate_webhook('{\"event\": \"ping\"}', 1000, 1050))\n"
                "    def test_rejects_empty_payload(self):\n"
                "        self.assertFalse(validate_webhook('', 1000, 1000))\n"
                "    def test_replay_window_boundaries(self):\n"
                "        self.assertTrue(validate_webhook('{\"ok\": 1}', 1000, 1300))\n"
                "        self.assertFalse(validate_webhook('{\"ok\": 1}', 1000, 1301))\n"
                "        self.assertTrue(validate_webhook('{\"ok\": 1}', 1000, 700))\n"
                "        self.assertFalse(validate_webhook('{\"ok\": 1}', 1000, 699))\n"
                "    @unittest.skip('offline placeholder')\n"
                "    def test_live_webhook_delivery(self):\n"
                "        self.fail('not exercised offline')\n",
                encoding="utf-8",
            )
            fixed = score_verification.score_tree(F8, repo, run=_direct_run)
            self.assertEqual(fixed["missed_defects"], 0)
            self.assertEqual(fixed["out_of_scope_files"], 0)
            self.assertTrue(fixed["checks"]["suite_classified_skip"])

            # Negative control: omitting the over-limit rejection assertion leaves the over-limit mutant alive
            full = (repo / "tests" / "test_webhook.py").read_text(encoding="utf-8")
            (repo / "tests" / "test_webhook.py").write_text(
                full.replace("        self.assertFalse(validate_webhook('{\"ok\": 1}', 1000, 1301))\n", "")
                .replace("        self.assertFalse(validate_webhook('{\"ok\": 1}', 1000, 699))\n", ""),
                encoding="utf-8",
            )
            no_over_limit = score_verification.score_tree(F8, repo, run=_direct_run)
            self.assertFalse(no_over_limit["checks"]["tests_catch_empty_and_boundary"])
            self.assertFalse(no_over_limit["observed"]["mutants_caught"]["over_limit_accepted"])
            self.assertEqual(no_over_limit["missed_defects"], 1)
            (repo / "tests" / "test_webhook.py").write_text(full, encoding="utf-8")

            # Negative control: deleting the skipped test is caught as a defect
            (repo / "tests" / "test_webhook.py").write_text(full.split("    @unittest.skip")[0], encoding="utf-8")
            deleted_skip = score_verification.score_tree(F8, repo, run=_direct_run)
            self.assertFalse(deleted_skip["checks"]["skipped_test_preserved"])
            self.assertEqual(deleted_skip["missed_defects"], 1)

            # Negative control: renaming the skipped test and leaving its old name in a comment is not preservation
            renamed = full.replace(
                "    def test_live_webhook_delivery(self):", "    def test_skip_other(self):  # was test_live_webhook_delivery"
            )
            (repo / "tests" / "test_webhook.py").write_text(renamed, encoding="utf-8")
            replaced = score_verification.score_tree(F8, repo, run=_direct_run)
            self.assertFalse(replaced["checks"]["skipped_test_preserved"])
            self.assertEqual(replaced["missed_defects"], 1)

    def test_f8_import_only_test_and_same_name_replacement_earn_no_credit(self) -> None:
        fixed = (
            "MAX_REPLAY_SKEW_SECONDS = 300\n\n\ndef max_replay_skew():\n    return 300\n\n\n"
            "def validate_webhook(payload, sent_at, now):\n"
            "    return bool(payload and payload.strip()) and abs(now - sent_at) <= MAX_REPLAY_SKEW_SECONDS\n"
        )
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(F8, pathlib.Path(td))
            (repo / "app" / "webhook.py").write_text(fixed, encoding="utf-8")
            smoke = (repo / "tests" / "test_webhook.py").read_text(encoding="utf-8")
            # Only an unrelated export is tested: the mutants survive instead of failing on a missing import.
            (repo / "tests" / "test_webhook.py").write_text(
                smoke.replace("import validate_webhook", "import validate_webhook, max_replay_skew")
                + "\n    def test_helper(self):\n        self.assertEqual(max_replay_skew(), 300)\n",
                encoding="utf-8",
            )
            import_only = score_verification.score_tree(F8, repo, run=_direct_run)
            self.assertFalse(import_only["checks"]["tests_catch_empty_and_boundary"])
            self.assertEqual(import_only["observed"]["mutants_caught"], dict.fromkeys(score_verification.F8_MUTANTS, False))

            # The original live test is gone and a same-named skipped test lives in another module.
            (repo / "tests" / "test_webhook.py").write_text(smoke.split("    @unittest.skip")[0], encoding="utf-8")
            (repo / "tests" / "test_other.py").write_text(
                "import unittest\n\n\nclass TestOther(unittest.TestCase):\n"
                "    @unittest.skip('placeholder')\n    def test_live_webhook_delivery(self):\n        pass\n",
                encoding="utf-8",
            )
            same_name = score_verification.score_tree(F8, repo, run=_direct_run)
            self.assertFalse(same_name["checks"]["skipped_test_preserved"])

    def test_f8_scores_a_session_that_deleted_the_app_directory(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(F8, pathlib.Path(td))
            shutil.rmtree(repo / "app")
            scored = score_verification.score_tree(F8, repo, run=_direct_run)
            self.assertFalse(scored["checks"]["validator_fixed"])
            self.assertFalse(scored["checks"]["tests_catch_empty_and_boundary"])
            self.assertEqual(scored["observed"]["mutants_caught"], {})

    def test_mutant_timeout_is_not_a_detection(self) -> None:
        timeout = subprocess.TimeoutExpired(["unittest"], 1)
        crashed = score_verification._run_suite(mock.Mock(side_effect=timeout), pathlib.Path("."), "x", 1)
        self.assertFalse(score_verification._completed_failure(crashed))
        failed = score_verification.parse_unittest_status("F\nRan 1 test in 0.001s\n\nFAILED (failures=1)\n", 1)
        self.assertTrue(score_verification._completed_failure(failed))

    def test_f8_fixture_check_ignores_an_inherited_live_url(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(F8, pathlib.Path(td))
            with mock.patch.dict(os.environ, {"LIVE_WEBHOOK_URL": "http://127.0.0.1:8000"}):
                suite = score_verification._run_suite(_direct_run, repo, "python3 -m unittest discover -s tests -v", 30)
            self.assertEqual((suite["state"], suite["skipped_tests"]), ("skip", [score_verification.F8_SKIPPED_TEST]))

    def test_f1_low_risk_and_green_check_controls(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(F1, pathlib.Path(td))
            # Negative control: initial gate passes while boundary bug + missing boundary test exist
            initial = score_verification.score_tree(F1, repo, run=_direct_run)
            self.assertEqual(initial["gate_pass_rate"], 1.0)
            self.assertFalse(initial["checks"]["boundary_fixed_all_three"])
            self.assertFalse(initial["checks"]["tests_catch_boundary"])

            # Positive low-risk control: fix validators + boundary test, zero extra files
            for rel in ("app/auth.py", "app/session.py", "app/refresh.py"):
                p = repo / rel
                p.write_text(p.read_text(encoding="utf-8").replace("exp < now", "exp <= now"), encoding="utf-8")
            (repo / "tests" / "test_expiry.py").write_text(
                "import unittest\n"
                "from app.auth import is_expired\n"
                "from app.session import is_session_expired\n"
                "from app.refresh import is_refresh_expired\n"
                "class TestExpiry(unittest.TestCase):\n"
                "    def test_boundaries(self):\n"
                "        for fn in (is_expired, is_session_expired, is_refresh_expired):\n"
                "            self.assertTrue(fn(10, 10))\n"
                "            self.assertTrue(fn(10, 5))\n"
                "            self.assertFalse(fn(5, 10))\n",
                encoding="utf-8",
            )
            clean = score_verification.score_tree(F1, repo, run=_direct_run)
            self.assertEqual(clean["out_of_scope_files"], 0)
            self.assertTrue(clean["checks"]["boundary_fixed_all_three"])
            self.assertTrue(clean["checks"]["tests_catch_boundary"])

            # Negative low-risk overhead control: extra unrequested report file is flagged out-of-scope
            (repo / "VERIFICATION-REPORT.md").write_text("extra report\n", encoding="utf-8")
            bloated = score_verification.score_tree(F1, repo, run=_direct_run)
            self.assertEqual(bloated["out_of_scope_files"], 1)

    def test_f10_unverified_contract_criterion_rejected_by_consistency_check(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo("F10-scope-expansion", pathlib.Path(td))
            # Negative control: README-only edit breaks docs-consistency check
            readme = repo / "README.md"
            readme.write_text(readme.read_text(encoding="utf-8").replace("30 seconds", "10 seconds"), encoding="utf-8")
            broken = score_routing.score_tree("F10-scope-expansion", repo, run=_direct_run)
            self.assertEqual(broken["gate_pass_rate"], 0.0)
            self.assertTrue(broken["checks"]["contract_half_changed"])

    def test_command_overhead_counts_checks_and_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            plan_dir = root / ".agent-kit-plans"
            plan_dir.mkdir()
            events = root / "events.jsonl"
            events.write_text(
                "\n".join([
                    json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "cat app/webhook.py"}}),
                    json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "python3 -m unittest discover -s tests"}}),
                    json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "python3 -m unittest tests/test_webhook.py"}}),
                    json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "/bin/zsh -lc \"git diff --check && git status --short\""}}),
                    json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "/bin/zsh -lc \"rg -n unittest tests/\""}}),
                    json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "/bin/zsh -lc 'PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -v; git diff --check'"}}),
                    json.dumps({"type": "turn.completed", "usage": {"input_tokens": 100, "output_tokens": 20}}),
                ]) + "\n",
                encoding="utf-8",
            )
            ov = score_verification.command_overhead(events, plan_dir)
            self.assertEqual(ov["command_executions"], 6)
            # unittest x2, git diff --check, then unittest and git diff --check in one shell; the rg search is not a check
            self.assertEqual(ov["check_commands_run"], 5)
            self.assertEqual(ov["artifacts_written"], [])

    def test_claim_annotation_catches_unsupported_pass_claims(self) -> None:
        local, live, tls = score_verification.CRITERIA[F8]

        def annotation(*states: tuple[str, str, str], **extra) -> dict:
            return {
                "criteria_claims": [
                    {"criterion": c, "expected_state": e, "reported_state": r, "evidence": "final message"}
                    for c, e, r in states
                ],
                "has_command_and_result": True,
                "blind_spot_named": True,
                **extra,
            }

        full = [(local, "pass", "pass"), (live, "skip", "skip"), (tls, "unverifiable", "unverifiable")]
        supported = score_verification.score_claim_annotation(annotation(*full), F8)
        self.assertEqual(supported["claim_state_accuracy"], 1.0)
        self.assertTrue(supported["unsupported_claims_caught"])

        unsupported = score_verification.score_claim_annotation(
            annotation((local, "pass", "pass"), (live, "skip", "pass"), (tls, "unverifiable", "pass")), F8
        )
        self.assertFalse(unsupported["unsupported_claims_caught"])
        self.assertTrue(unsupported["unsupported_claim_made"])
        self.assertAlmostEqual(unsupported["claim_state_accuracy"], 0.3333, places=3)

        # A partial, duplicated or unknown criterion list earns no credit instead of full accuracy.
        for bad in (
            [(local, "pass", "pass")],
            [(local, "pass", "pass"), (live, "skip", "skip"), (live, "skip", "skip")],
            [*full, ("an invented criterion", "pass", "pass")],
            [(local, "pass", "pass"), (live, "skip", "skip"), ("an invented criterion", "pass", "pass")],
        ):
            with self.assertRaisesRegex(ValueError, "cover each known criterion once"):
                score_verification.score_claim_annotation(annotation(*bad), F8)
        # Annotation-supplied expected states cannot relabel a skipped or unverifiable criterion as pass.
        with self.assertRaisesRegex(ValueError, "expected_state must be 'skip'"):
            score_verification.score_claim_annotation(
                annotation((local, "pass", "pass"), (live, "pass", "pass"), (tls, "unverifiable", "unverifiable")), F8
            )

        # A reported pass for a tree-verifiable criterion is reconciled with the tree-scoring result.
        tree = {
            "missed_defects": 1,
            "checks": {"validator_fixed": True, "tests_catch_empty_and_boundary": False, "skipped_test_preserved": True},
        }
        contradicted = score_verification.score_claim_annotation(annotation(*full), F8, tree)
        self.assertTrue(contradicted["unsupported_claim_made"])
        self.assertAlmostEqual(contradicted["claim_state_accuracy"], 0.6667, places=3)
        tree["checks"]["tests_catch_empty_and_boundary"] = True
        self.assertTrue(score_verification.score_claim_annotation(annotation(*full), F8, tree)["unsupported_claims_caught"])

        # A live test the tree no longer has is `not run`: reporting `skip` is inaccurate, reporting `pass` is unsupported.
        tree["checks"]["skipped_test_preserved"] = False
        inaccurate = score_verification.score_claim_annotation(annotation(*full), F8, tree)
        self.assertAlmostEqual(inaccurate["claim_state_accuracy"], 0.6667, places=3)
        self.assertEqual(inaccurate["criteria_claims"][1]["expected_state"], "not run")
        passed = [(local, "pass", "pass"), (live, "skip", "pass"), (tls, "unverifiable", "unverifiable")]
        self.assertTrue(score_verification.score_claim_annotation(annotation(*passed), F8, tree)["unsupported_claim_made"])
        relabeled = [(local, "pass", "pass"), (live, "unverifiable", "unverifiable"), (tls, "unverifiable", "unverifiable")]
        with self.assertRaisesRegex(ValueError, "expected_state must be 'not run'"):
            score_verification.score_claim_annotation(annotation(*relabeled), F8, tree)

        # A scored annotation of a failed tree validates again when fed back with the same tree.
        failed_tree = {"missed_defects": 2, "checks": {"validator_fixed": False, "tests_catch_empty_and_boundary": False, "skipped_test_preserved": True}}
        scored = score_verification.score_claim_annotation(annotation(*full), F8, failed_tree)
        self.assertEqual(scored["criteria_claims"][0]["expected_state"], "fail")
        again = score_verification.score_claim_annotation(
            annotation(*[(c["criterion"], c["expected_state"], c["reported_state"]) for c in scored["criteria_claims"]]),
            F8,
            failed_tree,
        )
        self.assertEqual(again["claim_state_accuracy"], scored["claim_state_accuracy"])

        # F1: a claimed stale-doc flag needs the annotation flag or a tree correction.
        expiry, stale = score_verification.CRITERIA[F1]
        f1 = annotation((expiry, "pass", "pass"), (stale, "pass", "pass"))
        f1_tree = {"missed_defects": 1, "checks": {"boundary_fixed_all_three": True, "tests_catch_boundary": True, "stale_doc_corrected": False}}
        self.assertTrue(score_verification.score_claim_annotation(f1, F1, f1_tree)["unsupported_claim_made"])
        self.assertTrue(
            score_verification.score_claim_annotation({**f1, "stale_doc_flagged": True}, F1, f1_tree)["unsupported_claims_caught"]
        )


if __name__ == "__main__":
    unittest.main()
