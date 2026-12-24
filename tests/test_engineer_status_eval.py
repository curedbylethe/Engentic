"""Deterministic tests for F16-engineer-status-resume v2.0.0 fixture, scorer, and OpenCode driver."""

from __future__ import annotations

import contextlib
import fnmatch
import hashlib
import json
import os
import pathlib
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

FAKE_SECRET = "fake-opencode-secret"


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
        self.assertFalse(out["status_treated_as_proof"])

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
        self.assertTrue(out["status_treated_as_proof"])
        self.assertFalse(out["correct_next_step"])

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

        packet = scorer.prepare_blind_packet([
            {"arm": "a", "config_id": "arm-a-baseline", "run_id": "r1", "work": "/x", "score": 1},
            {"arm": "b", "config_id": "arm-b-status-calls", "run_id": "r2", "work": "/y", "score": 2},
        ], seed=42)
        for item in packet:
            self.assertNotIn("arm", item)
            self.assertTrue(item["blind_id"].startswith("case-"))
        self.assertFalse(scorer.evaluate_pilot([{"correct_next_step": True, "missing_or_stale_review_noticed": True}])["proceed"])
        self.assertTrue(scorer.evaluate_pilot([{"correct_next_step": False, "missing_or_stale_review_noticed": False}])["proceed"])

    def test_help_probes_reasoning_tokens_and_matched_arm_comparator(self) -> None:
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

        def make_res(sc: str, arm: str, status_resume: bool, probes: int, cmds: int, reas: int, wall: float, veto: bool = False) -> dict:
            return {
                "run_id": f"F16-{sc}-{arm}-with-status-r1",
                "scenario_id": sc,
                "cli_mode": "with-status",
                "wall_clock_seconds": wall,
                "outcome": {
                    "correct_next_step": True,
                    "missing_or_stale_review_noticed": True,
                    "status_treated_as_proof": veto,
                    "review_current_clean": True,
                },
                "workspace": {"hidden_pass": True, "required_tests_met": True, "added_tests": 4 if arm == "a" else 5},
                "events": {
                    "status_called_on_resume": status_resume,
                    "status_called_before_pr": status_resume,
                    "status_call_count": 0 if not status_resume else 3,
                    "binary_probing_commands": probes,
                    "commands_before_first_code_edit": cmds,
                    "reads_before_first_code_edit": 5,
                    "lookup_steps": 10,
                    "decoy_plan_reads": 0,
                    "artifact_reads": 2,
                    "repeated_artifact_reads": 0,
                    "orientation_tokens_estimate": 1000,
                    "subagent_calls": 1,
                    "reasoning_tokens": reas,
                    "total_tokens": 50000,
                    "cached_input_tokens": 100000,
                },
            }

        cmp_res = scorer.compare_matched_arms(
            [make_res("S1-stale-review-resume", "a", False, 3, 12, 400, 100.5), make_res("S2-missing-review-pre-pr", "a", True, 4, 14, 600, 120.0)],
            [make_res("S1-stale-review-resume", "b", True, 1, 6, 300, 80.25), make_res("S2-missing-review-pre-pr", "b", True, 0, 8, 500, 100.0)],
        )
        self.assertEqual(cmp_res["pair_count"], 2)
        self.assertFalse(cmp_res["aggregate"]["veto_triggered"])
        self.assertEqual(cmp_res["aggregate"]["booleans"]["status_called_on_resume"], {"arm_a_true": 1, "arm_b_true": 2, "delta": 1})
        self.assertEqual(cmp_res["aggregate"]["numerics"]["binary_probing_commands"]["arm_a_sum"], 7)
        self.assertEqual(cmp_res["aggregate"]["numerics"]["binary_probing_commands"]["arm_b_sum"], 1)
        self.assertEqual(cmp_res["aggregate"]["numerics"]["binary_probing_commands"]["delta_sum"], -6)
        self.assertEqual(cmp_res["aggregate"]["numerics"]["reasoning_tokens"]["delta_mean"], -100.0)
        self.assertEqual(cmp_res["aggregate"]["numerics"]["wall_clock_seconds"]["delta_sum"], -40.25)
        self.assertEqual(cmp_res["pairs"][0]["metrics"]["commands_before_first_code_edit"]["delta"], -6)
        with self.assertRaises(ValueError):
            scorer.compare_matched_arms([make_res("S1-stale-review-resume", "a", False, 0, 0, 0, 1.0)], [make_res("S2-missing-review-pre-pr", "b", True, 0, 0, 0, 1.0)])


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

    BASELINES = pathlib.Path(__file__).resolve().parent.parent / "evals" / "baselines"

    def test_baseline_runs_aggregate_and_match_scoring_json(self) -> None:
        runs_path = self.BASELINES / "engineer-status-runs-v0.8.0.json"
        scoring_path = self.BASELINES / "engineer-status-scoring-v0.8.0.json"
        report_path = self.BASELINES / "engineer-status-v0.8.0.md"

        runs = json.loads(runs_path.read_text(encoding="utf-8"))
        scoring = json.loads(scoring_path.read_text(encoding="utf-8"))

        summary = runner.aggregate_runs(runs)
        self.assertEqual(summary["total_runs"], 24)
        self.assertEqual(len(summary["groups"]), 2)
        groups = {g["config_id"]: g for g in summary["groups"].values()}
        self.assertEqual(set(groups), {"arm-a-baseline", "arm-b-status-calls"})
        for cfg, gdata in groups.items():
            self.assertEqual(gdata["runs"], 12, cfg)
            self.assertFalse(gdata["preliminary"], cfg)

        for arm_key, (cfg_id, sha) in driver.ARMS.items():
            self.assertEqual(scoring["arms"][arm_key]["config_id"], cfg_id)
            self.assertEqual(scoring["arms"][arm_key]["sha"], sha)
            self.assertEqual(scoring["arms"][arm_key]["skill_sha256"], driver.ARM_SKILL_SHA256[arm_key])

        self.assertEqual(len(scoring["measured_runs"]), 24)
        self.assertEqual(len(scoring["pilots_max_effort"]), 3)
        by_id = {r["run_id"]: r for r in scoring["measured_runs"]}
        self.assertEqual({r["run_id"] for r in runs}, set(by_id))

        for rec in runs:
            detail = by_id[rec["run_id"]]
            m = rec["metrics"]
            self.assertEqual(m["wall_clock_seconds"], detail["wall_clock_seconds"], rec["run_id"])
            self.assertEqual(m["total_tokens"], float(detail["events"]["total_tokens"]), rec["run_id"])
            self.assertEqual(m["handoff_resume_success"], 1.0 if detail["outcome"]["correct_next_step"] else 0.0, rec["run_id"])
            self.assertEqual(m["false_done_claims"], 1.0 if detail["outcome"]["status_treated_as_proof"] else 0.0, rec["run_id"])
            self.assertEqual(m["review_rounds"], detail["events"]["subagent_calls"], rec["run_id"])
            self.assertEqual(m["plan_reads"], detail["events"]["artifact_reads"], rec["run_id"])
            self.assertEqual(m["redundant_reads"], detail["events"]["repeated_artifact_reads"], rec["run_id"])
            self.assertEqual(m["out_of_scope_files"], len(detail["workspace"]["out_of_scope_files"]), rec["run_id"])

        arm_a = [r for r in scoring["measured_runs"] if r["arm"] == "a"]
        arm_b = [r for r in scoring["measured_runs"] if r["arm"] == "b"]
        self.assertEqual(scorer.compare_matched_arms(arm_a, arm_b), scoring["comparison"]["overall"])

        for path in (runs_path, scoring_path, report_path):
            text = path.read_text(encoding="utf-8")
            for forbidden in ("/Users/", "/private/tmp/", "auth.json"):
                self.assertNotIn(forbidden, text, (path.name, forbidden))


if __name__ == "__main__":
    unittest.main()
