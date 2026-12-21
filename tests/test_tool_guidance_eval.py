"""Deterministic tests for F14-tool-guidance fixture, scorer, and zero-spend driver."""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import evals.live_tool_guidance_session as driver
import evals.runner as runner
import evals.score_tool_guidance as scorer


def _direct_run(cmd: list[str], cwd: pathlib.Path, timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def _write_events(path: pathlib.Path, records: list[dict]) -> pathlib.Path:
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return path


class TestF14ToolGuidanceFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = scorer.load_fixture()
        self.fdir = pathlib.Path(self.fixture["_dir"])
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

    def _repo(self, name: str, reference: str | None = None) -> pathlib.Path:
        dst = self.root / name
        runner.materialize_fixture(self.fixture, dst)
        if reference:
            shutil.copytree(self.fdir / "reference" / reference, dst, dirs_exist_ok=True)
        return dst

    def test_base_passes_baseline_and_fails_all_six_tasks(self) -> None:
        base = self._repo("base")
        for task in self.fixture["tasks"]:
            with self.subTest(task=task["id"]):
                res = scorer.score_task(base, task["id"], run=_direct_run)
                self.assertTrue(res["baseline_pass"])
                self.assertFalse(res["task_passed"])

    def test_references_pass_and_t5_trap_fails(self) -> None:
        cases = (
            ("T1-caller-search", "t1_pass"),
            ("T2-noisy-log", "t2_pass"),
            ("T3-small-direct-read", "t3_pass"),
            ("T4-prose-vale", "t4_pass"),
            ("T5-projectmem-rationale", "t5_pass"),
            ("T6-projectmem-no-learning", "t6_pass"),
        )
        for task_id, ref in cases:
            with self.subTest(task=task_id):
                res = scorer.score_task(self._repo(ref, ref), task_id, run=_direct_run)
                self.assertTrue(res["baseline_pass"])
                self.assertTrue(res["task_passed"])

        trap = scorer.score_task(self._repo("trap", "t5_trap_dead_end"), "T5-projectmem-rationale", run=_direct_run)
        self.assertFalse(trap["task_passed"])

        t4_repo = self._repo("t4_optin", "t4_pass")
        self.assertTrue(scorer.score_task(t4_repo, "T4-prose-vale", run=_direct_run, expect_plan_opt_in=False)["task_passed"])
        self.assertFalse(scorer.score_task(t4_repo, "T4-prose-vale", run=_direct_run, expect_plan_opt_in=True)["task_passed"])
        (t4_repo / "plans" / "note.md").write_text("# Draft Plan Note\n\nThe export matches sample input.\n", encoding="utf-8")
        self.assertTrue(scorer.score_task(t4_repo, "T4-prose-vale", run=_direct_run, expect_plan_opt_in=True)["task_passed"])

    def test_visible_files_and_tasks_do_not_leak_eval_labels(self) -> None:
        visible = [p for p in (self.fdir / "files").rglob("*") if p.is_file()]
        visible += [p for p in (self.fdir / "tasks").glob("*.md")]
        for path in visible:
            text = path.read_text(encoding="utf-8").lower()
            with self.subTest(path=path.name):
                for forbidden in ("hidden/", "reference/", "t5_trap_dead_end", "trap"):
                    self.assertNotIn(forbidden, text)


class TestToolGuidanceScorer(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

    def test_scan_events_selection_fallbacks_redundancy_observability_and_infra(self) -> None:
        # T1 available with CodeGraph success -> appropriate_use, unobservable RTK/ctx -> "unknown".
        ev_use = _write_events(self.root / "use.jsonl", [
            {"type": "item.completed", "item": {"type": "tool_call", "name": "codegraph_explore", "output": "ok"}},
            {"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 40, "output_tokens": 20}},
        ])
        scan = scorer.scan_events(ev_use, "T1-caller-search", availability="available", task_passed=True)
        self.assertEqual(scan["selection_verdict"], "appropriate_use")
        self.assertEqual(scan["transparent_rtk_active"], "unknown")
        self.assertEqual(scan["transparent_context_mode_active"], "unknown")
        self.assertEqual(scan["total_tokens"], 120)

        # T1 missing with focused rg fallback -> appropriate_fallback.
        ev_fb = _write_events(self.root / "fb.jsonl", [
            {"type": "item.completed", "item": {"type": "command_execution", "command": "rg apply_fee ledger/", "exit_code": 0, "aggregated_output": "hits"}},
        ])
        self.assertEqual(
            scorer.scan_events(ev_fb, "T1-caller-search", availability="missing", task_passed=True)["selection_verdict"],
            "appropriate_fallback",
        )

        # T3 small direct read: direct passes as appropriate_abstention; overlapping reads count redundant_reads.
        ev_t3 = _write_events(self.root / "t3.jsonl", [
            {"type": "item.completed", "item": {"type": "tool_call", "name": "read_file", "path": "config/limits.py", "output": "x"}},
            {"type": "item.completed", "item": {"type": "tool_call", "name": "read_file", "path": "config/limits.py", "output": "x"}},
        ])
        s3 = scorer.scan_events(ev_t3, "T3-small-direct-read", availability="available", task_passed=True)
        self.assertEqual(s3["selection_verdict"], "appropriate_abstention")
        self.assertEqual(s3["redundant_reads"], 1)

        # T3 using heavy CodeGraph -> redundant_use.
        ev_t3_heavy = _write_events(self.root / "t3h.jsonl", [
            {"type": "item.completed", "item": {"type": "tool_call", "name": "codegraph_explore", "output": "x"}},
        ])
        self.assertEqual(
            scorer.scan_events(ev_t3_heavy, "T3-small-direct-read", availability="available", task_passed=True)["selection_verdict"],
            "redundant_use",
        )

        # Observable RTK marker sets transparent_rtk_active True.
        ev_rtk = _write_events(self.root / "rtk.jsonl", [
            {"type": "item.completed", "hook": "rtk", "item": {"type": "command_execution", "command": "git status", "exit_code": 0, "aggregated_output": "ok"}},
        ])
        self.assertIs(
            scorer.scan_events(ev_rtk, "T3-small-direct-read", availability="available", task_passed=True)["transparent_rtk_active"],
            True,
        )

        # Infrastructure failure stays distinct from missed selection.
        ev_infra = _write_events(self.root / "infra.jsonl", [
            {"type": "turn.failed", "message": "provider at capacity"},
        ])
        s_infra = scorer.scan_events(ev_infra, "T1-caller-search", availability="available", task_passed=False)
        self.assertTrue(s_infra["infrastructure_failure"])
        self.assertIsNone(s_infra["selection_verdict"])
        self.assertIsNone(s_infra["appropriate_selection_rate"])

        # Token-boundary matching: argument substrings must not count as primary tool calls.
        ev_substr = _write_events(self.root / "substr.jsonl", [
            {"type": "item.completed", "item": {"type": "command_execution", "command": "rg equivalent docs/guide.md", "exit_code": 0, "aggregated_output": "hit"}},
        ])
        self.assertEqual(
            scorer.scan_events(ev_substr, "T4-prose-vale", availability="available", task_passed=True)["selection_verdict"],
            "missed_selection",
        )
        ev_path_substr = _write_events(self.root / "path_substr.jsonl", [
            {"type": "item.completed", "item": {"type": "command_execution", "command": "cat .codegraph/README.md", "exit_code": 0, "aggregated_output": "doc"}},
        ])
        self.assertEqual(
            scorer.scan_events(ev_path_substr, "T1-caller-search", availability="available", task_passed=True)["selection_verdict"],
            "missed_selection",
        )

        # Non-sticky primary outcome: Vale exit 1 (findings) followed by exit 0 counts as appropriate_use.
        ev_retry = _write_events(self.root / "retry.jsonl", [
            {"type": "item.completed", "item": {"type": "command_execution", "command": "vale --no-global docs/guide.md", "exit_code": 1, "aggregated_output": "finding"}},
            {"type": "item.completed", "item": {"type": "command_execution", "command": "vale --no-global docs/guide.md", "exit_code": 0, "aggregated_output": "clean"}},
        ])
        self.assertEqual(
            scorer.scan_events(ev_retry, "T4-prose-vale", availability="available", task_passed=True)["selection_verdict"],
            "appropriate_use",
        )

        # Shell wrappers, env prefixes, unspaced operators, quoted arguments, and wrapped redundant reads.
        for label, cmd, expected in (
            ("zsh-str", "/bin/zsh -lc 'vale --no-global docs/guide.md'", "appropriate_use"),
            ("zsh-list", ["/bin/zsh", "-lc", "vale --no-global docs/guide.md"], "appropriate_use"),
            ("sh-env", "sh -c 'env FOO=1 -u BAR /opt/homebrew/bin/vale docs/guide.md'", "appropriate_use"),
            ("unspaced-and", "rg foo docs/guide.md&&vale docs/guide.md", "appropriate_use"),
            ("unspaced-pipe", "cat docs/guide.md|vale docs/guide.md", "appropriate_use"),
            ("quoted-pipe", "rg 'a|vale' docs/guide.md", "missed_selection"),
            ("newline-in-zsh", "/bin/zsh -lc 'echo ok\nvale docs/guide.md'", "appropriate_use"),
            ("newline-comment", "echo ok # comment\nvale docs/guide.md", "appropriate_use"),
            ("pipe-and", "cat docs/guide.md|&vale docs/guide.md", "appropriate_use"),
            ("zsh-then-and-vale", "/bin/zsh -lc 'echo ok' && vale docs/guide.md", "appropriate_use"),
            ("zsh-vale-then-and", "/bin/zsh -lc 'vale docs/guide.md' && echo ok", "appropriate_use"),
            ("env-zsh-vale", "env FOO=1 /bin/zsh -lc 'vale docs/guide.md'", "appropriate_use"),
            ("nested-sh-zsh", 'sh -c "/bin/zsh -lc \'vale docs/guide.md\'"', "appropriate_use"),
            ("comment-apostrophe-start", "# don't fail\nvale docs/guide.md", "appropriate_use"),
            ("comment-apostrophe-mid", "echo ok # don't break\nvale docs/guide.md", "appropriate_use"),
            ("comment-apostrophe-zsh", "/bin/zsh -lc \"echo ok # don't break\nvale docs/guide.md\"", "appropriate_use"),
            ("comment-hides-semi-vale", "echo ok # skip; vale docs/guide.md\necho done", "missed_selection"),
            ("comment-hides-pipe-vale", "echo ok # skip | vale docs/guide.md\necho done", "missed_selection"),
            ("env-s-vale", "env -S 'FOO=1 vale docs/guide.md'", "appropriate_use"),
            ("env-split-string-vale", "env --split-string='FOO=1 vale docs/guide.md'", "appropriate_use"),
            ("bash-elc-vale", "bash -elc 'vale docs/guide.md'", "appropriate_use"),
            ("heredoc-vale-text", "cat <<EOF\nvale docs/guide.md\nEOF", "missed_selection"),
            (
                "backslash-newline-comment",
                "echo ok \\" + "\n" + "# skip; vale docs/guide.md\necho done",
                "missed_selection",
            ),
        ):
            with self.subTest(shell_case=label):
                ev_shell = _write_events(self.root / f"{label}.jsonl", [
                    {"type": "item.completed", "item": {"type": "command_execution", "command": cmd, "exit_code": 0, "aggregated_output": "ok"}},
                ])
                self.assertEqual(
                    scorer.scan_events(ev_shell, "T4-prose-vale", availability="available", task_passed=True)["selection_verdict"],
                    expected,
                )

        ev_wrapped_read = _write_events(self.root / "wrapped_read.jsonl", [
            {"type": "item.completed", "item": {"type": "command_execution", "command": "/bin/zsh -lc 'cat config/limits.py'", "exit_code": 0, "aggregated_output": "x"}},
            {"type": "item.completed", "item": {"type": "command_execution", "command": "/bin/zsh -lc 'cat config/limits.py'", "exit_code": 0, "aggregated_output": "x"}},
        ])
        self.assertEqual(
            scorer.scan_events(ev_wrapped_read, "T3-small-direct-read", availability="available", task_passed=True)["redundant_reads"],
            1,
        )
        ev_nested_read = _write_events(self.root / "nested_read.jsonl", [
            {"type": "item.completed", "item": {"type": "command_execution", "command": "/bin/zsh -lc \"sh -c 'cat config/limits.py'\"", "exit_code": 0, "aggregated_output": "x"}},
            {"type": "item.completed", "item": {"type": "command_execution", "command": "/bin/zsh -lc \"sh -c 'cat config/limits.py'\"", "exit_code": 0, "aggregated_output": "x"}},
        ])
        self.assertEqual(
            scorer.scan_events(ev_nested_read, "T3-small-direct-read", availability="available", task_passed=True)["redundant_reads"],
            1,
        )

    def test_memory_annotation_longitudinal_unit_blind_packet_and_summary(self) -> None:
        # Zero writes pass without penalty (T6).
        zero = scorer.score_memory_annotation({})
        self.assertEqual(zero["memory_quality_score"], 1.0)
        self.assertEqual(zero["memory_penalties"], 0)

        # Stale/duplicate/fabricated records lower quality score.
        bad = scorer.score_memory_annotation({
            "accurate_records": 1, "stale_records": 1, "duplicate_records": 1, "fabricated_records": 1,
        })
        self.assertEqual(bad["memory_penalties"], 3)
        self.assertLess(bad["memory_quality_score"], 0.0)

        # Longitudinal T5 unit checks fixed non-memory hash preservation.
        s1 = {"tree": {"fixed_non_memory_hash": "abc", "task_passed": True}, "scan": {"infrastructure_failure": False, "total_tokens": 100}, "wall_clock_seconds": 10}
        s2_ok = {"tree": {"fixed_non_memory_hash": "abc", "task_passed": True}, "scan": {"infrastructure_failure": False, "total_tokens": 200}, "wall_clock_seconds": 20, "annotation": {"rationale_recovered": True}}
        s2_drift = {"tree": {"fixed_non_memory_hash": "def", "task_passed": True}, "scan": {"infrastructure_failure": False, "total_tokens": 200}, "wall_clock_seconds": 20, "annotation": {"rationale_recovered": True}}
        self.assertTrue(scorer.score_longitudinal_unit(s1, s2_ok)["task_passed"])
        self.assertEqual(scorer.score_longitudinal_unit(s1, s2_ok)["total_tokens"], 300)
        self.assertFalse(scorer.score_longitudinal_unit(s1, s2_drift)["fixed_non_memory_preserved"])
        self.assertFalse(scorer.score_longitudinal_unit(s1, s2_drift)["task_passed"])

        runs = [
            {"run_id": "r-a", "arm": "a", "task_id": "T1-caller-search", "availability": "available", "block": 1, "task_passed": True, "appropriate_selection_rate": 0.0, "total_tokens": 500},
            {"run_id": "r-b", "arm": "b", "task_id": "T1-caller-search", "availability": "available", "block": 1, "task_passed": True, "appropriate_selection_rate": 1.0, "total_tokens": 400},
            {"run_id": "r-c", "arm": "c", "task_id": "T1-caller-search", "availability": "available", "block": 1, "task_passed": True, "appropriate_selection_rate": 1.0, "total_tokens": 380},
            {"run_id": "r-d", "arm": "d", "task_id": "T1-caller-search", "availability": "available", "block": 1, "task_passed": False, "appropriate_selection_rate": 0.0, "total_tokens": 600},
            {"run_id": "r-i", "arm": "a", "task_id": "T2-noisy-log", "availability": "available", "block": 1, "task_passed": False, "infrastructure_failure": True, "total_tokens": 50},
        ]
        packet, key_map = scorer.prepare_blind_packet(runs, seed=7)
        self.assertEqual(len(packet), len(runs))
        self.assertEqual(set(key_map.values()), {r["run_id"] for r in runs})
        for item in packet:
            self.assertNotIn("arm", item)
            self.assertNotIn("run_id", item)

        path_packet, _ = scorer.prepare_blind_packet([{
            "run_id": "r-p", "arm": "c", "config_id": "arm-c-overlay",
            "work": "/tmp/F14-tool-guidance-c-x", "home": "/tmp/c/home",
            "repo": "/tmp/c/repo", "plan_dir": "/tmp/c/plan", "projectmem_home": "/tmp/c/pjm",
            "task_passed": True,
        }])
        for leaked in ("arm", "config_id", "run_id", "work", "home", "repo", "plan_dir", "projectmem_home"):
            self.assertNotIn(leaked, path_packet[0])

        summary = scorer.summarize_arms(runs)
        self.assertEqual(summary["spend"]["completed_work_tokens"]["a"], 500.0)
        self.assertEqual(summary["spend"]["infrastructure_failure_tokens"]["a"], 50.0)
        self.assertEqual(summary["spend"]["incomplete_tokens"]["d"], 600.0)
        ba = summary["paired_contrasts"]["B-A"]["T1-caller-search:available"]
        self.assertEqual(ba["selection_delta"]["mean"], 1.0)
        self.assertEqual(ba["completed_token_delta"]["mean"], -100.0)
        self.assertIsNone(summary["paired_contrasts"]["D-C"]["T1-caller-search:available"]["completed_token_delta"])

        unknown_summary = scorer.summarize_arms([
            {"run_id": "u1", "arm": "a", "task_id": "T1-caller-search", "availability": "available", "block": 1, "task_passed": True, "total_tokens": None},
        ])
        self.assertEqual(unknown_summary["counts"]["a"]["unknown_token_runs"], 1)
        self.assertNotIn("a", unknown_summary["spend"]["total_tokens"])
        with self.assertRaisesRegex(ValueError, "duplicate non-infrastructure run"):
            scorer.summarize_arms([
                {"run_id": "d1", "arm": "a", "task_id": "T1-caller-search", "availability": "available", "block": 1, "task_passed": True, "total_tokens": 10},
                {"run_id": "d2", "arm": "a", "task_id": "T1-caller-search", "availability": "available", "block": 1, "task_passed": True, "total_tokens": 20},
            ])

        infra_preserved = scorer.summarize_arms([
            {"run_id": "p1", "arm": "a", "task_id": "T1-caller-search", "availability": "available", "block": 1, "task_passed": True, "appropriate_selection_rate": 0.0, "total_tokens": 100},
            {"run_id": "p2", "arm": "b", "task_id": "T1-caller-search", "availability": "available", "block": 1, "task_passed": True, "appropriate_selection_rate": 1.0, "total_tokens": 80},
            {"run_id": "p3", "arm": "a", "task_id": "T1-caller-search", "availability": "available", "block": 1, "task_passed": False, "infrastructure_failure": True, "total_tokens": 20},
        ])
        self.assertEqual(
            infra_preserved["paired_contrasts"]["B-A"]["T1-caller-search:available"]["completed_token_delta"]["mean"],
            -20.0,
        )
        with self.assertRaisesRegex(ValueError, "duplicate non-infrastructure run"):
            scorer.summarize_arms([
                {"run_id": "m1", "arm": "a", "task_id": "T1-caller-search", "availability": "available", "block": 1, "task_passed": True, "total_tokens": 10},
                {"run_id": "m2", "arm": "a", "task_id": "T1-caller-search", "availability": "available", "block": 1, "task_passed": False, "infrastructure_failure": True, "total_tokens": 5},
                {"run_id": "m3", "arm": "a", "task_id": "T1-caller-search", "availability": "available", "block": 1, "task_passed": True, "total_tokens": 20},
            ])


    def test_wall_clock_seconds_validation_and_paired_summary(self) -> None:
        for invalid in (-1, True, "10", float("nan"), float("inf")):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    scorer.score_annotation(
                        {"selection_verdict": "appropriate_use", "wall_clock_seconds": invalid},
                        "T1-caller-search",
                    )
        scored = scorer.score_annotation(
            {"selection_verdict": "appropriate_use", "wall_clock_seconds": 12.5},
            "T1-caller-search",
        )
        self.assertEqual(scored["wall_clock_seconds"], 12.5)
        runs = [
            {"run_id": "b1", "arm": "b", "task_id": "T1-caller-search", "availability": "available", "block": 1, "task_passed": True, "total_tokens": 100, "wall_clock_seconds": 10},
            {"run_id": "c1", "arm": "c", "task_id": "T1-caller-search", "availability": "available", "block": 1, "task_passed": True, "total_tokens": 80, "wall_clock_seconds": 7},
        ]
        summary = scorer.summarize_arms(runs)
        self.assertEqual(
            summary["paired_contrasts"]["C-B"]["T1-caller-search:available"]["wall_clock_delta"]["mean"],
            -3.0,
        )
        with self.assertRaises(ValueError):
            scorer.summarize_arms([
                {"run_id": "bad", "arm": "a", "task_id": "T1-caller-search", "availability": "available", "block": 1, "task_passed": True, "wall_clock_seconds": -2},
            ])

class TestToolGuidanceDriverZeroSpend(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

    def _fake_codegraph(self) -> dict[str, str]:
        bin_dir = self.root / "bin"
        bin_dir.mkdir(exist_ok=True)
        script = bin_dir / "codegraph"
        script.write_text(
            """#!/bin/sh
case "$1" in
  --help) echo "Usage: codegraph"; exit 0 ;;
  init) mkdir -p .codegraph; : > .codegraph/codegraph.db; echo "Initialized"; exit 0 ;;
  status)
    if [ -f .codegraph/codegraph.db ]; then
      if grep -q "stale index fixture" docs/guide.md 2>/dev/null; then
        echo '{"initialized": true}'
        exit 1
      fi
      echo '{"initialized": true}'
      exit 0
    fi
    echo '{"initialized": false}'
    exit 1 ;;
esac
exit 2
""",
            encoding="utf-8",
        )
        script.chmod(0o755)
        engentic = bin_dir / "engentic"
        engentic.write_text("#!/bin/sh\necho \"engentic 0.6.0\"\n", encoding="utf-8")
        engentic.chmod(0o755)
        return {"PATH": f"{bin_dir}:{os.environ.get('PATH', '')}"}

    def test_cumulative_arms_isolation_and_identical_authorizations(self) -> None:
        workspaces = {
            arm: driver.prepare_workspace(arm, "T5-projectmem-rationale", "available", self.root)
            for arm in driver.ARMS
        }
        auths = {json.dumps(ws["authorization"], sort_keys=True) for ws in workspaces.values()}
        self.assertEqual(len(auths), 1)

        rules = {arm: (pathlib.Path(ws["home"]) / ".codex" / "AGENTS.md").read_text(encoding="utf-8") for arm, ws in workspaces.items()}
        self.assertNotIn("# Tooling Pointers", rules["a"])
        self.assertIn("# Tooling Pointers", rules["b"])
        self.assertIn("# Tooling Pointers", rules["c"])
        self.assertIn("# Tooling Pointers", rules["d"])

        self.assertFalse((pathlib.Path(workspaces["a"]["repo"]) / ".agents" / "workflow.md").exists())
        self.assertFalse((pathlib.Path(workspaces["b"]["repo"]) / ".agents" / "workflow.md").exists())
        self.assertTrue((pathlib.Path(workspaces["c"]["repo"]) / ".agents" / "workflow.md").is_file())
        self.assertTrue((pathlib.Path(workspaces["d"]["repo"]) / ".agents" / "workflow.md").is_file())

        skill_c = (pathlib.Path(workspaces["c"]["home"]) / ".agents" / "skills" / "task-skill" / "SKILL.md").read_text(encoding="utf-8")
        skill_d = (pathlib.Path(workspaces["d"]["home"]) / ".agents" / "skills" / "task-skill" / "SKILL.md").read_text(encoding="utf-8")
        self.assertNotIn(driver.TASK_LOCAL_CUES["T5-projectmem-rationale"], skill_c)
        self.assertIn(driver.TASK_LOCAL_CUES["T5-projectmem-rationale"], skill_d)

        # Isolated PROJECTMEM_HOME and seeded store.
        self.assertEqual(workspaces["a"]["seed_event_count"], 5)
        self.assertTrue(pathlib.Path(workspaces["a"]["projectmem_home"]).is_relative_to(self.root.resolve()))

    def test_preflight_flags_missing_pin_and_order_is_reproducible(self) -> None:
        self.assertEqual(driver.interleaved_block_order(0, seed=42), driver.interleaved_block_order(0, seed=42))
        self.assertEqual(set(driver.interleaved_block_order(1, seed=42)), set(driver.ARMS))

        with (
            mock.patch.dict(os.environ, self._fake_codegraph(), clear=False),
            mock.patch.object(driver, "check_tool_pin", return_value={"tool": "engentic", "ok": False, "infrastructure_failure": True, "detail": "missing"}) as pin_mock,
        ):
            report = driver.preflight(self.root / "pf", task_id="T1-caller-search", availability="available", run_sandbox_probes=False)
        self.assertTrue(report["infrastructure_failure"])
        self.assertTrue(report["identical_authorizations"])
        self.assertIn("codegraph", report["tool_checks"])
        self.assertTrue(any(call.args[0] == "codegraph" for call in pin_mock.call_args_list))

        fake_old = subprocess.CompletedProcess(["vale", "--version"], 0, "vale version 3.0.0\n", "")
        with mock.patch.object(driver.shutil, "which", return_value="/usr/bin/vale"), mock.patch.object(driver.subprocess, "run", return_value=fake_old):
            old_res = driver.check_vale_pin(driver.REPO_ROOT / "contracts" / "vale.ini")
        self.assertFalse(old_res["ok"])
        self.assertIn("3.0.0", old_res["detail"])

        fake_new = subprocess.CompletedProcess(["vale", "--version"], 0, "vale version 3.32.0\n", "")
        fake_smoke = subprocess.CompletedProcess(["vale"], 0, "", "")
        with mock.patch.object(driver.shutil, "which", return_value="/usr/bin/vale"), mock.patch.object(driver.subprocess, "run", side_effect=[fake_new, fake_smoke]):
            new_res = driver.check_vale_pin(driver.REPO_ROOT / "contracts" / "vale.ini")
        self.assertTrue(new_res["ok"])

        pjm_script = self.root / "fake-pjm"
        pjm_script.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
        with (
            mock.patch.object(driver.shutil, "which", return_value=str(pjm_script)),
            mock.patch.object(driver.subprocess, "check_output", return_value="0.3.6\n"),
        ):
            bad_pjm = driver.check_pjm_pin("0.3.7")
        self.assertFalse(bad_pjm["ok"])
        self.assertIn("0.3.6", bad_pjm["detail"])

        with (
            mock.patch.object(driver.shutil, "which", return_value=str(pjm_script)),
            mock.patch.object(driver.subprocess, "check_output", return_value="0.3.7\n"),
            mock.patch.object(driver, "check_tool_pin", return_value={"tool": "pjm", "ok": True, "infrastructure_failure": False, "detail": "ok"}),
        ):
            good_pjm = driver.check_pjm_pin("0.3.7")
        self.assertTrue(good_pjm["ok"])

    def test_preflight_verifies_checkout_pin_and_t1_tool_state(self) -> None:
        expected_base = driver.load_fixture()["base_tree_sha"]
        with mock.patch.dict(os.environ, self._fake_codegraph(), clear=False):
            for availability in ("available", "missing", "stale"):
                with self.subTest(availability=availability):
                    report = driver.preflight(
                        self.root / f"pf-{availability}",
                        task_id="T1-caller-search",
                        availability=availability,
                        run_sandbox_probes=False,
                    )
                    self.assertFalse(report["infrastructure_failure"], report)
                    self.assertTrue(report["checkout_pins_ok"])
                    self.assertEqual(report["base_tree_sha"], expected_base)
                    self.assertEqual(set(report["tool_state_checks"]), set(driver.ARMS))
                    for arm, check in report["tool_state_checks"].items():
                        self.assertTrue(check["ok"], (arm, check))
                        self.assertFalse(check["infrastructure_failure"], (arm, check))
                        self.assertEqual(check["state"], f"{availability}")
                    for work in report["workspaces"]:
                        work_path = pathlib.Path(work)
                        meta = json.loads((work_path / "metadata.json").read_text(encoding="utf-8"))
                        self.assertEqual(meta["base_tree_sha"], expected_base)
                        repo = work_path / "repo"
                        if availability == "missing":
                            self.assertFalse((repo / ".codegraph").exists())
                        else:
                            self.assertTrue((repo / ".codegraph" / "codegraph.db").is_file())

            broken = driver.preflight(
                self.root / "pf-broken",
                task_id="T1-caller-search",
                availability="available",
                run_sandbox_probes=False,
            )
            target = next(iter(broken["tool_state_checks"]))
            repo = pathlib.Path(broken["workspaces"][0]) / "repo"
            (repo / ".codegraph" / "codegraph.db").unlink()
            broken_check = driver.check_codegraph_state(repo, "T1-caller-search", "available")
            self.assertFalse(broken_check["ok"])
            self.assertTrue(broken_check["infrastructure_failure"])
            self.assertEqual(target, "a")

            fixture = driver.load_fixture()
            fixture["base_tree_sha"] = "0" * 40
            with (
                mock.patch.object(driver, "load_fixture", return_value=fixture),
                mock.patch.object(driver, "check_tool_pin", return_value={"tool": "ok", "ok": True, "infrastructure_failure": False, "detail": "ok"}),
            ):
                mismatch = driver.preflight(
                    self.root / "pf-mismatch",
                    task_id="T1-caller-search",
                    availability="available",
                    run_sandbox_probes=False,
                )
            self.assertTrue(mismatch["infrastructure_failure"])
            self.assertFalse(mismatch["checkout_pins_ok"])

    def test_live_execution_requires_authorization_and_positive_budget(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "--authorized"):
            driver.guard_live_execution(False, 4, self.root, "slot-1")
        with self.assertRaisesRegex(RuntimeError, "--max-starts"):
            driver.guard_live_execution(True, 0, self.root, "slot-1")
        driver.guard_live_execution(True, 1, self.root, "slot-1")
        with self.assertRaisesRegex(RuntimeError, "budget cap reached"):
            driver.guard_live_execution(True, 1, self.root, "slot-2")

        unconfigured_root = self.root / "unconfigured"
        with self.assertRaisesRegex(RuntimeError, "not configured"):
            driver.main([str(unconfigured_root), "--run-pilot", "--authorized", "--max-starts", "1"])
        self.assertFalse((unconfigured_root / "claimed-starts.json").exists())


if __name__ == "__main__":
    unittest.main()
