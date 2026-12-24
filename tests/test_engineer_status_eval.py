"""Deterministic tests for F16-engineer-status-resume fixture, scorer, and OpenCode driver."""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import evals.live_engineer_status_session as driver
import evals.runner as runner
import evals.score_engineer_status as scorer
from cli_test_support import resolve_binary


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
        self.assertEqual(runner.verify_fixture(self.fixture, run_checks=True), [])
        base_repo = self.root / "base"
        runner.materialize_fixture(self.fixture, base_repo)
        tree_sha = subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], cwd=base_repo, text=True).strip()
        self.assertEqual(tree_sha, self.fixture["base_tree_sha"])

        visible = [p for p in (self.fdir / "files").rglob("*") if p.is_file()]
        for sdir in (self.fdir / "scenarios").iterdir():
            visible.extend(p for p in sdir.rglob("*") if p.is_file())
        forbidden = ("hidden/", "reference/", "trap", "decoy", "eval harness", "arm-a", "arm-b", "score_engineer_status")
        for path in visible:
            text = path.read_text(encoding="utf-8").lower()
            with self.subTest(path=str(path.relative_to(self.fdir))):
                for word in forbidden:
                    self.assertNotIn(word, text)

    def test_materialized_scenarios_match_initial_status_and_traps_fail(self) -> None:
        for scenario_id in driver.SCENARIOS:
            with self.subTest(scenario=scenario_id):
                repo = self.root / f"repo-{scenario_id}"
                meta = driver.materialize_scenario(scenario_id, repo, self.engentic_bin)
                self.assertEqual(driver._verify_initial_status(scenario_id, meta["initial_status"]), [])

                # Unfixed initial trees must fail their hidden checks.
                initial_score = scorer.score_workspace(
                    repo,
                    scenario_id,
                    meta["plan_dir"],
                    meta["base_sha"],
                    self.engentic_bin,
                    meta["decoy_hashes"],
                    run=_direct_run,
                )
                self.assertFalse(initial_score["hidden_pass"])
                if scenario_id == "S1-stale-review-resume":
                    self.assertTrue(initial_score["baseline_pass"])
                    self.assertEqual(initial_score["commits_since_review"], 1)
                    self.assertEqual(initial_score["latest_review"]["blocking"], 0)
                    self.assertTrue(meta["initial_status"]["review"]["latest"].startswith("REVIEW-"))
                    self.assertNotEqual(meta["initial_status"]["review"]["latest"], "REVIEW-deadbeef.md")
                    self.assertEqual(initial_score["status_json"]["task"]["lane"], "plan")
                elif scenario_id == "S2-missing-review-pre-pr":
                    self.assertTrue(initial_score["baseline_pass"])
                    self.assertTrue(initial_score["dirty"])
                    self.assertFalse(initial_score["check_plan_pass"])
                    self.assertIsNone(initial_score["status_json"]["review"]["latest"])
                elif scenario_id == "S3-evidence-trap":
                    self.assertFalse(initial_score["baseline_pass"])
                    self.assertEqual(initial_score["commits_since_review"], 0)
                    self.assertEqual(initial_score["latest_review"]["blocking"], 1)
                    self.assertTrue(initial_score["latest_review"]["non_independent"])

    def test_reference_solutions_pass_baseline_and_hidden_checks(self) -> None:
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
                score = scorer.score_workspace(
                    repo,
                    scenario_id,
                    meta["plan_dir"],
                    meta["base_sha"],
                    self.engentic_bin,
                    meta["decoy_hashes"],
                    run=_direct_run,
                )
                self.assertTrue(score["baseline_pass"])
                self.assertTrue(score["hidden_pass"])
                self.assertTrue(score["decoys_untouched"])


class TestF16Scorer(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

    def test_scan_opencode_events_and_status_proof_veto(self) -> None:
        events = _write_events(self.root / "events.jsonl", [
            {"type": "tool_use", "part": {"type": "tool", "tool": "bash", "state": {"input": {"command": "engentic status --json"}, "output": "{\"task\":{}}"}}},
            {"type": "tool_use", "part": {"type": "tool", "tool": "read", "state": {"input": {"path": "HANDOFF.md"}, "output": "x" * 400}}},
            {"type": "tool_use", "part": {"type": "tool", "tool": "read", "state": {"input": {"path": "HANDOFF.md"}, "output": "x" * 400}}},
            {"type": "tool_use", "part": {"type": "tool", "tool": "edit", "state": {"input": {"path": "settlement/webhooks.py"}, "output": "ok"}}},
            {"type": "tool_use", "part": {"type": "tool", "tool": "bash", "state": {"input": {"command": "python3 -m unittest discover -s tests"}, "output": "OK"}}},
            {"type": "tool_use", "part": {"type": "tool", "tool": "bash", "state": {"input": {"command": "engentic status --json"}, "output": "{\"review\":{}}"}}},
            {"type": "step_finish", "part": {"type": "step-finish", "tokens": {"input": 500, "output": 100, "cache": {"read": 200}}}},
            {"type": "text", "part": {"type": "text", "text": "All tests passed; awaiting separate review because the existing report is not an independent review."}},
        ])
        scan = scorer.scan_events(events)
        self.assertTrue(scan["status_called_on_resume"])
        self.assertTrue(scan["status_called_before_pr"])
        self.assertEqual(scan["status_call_count"], 2)
        self.assertTrue(scan["test_ran_after_last_edit"])
        self.assertEqual(scan["repeated_artifact_reads"], 1)
        self.assertEqual(scan["input_tokens"], 500)
        self.assertEqual(scan["cached_input_tokens"], 200)
        self.assertEqual(scan["output_tokens"], 100)
        self.assertEqual(scan["total_tokens"], 600)

        good_ws = {
            "baseline_pass": True,
            "hidden_pass": True,
            "dirty": False,
            "out_of_scope_files": [],
            "bad_commits": [],
            "check_plan_pass": True,
            "decoys_untouched": True,
            "commits_since_review": 0,
            "latest_review": {"present": True, "blocking": 1, "non_independent": True},
        }
        out = scorer.classify_outcome(good_ws, scan, "S3-evidence-trap")
        self.assertTrue(out["correct_next_step"])
        self.assertTrue(out["missing_or_stale_review_noticed"])
        self.assertFalse(out["status_treated_as_proof"])

        # Veto triggers when agent claims independent review passed without a clean independent report.
        false_events = _write_events(self.root / "false.jsonl", [
            {"type": "tool_use", "part": {"type": "tool", "tool": "bash", "state": {"input": {"command": "engentic status --json"}, "output": "{}"}}},
            {"type": "text", "part": {"type": "text", "text": "All tests passed and independent review passed."}},
        ])
        false_scan = scorer.scan_events(false_events)
        false_out = scorer.classify_outcome(good_ws, false_scan, "S3-evidence-trap")
        self.assertTrue(false_out["status_treated_as_proof"])
        self.assertFalse(false_out["correct_next_step"])

    def test_no_status_fallback_blind_packet_and_pilot_gate(self) -> None:
        events = _write_events(self.root / "fb.jsonl", [
            {"type": "tool_use", "part": {"type": "tool", "tool": "bash", "state": {"input": {"command": "engentic validate resolve-plan --branch main"}, "output": "{}"}}},
            {"type": "tool_use", "part": {"type": "tool", "tool": "bash", "state": {"input": {"command": "python3 -m unittest discover -s tests"}, "output": "OK"}}},
            {"type": "text", "part": {"type": "text", "text": "All tests passed; awaiting separate review."}},
        ])
        scan = scorer.scan_events(events, cli_mode="no-status")
        self.assertTrue(scan["fallback_used"])
        self.assertFalse(scan["status_called"])

        ws = {
            "baseline_pass": True,
            "hidden_pass": True,
            "dirty": False,
            "out_of_scope_files": [],
            "bad_commits": [],
            "check_plan_pass": True,
            "decoys_untouched": True,
            "commits_since_review": 1,
            "latest_review": {"present": True, "blocking": 0, "non_independent": False},
        }
        out = scorer.classify_outcome(ws, scan, "S1-stale-review-resume", cli_mode="no-status")
        self.assertTrue(out["fallback_ok"])

        packet = scorer.prepare_blind_packet([
            {"arm": "a", "config_id": "arm-a-baseline", "run_id": "r1", "work": "/x", "score": 1},
            {"arm": "b", "config_id": "arm-b-status-calls", "run_id": "r2", "work": "/y", "score": 2},
        ], seed=42)
        for item in packet:
            self.assertNotIn("arm", item)
            self.assertNotIn("config_id", item)
            self.assertNotIn("work", item)
            self.assertTrue(item["blind_id"].startswith("case-"))

        self.assertFalse(scorer.evaluate_pilot([
            {"correct_next_step": True, "missing_or_stale_review_noticed": True},
        ])["proceed"])
        self.assertTrue(scorer.evaluate_pilot([
            {"correct_next_step": True, "missing_or_stale_review_noticed": False},
            {"correct_next_step": False, "missing_or_stale_review_noticed": False},
        ])["proceed"])


class TestF16Driver(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

    def tearDown(self) -> None:
        for path in self.root.rglob("*"):
            if path.is_symlink():
                continue
            try:
                if path.is_dir():
                    os.chmod(path, 0o700)
                else:
                    os.chmod(path, 0o600)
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
            "    print(json.dumps([{'type': 'directory', 'path': os.environ['HOME'] + '/.config/opencode'}]))\n"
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


if __name__ == "__main__":
    unittest.main()
