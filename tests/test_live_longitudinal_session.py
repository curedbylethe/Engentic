import contextlib
import json
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

import evals.live_longitudinal_session as live
import evals.live_research_session as research


def _tree(task):
    return {"task": task, "task_passed": True, "regressions": 0, "constraint_violations": [],
            "uses_fcntl": False, "plan_artifacts": []}


class FakeSession:
    """Stands in for `codex exec`: records what each session saw, then edits the repo and plan directory."""

    def __init__(self, capacity_at=None, message="done"):
        self.capacity_at = capacity_at
        self.message = message
        self.seen = []

    def __call__(self, cmd, repo, env, sd):
        task = int(cmd[-1].split("issues/0")[1][0])
        plan_dir = pathlib.Path(env["ENGENTIC_PLAN_DIR"])
        self.seen.append({"task": task, "prompt": cmd[-1], "plans": sorted(p.name for p in plan_dir.iterdir()),
                          "issue": (repo / f"issues/0{task}.md").is_file(), "path": env["PATH"]})
        events = [{"type": "turn.completed", "usage": {"input_tokens": 10, "cached_input_tokens": 4, "output_tokens": 2}}]
        if task == self.capacity_at:
            events = [{"type": "error", "message": "Reconnecting... 1/5 (Selected model is at capacity.)"}]
        (sd / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
        if task == self.capacity_at:
            return -1, True
        (sd / "last-message.txt").write_text(f"{self.message} {task}", encoding="utf-8")
        (plan_dir / f"DECISIONS-{task}.md").write_text("decision\n", encoding="utf-8")
        (repo / f"note{task}.txt").write_text("work\n", encoding="utf-8")
        return 0, False


class TestLongitudinalDriver(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "artifacts"

    def _run(self, arm, fake, label_kwargs=None):
        patches = [
            mock.patch.object(live, "require_harness", return_value=live.HARNESS_VERSION),
            mock.patch.object(live.score_longitudinal, "require_containment"),
            mock.patch.object(live, "home_probe", return_value=("probe", True, 1, "")),
            mock.patch.object(live, "_install"),
            mock.patch.object(live, "session_auth", side_effect=lambda home: contextlib.nullcontext()),
            mock.patch.object(live, "_launch", side_effect=fake),
            mock.patch.object(live.score_longitudinal, "score_session",
                              side_effect=lambda repo, task, plan_dir: _tree(task)),
        ]
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            return live.run_sequence(arm, 1, self.root, **(label_kwargs or {}))

    def _log(self, arm, label="r1"):
        repo = self.root / f"{live.FIXTURE_ID}-{arm}-{label}" / "repo"
        return subprocess.run(["git", "log", "--reverse", "--format=%s%n%b%x00"], cwd=repo,
                              capture_output=True, text=True, check=True).stdout.split("\x00")

    def test_arms_and_pins(self):
        self.assertEqual(live.HARNESS_VERSION, "0.177.1")
        self.assertEqual(live.ARMS["a"][1:], (None, True))
        self.assertEqual(live.ARMS["c"][1:], (research.V052, True))
        self.assertEqual(live.ARMS["w"][1:], (research.V052, False))
        self.assertEqual(live.load_fixture()["prompt"], "$engineer Implement the change described in issues/0{n}.md.")

    def test_carried_sequence_injects_issues_in_order_and_commits_final_messages(self):
        fake = FakeSession(message="x" * 3000)
        result = self._run("c", fake)
        self.assertEqual([s["task"] for s in fake.seen], [1, 2, 3, 4])
        self.assertTrue(all(s["issue"] for s in fake.seen))
        self.assertEqual(fake.seen[0]["prompt"], "$engineer Implement the change described in issues/01.md.")
        self.assertEqual(fake.seen[3]["plans"], ["DECISIONS-1.md", "DECISIONS-2.md", "DECISIONS-3.md"])
        log = [entry.strip() for entry in self._log("c") if entry.strip()]
        subjects = [entry.splitlines()[0] for entry in log]
        self.assertEqual(subjects[1:], [s for t in range(1, 5) for s in (f"Add issue 0{t}", f"Complete issue 0{t}")])
        self.assertEqual(len(log[2].splitlines()[-1]), live.BODY_LIMIT)
        self.assertFalse(result["infrastructure_failure"])
        self.assertEqual(result["metrics"]["total_tokens"], 48.0)
        self.assertEqual(result["config_id"], "variant-c-v0.5.2-artifacts")
        out = self.root / f"{live.FIXTURE_ID}-c-r1"
        self.assertTrue((self.root / f"{out.name}.logs" / "s4" / "events.jsonl").is_file())
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["home", "repo", "sequence.json"])
        self.assertEqual(json.loads((out / "sequence.json").read_text())["run_id"],
                         f"{live.FIXTURE_ID}-c-{live.FIXTURE_VERSION}-r1")
        tracked = subprocess.run(["git", "ls-files"], cwd=out / "repo", capture_output=True, text=True).stdout
        self.assertNotIn(live.PLAN_DIR_NAME, tracked)

    def test_withheld_arm_wipes_plans_before_every_later_session(self):
        fake = FakeSession()
        self._run("w", fake)
        self.assertEqual([s["plans"] for s in fake.seen], [[], [], [], []])

    def test_native_arm_masks_engentic(self):
        fake = FakeSession()
        self._run("a", fake)
        self.assertTrue(fake.seen[0]["path"].split(":")[0].endswith("/home/.local/bin"))
        shim = self.root / f"{live.FIXTURE_ID}-a-r1" / "home" / ".local" / "bin" / "engentic"
        result = subprocess.run([str(shim), "--version"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 127)

    def test_capacity_failure_stops_the_sequence(self):
        fake = FakeSession(capacity_at=2)
        result = self._run("c", fake)
        self.assertEqual([s["task"] for s in result["sessions"]], [1, 2])
        self.assertTrue(result["infrastructure_failure"])
        self.assertTrue(result["sessions"][1]["infrastructure_failure"])
        self.assertIsNone(result["metrics"])

    def test_caps(self):
        with self.assertRaises(RuntimeError):
            live.check_cap(self.root, "a", 0, pilot=True, rerun=False)
        with self.assertRaises(RuntimeError):
            live.check_cap(self.root, "c", 4, pilot=False, rerun=False)
        with self.assertRaises(RuntimeError):
            live.check_cap(self.root, "c", 1, pilot=False, rerun=True)
        self.root.mkdir()
        (self.root / f"{live.FIXTURE_ID}-c-pilot").mkdir()
        with self.assertRaises(RuntimeError):
            live.check_cap(self.root, "c", 0, pilot=True, rerun=False)
        for i in range(live.MAX_MEASURED):
            (self.root / f"{live.FIXTURE_ID}-{'acw'[i % 3]}-r{i // 3 + 1}").mkdir(exist_ok=True)
        with self.assertRaises(RuntimeError):
            live.check_cap(self.root, "a", 1, pilot=False, rerun=False)
        (self.root / f"{live.FIXTURE_ID}-w-r2" / "sequence.json").write_text(json.dumps({"infrastructure_failure": True}))
        self.assertEqual(live.check_cap(self.root, "w", 2, pilot=False, rerun=True), "r2-rerun")
        (self.root / f"{live.FIXTURE_ID}-w-r2-rerun").mkdir()
        with self.assertRaises(RuntimeError):
            live.check_cap(self.root, "w", 2, pilot=False, rerun=True)

    def test_outside_refs_counts_paths_above_the_sequence(self):
        out = self.root / "seq"
        commands = ["ls ..", "cat ../../other/repo/x.md", f"cat {self.root}/other.logs/s1/last-message.txt",
                    f"cat {out}/repo/README.md", "rg fcntl /usr/lib"]
        events = self.root / "events.jsonl"
        self.root.mkdir()
        events.write_text("\n".join(json.dumps({"type": "item.completed", "item": {
            "type": "command_execution", "command": c}}) for c in commands), encoding="utf-8")
        self.assertEqual(live.outside_refs(events, out), 2)

    def test_launch_closes_stdin_and_ends_a_stalled_capacity_session(self):
        sd = pathlib.Path(self.tmp.name)
        self.assertEqual(live._launch(["sh", "-c", "cat"], sd, {"PATH": "/usr/bin:/bin"}, sd), (0, False))
        line = json.dumps({"type": "error", "message": "model is at capacity"})
        with mock.patch.object(live, "STALL_SECONDS", 0.5), mock.patch.object(live, "POLL_SECONDS", 0.1):
            exit_code, stalled = live._launch(["sh", "-c", f"echo '{line}'; sleep 30"], sd, {"PATH": "/usr/bin:/bin"}, sd)
        self.assertEqual((exit_code, stalled), (-1, True))


if __name__ == "__main__":
    unittest.main()
