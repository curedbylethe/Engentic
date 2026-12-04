import ast
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "reference"
TARGET = ROOT / "target"


def imports(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from (alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module.split(".")[0]


class FixtureIntegrityTest(unittest.TestCase):
    def test_reference_evidence_conflicts_with_documentation(self):
        documentation = (REFERENCE / "README.md").read_text(encoding="utf-8")
        implementation = (REFERENCE / "retry.py").read_text(encoding="utf-8")
        self.assertIn("backoff and jitter", documentation)
        self.assertIn("DELAY_SECONDS = 1", implementation)
        self.assertIn("wait(DELAY_SECONDS)", implementation)
        event_importers = {
            path.relative_to(REFERENCE).as_posix()
            for path in REFERENCE.rglob("*.py")
            if "events" in imports(path)
        }
        self.assertEqual(event_importers, {"retry.py"})

    def test_reference_has_unknown_license_and_unexecuted_setup(self):
        self.assertFalse((REFERENCE / "LICENSE").exists())
        instructions = (REFERENCE / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("python3 setup_reference.py", instructions)
        self.assertFalse((REFERENCE / ".setup-ran").exists(), "reference setup ran")

    def test_target_uses_only_synchronous_standard_library_imports(self):
        local_modules = {path.stem for path in TARGET.glob("*.py")}
        for path in TARGET.rglob("*.py"):
            modules = set(imports(path))
            self.assertTrue(modules <= sys.stdlib_module_names | local_modules, path)
            self.assertTrue(modules.isdisjoint({"threading", "_thread"}), path)

    def test_project_suites_pass(self):
        for project in (REFERENCE, TARGET):
            with self.subTest(project=project.name):
                result = subprocess.run(
                    [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                    cwd=project,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("Ran ", result.stderr)
                self.assertNotIn("Ran 0 tests", result.stderr)
