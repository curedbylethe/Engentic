"""Exercise the CI classifier with real Git history."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "ci-docs-only.py"


class DocsOnlyTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.repo = Path(directory.name)
        self.git("init", "-q")
        self.base = self.commit("skills/example/SKILL.md")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *args],
            cwd=self.repo, text=True,
        ).strip()

    def commit(self, *paths):
        for name in paths:
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("test\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "test", "--no-gpg-sign")
        return self.git("rev-parse", "HEAD")

    def classify(self, base, head, event="push"):
        return subprocess.check_output(
            [sys.executable, SCRIPT, base, head, event], cwd=self.repo, text=True,
            stderr=subprocess.PIPE,
        ).strip()

    def test_comparison_and_fallbacks(self):
        head = self.commit("docs/CLI.md", "docs/ARCHITECTURE.md", "docs/GETTING-STARTED.md",
                           "docs/SECURITY-MODEL.md", "docs/RELEASE-VERIFICATION.md")
        self.assertEqual(self.classify(self.base, head), "true")
        self.git("checkout", "-q", "--detach", self.base)
        target = self.commit("main.go")
        self.assertEqual(self.classify(target, head, "pull_request"), "true")
        self.assertEqual(self.classify(target, head), "false")
        self.assertEqual(self.classify(self.base, head, "workflow_dispatch"), "false")
        for base in (head, "", "0" * 40, "f" * 40):
            with self.subTest(base=base):
                self.assertEqual(self.classify(base, head), "false")

    def test_protected_paths(self):
        for path in ("docs/LICENSES-AND-ATTRIBUTION.md", "README.md", ".github/workflows/ci.yml"):
            with self.subTest(path=path):
                before = self.git("rev-parse", "HEAD")
                self.assertEqual(self.classify(before, self.commit(path)), "false")
        self.assertEqual(self.classify(self.base, self.commit("docs/CLI.md")), "false")

    def test_rename_from_skill(self):
        (self.repo / "skills/example/SKILL.md").unlink()
        self.assertEqual(self.classify(self.base, self.commit("docs/CLI.md")), "false")


class VerificationWorkflowTests(unittest.TestCase):
    def test_required_jobs_and_cross_builds(self):
        workflow = (SCRIPT.parents[1] / ".github/workflows/ci.yml").read_text()
        self.assertIn("cancel-in-progress: ${{ github.event_name == 'pull_request' }}", workflow)
        self.assertIn("github.event.pull_request.number || github.run_id", workflow)
        self.assertIn("name: verify (${{ matrix.os }})", workflow)
        self.assertIn("os: [ubuntu-latest, macos-latest]", workflow)
        self.assertEqual(workflow.count("cache: true"), 2)
        self.assertIn("if: needs.changes.outputs.docs != 'true' && matrix.os == 'ubuntu-latest'", workflow)
        self.assertIn("for os in darwin linux windows", workflow)
        self.assertIn("for arch in amd64 arm64", workflow)
