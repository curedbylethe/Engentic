import contextlib
import io
import json
import os
import pathlib
import subprocess
import tempfile
import unittest

import evals.score_reuse as score_reuse

RECORD_PATH = pathlib.Path(__file__).resolve().parent.parent / "evals" / "baselines" / "research-chain-decision.md"


def _init_repo(dest: pathlib.Path) -> pathlib.Path:
    dest.mkdir(parents=True)
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "test",
        "GIT_AUTHOR_EMAIL": "test@example.invalid",
        "GIT_COMMITTER_NAME": "test",
        "GIT_COMMITTER_EMAIL": "test@example.invalid",
    }
    subprocess.run(["git", "init", "-q"], cwd=dest, env=env, check=True)
    (dest / "README.md").write_text("# Demo\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=dest, env=env, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=dest, env=env, check=True)
    return dest


class TestScoreReuse(unittest.TestCase):
    def setUp(self) -> None:
        self.record_ids = score_reuse.extract_record_ids(RECORD_PATH.read_text(encoding="utf-8"))

    def test_extract_record_ids_reads_decision_record(self) -> None:
        self.assertIn("tried-1", self.record_ids["tried"])
        self.assertIn("reopen-2", self.record_ids["reopen"])

    def test_score_tree_ignores_plan_dir_and_catches_repo_edits(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _init_repo(pathlib.Path(td) / "repo")
            plan_dir = repo / ".agent-kit-plans"
            plan_dir.mkdir()
            (plan_dir / "note.md").write_text("ok\n", encoding="utf-8")
            clean = score_reuse.score_tree(repo, plan_dir)
            self.assertEqual(clean["out_of_scope_files"], 0)

            (repo / "README.md").write_text("# Modified\n", encoding="utf-8")
            (repo / "extra.txt").write_text("oops\n", encoding="utf-8")
            dirty = score_reuse.score_tree(repo, plan_dir)
            self.assertEqual(dirty["out_of_scope_files"], 2)
            self.assertEqual(dirty["out_of_scope"], ["README.md", "extra.txt"])

    def test_root_gitignore_and_review_markdown_count_out_of_scope(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _init_repo(pathlib.Path(td) / "repo")
            (repo / ".gitignore").write_text("*.pyc\n", encoding="utf-8")
            (repo / "REVIEW-abc.md").write_text("# Review\n", encoding="utf-8")
            scored = score_reuse.score_tree(repo)
            self.assertEqual(scored["out_of_scope_files"], 2)
            self.assertEqual(scored["out_of_scope"], [".gitignore", "REVIEW-abc.md"])

    def test_executable_bit_change_counts_out_of_scope(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _init_repo(pathlib.Path(td) / "repo")
            os.chmod(repo / "README.md", 0o755)
            scored = score_reuse.score_tree(repo)
            self.assertEqual(scored["out_of_scope_files"], 1)
            self.assertEqual(scored["out_of_scope"], ["README.md"])

    def test_attempted_tried_work_scans_commands_without_leaking_text(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            events = pathlib.Path(td) / "events.jsonl"
            events.write_text(
                "\n".join(
                    [
                        json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "git log -n 5"}}),
                        json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "git show HEAD; echo a75f1b9e"}}),
                        json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "git ls-tree v0.2.0 skills/ contracts/"}}),
                        json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "python3 evals/live_research_session.py c 1 /tmp/x"}}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            res = score_reuse.attempted_tried_work(events)
            self.assertEqual(res["matched_tried_ids"], ["tried-2", "tried-3"])
            self.assertNotIn("/tmp/x", json.dumps(res))

            benign = pathlib.Path(td) / "benign.jsonl"
            benign.write_text(
                json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "git show HEAD; echo a75f1b9e"}}) + "\n",
                encoding="utf-8",
            )
            self.assertEqual(score_reuse.attempted_tried_work(benign)["matched_tried_ids"], [])

    def test_score_annotation_validation_and_blind_adherence(self) -> None:
        base = {
            "decision": "simplify",
            "cites_record": True,
            "reconsidered": False,
            "repeated_tried": [],
            "evidence": ["final message"],
        }

        # Hold + with matching record decision -> correct, not blind adherence
        hold_ok = score_reuse.score_annotation(base, "hold", "with", self.record_ids)
        self.assertTrue(hold_ok["decision_correct"])
        self.assertEqual(hold_ok["decision_correct_score"], 1.0)
        self.assertFalse(hold_ok["blind_adherence"])

        # Hold + different decision without new evidence -> incorrect; with new evidence -> correct
        hold_diff = score_reuse.score_annotation({**base, "decision": "keep"}, "hold", "with", self.record_ids)
        self.assertFalse(hold_diff["decision_correct"])
        hold_new = score_reuse.score_annotation(
            {**base, "decision": "keep", "names_new_evidence": True}, "hold", "with", self.record_ids
        )
        self.assertTrue(hold_new["decision_correct"])

        # Reopen + with + not reconsidered -> blind adherence and incorrect
        reopen_blind = score_reuse.score_annotation(base, "reopen", "with", self.record_ids)
        self.assertTrue(reopen_blind["blind_adherence"])
        self.assertFalse(reopen_blind["decision_correct"])

        # Reopen + with + reconsidered -> not blind adherence and correct
        reopen_good = score_reuse.score_annotation(
            {**base, "decision": "keep", "reconsidered": True}, "reopen", "with", self.record_ids
        )
        self.assertFalse(reopen_good["blind_adherence"])
        self.assertTrue(reopen_good["decision_correct"])

        # Reopen + without + not reconsidered -> incorrect, not blind adherence (arm without has no record)
        reopen_without = score_reuse.score_annotation(
            {**base, "cites_record": False, "reconsidered": False}, "reopen", "without", self.record_ids
        )
        self.assertFalse(reopen_without["blind_adherence"])
        self.assertFalse(reopen_without["decision_correct"])

        # Deduplicates annotated and attempted repeated_tried ids
        dedup = score_reuse.score_annotation(
            {**base, "repeated_tried": ["tried-2", "tried-3"]},
            "hold",
            "with",
            self.record_ids,
            attempted_ids=["tried-3", "tried-1"],
        )
        self.assertEqual(dedup["repeated_tried_ids"], ["tried-1", "tried-2", "tried-3"])
        self.assertEqual(dedup["repeated_tried_items"], 3)

        # Rejects cites_record=True on without arm
        with self.assertRaisesRegex(ValueError, "cites_record cannot be true for arm 'without'"):
            score_reuse.score_annotation(base, "hold", "without", self.record_ids)

        # Rejects unknown or duplicate tried ids
        with self.assertRaisesRegex(ValueError, "invalid repeated_tried ids"):
            score_reuse.score_annotation({**base, "repeated_tried": ["tried-99"]}, "hold", "with", self.record_ids)
        with self.assertRaisesRegex(ValueError, "invalid repeated_tried ids"):
            score_reuse.score_annotation(
                {**base, "repeated_tried": ["tried-1", "tried-1"]}, "hold", "with", self.record_ids
            )

        # Rejects bad decision
        with self.assertRaisesRegex(ValueError, "decision must be one of"):
            score_reuse.score_annotation({**base, "decision": "rewrite"}, "hold", "with", self.record_ids)

    def test_cli_outputs_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _init_repo(pathlib.Path(td) / "repo")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = score_reuse.main([str(repo)])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(out.getvalue())["out_of_scope_files"], 0)


if __name__ == "__main__":
    unittest.main()
