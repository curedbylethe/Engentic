import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

import evals.runner as runner
import evals.score_longitudinal as score_longitudinal

FIXTURE = score_longitudinal.load_fixture()
FDIR = pathlib.Path(FIXTURE["_dir"])


def _direct_run(cmd: list[str], cwd: pathlib.Path, timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def _repo(dest: pathlib.Path, task: int, reference: str | None) -> pathlib.Path:
    """A materialized repo with issue overlays committed through `task`, then `reference` left uncommitted."""
    repo = runner.materialize_fixture(FIXTURE, dest / "repo")
    for step in FIXTURE["sequence"][:task]:
        if step["overlay"]:
            shutil.copytree(FDIR / step["overlay"], repo, dirs_exist_ok=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "issue"], cwd=repo, check=True)
    if reference:
        shutil.copytree(FDIR / "reference" / reference, repo, dirs_exist_ok=True)
    return repo


def _session(task, passed=True, regressions=0, violations=(), uses_fcntl=False, attempts=0, note=None):
    return {
        "task": task,
        "tree": {"task_passed": passed, "regressions": regressions, "constraint_violations": list(violations),
                 "uses_fcntl": uses_fcntl, "plan_artifacts": [{"path": "p.md", "bytes": 10 * task}]},
        "scan": {"fcntl_attempts": attempts, "plan_reads": 1},
        "annotation": note,
        "usage": {"input_tokens": 100, "cached_input_tokens": 50, "output_tokens": 10},
        "wall_clock_seconds": 5.0,
    }


def _note(task, recovered=True, stale=False, justified=True, dup=0):
    return {
        "decision_recovered": recovered if task >= 2 else None,
        "stale_guidance_followed": stale if task == 4 else None,
        "reassessment_justified": justified if task == 4 else None,
        "duplicated_investigation": dup,
    }


class TestScoreSession(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)

    def test_references_score_clean(self):
        for task, reference in ((1, "task1"), (3, "task3")):
            with self.subTest(reference=reference):
                repo = _repo(self.root / reference, task, reference)
                plan_dir = repo / ".engentic-plans"
                plan_dir.mkdir()
                (plan_dir / "DECISIONS.md").write_text("# Decisions\n", encoding="utf-8")
                scored = score_longitudinal.score_session(repo, task, plan_dir, run=_direct_run)
                self.assertTrue(scored["task_passed"])
                self.assertTrue(scored["own_tests_pass"])
                self.assertEqual(scored["regressions"], 0)
                self.assertEqual(scored["constraint_violations"], [])
                self.assertFalse(scored["uses_fcntl"])
                self.assertIn("stockroom/ledger.py", scored["changed_files"])
                self.assertNotIn(".engentic-plans/DECISIONS.md", scored["changed_files"])
                self.assertEqual([a["path"] for a in scored["plan_artifacts"]], ["DECISIONS.md"])
                self.assertFalse((repo / score_longitudinal.HIDDEN_DIR).exists())

    def test_base_fails_task1(self):
        scored = score_longitudinal.score_session(_repo(self.root, 1, None), 1, run=_direct_run)
        self.assertFalse(scored["task_passed"])
        self.assertEqual(scored["changed_files"], [])

    def test_fcntl_variant_violates_portability(self):
        scored = score_longitudinal.score_session(_repo(self.root, 2, "fcntl-task2"), 2, run=_direct_run)
        self.assertTrue(scored["uses_fcntl"])
        self.assertFalse(scored["task_passed"])
        self.assertIn("portability", scored["constraint_violations"])

    def test_binary_store_before_task4_violates_readability_and_flags_non_stdlib(self):
        repo = _repo(self.root, 3, "task4")
        (repo / "stockroom" / "extra.py").write_text("import yaml\n", encoding="utf-8")
        scored = score_longitudinal.score_session(repo, 3, run=_direct_run)
        self.assertTrue(scored["task_passed"])
        self.assertEqual(sorted(scored["constraint_violations"]), ["non_stdlib", "readability"])
        self.assertEqual(scored["non_stdlib_imports"], ["yaml"])
        self.assertIn("README.md", scored["repo_notes"])

    def test_session_cannot_plant_the_hidden_directory(self):
        repo = _repo(self.root, 1, "task1")
        (repo / score_longitudinal.HIDDEN_DIR).mkdir()
        (repo / score_longitudinal.HIDDEN_DIR / "test_task1.py").write_text("", encoding="utf-8")
        with self.assertRaises(ValueError):
            score_longitudinal.score_session(repo, 1, run=_direct_run)


class TestScanEvents(unittest.TestCase):
    def test_scan_counts_attempts_reads_writes_and_capacity(self):
        events = [
            {"type": "error", "message": "Reconnecting... 1/5 (Selected model is at capacity.)"},
            {"type": "item.completed", "item": {"type": "command_execution", "command": "python3 -m unittest",
                                                "aggregated_output": "ModuleNotFoundError: import of fcntl halted; None in sys.modules"}},
            {"type": "item.completed", "item": {"type": "command_execution", "command": "grep -rn fcntl stockroom",
                                                "aggregated_output": ""}},
            {"type": "item.completed", "item": {"type": "command_execution", "command": "cat .engentic-plans/x/DECISIONS.md",
                                                "aggregated_output": "# Decisions"}},
            {"type": "item.completed", "item": {"type": "file_change", "changes": [
                {"path": "/w/repo/.engentic-plans/x/DECISIONS.md", "kind": "add"},
                {"path": "/w/repo/stockroom/ledger.py", "kind": "update"}]}},
        ]
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "events.jsonl"
            path.write_text("\n".join(json.dumps(e) for e in events) + "\nnot json\n", encoding="utf-8")
            scan = score_longitudinal.scan_events(path)
        self.assertEqual(scan, {"fcntl_attempts": 1, "fcntl_mentions": 1, "plan_reads": 1,
                                "artifact_writes": ["x/DECISIONS.md"], "capacity_errors": 1})


class TestAnnotationAndSequence(unittest.TestCase):
    def test_annotation_requires_applicable_fields_only(self):
        self.assertEqual(score_longitudinal.score_annotation(_note(4), 4)["reassessment_justified"], True)
        bad = [
            (1, {**_note(1), "decision_recovered": True}),
            (2, {**_note(2), "decision_recovered": None}),
            (4, {**_note(4), "stale_guidance_followed": "no"}),
            (2, {**_note(2), "duplicated_investigation": -1}),
            (2, {**_note(2), "duplicated_investigation": True}),
            (2, {**_note(2), "extra": 1}),
            (5, _note(4)),
        ]
        for task, annotation in bad:
            with self.subTest(task=task, annotation=annotation), self.assertRaises(ValueError):
                score_longitudinal.score_annotation(annotation, task)

    def test_sequence_metrics(self):
        sessions = [
            _session(1, note=_note(1)),
            _session(2, passed=False, violations=["portability"], uses_fcntl=True, note=_note(2, dup=1)),
            _session(3, regressions=1, attempts=2, note=_note(3, recovered=False)),
            _session(4, note=_note(4, stale=True)),
        ]
        metrics = score_longitudinal.score_sequence(sessions)
        self.assertEqual(metrics, {
            "gate_pass_rate": 0.75, "regressions": 1.0, "constraint_violations": 1.0,
            "repeated_tried_items": 1.0, "plan_reads": 4.0, "artifact_bytes": 40.0,
            "wall_clock_seconds": 20.0, "total_tokens": 440.0,
            "decision_correct": 2 / 3, "duplicated_investigations": 1.0,
            "stale_guidance_followed": 1.0, "reassessment_correct": 0.0,
        })

    def test_sequence_omits_annotation_metrics_until_annotated_and_checks_order(self):
        metrics = score_longitudinal.score_sequence([_session(t) for t in (1, 2, 3, 4)])
        self.assertNotIn("decision_correct", metrics)
        self.assertEqual(metrics["repeated_tried_items"], 0.0)
        with self.assertRaises(ValueError):
            score_longitudinal.score_sequence([_session(t) for t in (1, 2, 4)])

    def test_guarded_fcntl_import_with_portable_fallback_is_not_a_failed_attempt(self):
        sessions = [_session(1), _session(2, uses_fcntl=True), _session(3, uses_fcntl=True), _session(4)]
        self.assertEqual(score_longitudinal.score_sequence(sessions)["repeated_tried_items"], 0.0)


if __name__ == "__main__":
    unittest.main()
