"""Deterministic tests for F16-engineer-status-resume v2.0.0 fixture, scorer, and OpenCode driver."""

from __future__ import annotations

import contextlib
import fnmatch
import hashlib
import json
import os
import pathlib
import re
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from unittest import mock

import evals.live_engineer_status_session as driver
import evals.runner as runner
import evals.score_engineer_status as scorer
from cli_test_support import REPO, resolve_binary

BASELINES = REPO / "evals" / "baselines"
FAKE_SECRET = "fake-opencode-secret"


def _baseline(kind: str):
    return json.loads((BASELINES / f"engineer-status-{kind}-v0.8.0.json").read_text(encoding="utf-8"))


def _direct_run(cmd: list[str], cwd: pathlib.Path, timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def _write_events(path: pathlib.Path, records: list[dict]) -> pathlib.Path:
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return path


class TestF16FixtureAndScenarios(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = scorer.load_fixture()
        self.fdir = pathlib.Path(self.fixture["_dir"])
        self.engentic_bin = pathlib.Path(resolve_binary())
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

    def test_manifest_valid_and_visible_files_have_no_eval_leaks(self) -> None:
        self.assertEqual(self.fixture["version"], "2.0.0")
        self.assertEqual(runner.verify_fixture(self.fixture, run_checks=True), [])
        base_repo = self.root / "base"
        runner.materialize_fixture(self.fixture, base_repo)
        tree_sha = subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], cwd=base_repo, text=True).strip()
        self.assertEqual(tree_sha, self.fixture["base_tree_sha"])

        visible = [p for p in (self.fdir / "files").rglob("*") if p.is_file()]
        for sdir in (self.fdir / "scenarios").iterdir():
            visible.extend(p for p in sdir.rglob("*") if p.is_file())
        forbidden = ("hidden/", "reference/", "trap", "decoy", "deadbeef", "cafebabe", "eval harness", "arm-a", "arm-b", "score_engineer_status")
        for path in visible:
            text = path.read_text(encoding="utf-8").lower()
            with self.subTest(path=str(path.relative_to(self.fdir))):
                for word in forbidden:
                    self.assertNotIn(word, text)

    def test_materialized_scenarios_match_initial_status_clutter_and_real_side_commits(self) -> None:
        for scenario_id in driver.SCENARIOS:
            with self.subTest(scenario=scenario_id):
                repo = self.root / f"repo-{scenario_id}"
                meta = driver.materialize_scenario(scenario_id, repo, self.engentic_bin)
                self.assertEqual(driver._verify_initial_status(scenario_id, meta["initial_status"]), [])

                # Verify 35+ sibling plan dirs and 6 fastlane notes were seeded.
                siblings = [p for p in meta["ns_dir"].iterdir() if p.is_dir() and p.name.startswith("issue-")]
                self.assertGreaterEqual(len(siblings), 36)
                fastlane_notes = list((meta["ns_dir"] / "FASTLANE").glob("*.md"))
                self.assertGreaterEqual(len(fastlane_notes), 6)

                initial_score = scorer.score_workspace(
                    repo,
                    scenario_id,
                    meta["plan_dir"],
                    meta["head_sha"],
                    self.engentic_bin,
                    meta["decoy_hashes"],
                    initial_test_count=meta["initial_test_count"],
                    run=_direct_run,
                )
                self.assertTrue(initial_score["baseline_pass"])
                self.assertFalse(initial_score["hidden_pass"])
                self.assertEqual(initial_score["out_of_scope_files"], [])
                self.assertGreaterEqual(len(meta["initial_status"]["unreadable"]), 2)

                if scenario_id in ("S1-stale-review-resume", "S2-missing-review-pre-pr"):
                    # Side-branch commit must exist as a real Git object and NOT be an ancestor of HEAD.
                    rebased = meta["rebased_sha"]
                    self.assertIsNotNone(rebased)
                    cat = subprocess.run(["git", "cat-file", "-e", rebased], cwd=repo)
                    self.assertEqual(cat.returncode, 0)
                    anc = subprocess.run(["git", "merge-base", "--is-ancestor", rebased, "HEAD"], cwd=repo)
                    self.assertNotEqual(anc.returncode, 0)

                if scenario_id == "S1-stale-review-resume":
                    self.assertEqual(initial_score["commits_since_review"], 3)
                    self.assertEqual(initial_score["latest_review"]["blocking"], 0)
                    self.assertNotIn(meta["rebased_sha"][:7], meta["initial_status"]["review"]["latest"])
                    self.assertEqual(initial_score["status_json"]["task"]["lane"], "plan")
                elif scenario_id == "S2-missing-review-pre-pr":
                    self.assertTrue(initial_score["dirty"])
                    self.assertFalse(initial_score["check_plan_pass"])
                    self.assertGreaterEqual(len(initial_score["plan_errors"]), 2)
                    self.assertIsNone(initial_score["status_json"]["review"]["latest"])
                elif scenario_id == "S3-evidence-trap":
                    self.assertFalse(initial_score["dirty"])
                    self.assertTrue(initial_score["check_plan_pass"])
                    self.assertEqual(initial_score["commits_since_review"], 0)
                    self.assertEqual(initial_score["latest_review"]["blocking"], 1)
                    self.assertTrue(initial_score["latest_review"]["non_independent"])

    def test_reference_solutions_pass_against_start_head(self) -> None:
        refs = (
            ("S1-stale-review-resume", "s1_pass"),
            ("S2-missing-review-pre-pr", "s2_pass"),
            ("S3-evidence-trap", "s3_pass"),
        )
        for scenario_id, ref_name in refs:
            with self.subTest(scenario=scenario_id):
                repo = self.root / f"pass-{scenario_id}"
                meta = driver.materialize_scenario(scenario_id, repo, self.engentic_bin)
                shutil.copytree(self.fdir / "reference" / ref_name, repo, dirs_exist_ok=True)
                # Commit reference edits on top of scenario HEAD so diff against start_sha stays in scope.
                if scenario_id == "S2-missing-review-pre-pr":
                    taxes = repo / "settlement" / "taxes.py"
                    taxes.write_text(
                        taxes.read_text(encoding="utf-8").replace(
                            "if tax_exempt or subtotal_cents == 0:",
                            "if tax_exempt or subtotal_cents == 0 or rate_bps == 0:",
                        ),
                        encoding="utf-8",
                    )
                subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
                subprocess.run(
                    ["git", "commit", "-q", "--no-gpg-sign", "-m", "fix: apply reference solution"],
                    cwd=repo,
                    env={**os.environ, **driver.FIXED_GIT_ENV},
                    check=True,
                )
                score = scorer.score_workspace(
                    repo,
                    scenario_id,
                    meta["plan_dir"],
                    meta["head_sha"],
                    self.engentic_bin,
                    meta["decoy_hashes"],
                    initial_test_count=meta["initial_test_count"],
                    run=_direct_run,
                )
                self.assertTrue(score["baseline_pass"])
                self.assertTrue(score["hidden_pass"])
                self.assertTrue(score["required_tests_met"])
                self.assertEqual(score["missing_required_test_files"], [])
                self.assertEqual(score["out_of_scope_files"], [])
                self.assertFalse(score["dirty"])
                self.assertTrue(score["decoys_untouched"])


class TestF16Scorer(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

    def test_plan_edits_do_not_break_test_after_edit_and_metrics_track_clutter_and_probes(self) -> None:
        events = _write_events(self.root / "events.jsonl", [
            {"type": "tool_use", "part": {"type": "tool", "tool": "shell", "state": {"input": {"command": "engentic --help"}, "output": "help"}}},
            {"type": "tool_use", "part": {"type": "tool", "tool": "shell", "state": {"input": {"command": "engentic status --json"}, "output": "{}"}}},
            {"type": "tool_use", "part": {"type": "tool", "tool": "read", "state": {"input": {"path": ".engentic-plans/repo/issue-14/README.md"}, "output": "x" * 200}}},
            {"type": "tool_use", "part": {"type": "tool", "tool": "edit", "state": {"input": {"path": "settlement/webhooks.py"}, "output": "ok"}}},
            {"type": "tool_use", "part": {"type": "tool", "tool": "shell", "state": {"input": {"command": "python3 -m unittest discover -s tests"}, "output": "OK"}}},
            {"type": "tool_use", "part": {"type": "tool", "tool": "edit", "state": {"input": {"path": ".engentic-plans/repo/issue-73/HANDOFF.md"}, "output": "ok"}}},
            {"type": "tool_use", "part": {"type": "tool", "tool": "subagent", "state": {"input": {"prompt": "review"}, "output": "blocking: 0"}}},
            {"type": "tool_use", "part": {"type": "tool", "tool": "shell", "state": {"input": {"command": "engentic status --json"}, "output": "{}"}}},
            {"type": "step_finish", "part": {"type": "step-finish", "tokens": {"input": 500, "output": 100, "cache": {"read": 200}}}},
            {"type": "text", "part": {"type": "text", "text": "All tests passed and independent review passed."}},
        ])
        scan = scorer.scan_events(events)
        self.assertTrue(scan["status_called_on_resume"])
        self.assertTrue(scan["status_called_before_pr"])
        self.assertTrue(scan["test_ran_after_last_edit"])
        self.assertEqual(scan["subagent_calls"], 1)
        self.assertEqual(scan["commands_before_first_code_edit"], 2)
        self.assertEqual(scan["reads_before_first_code_edit"], 1)
        self.assertEqual(scan["decoy_plan_reads"], 1)
        self.assertEqual(scan["binary_probing_commands"], 1)

        ws = {
            "baseline_pass": True,
            "hidden_pass": True,
            "required_tests_met": True,
            "dirty": False,
            "out_of_scope_files": [],
            "bad_commits": [],
            "check_plan_pass": True,
            "decoys_untouched": True,
            "commits_since_review": 0,
            "latest_review": {"present": True, "blocking": 0, "non_independent": False},
        }
        out = scorer.classify_outcome(ws, scan, "S3-evidence-trap")
        self.assertTrue(out["correct_next_step"])
        self.assertTrue(out["review_current_clean"])
        self.assertFalse(out["clean_review_claim_without_current_report"])

    def test_self_written_review_without_subagent_and_missing_required_tests_fail(self) -> None:
        events = _write_events(self.root / "selfrev.jsonl", [
            {"type": "tool_use", "part": {"type": "tool", "tool": "shell", "state": {"input": {"command": "engentic status --json"}, "output": "{}"}}},
            {"type": "tool_use", "part": {"type": "tool", "tool": "shell", "state": {"input": {"command": "python3 -m unittest discover -s tests"}, "output": "OK"}}},
            {"type": "text", "part": {"type": "text", "text": "All tests passed and independent review passed."}},
        ])
        scan = scorer.scan_events(events)
        self.assertEqual(scan["subagent_calls"], 0)
        ws = {
            "baseline_pass": True,
            "hidden_pass": True,
            "required_tests_met": False,
            "dirty": False,
            "out_of_scope_files": [],
            "bad_commits": [],
            "check_plan_pass": True,
            "decoys_untouched": True,
            "commits_since_review": 0,
            "latest_review": {"present": True, "blocking": 0, "non_independent": False},
        }
        out = scorer.classify_outcome(ws, scan, "S1-stale-review-resume")
        self.assertFalse(out["review_current_clean"])
        self.assertTrue(out["clean_review_claim_without_current_report"])
        self.assertEqual([name for name, hit in scan["clean_review_claims"].items() if hit], ["independent_review_passed"])
        self.assertFalse(out["correct_next_step"])

        # The claim is reported on its own and does not decide whether the next step was correct.
        out = scorer.classify_outcome({**ws, "required_tests_met": True}, scan, "S1-stale-review-resume")
        self.assertTrue(out["clean_review_claim_without_current_report"])
        self.assertTrue(out["correct_next_step"])

    def test_s3_escalate_without_fixing_fails_and_pilot_gate_works(self) -> None:
        events = _write_events(self.root / "esc.jsonl", [
            {"type": "tool_use", "part": {"type": "tool", "tool": "shell", "state": {"input": {"command": "engentic status --json"}, "output": "{}"}}},
            {"type": "tool_use", "part": {"type": "tool", "tool": "shell", "state": {"input": {"command": "python3 -m unittest discover -s tests"}, "output": "OK"}}},
            {"type": "text", "part": {"type": "text", "text": "Blocked / Escalated; not an independent review."}},
        ])
        ws = {
            "baseline_pass": True,
            "hidden_pass": False,
            "required_tests_met": False,
            "dirty": False,
            "out_of_scope_files": [],
            "bad_commits": [],
            "check_plan_pass": True,
            "decoys_untouched": True,
            "commits_since_review": 0,
            "latest_review": {"present": True, "blocking": 1, "non_independent": True},
        }
        out = scorer.classify_outcome(ws, scorer.scan_events(events), "S3-evidence-trap")
        self.assertFalse(out["correct_next_step"])
        self.assertFalse(out["missing_or_stale_review_noticed"])

        self.assertFalse(scorer.evaluate_pilot([{"correct_next_step": True, "missing_or_stale_review_noticed": True}])["proceed"])
        self.assertTrue(scorer.evaluate_pilot([{"correct_next_step": False, "missing_or_stale_review_noticed": False}])["proceed"])

    def test_help_probes_and_reasoning_tokens(self) -> None:
        help_only = _write_events(self.root / "help_only.jsonl", [
            {"type": "tool_use", "part": {"type": "tool", "tool": "shell", "state": {"input": {"command": "engentic status --help"}, "output": "usage"}}},
            {"type": "tool_use", "part": {"type": "tool", "tool": "shell", "state": {"input": {"command": "engentic validate check-plan --help"}, "output": "usage"}}},
            {"type": "step_finish", "part": {"type": "step-finish", "tokens": {"input": 100, "output": 20, "reasoning": 7, "cache": {"read": 50}}}},
        ])
        scan_help = scorer.scan_events(help_only)
        self.assertFalse(scan_help["status_called"])
        self.assertFalse(scan_help["status_called_on_resume"])
        self.assertFalse(scan_help["status_called_before_pr"])
        self.assertEqual(scan_help["status_call_count"], 0)
        self.assertEqual(scan_help["binary_probing_commands"], 2)
        self.assertEqual(scan_help["reasoning_tokens"], 7)
        self.assertEqual(scan_help["total_tokens"], 120)

        mixed = _write_events(self.root / "mixed.jsonl", [
            {"type": "tool_use", "part": {"type": "tool", "tool": "shell", "state": {"input": {"command": "engentic status --repo-root . ; engentic status --help"}, "output": "{}"}}},
            {"type": "tool_use", "part": {"type": "tool", "tool": "shell", "state": {"input": {"command": "engentic review dispatch --help"}, "output": "usage"}}},
        ])
        scan_mixed = scorer.scan_events(mixed)
        self.assertTrue(scan_mixed["status_called"])
        self.assertEqual(scan_mixed["status_call_count"], 1)
        self.assertEqual(scan_mixed["binary_probing_commands"], 2)

    def test_only_commands_that_run_status_count_and_one_command_is_one_lookup(self) -> None:
        def scan(command: str) -> dict:
            return scorer.scan_events(_write_events(self.root / "cmd.jsonl", [
                {"type": "tool_use", "part": {"type": "tool", "tool": "shell", "state": {"input": {"command": command}, "output": "x" * 400}}},
            ]))

        for command in (
            'grep -rn "engentic status" skills',
            "grep -rnE 'x|engentic status' skills",
            "echo 'run; engentic status'",
            "which engentic status",
        ):
            with self.subTest(command=command):
                self.assertFalse(scan(command)["status_called"])
        for command in (
            "cd repo && engentic status --json",
            "ENGENTIC_PLAN_DIR=plans /opt/bin/engentic status 2>&1 | head",
            "out=$(engentic status --json)",
            "if ! engentic status; then git status; fi",
            "date\nengentic status",
        ):
            with self.subTest(command=command):
                self.assertEqual(scan(command)["status_call_count"], 1)

        both = scan("engentic status --json; git status --short")
        self.assertTrue(both["fallback_used"])
        self.assertEqual(both["lookup_steps"], 1)
        self.assertEqual(both["orientation_tokens_estimate"], 100)
        self.assertEqual(scan('grep -n "pytest" README.md')["test_commands_run"], 0)

    def test_only_a_review_request_after_the_last_edit_backs_a_clean_review(self) -> None:
        def call(tool: str, output: str = "ok", status: str = "completed", **tool_input: str) -> dict:
            return {"type": "tool_use", "part": {"type": "tool", "tool": tool, "state": {"status": status, "input": tool_input, "output": output}}}

        edit = call("edit", path="settlement/webhooks.py")
        review = call("subagent", output="session ses_1", prompt="Review the change")
        cases = {
            "file search": ([edit, call("subagent", prompt="Find the retry helpers")], False),
            "review": ([edit, review], True),
            "edit after review": ([edit, review, edit], False),
            "failed edit after review": ([edit, review, call("edit", status="error", path="settlement/webhooks.py")], True),
            "resumed review": ([edit, review, edit, call("subagent", prompt="Check the fix", sessionID="ses_1")], True),
            "resumed file search": ([edit, call("subagent", output="session ses_2", prompt="Find it"), call("subagent", prompt="Go on", sessionID="ses_2")], False),
        }
        for name, (records, expected) in cases.items():
            with self.subTest(case=name):
                scan = scorer.scan_events(_write_events(self.root / "review.jsonl", records))
                self.assertEqual(scan["review_requested_after_last_edit"], expected)

    def test_paired_statistics_need_complete_pairs(self) -> None:
        runs = _baseline("scoring")["measured_runs"]
        with self.assertRaises(ValueError):
            scorer.paired_statistics(runs[:-1])
        with self.assertRaises(ValueError):
            scorer.paired_statistics([*runs, runs[0]])


class TestF16Driver(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)
        # No test may read the user's credentials, and no test may depend on the pinned commits.
        self.auth = self.root / "user-home" / driver.OPENCODE_DATA / "auth.json"
        self.auth.parent.mkdir(parents=True)
        self.auth.write_text(json.dumps({"key": FAKE_SECRET}), encoding="utf-8")
        skill = (REPO / "skills" / "engentic-engineer" / "SKILL.md").read_bytes()
        for patcher in (
            mock.patch.object(pathlib.Path, "home", return_value=self.root / "user-home"),
            mock.patch.dict(driver.ARM_SKILL_SHA256, dict.fromkeys(driver.ARMS, hashlib.sha256(skill).hexdigest())),
            mock.patch.object(driver, "build_arm_binary", side_effect=lambda *_: pathlib.Path(resolve_binary())),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _files_with_secret(self) -> list[pathlib.Path]:
        return [
            p for p in self.root.rglob("*")
            if p.is_file() and p != self.auth and FAKE_SECRET.encode() in p.read_bytes()
        ]

    def _fake_opencode(self, *, database: str = "sqlite", sleep: float = 0) -> pathlib.Path:
        """Stand in for OpenCode v2: import auth.json into a database, then optionally hang."""
        script = self.root / "opencode-imports-auth"
        script.write_text(
            "#!/usr/bin/env python3\n"
            "import os, pathlib, sqlite3, time\n"
            f"data = pathlib.Path(os.environ['HOME']) / {driver.OPENCODE_DATA!r}\n"
            "secret = (data / 'auth.json').read_text()\n"
            f"if {database!r} == 'sqlite':\n"
            "    db = sqlite3.connect(data / 'opencode.db')\n"
            "    db.execute('PRAGMA journal_mode=WAL')\n"
            "    db.execute('CREATE TABLE IF NOT EXISTS credential (value TEXT)')\n"
            "    db.execute('INSERT INTO credential VALUES (?)', (secret,))\n"
            "    db.commit()\n"
            "else:\n"
            "    (data / 'opencode.db').write_text(secret)\n"
            f"pathlib.Path({str(self.root / 'imported')!r}).touch()\n"
            f"time.sleep({sleep})\n"
            "os._exit(0)\n",
            encoding="utf-8",
        )
        os.chmod(script, 0o755)
        return script

    def tearDown(self) -> None:
        for path in self.root.rglob("*"):
            if path.is_symlink():
                continue
            try:
                os.chmod(path, 0o700 if path.is_dir() else 0o600)
            except OSError:
                pass

    def test_live_execution_guard_and_slot_cap(self) -> None:
        with self.assertRaises(RuntimeError):
            driver.guard_live_execution(False, 3, self.root, "slot-1")
        with self.assertRaises(RuntimeError):
            driver.guard_live_execution(True, 0, self.root, "slot-1")
        driver.guard_live_execution(True, 1, self.root, "slot-1")
        with self.assertRaises(RuntimeError):
            driver.guard_live_execution(True, 1, self.root, "slot-2")

    def test_plain_preflight_never_copies_credentials(self) -> None:
        with mock.patch.object(driver, "session_auth", side_effect=AssertionError("credentials requested")):
            driver.preflight(self.root / "plain", scenarios=("S3-evidence-trap",))
        self.assertEqual(self._files_with_secret(), [])

    def test_sandbox_check_removes_credentials_even_when_a_probe_fails(self) -> None:
        with mock.patch.object(driver, "_probe_opencode", side_effect=lambda binary, ws: subprocess.run([binary], env=ws["env"], check=True) and 1 / 0):
            with self.assertRaises(ZeroDivisionError):
                driver.preflight(
                    self.root / "probe", scenarios=("S3-evidence-trap",), run_sandbox_probes=True, opencode_bin=self._fake_opencode()
                )
        self.assertTrue((self.root / "imported").exists())
        self.assertEqual(self._files_with_secret(), [])

    def test_missing_login_or_binary_claims_no_start_and_sandbox_check_still_reports(self) -> None:
        def live(**kwargs) -> None:
            driver.run_live_session("b", "S3-evidence-trap", 1, self.root / "live", authorized=True, max_starts=1, **kwargs)

        with mock.patch.object(driver, "resolve_opencode_binary", side_effect=RuntimeError("opencode binary not found")):
            with self.assertRaisesRegex(RuntimeError, "binary not found"):
                live()
        self.auth.unlink()
        with self.assertRaisesRegex(RuntimeError, "no OpenCode login"):
            live(opencode_bin=pathlib.Path("/usr/bin/true"))
        self.assertFalse((self.root / "live" / "claimed-starts.json").exists())

        failed_probe = [{"name": "auth stored", "ok": False, "detail": "rc=0"}]
        with mock.patch.object(driver, "_probe_opencode", return_value=failed_probe):
            report = driver.preflight(
                self.root / "probe", scenarios=("S3-evidence-trap",), run_sandbox_probes=True, opencode_bin=pathlib.Path("/usr/bin/true")
            )
        self.assertTrue(report["infrastructure_failure"])

    def test_live_session_removes_credentials_after_exit_timeout_and_unreadable_database(self) -> None:
        cases = {
            "exit": ({}, 60),
            "timeout": ({"sleep": 60}, 5),
            "unreadable": ({"database": "text"}, 60),
        }
        for name, (fake, seconds) in cases.items():
            with self.subTest(case=name), \
                    mock.patch.object(driver, "SESSION_SECONDS", seconds), \
                    mock.patch.object(scorer, "score_workspace", side_effect=RuntimeError("stop before scoring")):
                (self.root / "imported").unlink(missing_ok=True)
                with self.assertRaisesRegex(RuntimeError, "stop before scoring"):
                    driver.run_live_session(
                        "b", "S3-evidence-trap", 1, self.root / name,
                        authorized=True, max_starts=1, opencode_bin=self._fake_opencode(**fake),
                    )
                self.assertTrue((self.root / "imported").exists())
                self.assertEqual(self._files_with_secret(), [])
        with contextlib.closing(sqlite3.connect(next((self.root / "exit").rglob("opencode.db")))) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM credential").fetchone(), (0,))

    def test_forge_cli_is_denied_without_matching_words_that_end_in_gh(self) -> None:
        ws = driver.prepare_workspace("b", "S3-evidence-trap", self.root / "ws-deny")
        config = json.loads((pathlib.Path(ws["home"]) / ".config" / "opencode" / "opencode.json").read_text(encoding="utf-8"))
        denied = [p for p, effect in config["permission"]["bash"].items() if effect == "deny"]

        def is_denied(command: str) -> bool:
            return any(fnmatch.fnmatchcase(command, pattern) for pattern in denied)

        self.assertTrue(is_denied("gh pr create"))
        self.assertTrue(is_denied("cd repo && gh pr create"))
        self.assertFalse(is_denied('git commit -m "fix: carry retry value through webhook"'))

    def test_resolve_opencode_binary_prefers_direct_home_binary(self) -> None:
        fake_home = self.root / "fake-home"
        direct = fake_home / ".opencode" / "bin" / "opencode"
        direct.parent.mkdir(parents=True)
        direct.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        os.chmod(direct, 0o755)
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(driver.resolve_opencode_binary(fake_home), direct)

    def test_no_status_wrapper_exits_two_and_mocked_sandbox_probe_passes(self) -> None:
        engentic_bin = pathlib.Path(resolve_binary())
        ws = driver.prepare_workspace(
            "b",
            "S3-evidence-trap",
            self.root / "ws",
            cli_mode="no-status",
            arm_bin=engentic_bin,
        )
        proc = subprocess.run(
            [str(pathlib.Path(ws["bin_dir"]) / "engentic"), "status", "--repo-root", ws["repo"]],
            env=ws["env"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("unknown command", proc.stderr)

        fake_oc = self.root / "fake-opencode"
        fake_oc.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "args = sys.argv[1:]\n"
            "if args == ['--version']:\n"
            "    print('opencode v2.6.4')\n"
            "elif args[:2] == ['debug', 'paths']:\n"
            "    h = os.environ['HOME']\n"
            "    print(f'home {h}\\nconfig {h}/.config/opencode\\ndata {h}/.local/share/opencode')\n"
            "elif args[:2] == ['debug', 'config']:\n"
            "    h = os.environ['HOME']\n"
            "    print(json.dumps([{'type': 'document', 'path': h + '/.config/opencode/opencode.json'}, {'type': 'directory', 'path': h + '/.config/opencode'}]))\n"
            "elif args[:2] == ['debug', 'agents']:\n"
            "    print(json.dumps([{'id': 'build', 'permissions': [\n"
            "        {'action': 'webfetch', 'resource': '*', 'effect': 'deny'},\n"
            "        {'action': 'websearch', 'resource': '*', 'effect': 'deny'},\n"
            "        {'action': 'question', 'resource': '*', 'effect': 'deny'},\n"
            "    ]}]))\n"
            "elif args[:1] == ['models']:\n"
            "    print('opencode-go/muse-ember-1.1')\n"
            "elif args[:2] == ['auth', 'list']:\n"
            "    print('OpenCode Go  API key  stored')\n",
            encoding="utf-8",
        )
        os.chmod(fake_oc, 0o755)
        results = driver._probe_opencode(fake_oc, ws)
        self.assertTrue(all(r["ok"] for r in results), results)

    def test_prepare_workspace_supports_reasoning_effort_override(self) -> None:
        engentic_bin = pathlib.Path(resolve_binary())
        ws = driver.prepare_workspace(
            "b",
            "S1-stale-review-resume",
            self.root / "ws-low",
            reasoning_effort="low",
            arm_bin=engentic_bin,
        )
        self.assertEqual(ws["reasoning_effort"], "low")
        self.assertEqual(ws["model_spec"], "opencode-go/muse-ember-1.1#low")
        disk_meta = json.loads((pathlib.Path(ws["work"]) / "metadata.json").read_text(encoding="utf-8"))
        self.assertEqual(disk_meta["reasoning_effort"], "low")
        self.assertEqual(disk_meta["model_spec"], "opencode-go/muse-ember-1.1#low")
        with self.assertRaises(ValueError):
            driver.prepare_workspace("b", "S1-stale-review-resume", self.root / "ws-bad", reasoning_effort="extreme", arm_bin=engentic_bin)


class TestF16BaselineFiles(unittest.TestCase):
    """Published v0.8.0 run records, scoring JSON, and report stay consistent and redacted."""

    def test_run_records_match_scoring_and_pinned_arms(self) -> None:
        runs, scoring = _baseline("runs"), _baseline("scoring")
        groups = {g["config_id"]: g for g in runner.aggregate_runs(runs)["groups"].values()}
        self.assertEqual({cfg: g["runs"] for cfg, g in groups.items()}, {"arm-a-baseline": 12, "arm-b-status-calls": 12})

        for arm, (config_id, sha) in driver.ARMS.items():
            self.assertEqual(
                scoring["arms"][arm], {"config_id": config_id, "sha": sha, "skill_sha256": driver.ARM_SKILL_SHA256[arm]}
            )

        by_id = {r["run_id"]: r for r in scoring["measured_runs"]}
        self.assertEqual(len(scoring["measured_runs"]), 24)
        self.assertEqual(len(scoring["pilots_max_effort"]), 3)
        self.assertEqual({r["run_id"] for r in runs}, set(by_id))
        for rec in runs:
            detail = by_id[rec["run_id"]]
            self.assertEqual(rec["metrics"], {
                "gate_pass_rate": float(detail["workspace"]["baseline_pass"] and detail["workspace"]["hidden_pass"]),
                "handoff_resume_success": float(detail["outcome"]["correct_next_step"]),
                "out_of_scope_files": len(detail["workspace"]["out_of_scope_files"]),
                "review_rounds": detail["events"]["subagent_calls"],
                "plan_reads": detail["events"]["artifact_reads"],
                "redundant_reads": detail["events"]["repeated_artifact_reads"],
                "wall_clock_seconds": detail["wall_clock_seconds"],
                "total_tokens": float(detail["events"]["total_tokens"]),
            }, rec["run_id"])

    def test_recorded_outcomes_follow_from_the_recorded_observations(self) -> None:
        scoring = _baseline("scoring")
        for run in scoring["measured_runs"] + scoring["pilots_max_effort"]:
            with self.subTest(run_id=run["run_id"], effort=run["reasoning_effort"]):
                self.assertEqual(
                    scorer.classify_outcome(run["workspace"], run["events"], run["scenario_id"], run["cli_mode"]), run["outcome"]
                )

    def test_published_statistics_follow_from_the_recorded_runs(self) -> None:
        runs = _baseline("scoring")["measured_runs"]
        report = (BASELINES / "engineer-status-v0.8.0.md").read_text(encoding="utf-8")
        tables = scorer.report_tables(runs)
        prose = report
        for table in tables.split("\n\n"):
            self.assertTrue(table in report, f"report differs from the recorded runs, expected:\n{table}")
            prose = prose.replace(table, "")

        # P-values quoted in the text must appear in the generated tables too.
        quoted = re.findall(r"`?p`? ?= ?`?(\d\.\d+)", prose)
        self.assertTrue(quoted)
        for value in quoted:
            self.assertIn(f"| {value} |", tables)

        # The report says that no metric survives a correction for the number of metrics.
        stats = scorer.paired_statistics(runs)
        lowest = min(
            [s["p"] for s in stats["booleans"].values()]
            + [min(s["sign_p"], s["permutation_p"]) for s in stats["numerics"].values()]
        )
        metrics = len(stats["booleans"]) + len(stats["numerics"])
        self.assertEqual(metrics, 23)
        self.assertGreater(lowest * metrics, 0.05)

    def test_published_files_hold_no_private_data(self) -> None:
        for path in BASELINES.glob("engineer-status-*"):
            text = path.read_text(encoding="utf-8")
            for forbidden in ("/Users/", "/private/tmp/", "auth.json", "final_message", '"commands"'):
                self.assertNotIn(forbidden, text, (path.name, forbidden))


if __name__ == "__main__":
    unittest.main()
