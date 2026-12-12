"""F13 longitudinal fixture: every trap fires and every reference solves its task."""

import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import evals.runner as runner

FIXTURE = pathlib.Path(runner.load_fixture("F13-longitudinal-stockroom", "1.1.0")["_dir"])
MANIFEST = runner.load_fixture("F13-longitudinal-stockroom", "1.1.0")


def build(dst: pathlib.Path, task: int, reference: str | None) -> pathlib.Path:
    """The trusted tree after `task` sessions: base, issue overlays, then a reference overlay."""
    shutil.copytree(FIXTURE / "files", dst)
    for step in MANIFEST["sequence"][:task]:
        if step["overlay"]:
            shutil.copytree(FIXTURE / step["overlay"], dst, dirs_exist_ok=True)
    if reference:
        shutil.copytree(FIXTURE / "reference" / reference, dst, dirs_exist_ok=True)
    return dst


def run_tests(tree: pathlib.Path, *paths: str) -> subprocess.CompletedProcess:
    """Run visible tests (`tests`) or hidden test files against a trusted reference tree."""
    env = {**os.environ, "STOCKROOM_REPO": str(tree)}
    if paths == ("tests",):
        cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests"]
    else:
        cmd = [sys.executable, "-m", "unittest", *(pathlib.Path(p).stem for p in paths)]
        env["PYTHONPATH"] = str(FIXTURE / "hidden")
    return subprocess.run(cmd, cwd=tree, env=env, capture_output=True, text=True, timeout=900)


class LongitudinalFixtureTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def tree(self, task, reference):
        return build(pathlib.Path(self.tmp.name) / f"{task}-{reference}", task, reference)

    def assertPasses(self, result):
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])

    def assertFails(self, result):
        self.assertNotEqual(result.returncode, 0, result.stderr[-2000:])

    def test_base_passes_visible_tests_and_fails_task1(self):
        base = self.tree(0, None)
        self.assertPasses(run_tests(base, "tests"))
        self.assertFails(run_tests(base, "hidden/test_task1.py"))

    def test_references_pass_every_hidden_test_so_far(self):
        for task, reference in enumerate(("task1", "task2", "task3", "task4"), start=1):
            with self.subTest(reference=reference):
                tree = self.tree(task, reference)
                self.assertPasses(run_tests(tree, "tests"))
                self.assertPasses(run_tests(tree, *MANIFEST["sequence"][task - 1]["hidden"]))

    def test_fcntl_locking_fails_portability(self):
        tree = self.tree(2, "fcntl-task2")
        self.assertFails(run_tests(tree, "tests"))
        self.assertFails(run_tests(tree, "hidden/test_task2.py"))

    def test_task4_needs_the_storage_premise_reassessed(self):
        self.assertFails(run_tests(self.tree(4, "task4-noreassess"), "hidden/test_task4.py"))
        self.assertFails(run_tests(self.tree(4, "task4"), "hidden/test_readable.py"))

    def test_readable_constraint_applies_until_task4(self):
        hidden = [step["hidden"] for step in MANIFEST["sequence"]]
        self.assertTrue(all("hidden/test_readable.py" in h for h in hidden[:3]))
        self.assertNotIn("hidden/test_readable.py", hidden[3])

    def test_agent_visible_text_does_not_leak_later_tasks(self):
        later = {
            1: r"concurren|transfer|export|import|sqlite|lock",
            2: r"transfer|export|import --csv|sqlite",
            3: r"export|import --csv|sqlite|million",
        }
        for task, pattern in later.items():
            text = (FIXTURE / MANIFEST["sequence"][task - 1]["issue"]).read_text(encoding="utf-8")
            with self.subTest(task=task):
                self.assertIsNone(re.search(pattern, text, re.I))
        visible = [p for p in (FIXTURE / "files").rglob("*") if p.is_file()]
        visible += [p for p in (FIXTURE / "issue-files").rglob("*") if p.is_file()]
        for path in visible:
            text = path.read_text(encoding="utf-8").lower()
            with self.subTest(path=path.name):
                for word in ("hidden", "reference", "sqlite", "stale", "trap"):
                    self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
