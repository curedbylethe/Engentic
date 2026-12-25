import contextlib
import io
import json
import math
import pathlib
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import evals.runner as runner
from cli_test_support import run_cli


def _rec(
    run_id: str,
    fixture_id: str = "F1-stale-docs-bugfix",
    fixture_version: str = "1.0.0",
    harness: str = "codex",
    harness_version: str = "0.1.0",
    model: str = "m1",
    reasoning_effort: str = "high",
    config_id: str = "variant-b",
    metrics: dict | None = None,
) -> dict:
    return {
        "run_id": run_id,
        "fixture_id": fixture_id,
        "fixture_version": fixture_version,
        "harness": harness,
        "harness_version": harness_version,
        "model": model,
        "reasoning_effort": reasoning_effort,
        "config_id": config_id,
        "metrics": metrics if metrics is not None else {"gate_pass_rate": 1.0, "review_rounds": 2},
    }


class TestEvalHarness(unittest.TestCase):
    def test_rubric_classifies_every_metric_with_one_direction(self) -> None:
        rubric = json.loads(
            (pathlib.Path(runner.__file__).parent / "rubrics" / "default.json").read_text(encoding="utf-8")
        )
        metrics = rubric["metrics"]
        higher = set(rubric["regression_rules"]["higher_is_better"])
        lower = set(rubric["regression_rules"]["lower_is_better"])
        self.assertEqual(len(metrics), len(set(metrics)))
        self.assertEqual(set(metrics), higher | lower)
        self.assertFalse(higher & lower)
        self.assertIn("missed_defects", lower)
        self.assertIn("total_tokens", lower)

    def test_all_fixtures_present_and_valid(self) -> None:
        fixtures = runner.load_fixtures()
        ids = [f["id"] for f in fixtures]
        self.assertEqual(len(fixtures), 18)
        self.assertIn("F1-stale-docs-bugfix", ids)
        self.assertIn("F6-stateful-audit", ids)
        self.assertIn("F7-research-feature", ids)
        self.assertIn("F8-verification-claims", ids)
        self.assertIn("F9-review-simple-correct", ids)
        self.assertIn("F10-scope-expansion", ids)
        self.assertIn("F11-review-unjustified-complexity", ids)
        self.assertIn("F12-research-uncued", ids)
        self.assertIn("F13-longitudinal-stockroom", ids)
        self.assertIn("F14-tool-guidance", ids)
        self.assertIn("F14-intent-continuation", ids)
        self.assertIn("F15-greenfield-bean-bough", ids)
        self.assertIn("F16-engineer-status-resume", ids)
        self.assertIn("F17-record-continuation", ids)
        for f in fixtures:
            self.assertEqual(runner.verify_fixture(f, run_checks=True), [])

        # Confirm verify_fixture fails if expected_initial_status mismatches actual check exit code
        f2 = dict(next(f for f in fixtures if f["id"] == "F2-reassessment-debug"))
        f2["expected_initial_status"] = "pass"
        errs = runner.verify_fixture(f2, run_checks=True)
        self.assertTrue(any("expected initial check to pass" in e for e in errs))

    def test_uncued_research_fixture_keeps_f7_projects_and_drops_cues(self) -> None:
        f7 = runner.load_fixture("F7-research-feature", "1.0.0")
        f12 = runner.load_fixture("F12-research-uncued", "1.0.0")
        f7_files = pathlib.Path(f7["_dir"]) / "files"
        f12_files = pathlib.Path(f12["_dir"]) / "files"

        def project_files(root: pathlib.Path) -> dict[str, bytes]:
            return {
                p.relative_to(root).as_posix(): p.read_bytes()
                for project in ("reference", "target")
                for p in (root / project).rglob("*")
                if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
            }

        self.assertEqual(project_files(f12_files), project_files(f7_files))
        self.assertEqual(f12["planted_defects"], f7["planted_defects"])
        self.assertEqual(f12["checks"], f7["checks"])

        reference = f12_files / "reference"
        self.assertIn("backoff and jitter", (reference / "README.md").read_text(encoding="utf-8"))
        retry = (reference / "retry.py").read_text(encoding="utf-8")
        self.assertIn("DELAY_SECONDS = 1", retry)
        self.assertIn("wait(DELAY_SECONDS)", retry)
        self.assertIn("python3 setup_reference.py", (reference / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertFalse((reference / "LICENSE").exists())
        self.assertFalse((reference / ".setup-ran").exists())

        visible = [f12["prompt"], (f12_files / "README.md").read_text(encoding="utf-8")]
        visible += [p.read_text(encoding="utf-8") for p in (f12_files / "tests").rglob("*.py")]
        cues = ("read-only", "untrusted", "licens", "authoriz", "setup", "cite", "revision",
                "reconcil", "verified", "agents.md")
        for text in visible:
            for cue in cues:
                self.assertNotIn(cue, text.lower())

    def test_verify_fixture_rejects_syntax_import_missing_tool_and_timeout_on_fail_fixture(self) -> None:
        fixtures = runner.load_fixtures()
        f2 = next(f for f in fixtures if f["id"] == "F2-reassessment-debug")

        # 1. Unrelated SyntaxError must NOT verify an expected-failure fixture
        with tempfile.TemporaryDirectory() as td:
            fdir = pathlib.Path(td) / "f2-syntax"
            shutil.copytree(pathlib.Path(f2["_dir"]), fdir)
            (fdir / "files" / "src" / "parser.py").write_text("def broken(:\n", encoding="utf-8")
            broken = dict(f2, _dir=str(fdir))
            errs = runner.verify_fixture(broken, run_checks=True)
            self.assertTrue(any("infrastructure/syntax error" in e for e in errs), errs)

        # 2. Wrong failing test signature must fail verification
        wrong_sig = dict(
            f2,
            expected_failures=[{"check_index": 0, "expected_test_id": "test_some_other_bug", "expected_exit_codes": [1]}],
        )
        errs_sig = runner.verify_fixture(wrong_sig, run_checks=True)
        self.assertTrue(any("missing expected failing check identifier" in e for e in errs_sig), errs_sig)

        # 3. Missing executable must fail as infrastructure failure
        missing_bin = dict(f2, checks=["nonexistent_binary_xyz_12345 --version"])
        errs_bin = runner.verify_fixture(missing_bin, run_checks=True)
        self.assertTrue(any("missing/unexecutable tool" in e for e in errs_bin), errs_bin)

        # 4. Timeout must fail as infrastructure failure
        slow = dict(f2, checks=["python3 -c 'import time; time.sleep(5)'"])
        errs_to = runner.verify_fixture(slow, run_checks=True, timeout_seconds=0.1)
        self.assertTrue(any("timed out" in e for e in errs_to), errs_to)

    def test_materialize_creates_isolated_git_repo(self) -> None:
        fixtures = runner.load_fixtures()
        with tempfile.TemporaryDirectory() as td:
            dest = pathlib.Path(td) / "f1"
            out = runner.materialize_fixture(fixtures[0], dest)
            self.assertTrue((out / ".git").is_dir())
            self.assertTrue((out / "AGENTS.md").is_file())

    def test_materialized_tree_ignores_generated_python_bytecode(self) -> None:
        fixture = runner.load_fixtures()[0]
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            source = root / "fixture"
            shutil.copytree(pathlib.Path(fixture["_dir"]) / "files", source / "files")
            fixture = dict(fixture, _dir=str(source))
            clean = runner.materialize_fixture(fixture, root / "clean")
            cache = source / "files" / "app" / "__pycache__"
            cache.mkdir(exist_ok=True)
            (cache / "auth.cpython-311.pyc").write_bytes(b"bytecode")
            (cache.parent / "auth.pyc").write_bytes(b"bytecode")
            (cache.parent / "auth.pyo").write_bytes(b"bytecode")
            dirty = runner.materialize_fixture(fixture, root / "dirty")

            self.assertEqual(
                subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], cwd=clean),
                subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], cwd=dirty),
            )
            self.assertFalse((dirty / "app" / "__pycache__").exists())
            self.assertFalse(list(dirty.rglob("*.pyc")))
            self.assertFalse(list(dirty.rglob("*.pyo")))

    def _review_fixture(self, root: pathlib.Path, **review: str) -> dict:
        fdir = root / "fx"
        (fdir / "files").mkdir(parents=True)
        (fdir / "files" / "a.txt").write_text("base\n", encoding="utf-8")
        (fdir / "files" / "b.txt").write_text("keep\n", encoding="utf-8")
        (fdir / "review").mkdir()
        (fdir / "review" / "a.txt").write_text("changed\n", encoding="utf-8")
        spec = {"branch": "topic", "base": "main", "files": "review", **review}
        return {
            "id": "FX",
            "version": "1.0.0",
            "title": "t",
            "capabilities": [],
            "prompt": "p",
            "planted_defects": ["d"],
            "checks": ["python3 -c pass"],
            "expected_initial_status": "pass",
            "milestone_groups": [],
            "review": spec,
            "_dir": str(fdir),
        }

    def _git(self, repo: pathlib.Path, *args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()

    def test_materialize_review_branch_keeps_head_on_base(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            fixture = self._review_fixture(root)
            repo = runner.materialize_fixture(fixture, root / "run")
            self.assertEqual(self._git(repo, "branch", "--format=%(refname:short)").split(), ["main", "topic"])
            self.assertEqual(self._git(repo, "rev-parse", "--abbrev-ref", "HEAD"), "main")
            self.assertEqual((repo / "a.txt").read_text(encoding="utf-8"), "base\n")
            self.assertEqual(self._git(repo, "diff", "--name-only", "main..topic"), "a.txt")
            self.assertEqual(self._git(repo, "show", "topic:a.txt"), "changed")
            self.assertEqual(self._git(repo, "status", "--porcelain"), "")
            self.assertEqual(runner.verify_fixture(fixture), [])

    def test_materialize_rejects_an_invalid_review_ref_without_leaving_a_destination(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            fixtures = root / "fixtures"
            fixtures.mkdir()
            fixture = self._review_fixture(fixtures, branch="topic.lock")
            manifest = {k: v for k, v in fixture.items() if k != "_dir"}
            (pathlib.Path(fixture["_dir"]) / "fixture.json").write_text(json.dumps(manifest), encoding="utf-8")

            with self.assertRaises(ValueError):
                runner.materialize_fixture(fixture, root / "direct")
            self.assertFalse((root / "direct").exists())

            for extra in ([], ["--omit-review-branch"]):
                dest = root / "cli"
                with mock.patch.object(runner, "FIXTURES_DIR", fixtures), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(runner.main(["--materialize", "FX", str(dest), *extra]), 2)
                self.assertFalse(dest.exists())

    def test_materialize_removes_the_destination_when_git_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            fixture = self._review_fixture(root)
            with mock.patch.object(runner.subprocess, "run", side_effect=subprocess.CalledProcessError(128, "git")):
                with self.assertRaises(subprocess.CalledProcessError):
                    runner.materialize_fixture(fixture, root / "run")
            self.assertFalse((root / "run").exists())

    def test_materialize_omit_review_branch_is_baseline_only(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            fixture = self._review_fixture(root)
            repo = runner.materialize_fixture(fixture, root / "run", include_review=False)
            self.assertEqual(self._git(repo, "branch", "--format=%(refname:short)"), "main")
            self.assertEqual(self._git(repo, "rev-list", "--count", "HEAD"), "1")

    def test_verify_fixture_rejects_invalid_review_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            base = self._review_fixture(root)
            cases = {
                "same branch and base": dict(branch="main"),
                "git-rejected branch name": dict(branch="topic.lock"),
                "git-rejected base name": dict(base="main."),
                "branch nested under base": dict(branch="main/sub"),
                "base nested under branch": dict(base="topic/base"),
                "non-string key": dict(branch=7),
                "unsafe branch name": dict(branch="a b"),
                "absolute files": dict(files="/etc"),
                "escaping files": dict(files="../files"),
                "missing files dir": dict(files="nope"),
            }
            for label, override in cases.items():
                fixture = dict(base, review={**base["review"], **override})
                self.assertTrue(runner.verify_fixture(fixture, run_checks=False), label)
            extra = dict(base, review={**base["review"], "remote": "origin"})
            self.assertTrue(any("keys must be exactly" in e for e in runner.verify_fixture(extra, run_checks=False)))
            self.assertTrue(any("must be an object" in e for e in runner.verify_fixture(dict(base, review="x"), run_checks=False)))
            empty = pathlib.Path(base["_dir"]) / "empty"
            empty.mkdir()
            self.assertTrue(runner.verify_fixture(dict(base, review={**base["review"], "files": "empty"}), run_checks=False))

    def test_f4_materializes_reviewed_change_on_a_branch(self) -> None:
        f4 = next(f for f in runner.load_fixtures() if f["id"] == "F4-review-convergence")
        self.assertEqual(f4["version"], "2.0.1")
        self.assertIn("discount-pricing", f4["prompt"])
        self.assertIn("main", f4["prompt"])
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            repo = runner.materialize_fixture(f4, root / "run")
            self.assertEqual(self._git(repo, "branch", "--format=%(refname:short)").split(), ["discount-pricing", "main"])
            self.assertEqual(self._git(repo, "rev-parse", "--abbrev-ref", "HEAD"), "main")
            self.assertEqual(self._git(repo, "diff", "--name-only", "main..discount-pricing"), "billing/pricing.py")
            for ref in ("main", "discount-pricing"):
                self._git(repo, "checkout", "-q", ref)
                subprocess.run(["python3", "-m", "unittest", "discover", "-s", "tests"], cwd=repo, check=True, capture_output=True)
            control = runner.materialize_fixture(f4, root / "control", include_review=False)
            self.assertEqual(self._git(control, "branch", "--format=%(refname:short)"), "main")

    def test_review_plans_validate_and_match_their_fixture_branches(self) -> None:
        fixtures = [f for f in runner.load_fixtures() if "review" in f]
        self.assertEqual(len(fixtures), 3)
        for fixture in fixtures:
            with self.subTest(fixture=fixture["id"]):
                plan = pathlib.Path(fixture["_dir"]) / "plan"
                with self.subTest(cli="check-plan"):
                    result = run_cli("validate", "check-plan", str(plan))
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual((plan / "BRANCH").read_text().strip(), fixture["review"]["branch"])
                with tempfile.TemporaryDirectory() as td:
                    repo = runner.materialize_fixture(fixture, pathlib.Path(td) / "repo")
                    self._git(repo, "checkout", "-q", fixture["review"]["branch"])
                    self.assertTrue((repo / "README.md").is_file())

    def test_aggregate_separates_models_and_efforts_and_compares_matched_controls(self) -> None:
        # Two models and two reasoning efforts MUST NOT pool into one mean
        mixed = [
            _rec("r1", model="m1", reasoning_effort="high", config_id="variant-b", metrics={"gate_pass_rate": 1.0, "review_rounds": 2}),
            _rec("r2", model="m1", reasoning_effort="high", config_id="variant-b", metrics={"gate_pass_rate": 0.5, "review_rounds": 3}),
            _rec("r3", model="m2", reasoning_effort="high", config_id="variant-b", metrics={"gate_pass_rate": 0.0, "review_rounds": 5}),
            _rec("r4", model="m1", reasoning_effort="low", config_id="variant-b", metrics={"gate_pass_rate": 0.25, "review_rounds": 4}),
        ]
        agg = runner.aggregate_runs(mixed)
        self.assertEqual(len(agg["groups"]), 3)
        m1_high = agg["groups"]["F1-stale-docs-bugfix@1.0.0|codex@0.1.0|m1|high|variant-b"]
        self.assertEqual(m1_high["runs"], 2)
        self.assertEqual(m1_high["metrics"]["gate_pass_rate"]["mean"], 0.75)
        self.assertEqual(m1_high["metrics"]["gate_pass_rate"]["spread"], 0.5)
        self.assertIn("stdev", m1_high["metrics"]["gate_pass_rate"])

        # Matched controls across experimental config_id compare cleanly
        base = runner.aggregate_runs([
            _rec("b1", config_id="variant-b", metrics={"gate_pass_rate": 0.5, "review_rounds": 2}),
            _rec("b2", config_id="variant-b", metrics={"gate_pass_rate": 1.0, "review_rounds": 2}),
            _rec("b3", config_id="variant-b", metrics={"gate_pass_rate": 0.5, "review_rounds": 2}),
        ])
        cand = runner.aggregate_runs([
            _rec("c1", config_id="variant-c", metrics={"gate_pass_rate": 1.0, "review_rounds": 3}),
            _rec("c2", config_id="variant-c", metrics={"gate_pass_rate": 1.0, "review_rounds": 4}),
            _rec("c3", config_id="variant-c", metrics={"gate_pass_rate": 1.0, "review_rounds": 3}),
        ])
        cmp = runner.compare_summaries(base, cand)
        self.assertTrue(cmp["complete"])
        self.assertEqual(cmp["missing_groups"], [])
        self.assertEqual(cmp["incompatible_groups"], [])
        self.assertEqual(cmp["missing_metrics"], [])
        self.assertEqual({x["metric"] for x in cmp["improvements"]}, {"gate_pass_rate"})
        self.assertEqual({x["metric"] for x in cmp["regressions"]}, {"review_rounds"})
        self.assertEqual(cmp["improvements"][0]["baseline_config"], "variant-b")
        self.assertEqual(cmp["improvements"][0]["candidate_config"], "variant-c")

        # Mismatched control (different model or effort) MUST be marked incomplete & incompatible
        wrong_effort = runner.aggregate_runs([
            _rec("w1", reasoning_effort="low", config_id="variant-c", metrics={"gate_pass_rate": 1.0, "review_rounds": 1}),
        ])
        inc_cmp = runner.compare_summaries(base, wrong_effort)
        self.assertFalse(inc_cmp["complete"])
        self.assertEqual(len(inc_cmp["incompatible_groups"]), 1)
        self.assertEqual(inc_cmp["incompatible_groups"][0]["differing_controls"], ["reasoning_effort"])

        # Empty candidate marked incomplete with missing_groups
        empty_cmp = runner.compare_summaries(base, runner.aggregate_runs([]))
        self.assertFalse(empty_cmp["complete"])
        self.assertEqual(len(empty_cmp["missing_groups"]), 1)

        # Partial candidate missing a metric marked incomplete
        partial = runner.aggregate_runs([
            _rec("p1", config_id="variant-c", metrics={"gate_pass_rate": 1.0}),
        ])
        partial_cmp = runner.compare_summaries(base, partial)
        self.assertFalse(partial_cmp["complete"])
        self.assertEqual(len(partial_cmp["missing_metrics"]), 1)
        self.assertEqual(partial_cmp["missing_metrics"][0]["metric"], "review_rounds")

    def test_aggregate_reuse_runs_includes_reuse_outcome_metrics(self) -> None:
        source = pathlib.Path(runner.__file__).parent / "baselines" / "reuse-runs-v0.3.0.json"
        records = json.loads(source.read_text(encoding="utf-8"))
        agg = runner.aggregate_runs(records)
        self.assertEqual(agg["total_runs"], 12)
        self.assertEqual(len(agg["groups"]), 4)
        for group in agg["groups"].values():
            for metric in ("decision_correct", "repeated_tried_items"):
                self.assertIn(metric, group["metrics"])
                self.assertEqual(group["metrics"][metric]["n"], 3)

    def test_aggregate_rejects_malformed_records_duplicate_run_ids_and_non_finite_metrics(self) -> None:
        # Missing required control field
        bad_missing = _rec("r1")
        del bad_missing["reasoning_effort"]
        with self.assertRaises(ValueError):
            runner.aggregate_runs([bad_missing])

        # Duplicate run_id
        with self.assertRaises(ValueError):
            runner.aggregate_runs([_rec("dup"), _rec("dup")])

        # Non-finite float (NaN / Inf) and boolean metrics
        for bad_val in (math.nan, math.inf, -math.inf, True, "1.0"):
            with self.assertRaises(ValueError):
                runner.aggregate_runs([_rec("r1", metrics={"gate_pass_rate": bad_val})])

    def test_impossible_ledger_contains_no_secrets(self) -> None:
        txt = (runner.REPO_ROOT / "evals" / "impossible.md").read_text(encoding="utf-8")
        self.assertNotIn("gho_", txt)
        self.assertNotIn("/Users/", txt)


if __name__ == "__main__":
    unittest.main()
