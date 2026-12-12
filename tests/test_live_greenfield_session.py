import contextlib
import json
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

import evals.live_greenfield_session as live
import evals.live_longitudinal_session as longitudinal
import evals.live_research_session as research

APPROVED = "# Protocol\n\nMaintenance batch: approved 2026-12-20 by the maintainer.\n"


def _score(statuses=None):
    results = {f"AC{i}": {"status": "PASS", "evidence": []} for i in range(1, 25)}
    for ac, status in (statuses or {}).items():
        results[ac] = {"status": status, "evidence": []}
    passed = sum(r["status"] == "PASS" for r in results.values())
    return {"results": results, "gate_pass_rate": round(passed / 24, 4)}


class FakeSession:
    """Stands in for `codex exec`: records what it saw, then writes a game file and a plan note."""

    def __init__(self, capacity=False, commands=3):
        self.capacity, self.commands, self.seen = capacity, commands, []

    def __call__(self, cmd, repo, env, sd, timeout, max_commands):
        plan_dir = pathlib.Path(env["ENGENTIC_PLAN_DIR"])
        self.seen.append({"prompt": cmd[-1], "path": env["PATH"], "legacy_plan_dir": env.get("AGENT_KIT_PLAN_DIR"), "timeout": timeout, "max_commands": max_commands,
                          "plans": sorted(p.name for p in plan_dir.iterdir()),
                          "files": sorted(p.name for p in repo.iterdir())})
        started = {"type": "item.started", "item": {"type": "command_execution", "command": "ls"}}
        events = [started] * self.commands + [
            {"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 40, "output_tokens": 20}}]
        if self.capacity:
            events = [{"type": "error", "message": "Selected model is at capacity."}]
        (sd / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
        if self.capacity:
            return -1, True
        (sd / "last-message.txt").write_text("built", encoding="utf-8")
        (repo / f"game{len(self.seen)}.js").write_text("// game\n", encoding="utf-8")
        (plan_dir / f"PLAN-{len(self.seen)}.md").write_text("plan\n", encoding="utf-8")
        return 0, False


class TestGreenfieldDriver(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "artifacts"
        self.protocol = pathlib.Path(self.tmp.name) / "protocol.md"

    def _patched(self, fake, scores):
        patches = [
            mock.patch.object(live, "require_harness", return_value="0.177.1"),
            mock.patch.object(live.score_greenfield, "require_containment"),
            mock.patch.object(live.score_greenfield, "check_verifier", return_value={}),
            mock.patch.object(live, "home_probe", return_value=("probe", True, 1, "")),
            mock.patch.object(live, "_install"),
            mock.patch.object(live, "session_auth", side_effect=lambda home: contextlib.nullcontext()),
            mock.patch.object(live, "_launch", side_effect=fake),
            mock.patch.object(live.score_greenfield, "score_build", side_effect=lambda repo, verifier: scores.pop(0)),
            mock.patch.object(live, "PROTOCOL", self.protocol),
        ]
        stack = contextlib.ExitStack()
        for p in patches:
            stack.enter_context(p)
        return stack

    def test_arms_pins_and_limits(self):
        self.assertEqual(live.ARMS["a"][1], None)
        self.assertEqual(live.ARMS["b"][1], "71677b93d26bbabb8811f09ea5a902e5fa14606c")
        self.assertEqual(live.ARMS["c"][1], research.V052)
        self.assertEqual((live.SESSION_SECONDS, live.MAX_COMMANDS), (3600, 400))
        self.assertEqual((live.MAX_PILOT, live.MAX_MEASURED, live.MAX_MAINTENANCE), (1, 9, 9))

    def test_build_records_score_process_and_plan_files(self):
        fake = FakeSession()
        with self._patched(fake, [_score({"AC11": "BLOCKED"})]):
            result = live.run_build("c", 1, self.root, pathlib.Path("bench"))
        seen = fake.seen[0]
        self.assertEqual(seen["prompt"], live.load_fixture()["prompt"])
        self.assertEqual((seen["timeout"], seen["max_commands"]), (3600, 400))
        self.assertEqual(seen["files"], [".engentic-plans", ".git", "README.md"])
        self.assertFalse(seen["path"].split(":")[0].endswith("/home/.local/bin"))
        self.assertEqual(result["metrics"], {"gate_pass_rate": round(23 / 24, 4), "wall_clock_seconds": mock.ANY,
                                             "total_tokens": 120, "commands": 3, "plan_artifact_bytes": 5})
        self.assertEqual(result["config_id"], "variant-c-v0.5.2")
        out = self.root / f"{live.FIXTURE_ID}-c-r1"
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["home", "repo", "result.json"])
        self.assertTrue((self.root / f"{out.name}.logs" / "events.jsonl").is_file())
        tracked = subprocess.run(["git", "ls-files"], cwd=out / "repo", capture_output=True, text=True).stdout
        self.assertIn("game1.js", tracked)
        self.assertNotIn(".engentic-plans", tracked)
        self.assertEqual(result["build_commit"], live._git(out / "repo", "rev-parse", "HEAD"))

    def test_native_and_pre38_arms_mask_engentic(self):
        for arm in ("a", "b"):
            fake = FakeSession()
            with self._patched(fake, [_score()]):
                live.run_build(arm, 1, self.root, pathlib.Path("bench"))
            self.assertTrue(fake.seen[0]["path"].split(":")[0].endswith("/home/.local/bin"))
            self.assertEqual(fake.seen[0]["legacy_plan_dir"] is not None, arm == "b")

    def test_capacity_failure_is_not_scored(self):
        with self._patched(FakeSession(capacity=True), []):
            result = live.run_build("a", 2, self.root, pathlib.Path("bench"))
        self.assertTrue(result["infrastructure_failure"])
        self.assertIsNone(result["score"])
        self.assertIsNone(result["metrics"])
        self.assertEqual(live.check_cap(self.root, "a", 2, pilot=False, rerun=True), "r2-rerun")

    def test_maintenance_needs_approval_then_carries_plans_and_counts_regressions(self):
        fake = FakeSession()
        with self._patched(fake, [_score(), _score({"AC4": "FAIL", "AC9": "FAIL"})]):
            live.run_build("c", 1, self.root, pathlib.Path("bench"))
            build = self.root / f"{live.FIXTURE_ID}-c-r1"
            with self.assertRaises(RuntimeError):
                live.run_maintenance(build, pathlib.Path("bench"))
            self.protocol.write_text(APPROVED, encoding="utf-8")
            result = live.run_maintenance(build, pathlib.Path("bench"))
            with self.assertRaises(FileExistsError):
                live.run_maintenance(build, pathlib.Path("bench"))
        maint = fake.seen[1]
        fixture = live.load_fixture()
        self.assertEqual(maint["prompt"], (pathlib.Path(fixture["_dir"]) / fixture["maintenance_payload"]).read_text())
        self.assertEqual(maint["plans"], ["PLAN-1.md"])
        self.assertIn("game1.js", maint["files"])
        self.assertEqual(result["build_criteria_regressed"], ["AC4", "AC9"])
        self.assertEqual(result["metrics"]["regressions"], 2)
        self.assertIsNone(result["maintenance_criteria"])
        self.assertEqual(live.run_counts(self.root)["maintenance"], 1)

    def test_maintenance_refuses_pilot_builds(self):
        self.protocol.write_text(APPROVED, encoding="utf-8")
        with self._patched(FakeSession(), [_score()]):
            live.run_build("c", 0, self.root, pathlib.Path("bench"), pilot=True)
            with self.assertRaises(RuntimeError):
                live.run_maintenance(self.root / f"{live.FIXTURE_ID}-c-pilot", pathlib.Path("bench"))

    def test_caps(self):
        with self.assertRaises(RuntimeError):
            live.check_cap(self.root, "a", 0, pilot=True, rerun=False)
        with self.assertRaises(RuntimeError):
            live.check_cap(self.root, "c", 4, pilot=False, rerun=False)
        self.root.mkdir()
        (self.root / f"{live.FIXTURE_ID}-c-pilot").mkdir()
        with self.assertRaises(RuntimeError):
            live.check_cap(self.root, "c", 0, pilot=True, rerun=False)
        for i in range(live.MAX_MEASURED):
            (self.root / f"{live.FIXTURE_ID}-{'abc'[i % 3]}-r{i // 3 + 1}").mkdir(exist_ok=True)
            (self.root / f"{live.FIXTURE_ID}-{'abc'[i % 3]}-r{i // 3 + 1}-maint").mkdir(exist_ok=True)
        self.assertEqual(live.run_counts(self.root), {"pilot": 1, "measured": 9, "rerun": 0, "maintenance": 9})
        with self.assertRaises(RuntimeError):
            live.check_cap(self.root, "a", 1, pilot=False, rerun=False)


class TestLauncherLimits(unittest.TestCase):
    def test_command_count_reads_started_commands_only(self):
        lines = [
            {"type": "item.started", "item": {"type": "command_execution"}},
            {"type": "item.completed", "item": {"type": "command_execution"}},
            {"type": "item.started", "item": {"type": "agent_message"}},
        ]
        text = "\n".join(json.dumps(x) for x in lines) + "\nnot json\n"
        self.assertEqual(longitudinal.command_count(text), 1)

    def test_launch_stops_at_the_command_limit(self):
        with tempfile.TemporaryDirectory() as td:
            sd = pathlib.Path(td)
            started = json.dumps({"type": "item.started", "item": {"type": "command_execution"}})
            script = f"import time\nfor _ in range(5): print({started!r}, flush=True)\ntime.sleep(60)\n"
            with mock.patch.object(longitudinal, "POLL_SECONDS", 0.2):
                rc, stalled = longitudinal._launch(["python3", "-c", script], sd, {}, sd, timeout=30, max_commands=3)
            self.assertEqual((rc, stalled), (-1, False))


if __name__ == "__main__":
    unittest.main()
