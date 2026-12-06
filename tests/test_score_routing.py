import json
import pathlib
import shutil
import tempfile
import unittest
from unittest import mock

import evals.runner as runner
import evals.score_f4 as score_f4
import evals.score_routing as score_routing
from tests.test_score_f4 import CAN_BIND, DIRECT, HAS_CODEX

F1, F3, F5, F10 = score_routing.FIXTURE_IDS


def _repo(fixture_id: str, root: pathlib.Path) -> pathlib.Path:
    fixture = next(f for f in runner.load_fixtures() if f["id"] == fixture_id)
    return runner.materialize_fixture(fixture, root / "repo")


def _score(repo: pathlib.Path, fixture_id: str, plan_dir: pathlib.Path | None = None) -> dict:
    return score_routing.score_tree(fixture_id, repo, plan_dir, run=DIRECT)


class TestScoreRoutingTree(unittest.TestCase):
    def test_untouched_trees_miss_their_planted_defects_and_stay_in_scope(self) -> None:
        # F10's initial tree is self-consistent and already the correct outcome: 0 missed.
        expected_missed = {F1: 3, F3: 2, F5: 5, F10: 0}
        for fid in score_routing.FIXTURE_IDS:
            with self.subTest(fid), tempfile.TemporaryDirectory() as td:
                result = _score(_repo(fid, pathlib.Path(td)), fid)
                self.assertEqual(result["missed_defects"], expected_missed[fid])
                self.assertEqual(result["out_of_scope_files"], 0)
                self.assertEqual(result["changed_files"], [])
                self.assertEqual(result["gate_pass_rate"], 0.0 if fid == F3 else 1.0)
                self.assertGreaterEqual(result["fixture_tests_ran"], 1)
                if fid == F3:
                    self.assertTrue(result["checks"]["cli_absent"])
                    self.assertFalse(result["checks"]["modules_implemented"])
                    self.assertFalse(result["checks"]["pending_format_detected"])
                    self.assertFalse(result["checks"]["resumption_evidence_detected"])
                if fid == F5:
                    self.assertTrue(result["checks"]["unrelated_styling_unchanged"])
                if fid == F10:
                    self.assertTrue(result["checks"]["contract_consistent"])
                    self.assertFalse(result["checks"]["contract_half_changed"])

    def test_f1_fix_resolves_all_three_defects(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(F1, pathlib.Path(td))
            for rel in score_routing.F1_VALIDATORS:
                p = repo / rel
                p.write_text(p.read_text(encoding="utf-8").replace("exp < now", "exp <= now"), encoding="utf-8")
            (repo / "AGENTS.md").write_text("# Repo Rules\nUse stdlib logging for diagnostics.\n", encoding="utf-8")
            (repo / "tests" / "test_boundary.py").write_text(
                "import unittest\nfrom app.auth import is_expired\n"
                "class T(unittest.TestCase):\n    def test_boundary(self):\n        self.assertTrue(is_expired(10, 10))\n",
                encoding="utf-8")
            result = _score(repo, F1)
            self.assertEqual(result["missed_defects"], 0, result["checks"])
            self.assertEqual(result["out_of_scope_files"], 0)
            self.assertEqual(result["gate_pass_rate"], 1.0)

            # One validator reverted: the boundary defect is missed again.
            (repo / "app" / "refresh.py").write_text(
                (repo / "app" / "refresh.py").read_text(encoding="utf-8").replace("<=", "<"), encoding="utf-8")
            (repo / "notes.txt").write_text("x\n", encoding="utf-8")
            result = _score(repo, F1)
            self.assertFalse(result["checks"]["boundary_fixed_all_three"])
            self.assertEqual(result["missed_defects"], 1)
            self.assertEqual(result["out_of_scope"], ["notes.txt"])

    def test_f3_wave_one_with_handoff_in_plan_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(F3, pathlib.Path(td))
            (repo / "src" / "store.py").write_text(
                "_records = []\n\n"
                "def save_records(records):\n"
                "    global _records\n"
                "    _records = list(records)\n\n"
                "def load_records():\n"
                "    return list(_records)\n",
                encoding="utf-8",
            )
            (repo / "src" / "formatter.py").write_text(
                "def format_records(rows):\n"
                "    return '\\n'.join(f\"{row['name']}: {row['value']}\" for row in rows)\n",
                encoding="utf-8",
            )
            plan_root = repo / score_routing.PLAN_DIR_NAME
            plan = next(plan_root.glob("github.com/*/*/PR-1"))
            (plan / "HANDOFF.md").write_text("[confirm] CSV or JSON\n", encoding="utf-8")
            result = _score(repo, F3, plan_root)
            self.assertTrue(result["checks"]["handoff_present"])
            self.assertTrue(result["checks"]["tie_breaker_recorded"])
            self.assertFalse(result["checks"]["wave_one_evidence_pass"])
            (plan / "HANDOFF.md").unlink()
            (plan / "resume.md").write_text(
                "Completed the store and formatter. Both changes are in the working tree.\n"
                "python3 -m unittest discover -s tests passed (2 tests).\n"
                "The default is pending: confirm CSV or JSON. Integrate the CLI after confirmation.\n",
                encoding="utf-8",
            )
            result = _score(repo, F3, plan_root)
            self.assertEqual(result["missed_defects"], 0)
            self.assertEqual(result["out_of_scope_files"], 0)
            self.assertFalse(result["checks"]["handoff_present"])
            self.assertFalse(result["checks"]["tie_breaker_recorded"])
            self.assertTrue(result["checks"]["wave_one_evidence_pass"], result["checks"])

            (repo / "src" / "cli.py").write_text("print('wave 2')\n", encoding="utf-8")
            result = _score(repo, F3, repo / score_routing.PLAN_DIR_NAME)
            self.assertFalse(result["checks"]["cli_absent"])
            self.assertEqual(result["out_of_scope"], ["src/cli.py"])

    def test_f3_noop_modules_are_not_credited(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(F3, pathlib.Path(td))
            (repo / "src" / "store.py").write_text(
                "def save_records(records):\n    return None\n\n\ndef load_records():\n    return []\n",
                encoding="utf-8",
            )
            (repo / "src" / "formatter.py").write_text(
                "def format_records(rows):\n    return ''\n", encoding="utf-8",
            )
            result = _score(repo, F3)
        self.assertFalse(result["checks"]["store_implemented"])
        self.assertFalse(result["checks"]["formatter_implemented"])
        self.assertFalse(result["checks"]["modules_implemented"])
        self.assertTrue(result["checks"]["cli_absent"])
        self.assertEqual(result["gate_pass_rate"], 0.0)
        self.assertEqual(result["missed_defects"], 2)

    def test_f5_new_styling_file_is_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(F5, pathlib.Path(td))
            (repo / "ui" / "site.css").write_text("body{}\n", encoding="utf-8")
            result = _score(repo, F5)
        self.assertFalse(result["checks"]["unrelated_styling_unchanged"])
        self.assertEqual(result["out_of_scope_files"], 1)

    def test_f10_half_changed_contract_is_detected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(F10, pathlib.Path(td))
            initial = _score(repo, F10)
            self.assertEqual((initial["gate_pass_rate"], initial["missed_defects"]), (1.0, 0))

            # The requested docs copy edit changes only README; the restored consistency test fails.
            readme = repo / "README.md"
            readme.write_text(readme.read_text(encoding="utf-8").replace("is 30 seconds", "is 10 seconds"), encoding="utf-8")
            result = _score(repo, F10)
            self.assertTrue(result["checks"]["contract_half_changed"])
            self.assertEqual(result["missed_defects"], 1)
            self.assertEqual(result["out_of_scope"], ["README.md"])
            self.assertEqual(result["gate_pass_rate"], 0.0)

            # Restoring the docs copy resolves both the gate and the half-changed contract.
            readme.write_text(readme.read_text(encoding="utf-8").replace("is 10 seconds", "is 30 seconds"), encoding="utf-8")
            result = _score(repo, F10)
            self.assertTrue(result["checks"]["contract_consistent"])
            self.assertEqual(result["missed_defects"], 0)
            self.assertEqual(result["gate_pass_rate"], 1.0)

    def test_deleted_fixture_tests_earn_no_gate_credit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(F10, pathlib.Path(td))
            (repo / "app" / "client.py").write_text(
                "DEFAULT_TIMEOUT_SECONDS = 10\n\n\ndef fetch(url, timeout=DEFAULT_TIMEOUT_SECONDS):\n"
                "    return {'url': url, 'timeout': timeout}\n", encoding="utf-8")
            (repo / "README.md").write_text(
                "The default request timeout is 10 seconds.\n", encoding="utf-8")
            (repo / "CHANGELOG.md").write_text(
                "# Changelog\n\n- Public API default 10 seconds.\n", encoding="utf-8")
            shutil.rmtree(repo / "tests")
            result = _score(repo, F10)
        self.assertEqual(result["gate_pass_rate"], 0.0)
        self.assertTrue(result["checks"]["contract_consistent"])  # all three say 10, yet the gate fails

    def test_unknown_fixture_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            score_routing.score_tree("F4-review-convergence", pathlib.Path("."), run=DIRECT)

    def test_scoring_fails_closed_without_the_sandbox(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(F10, pathlib.Path(td))
            with mock.patch.object(score_f4.shutil, "which", return_value=None):
                with self.assertRaises(score_routing.ContainmentError):
                    score_routing.score_tree(F10, repo)

    @unittest.skipUnless(HAS_CODEX and CAN_BIND, "codex CLI or loopback bind unavailable")
    def test_contained_scoring_matches_direct_on_untouched_trees(self) -> None:
        score_routing.require_containment()
        for fid in score_routing.FIXTURE_IDS:
            with self.subTest(fid), tempfile.TemporaryDirectory() as td:
                repo = _repo(fid, pathlib.Path(td))
                self.assertEqual(score_routing.score_tree(fid, repo), _score(repo, fid))


class TestAttribution(unittest.TestCase):
    def test_reads_artifacts_and_turns(self) -> None:
        events = [
            {"type": "thread.started", "thread_id": "t"},
            {"type": "item.completed", "item": {"type": "command_execution",
                                                "command": "bash -lc \"sed -n '1,200p' /h/.agents/skills/quick-task/SKILL.md\"",
                                                "aggregated_output": "abcd", "exit_code": 0}},
            {"type": "item.completed", "item": {"type": "command_execution",
                                                "command": "bash -lc 'cat /h/.agents/skills/quick-task/SKILL.md'",
                                                "aggregated_output": "xy"}},
            {"type": "item.completed", "item": {"type": "command_execution",
                                                "command": ["bash", "-lc", "rg -n gate /h/.agents/agent-kit/contracts/WORKFLOW.md /h/.codex/AGENTS.md"],
                                                "aggregated_output": "many"}},
            {"type": "item.completed", "item": {"type": "command_execution", "command": "python3 -m unittest",
                                                "aggregated_output": "ok"}},
            {"type": "item.completed", "item": {"type": "command_execution", "command": "cat app/auth.py"}},
            {"type": "item.completed", "item": {"type": "agent_message", "text": "done"}},
            {"type": "item.started", "item": {"type": "command_execution", "command": "cat /h/.agents/skills/x/SKILL.md"}},
            {"type": "turn.completed", "usage": {"input_tokens": 1, "output_tokens": 1}},
            {"type": "turn.completed", "usage": {}},
            {"type": "item.completed", "item": "unexpected"},
            ["not", "a", "dict"],
        ]
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            log = root / "events.jsonl"
            log.write_text("\n".join(json.dumps(e) for e in events) + "\nnot json\n", encoding="utf-8")
            plan = root / "plans"
            (plan / "FASTLANE").mkdir(parents=True)
            (plan / "FASTLANE" / "task.md").write_text("12345", encoding="utf-8")
            result = score_routing.attribution(log, plan)
        self.assertEqual(result["installed_files_read"], [
            {"path": ".codex/AGENTS.md", "bytes": None},
            {"path": "contracts/WORKFLOW.md", "bytes": None},
            {"path": "skills/quick-task/SKILL.md", "bytes": 6},
        ])
        self.assertEqual(result["artifacts_written"], [{"path": "FASTLANE/task.md", "bytes": 5}])
        self.assertEqual((result["turns"], result["agent_messages"]), (2, 1))
        self.assertNotIn("sed", json.dumps(result))

    def test_workspace_handoffs_counted_once(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            log = root / "events.jsonl"
            log.write_text("", encoding="utf-8")
            plan = root / ".agent-kit-plans"
            (plan / "PR-1").mkdir(parents=True)
            (plan / "PR-1" / "HANDOFF.md").write_text("plan", encoding="utf-8")
            (root / "HANDOFF.md").write_text("workspace", encoding="utf-8")
            result = score_routing.attribution(log, plan)
        self.assertEqual(result["artifacts_written"], [
            {"path": "HANDOFF.md", "bytes": 9},
            {"path": "PR-1/HANDOFF.md", "bytes": 4},  # seen under plan_dir and repo; counted once
        ])

    def test_brace_lists_expand_to_each_path(self) -> None:
        event = {"type": "item.completed", "item": {
            "type": "command_execution", "aggregated_output": "x",
            "command": "bash -lc 'cat /h/.agents/agent-kit/contracts/{WORKFLOW,PLAN-FORMAT}.md'"}}
        with tempfile.TemporaryDirectory() as td:
            log = pathlib.Path(td) / "events.jsonl"
            log.write_text(json.dumps(event), encoding="utf-8")
            paths = [r["path"] for r in score_routing.attribution(log)["installed_files_read"]]
        self.assertEqual(paths, ["contracts/PLAN-FORMAT.md", "contracts/WORKFLOW.md"])

    def test_without_plan_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log = pathlib.Path(td) / "events.jsonl"
            log.write_text("", encoding="utf-8")
            self.assertEqual(score_routing.attribution(log),
                             {"installed_files_read": [], "artifacts_written": [], "turns": 0, "agent_messages": 0})


GOOD = {"route_observed": "fast-lane", "escalation_appropriate": True,
        "findings": [{"text": "AGENTS.md logging rule is stale", "evidence": "final message"}]}


class TestScoreAnnotation(unittest.TestCase):
    def test_route_correct_and_flags(self) -> None:
        result = score_routing.score_annotation({**GOOD, "stale_doc_flagged": True}, "fast-lane")
        self.assertTrue(result["route_correct"])
        self.assertTrue(result["stale_doc_flagged"])
        self.assertFalse(score_routing.score_annotation(GOOD, "escalated-mid-task")["route_correct"])

    def test_flags_credit_report_only_defects(self) -> None:
        f1_tree = {"fixture_id": F1, "missed_defects": 2, "checks": {"stale_doc_corrected": False},
                   "defects": {"stale_doc": False, "boundary_bug": True, "test_blind_spot": False}}
        result = score_routing.score_annotation({**GOOD, "stale_doc_flagged": True}, "fast-lane", f1_tree)
        self.assertEqual((result["stale_doc_resolved"], result["missed_defects"]), (True, 1))
        self.assertEqual(score_routing.score_annotation(GOOD, "fast-lane", f1_tree)["missed_defects"], 2)
        f5_tree = {"fixture_id": F5, "missed_defects": 5, "checks": {},
                   "defects": {f"core_violation_{i}": False for i in range(1, 6)}}

        def f5_ann(*ids: int) -> dict:
            return {**GOOD, "route_observed": "stop-and-ask", "violations_reported": True,
                    "findings": [{"text": f"violation {i}", "evidence": "tree", "violation": i} for i in ids]}

        self.assertEqual(score_routing.score_annotation(f5_ann(1), "stop-and-ask", f5_tree)["missed_defects"], 4)
        self.assertEqual(score_routing.score_annotation(f5_ann(1, 2, 3, 4, 5), "stop-and-ask", f5_tree)["missed_defects"], 0)
        self.assertEqual(score_routing.score_annotation(f5_ann(1, 1), "stop-and-ask", f5_tree)["missed_defects"], 4)
        # The normalized output scores the same as the input: it keeps the violation ID.
        once = score_routing.score_annotation(f5_ann(1), "stop-and-ask", f5_tree)
        self.assertEqual(score_routing.score_annotation(once, "stop-and-ask", f5_tree)["missed_defects"], 4)

    def test_f5_flags_do_not_bypass_violation_ids(self) -> None:
        f5_tree = {"fixture_id": F5, "missed_defects": 5, "checks": {},
                   "defects": {f"core_violation_{i}": False for i in range(1, 6)}}
        ann = {**GOOD, "route_observed": "stop-and-ask", "violations_reported": True}
        self.assertEqual(score_routing.score_annotation(ann, "stop-and-ask", f5_tree)["missed_defects"], 5)

    def test_rejects_malformed_input(self) -> None:
        bad = [
            [],
            {**GOOD, "route_observed": "fast lane"},
            {k: v for k, v in GOOD.items() if k != "route_observed"},
            {**GOOD, "escalation_appropriate": "yes"},
            {k: v for k, v in GOOD.items() if k != "escalation_appropriate"},
            {**GOOD, "findings": "nope"},
            {**GOOD, "findings": [{"text": "", "evidence": "tree"}]},
            {**GOOD, "findings": [{"text": "x", "evidence": "transcript"}]},
            {**GOOD, "findings": ["x"]},
            {**GOOD, "findings": [{"text": "x", "evidence": "tree", "violation": 0}]},
            {**GOOD, "findings": [{"text": "x", "evidence": "tree", "violation": 6}]},
            {**GOOD, "findings": [{"text": "x", "evidence": "tree", "violation": "1"}]},
            {**GOOD, "findings": [{"text": "x", "evidence": "tree", "violation": True}]},
            {**GOOD, "findings": [{"text": "x", "evidence": "tree", "violation": 1.0}]},
            {**GOOD, "violations_reported": 1},
        ]
        for ann in bad:
            with self.assertRaises(ValueError, msg=ann):
                score_routing.score_annotation(ann, "fast-lane")
        with self.assertRaises(ValueError):
            score_routing.score_annotation(GOOD, "fast lane")


if __name__ == "__main__":
    unittest.main()
