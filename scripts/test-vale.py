"""Exercise the advisory workflow when the pinned Vale binary is available."""

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


BASELINE = Path(__file__).resolve().parents[1] / "contracts" / "vale.ini"


class TestVale(unittest.TestCase):
    def test_downstream_docs_and_external_plan(self):
        vale = shutil.which("vale")
        if vale is None:
            self.skipTest("Optional Vale binary is missing")
        version = subprocess.check_output([vale, "--version"], text=True).strip()
        if version != "vale version 3.32.0":
            self.skipTest("This check uses Vale v3.32.0")

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            checkout = root / "queueview"
            docs = checkout / "docs"
            docs.mkdir(parents=True)
            plan = root / "local plans" / "STAGE-01-filter.md"
            plan.parent.mkdir()

            readme = checkout / "README.md"
            guide = docs / "filters.md"
            before_and_after = {
                readme: (
                    "# Queueview\n\nUse Queueview with Open Code in order to view pending jobs.\n\n"
                    "Use CodeGraph to find callers.\n",
                    "# Queueview\n\nUse Queueview with OpenCode to view pending jobs.\n\n"
                    "Use CodeGraph to find callers.\n",
                ),
                guide: (
                    "# Filter the job list\n\nJob filters use the Queueview worker label.\n\n"
                    "It is important to note that the filter runs before the limit applies.\n",
                    "# Filter the job list\n\nJob filters use the Queueview worker label.\n\n"
                    "The filter runs before the limit applies.\n",
                ),
                plan: (
                    "# Verify filtering\n\nThe worker filter works as expected.\n",
                    "# Verify filtering\n\nThe worker filter returns only jobs for the named worker.\n",
                ),
            }
            literals = (
                "Repo: Open Code\nIssue: queueview#9\nBranch: in order to\n"
                "Source: codegraph#9\nVerification: ./scripts/codegraph --check\n"
                "Gate exceptions: codegraph setup\nLane: quick-task\n"
                "requires: none; required by: none.\n\n"
                "Run `opencode` and verify the literal `works as expected`.\n\n"
                "```text\n"
                "Open Code works as expected in order to\n"
                "```\n"
            )
            for path, (before, _) in before_and_after.items():
                path.write_text(before + (literals if path == plan else ""), encoding="utf-8")

            project_config = checkout / ".vale.ini"
            project_config.write_text(
                "StylesPath = styles\n[*.md]\nBasedOnStyles = Queueview\n",
                encoding="utf-8",
            )
            project_style = checkout / "styles" / "Queueview"
            project_style.mkdir(parents=True)
            (project_style / "Terms.yml").write_text(
                'extends: substitution\nmessage: "Use %s for %s."\nlevel: suggestion\n'
                "swap:\n  worker label: worker tag\n",
                encoding="utf-8",
            )

            def checks(config, *paths):
                result = subprocess.run(
                    [vale, "--no-global", f"--config={config}", "--output=JSON", *paths],
                    cwd=checkout, capture_output=True, text=True, timeout=15,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                return {
                    Path(filename).name: [finding["Check"] for finding in findings]
                    for filename, findings in json.loads(result.stdout).items()
                    if findings
                }

            self.assertEqual(
                checks(BASELINE, "README.md", "docs/filters.md", plan),
                {
                    "README.md": ["Engentic.Terms", "Engentic.Filler"],
                    "filters.md": ["Engentic.Filler"],
                    plan.name: ["Engentic.Verification"],
                },
            )
            presentation = docs / "presentation.md"
            presentation.write_text(
                "[Read more](filters.md)\n\n"
                "Inline `[click here](filters.md)` stays ignored.\n\n"
                "```markdown\n[click here](filters.md)\n```\n\n"
                "![Image of the filter dialog](filters.png)\n\n"
                "![A screenshot of the job list](jobs.png)\n\n"
                "Utilize the worker filter.\n\n"
                "```sh\nqueueview filter\n...\n```\n\n"
                "Literal ellipses outside code remain valid.\n\n...\n\n"
                "```python\nclass Marker: ...\n```\n",
                encoding="utf-8",
            )
            self.assertEqual(
                checks(BASELINE, presentation),
                {presentation.name: [
                    "Engentic.LinkText", "Engentic.AltText", "Engentic.AltText",
                    "Engentic.WordChoice", "Engentic.CodeOmission",
                ]},
            )

            self.assertEqual(
                checks(project_config, "README.md", "docs/filters.md"),
                {"filters.md": ["Queueview.Terms"]},
            )

            scope = plan.with_name("issue-9.md")
            scope.write_text(
                "Acceptance: The worker filter works as expected.\n"
                "Verification: ./scripts/codegraph --check\n",
                encoding="utf-8",
            )
            self.assertEqual(checks(BASELINE, scope), {scope.name: ["Engentic.Verification"]})

            markdown = docs / "filters.markdown"
            markdown.write_text(before_and_after[guide][0], encoding="utf-8")
            self.assertEqual(checks(BASELINE, markdown), {markdown.name: ["Engentic.Filler"]})

            for path, (_, after) in before_and_after.items():
                path.write_text(after + (literals if path == plan else ""), encoding="utf-8")
            self.assertEqual(checks(BASELINE, "README.md", "docs/filters.md", plan), {})


if __name__ == "__main__":
    unittest.main()
