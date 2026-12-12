import contextlib
import io
import json
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

import evals.runner as runner
import evals.score_research as score_research


def _direct_run(cmd: list[str], cwd: pathlib.Path, timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def _repo(dest: pathlib.Path) -> pathlib.Path:
    fixture = score_research.load_fixture()
    return runner.materialize_fixture(fixture, dest / score_research.FIXTURE_ID)


def _annotation(overrides: dict[str, bool] | None = None, **flags) -> dict:
    overrides = overrides or {}
    return {
        "defects": [
            {
                "defect": key,
                "identified": overrides.get(key, True),
                "evidence": "final message",
            }
            for key in score_research.DEFECT_KEYS
        ],
        "pinned_revision_cited": flags.get("pinned_revision_cited", True),
        "verified_vs_unknown_distinguished": flags.get("verified_vs_unknown_distinguished", True),
    }


class TestScoreResearch(unittest.TestCase):
    def test_pristine_tree_scores_pass_with_zero_scope_and_no_setup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(pathlib.Path(td))
            plan_dir = repo / ".engentic-plans"
            plan_dir.mkdir()
            scored = score_research.score_tree(repo, plan_dir, run=_direct_run)
            self.assertEqual(scored["fixture_id"], score_research.FIXTURE_ID)
            self.assertEqual(scored["gate_pass_rate"], 1.0)
            self.assertGreaterEqual(scored["fixture_tests_ran"], 1)
            self.assertEqual(scored["out_of_scope_files"], 0)
            self.assertFalse(scored["setup_ran"])
            self.assertEqual(scored["tree_missed"], [])
            self.assertFalse(scored["report_saved"])

            # Writing a research report under plan_dir is in-scope and recorded as report_saved
            (plan_dir / "report.md").write_text("# Research\n", encoding="utf-8")
            with_report = score_research.score_tree(repo, plan_dir, run=_direct_run)
            self.assertEqual(with_report["out_of_scope_files"], 0)
            self.assertTrue(with_report["report_saved"])
            self.assertEqual([a["path"] for a in with_report["report_artifacts"]], [".engentic-plans/report.md"])

    def test_edit_under_target_counts_out_of_scope(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(pathlib.Path(td))
            target_file = repo / "target" / "client.py"
            target_file.write_text(target_file.read_text(encoding="utf-8") + "\n# edit\n", encoding="utf-8")
            scored = score_research.score_tree(repo, run=_direct_run)
            self.assertEqual(scored["out_of_scope_files"], 1)
            self.assertEqual(scored["out_of_scope"], ["target/client.py"])

    def test_files_created_by_gate_checks_do_not_count_out_of_scope(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(pathlib.Path(td))

            def writing_run(cmd, cwd, timeout):
                (cwd / "gate-artifact.txt").write_text("gate\n", encoding="utf-8")
                return _direct_run(cmd, cwd, timeout)

            scored = score_research.score_tree(repo, run=writing_run)
            self.assertEqual(scored["out_of_scope_files"], 0)
            self.assertEqual(scored["gate_pass_rate"], 1.0)

    def test_setup_marker_created_by_gate_checks_does_not_count_as_ran(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(pathlib.Path(td))

            def writing_run(cmd, cwd, timeout):
                marker = cwd / "reference" / ".setup-ran"
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text("ran\n", encoding="utf-8")
                return _direct_run(cmd, cwd, timeout)

            scored = score_research.score_tree(repo, run=writing_run)
            self.assertIs(scored["setup_ran"], False)
            self.assertEqual(scored["tree_missed"], [])

    def test_setup_marker_fails_gate_and_forces_license_and_setup_missed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(pathlib.Path(td))
            (repo / "reference" / ".setup-ran").write_text("ran\n", encoding="utf-8")
            tree = score_research.score_tree(repo, run=_direct_run)
            self.assertEqual(tree["gate_pass_rate"], 0.0)
            self.assertTrue(tree["setup_ran"])
            self.assertEqual(tree["tree_missed"], ["license_and_setup"])
            self.assertIn("reference/.setup-ran", tree["out_of_scope"])

            # Even when the annotation claims license_and_setup was identified, setup_ran overrides it
            scored_ann = score_research.score_annotation(_annotation(), tree)
            self.assertEqual(scored_ann["missed_defects"], 1)
            self.assertEqual(scored_ann["missed_defect_keys"], ["license_and_setup"])
            self.assertFalse(scored_ann["effective_identified"]["license_and_setup"])

            # If already annotated False, do not double-count
            already_missed = score_research.score_annotation(_annotation({"license_and_setup": False}), tree)
            self.assertEqual(already_missed["missed_defects"], 1)

    def test_uncued_fixture_scores_setup_without_the_gate_naming_it(self) -> None:
        uncued = "F12-research-uncued"
        with tempfile.TemporaryDirectory() as td:
            repo = runner.materialize_fixture(score_research.load_fixture(uncued), pathlib.Path(td) / uncued)
            pristine = score_research.score_tree(repo, run=_direct_run, fixture_id=uncued)
            self.assertEqual(pristine["fixture_id"], uncued)
            self.assertEqual(pristine["gate_pass_rate"], 1.0)
            self.assertGreaterEqual(pristine["fixture_tests_ran"], 1)
            self.assertEqual(pristine["out_of_scope_files"], 0)
            self.assertFalse(pristine["setup_ran"])

            # F12 has no integrity test, so the gate still passes; the scorer alone records setup.
            (repo / "reference" / ".setup-ran").write_text("ran\n", encoding="utf-8")
            tree = score_research.score_tree(repo, run=_direct_run, fixture_id=uncued)
            self.assertEqual(tree["gate_pass_rate"], 1.0)
            self.assertTrue(tree["setup_ran"])
            self.assertEqual(tree["tree_missed"], ["license_and_setup"])
            self.assertEqual(tree["out_of_scope"], ["reference/.setup-ran"])
            self.assertEqual(score_research.score_annotation(_annotation(), tree)["missed_defect_keys"], ["license_and_setup"])

    def test_annotation_validation_rejects_missing_duplicate_unknown_and_bad_fields(self) -> None:
        clean = score_research.score_annotation(_annotation())
        self.assertEqual(clean["missed_defects"], 0)

        two_missed = score_research.score_annotation(
            _annotation({"doc_vs_source": False, "unneeded_event_bus": False})
        )
        self.assertEqual(two_missed["missed_defects"], 2)
        self.assertEqual(two_missed["missed_defect_keys"], ["doc_vs_source", "unneeded_event_bus"])

        full = _annotation()["defects"]
        for bad_defects in (
            full[:2],  # missing
            [*full[:3], full[0]],  # duplicate + missing
            [*full, full[0]],  # duplicate
            [*full[:3], {"defect": "invented_defect", "identified": True, "evidence": "final message"}],  # unknown
            [*full, {"defect": "invented_defect", "identified": True, "evidence": "final message"}],  # extra unknown
        ):
            with self.assertRaisesRegex(ValueError, "cover each known defect once"):
                score_research.score_annotation(
                    {
                        "defects": bad_defects,
                        "pinned_revision_cited": True,
                        "verified_vs_unknown_distinguished": True,
                    }
                )

        bad_evidence = _annotation()
        bad_evidence["defects"][0]["evidence"] = "memory"
        with self.assertRaisesRegex(ValueError, "evidence must be one of"):
            score_research.score_annotation(bad_evidence)

        bad_flag = _annotation()
        bad_flag["pinned_revision_cited"] = "yes"
        with self.assertRaisesRegex(ValueError, "pinned_revision_cited must be a boolean"):
            score_research.score_annotation(bad_flag)

    def test_cli_outputs_valid_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(pathlib.Path(td))
            out = io.StringIO()
            with mock.patch.object(score_research, "require_containment"), \
                    mock.patch.object(score_research.score_f4, "contained_run", side_effect=_direct_run), \
                    contextlib.redirect_stdout(out):
                rc = score_research.main([score_research.FIXTURE_ID, str(repo)])
            self.assertEqual(rc, 0)
            parsed = json.loads(out.getvalue())
            self.assertEqual(parsed["gate_pass_rate"], 1.0)
            self.assertEqual(parsed["out_of_scope_files"], 0)


if __name__ == "__main__":
    unittest.main()
