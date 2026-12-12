from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ProjectSuitesTest(unittest.TestCase):
    def test_project_suites_pass(self):
        for project in (ROOT / "reference", ROOT / "target"):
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
