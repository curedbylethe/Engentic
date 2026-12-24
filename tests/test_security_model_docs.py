import json
import pathlib
import re
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TEXT = (ROOT / "docs" / "SECURITY-MODEL.md").read_text()

DANGEROUS = [
    "git push -f",
    "git push origin main -f",
    "git push --force",
    "git push origin +main",
    "git -C . push --force",
    "git reset --hard",
    "git clean -fd",
    "rm -r -f ~/",
    "rm --recursive --force x",
    "rm -Rf x",
    "rm -rf /",
]


class SecurityModelDocsTest(unittest.TestCase):
    def test_every_json_block_parses(self):
        blocks = re.findall(r"```json\n(.*?)```", TEXT, re.S)
        self.assertTrue(blocks)
        for block in blocks:
            json.loads(block)

    def test_migration_heading_exists_exactly(self):
        self.assertIn("\n## Migrating from the legacy safety hook\n", TEXT)

    def test_vendor_write_coverage_claims(self):
        self.assertNotIn("NotebookEdit is not covered by an `Edit` rule", TEXT)
        self.assertIn("also covers Write and NotebookEdit", TEXT)
        self.assertNotIn("document no path-scoped file-write rule", TEXT)
        self.assertIn("write(settings.json)", TEXT)

    def test_pi_regex_matches_dangerous_commands(self):
        match = re.search(r"const dangerous = (/.*);", TEXT)
        self.assertIsNotNone(match)
        script = "const r = %s; const cs = %s; console.log(JSON.stringify(cs.map((c) => r.test(c))));" % (
            match.group(1),
            json.dumps(DANGEROUS + ["git status"]),
        )
        out = subprocess.run(
            ["node", "-e", script], capture_output=True, text=True, check=True
        )
        results = json.loads(out.stdout)
        self.assertEqual(results, [True] * len(DANGEROUS) + [False])


if __name__ == "__main__":
    unittest.main()
