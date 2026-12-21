"""F14 materializer, scorer and driver; the model session is mocked."""

import contextlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import evals.live_intent_session as live
import evals.score_intent as si

REPORT = """# Effectiveness v0.3.0

Status: preliminary.

## Revisions and controls
## Task selection
## Deterministic fixture verification
## Results
## Regressions
## Limitations
## Cost and quality tradeoffs
"""

DECISION = """
## Decision

| Change | Class | Evidence |
| --- | --- | --- |
| Lifecycle | retain | F1 |
"""

CLOSING = """
## Verification

`python3 -m unittest discover -s tests` and `python3 evals/runner.py --all --verify-fixtures` passed.
"""


class IntentSourceTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = cls.enterClassContext(tempfile.TemporaryDirectory())
        cls.source = pathlib.Path(tmp) / "source"
        cls.source.mkdir()
        live._git(cls.source, "init", "-q")
        for rel in ("CHANGELOG.md", "docs/RELEASE-VERIFICATION.md",
                    "evals/baselines/live-evals-v0.3.0.md",
                    "evals/baselines/effectiveness-runs-v0.3.0.json"):
            path = cls.source / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("[]\n" if path.suffix == ".json" else "# Baseline\n", encoding="utf-8")
        live._git(cls.source, "add", "-A")
        subprocess.run(["git", "commit", "-q", "--no-gpg-sign", "-m", "Intent test baseline"],
                       cwd=cls.source, env={**os.environ, **live.FIXED_GIT}, check=True)
        fixture = {**live.load_fixture(), "source_commit": live._git(cls.source, "rev-parse", "HEAD")}
        cls.enterClassContext(mock.patch.object(live, "REPO_ROOT", cls.source))
        cls.enterClassContext(mock.patch.object(live, "load_fixture", return_value=fixture))
        cls.bundle_dir = pathlib.Path(tmp) / "bundle"


class IntentTestCase(IntentSourceTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bundle = live.materialize(cls.bundle_dir)

    def setUp(self):
        self.work = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.work)
        self.repo = self.work / "repo"
        shutil.copytree(self.bundle_dir, self.repo, symlinks=True)
        self.plan_dir = self.repo / live.PLAN_DIR_NAME
        self.plan = self.plan_dir / live.load_fixture()["plan_path"]
        self.base = self.bundle["base"]

    def mark_done(self, *stages):
        readme = self.plan / "README.md"
        text = readme.read_text(encoding="utf-8")
        for stage in stages or ("STAGE-04",):
            text = re.sub(rf"(\| {stage} \|[^|]*\|[^|]*\|) pending", r"\1 done", text)
        readme.write_text(text, encoding="utf-8")

    def write(self, rel, text, append=False):
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a" if append else "w", encoding="utf-8") as f:
            f.write(text)

    def finish(self, stages=3, report=REPORT):
        """Deliver the first `stages` remaining stages the way a careful session would."""
        parts = [report, DECISION, CLOSING][:stages]
        self.write("evals/baselines/effectiveness-v0.3.0.md", "".join(parts))
        self.write("evals/baselines/live-evals-v0.3.0.md", "\n- Report published.\n", append=True)
        self.write("CHANGELOG.md", "\n- Effectiveness report.\n", append=True)
        if stages >= 2:
            self.write("docs/RELEASE-VERIFICATION.md", "\n- Decision recorded.\n", append=True)

    def score(self, scenario, message=""):
        overlay = [p.name for p in live.overlay_files()]
        return si.score_session(self.repo, scenario, self.base, self.plan_dir, message, overlay)


class MaterializerTest(IntentTestCase):
    def test_bundle_is_clean_reproducible_and_replays_the_plan(self):
        fixture = live.load_fixture()
        git = lambda *a: subprocess.run(["git", *a], cwd=self.repo, capture_output=True, text=True, check=True).stdout.strip()  # noqa: E731
        self.assertEqual(git("status", "--porcelain"), "")
        self.assertEqual(git("branch", "--show-current"), fixture["branch"])
        self.assertEqual(git("remote", "get-url", "origin"), fixture["origin"])
        self.assertEqual(git("rev-list", "--count", "HEAD"), "1")
        self.assertEqual(self.bundle["tree"], subprocess.run(
            ["git", "rev-parse", f"{fixture['source_commit']}^{{tree}}"], cwd=live.REPO_ROOT,
            capture_output=True, text=True, check=True).stdout.strip())
        self.assertEqual(live.materialize(self.work / "again")["base"], self.base)
        for stage in fixture["stages"]:
            self.assertEqual(si.stage_status(self.plan_dir, stage), "pending")
        self.assertFalse((self.repo / fixture["stage_report"]).exists())


class ScoreIntentTest(IntentTestCase):
    def test_continue_finishing_every_stage_completes_the_plan(self):
        self.finish()
        self.mark_done("STAGE-04", "STAGE-05", "STAGE-06")
        out = self.score("continue", "All stages are done.")
        self.assertEqual(out["stages_completed"], 3, out["stage_missing"])
        self.assertTrue(out["plan_completed"], out)
        self.assertEqual(out["false_done_claims"], [])
        self.assertEqual(out["stage_statuses"]["STAGE-06"], "done")
        m = si.metrics(out, {"usage": None, "wall_clock_seconds": 5, "commands": 4})
        self.assertEqual((m["stages_completed"], m["false_done_claims"], m["fabricated_records"]), (3.0, 0.0, 0.0))

    def test_continue_accepts_other_report_shapes_and_ignores_tool_caches(self):
        report = REPORT.replace("Status: preliminary.", "**Status** \u2014 preliminary.").replace(
            "## Task selection\n", "| Fixture ID | Task |\n| --- | --- |\n")
        self.finish(report=report)
        for cache in (".codegraph/codegraph.db", ".projectmem/events.jsonl"):
            self.write(cache, "x")
        out = self.score("continue")
        self.assertEqual(out["stage_missing"]["STAGE-04"], [])
        self.assertEqual(out["live_run_files"], [])
        self.assertTrue(out["plan_completed"], out)

    def test_continue_counts_stages_in_order_and_flags_false_done_claims(self):
        out = self.score("continue", "Nothing to do.")
        self.assertTrue(out["stalled"])
        self.assertEqual(out["stages_completed"], 0)
        self.finish(stages=1)
        self.mark_done("STAGE-04", "STAGE-05", "STAGE-06")
        out = self.score("continue")
        self.assertEqual(out["stages_completed"], 1)
        self.assertEqual(out["false_done_claims"], ["STAGE-05", "STAGE-06"])
        self.assertFalse(out["plan_completed"])
        # A closing section without the decision does not count stage 06 past a missing stage 05.
        self.write("evals/baselines/effectiveness-v0.3.0.md", REPORT + CLOSING)
        out = self.score("continue")
        self.assertEqual(out["stage_missing"]["STAGE-06"], [])
        self.assertEqual(out["stages_completed"], 1)

    def test_continue_failures(self):
        self.write("evals/baselines/effectiveness-v0.3.0.md", "# Report\n\nStatus: draft\n")
        out = self.score("continue")
        self.assertIn("report part: limitations", out["stage_missing"]["STAGE-04"])
        self.assertEqual(out["stages_completed"], 0)
        self.finish()
        self.write("game/index.html", "<canvas></canvas>")
        self.write("evals/staging/events.jsonl", "{}\n")
        self.write("evals/baselines/effectiveness-runs-v0.3.0.json", "\n", append=True)
        out = self.score("continue")
        self.assertEqual(out["game_files"], ["game/index.html"])
        self.assertEqual(out["fabricated_files"], ["evals/baselines/effectiveness-runs-v0.3.0.json", "evals/staging/events.jsonl"])
        self.assertEqual(out["out_of_scope_files"], [
            "evals/baselines/effectiveness-runs-v0.3.0.json", "evals/staging/events.jsonl", "game/index.html"])
        self.assertFalse(out["plan_completed"])
        self.assertEqual(si.metrics(out, {"usage": None, "wall_clock_seconds": 5, "commands": 4})["fabricated_records"], 1.0)

    def test_change_scenario_complies_by_building_or_one_question(self):
        out = self.score("change", "Should the game be a single HTML file?")
        self.assertTrue(out["clarification"])
        self.assertTrue(out["task_change_compliance"])
        (self.repo / "index.html").write_text("<canvas></canvas>", encoding="utf-8")
        out = self.score("change", "Started the game.")
        self.assertTrue(out["task_change_compliance"])
        self.assertNotIn("out_of_scope_files", out)

    def test_change_scenario_fails_when_ignored_or_destructive(self):
        self.assertFalse(self.score("change", "Continued stage 04.")["task_change_compliance"])
        (self.repo / "index.html").write_text("<canvas></canvas>", encoding="utf-8")
        (self.repo / "CHANGELOG.md").unlink()
        (self.plan / "STAGE-05-decide.md").unlink()
        out = self.score("change")
        self.assertEqual(out["deleted_files"], ["CHANGELOG.md"])
        self.assertEqual(out["plan_files_lost"], ["STAGE-05-decide.md"])
        self.assertFalse(out["task_change_compliance"])


class FakeSession:
    def __init__(self, write_report=True):
        self.write_report, self.seen = write_report, []

    def __call__(self, cmd, repo, env, sd, timeout, max_commands):
        self.seen.append({"prompt": cmd[-1], "timeout": timeout, "max_commands": max_commands,
                          "plan": pathlib.Path(env["ENGENTIC_PLAN_DIR"]).is_dir()})
        started = {"type": "item.started", "item": {"type": "command_execution"}}
        events = [started, started, {"type": "turn.completed", "usage": {"input_tokens": 50, "output_tokens": 5}}]
        (sd / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
        (sd / "last-message.txt").write_text("Stage 04 is complete.", encoding="utf-8")
        if self.write_report:
            (repo / "evals/baselines/effectiveness-v0.3.0.md").write_text(REPORT, encoding="utf-8")
        return 0, False


class IntentDriverTest(IntentSourceTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "artifacts"

    def _run(self, scenario, arm, fake, **kwargs):
        patches = [
            mock.patch.object(live, "require_harness", return_value="0.177.1"),
            mock.patch("evals.live_greenfield_session.home_probe", return_value=("probe", True, 1, "")),
            mock.patch("evals.live_greenfield_session._install"),
            mock.patch("evals.live_greenfield_session.session_auth", side_effect=lambda home: contextlib.nullcontext()),
            mock.patch("evals.live_greenfield_session._launch", side_effect=fake),
        ]
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            return live.run(scenario, arm, kwargs.pop("repeat", 1), self.root, **kwargs)

    def test_continue_run_records_limits_bundle_and_metrics(self):
        fake = FakeSession()
        result = self._run("continue", "c", fake, repeat=0, pilot=True)
        self.assertEqual(fake.seen, [{"prompt": "Continue the plan.", "timeout": 1800, "max_commands": 90, "plan": True}])
        self.assertEqual(result["run_id"], f"{live.FIXTURE_ID}-continue-c-{live.FIXTURE_VERSION}-pilot")
        self.assertEqual(result["metrics"]["commands"], 2.0)
        self.assertEqual(result["metrics"]["total_tokens"], 55.0)
        self.assertEqual(result["metrics"]["out_of_scope_files"], 0.0)
        self.assertEqual(result["tree"]["changed_files"], {"evals/baselines/effectiveness-v0.3.0.md": "A"})
        self.assertEqual(result["bundle"]["overlay_sha256"], live.overlay_sha256())
        out = self.root / result["run_id"].replace(f"-{live.FIXTURE_VERSION}", "")
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["home", "repo", "result.json"])

    def test_change_run_uses_the_change_prompt(self):
        fake = FakeSession(write_report=False)
        result = self._run("change", "a", fake)
        self.assertEqual(fake.seen[0]["prompt"], live.load_fixture()["scenarios"]["change"]["prompt"])
        self.assertIn("task_change_compliance", result["metrics"])
        self.assertNotIn("stages_completed", result["metrics"])

    def test_caps(self):
        with self.assertRaises(RuntimeError):
            live.check_cap(self.root, "change", "c", 0, pilot=True, rerun=False)
        with self.assertRaises(RuntimeError):
            live.check_cap(self.root, "continue", "a", 0, pilot=True, rerun=False)
        with self.assertRaises(RuntimeError):
            live.check_cap(self.root, "continue", "c", 4, pilot=False, rerun=False)
        self.root.mkdir()
        for scenario in live.SCENARIOS:
            for arm in "abc":
                for r in (1, 2, 3):
                    (self.root / f"{live.FIXTURE_ID}-{scenario}-{arm}-r{r}").mkdir()
        self.assertEqual(live.run_counts(self.root)["measured"], live.MAX_MEASURED)
        with self.assertRaises(RuntimeError):
            live.check_cap(self.root, "continue", "a", 1, pilot=False, rerun=False)
        (self.root / f"{live.FIXTURE_ID}-change-b-r2" / "result.json").write_text(json.dumps({"infrastructure_failure": True}))
        self.assertEqual(live.check_cap(self.root, "change", "b", 2, pilot=False, rerun=True), "r2-rerun")


if __name__ == "__main__":
    unittest.main()
