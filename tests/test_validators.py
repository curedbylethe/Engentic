import json
import os
import pathlib
import tempfile
import unittest

from cli_test_support import run_cli

REPO = pathlib.Path(__file__).resolve().parent.parent


class TestFastlaneReview(unittest.TestCase):
    def test_review_entry_points_share_fastlane_target_and_status_contract(self):
        def read(path):
            return " ".join((REPO / path).read_text(encoding="utf-8").split())

        workflow = read("contracts/WORKFLOW.md")
        self.assertIn('resolve-plan --issue "<ref>" --lane fastlane', workflow)
        self.assertIn('resolve-plan --branch "<branch>" --lane fastlane', workflow)
        plan_format = read("contracts/PLAN-FORMAT.md")
        self.assertIn("<note-stem>.REVIEW-<head-sha>.md", plan_format)
        self.assertIn("`Status:`", plan_format)
        review = read("skills/review-plan/SKILL.md")
        address = read("skills/address-review/SKILL.md")
        for entry_point in (review, address):
            self.assertIn("Review target resolution", entry_point)
            self.assertIn("`PLAN-FORMAT.md`", entry_point)
        self.assertIn("`Files:`", review)
        self.assertIn("`Acceptance:`", review)
        self.assertIn("skip the full-plan conformance checks", review)
        self.assertIn("add a `Status:` line", address)
        self.assertIn("With a fast-lane note, stop after updating the report", address)


def _stage_text(scope_line: str, context_heading: str, context_lines: str) -> str:
    return (
        "# Stage 01\nrequires: none\n"
        f"## Scope\n{scope_line}\n"
        "## Acceptance criteria covered\n- a\n"
        "## Dependencies\n- d\n"
        "## Gaps resolved here\n- g\n"
        f"## {context_heading}\n{context_lines}"
        "## Verification\n- v\n"
        "## What the agent must not do\n- x\n"
        "## Definition of done\n- d\n"
        "## Open questions carried\n- o\n"
    )


def _write_plan(root: pathlib.Path, stage: str) -> pathlib.Path:
    plan = root / "plan"
    plan.mkdir()
    (plan / "README.md").write_text(
        "Repo: git@github.com:o/r.git\nIssue: #1\nGaps: none\nOpen questions: none\n"
    )
    (plan / "STAGE-01-a.md").write_text(stage)
    return plan


def _write_checkout(root: pathlib.Path) -> pathlib.Path:
    checkout = root / "repo"
    (checkout / "pkg").mkdir(parents=True)
    (checkout / "pkg" / "tool.py").write_text("")
    (checkout / "notes").mkdir()
    (checkout / "blocker.py").write_text("")
    return checkout


class TestValidatorCLI(unittest.TestCase):
    def test_migration_preview_apply_and_no_replace(self):
        remote = "git@github.com:o/r.git"
        with tempfile.TemporaryDirectory() as temp:
            plans = pathlib.Path(temp)
            source = plans / "github.com" / "o" / "r" / "PR-3"
            source.mkdir(parents=True)
            content = b"Repo: git@github.com:o/r.git\nIssue: o/r#3\n"
            (source / "README.md").write_bytes(content)
            args = ("migrate-plans", "--plan-root", temp, "--repo-root", str(REPO), "--remote", remote)
            preview = run_cli("validate", *args)
            item, = json.loads(preview.stdout)
            self.assertEqual(item["action"], "move")
            self.assertEqual((source / "README.md").read_bytes(), content)
            target = pathlib.Path(item["to"])
            self.assertFalse(target.exists())

            for invalid_options in (("-apply",), ("--apply", "--")):
                invalid = run_cli("validate", *args, *invalid_options)
                self.assertEqual(invalid.returncode, 2, invalid.stderr)
                self.assertFalse(target.exists())
                self.assertEqual((source / "README.md").read_bytes(), content)

            for malformed in ("https://user[foo@github.com/o/r", "https://user／foo@github.com/o/r"):
                bad_args = (*args[:-1], malformed, "--apply")
                refused = run_cli("validate", *bad_args)
                self.assertEqual(refused.returncode, 1)
                self.assertFalse(target.exists())
                self.assertEqual((source / "README.md").read_bytes(), content)

            target.mkdir(parents=True)
            sentinel = target / "keep"
            sentinel.write_bytes(b"existing destination")
            blocked = run_cli("validate", *args, "--apply")
            self.assertEqual(blocked.returncode, 1)
            self.assertEqual(sentinel.read_bytes(), b"existing destination")
            self.assertEqual((source / "README.md").read_bytes(), content)
            sentinel.unlink()
            target.rmdir()

            moved = run_cli("validate", *args, "--apply", check=True)
            self.assertEqual(json.loads(moved.stdout)[0]["action"], "moved")
            self.assertFalse(source.exists())
            self.assertIn("Repo-ID:", (target / "README.md").read_text(encoding="utf-8"))
            self.assertEqual(json.loads(run_cli("validate", *args, check=True).stdout), [])


class TestResearchContract(unittest.TestCase):
    def test_feature_research_shares_attributed_methodology(self) -> None:
        contract_path = "contracts/SOURCE-RESEARCH.md"
        for skill in ("research-feature", "plan-from-issue"):
            with self.subTest(skill=skill):
                skill_text = (REPO / "skills" / skill / "SKILL.md").read_text(
                    encoding="utf-8"
                )
                self.assertIn("SOURCE-RESEARCH.md", skill_text)

        contract = (REPO / contract_path).read_text(encoding="utf-8")
        for expected in (
            "https://copybook.page/t/reverse-engineer-a-feature-with-rea",
            "CC BY 4.0",
            "owner/repo@<sha>:<path>#L<a>-L<b>",
            "**Verified**",
            "**Observed**",
            "**Inferred**",
            "**Unknown**",
        ):
            self.assertIn(expected, contract)
        provenance = (REPO / "docs/LICENSES-AND-ATTRIBUTION.md").read_text(
            encoding="utf-8"
        )
        self.assertIn(contract_path, provenance)
        self.assertFalse(
            (REPO / "skills/plan-from-issue/references/source-research.md").exists()
        )

    def test_research_report_header_and_linkage_contract(self) -> None:
        contract = (REPO / "contracts/SOURCE-RESEARCH.md").read_text(encoding="utf-8")
        for line in (
            "Question: <one line>",
            "Target: <owner/repo@<sha>>",
            "Sources: <owner/repo@<sha>>",
            "Status: current",
            "Issues: <issue references, possibly empty>",
            "`Decision`",
            "`Findings`",
            "`Rejected or already tried`",
            "`Reopen when`",
            "`Open questions`",
            "superseded by <slug>",
        ):
            self.assertIn(line, contract)
        self.assertNotIn("Save Markdown only when requested", contract)
        self.assertIn("`RESEARCH/` reports as a separate command", contract)

        file_issue = (REPO / "skills/file-issue/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("append it once to that report's `Issues:` line", file_issue)

        plan_from_issue = (REPO / "skills/plan-from-issue/SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("`Research: <slug>`", plan_from_issue)

        plan_format = (REPO / "contracts/PLAN-FORMAT.md").read_text(encoding="utf-8")
        self.assertIn("Standalone research reports live", plan_format)
        self.assertIn(
            "issue-specific research done during targeted investigation", plan_format
        )
        self.assertNotIn("saved by `research-feature`", plan_format)

        combined = " ".join(
            (REPO / path).read_text(encoding="utf-8")
            for path in ("skills/research-feature/SKILL.md", "contracts/SOURCE-RESEARCH.md")
        )
        self.assertGreaterEqual(len(combined.split()), 915)
        self.assertLessEqual(len(combined.split()), 1011)


class TestValidateWorkflow(unittest.TestCase):
    def test_check_plan_cli_repo_root_flag(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            checkout = _write_checkout(base)
            plan = _write_plan(base, _stage_text("`gone/thing.py` exclusive to this stage.", "Context", ""))
            legacy = run_cli("validate", "check-plan", str(plan))
            self.assertEqual(legacy.returncode, 0)
            self.assertIn("check-plan: PASS", legacy.stdout)
            self.assertEqual(legacy.stderr, "")

            flagged = run_cli("validate", "check-plan", str(plan), "--repo-root", str(checkout))
            self.assertEqual(flagged.returncode, 1)
            self.assertIn("gone/thing.py", flagged.stderr)

            invalid = run_cli("validate", "check-plan", str(plan), "--repo-root", str(base / "absent"))
            self.assertEqual(invalid.returncode, 1)
            self.assertIn("Repository root is not a directory", invalid.stderr)

            # A relative root resolves from the caller's working directory.
            workdir = base / "work"
            workdir.mkdir()
            relative = run_cli(
                "validate", "check-plan", str(plan), "--repo-root",
                os.path.relpath(checkout, workdir), cwd=workdir,
            )
            self.assertEqual(relative.returncode, 1)
            self.assertIn("gone/thing.py", relative.stderr)

    def test_plan_root_precedence(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            base_env = {k: v for k, v in os.environ.items() if k != "ENGENTIC_PLAN_DIR"}
            base_env["HOME"] = str(home)
            res1 = json.loads(run_cli("validate", "resolve-plan", "--repo-root", str(REPO), "--issue", "#1", env=base_env, check=True).stdout)
            self.assertEqual(pathlib.Path(res1["canonical_path"]).parent.parent, home / ".agents" / "plans")
            (home / ".opencode" / "plan").mkdir(parents=True)
            res2 = json.loads(run_cli("validate", "resolve-plan", "--repo-root", str(REPO), "--issue", "#1", env=base_env, check=True).stdout)
            self.assertEqual(pathlib.Path(res2["canonical_path"]).parent.parent, home / ".agents" / "plans")
            custom = home / "custom-plans"
            res3 = json.loads(run_cli(
                "validate", "resolve-plan", "--repo-root", str(REPO), "--issue", "#1",
                env={**base_env, "ENGENTIC_PLAN_DIR": str(custom)}, check=True,
            ).stdout)
            self.assertEqual(pathlib.Path(res3["canonical_path"]).parent.parent, custom)

    def test_lifecycle_skills_require_checkout_repo_verification(self) -> None:
        required_skills = [
            "engineer",
            "plan-from-issue",
            "quick-task",
            "implement-from-plan",
            "review-plan",
            "address-review",
        ]
        for skill in required_skills:
            text = (REPO / "skills" / skill / "SKILL.md").read_text(encoding="utf-8").lower()
            self.assertIn("matches_remote", text, f"{skill} must reference matches_remote checkout verification")
            self.assertIn("repo-id", text, f"{skill} must verify the repository identity")


class TestEngineerContract(unittest.TestCase):
    def _normalized(self, rel: str) -> str:
        return " ".join((REPO / rel).read_text(encoding="utf-8").split())

    def test_engineer_skill_is_thin_and_covers_contract(self) -> None:
        skill = REPO / "skills" / "engineer" / "SKILL.md"
        self.assertTrue(skill.is_file())
        text = " ".join(skill.read_text(encoding="utf-8").split())
        self.assertLessEqual(len(text.split()), 500)
        for expected in (
            "WORKFLOW.md",
            "PLAN-FORMAT.md",
            "SOURCE-RESEARCH.md",
            "build mode",
            'fork_turns: "none"',
            "No change needed / Existing solution available",
            "Implementation complete (local, no PR)",
            "PR opened — independent review passed",
            "PR opened — awaiting separate review",
            "Blocked / Escalated",
        ):
            self.assertIn(expected, text)

    def test_contracts_and_handoff_hooks_cover_engineer(self) -> None:
        workflow = self._normalized("contracts/WORKFLOW.md")
        self.assertIn("`engineer`", workflow)
        self.assertIn("Consequential Trade-Off Approval Gate", workflow)
        self.assertIn("No change needed / Existing solution available", workflow)
        quick_task = self._normalized("skills/quick-task/SKILL.md")
        self.assertIn("Reason: scope-growth", quick_task)
        self.assertIn("Reason: hard-stop", quick_task)
        self.assertIn(
            "scope-growth",
            self._normalized("skills/plan-from-issue/SKILL.md"),
        )
        self.assertIn(
            "/review-plan",
            self._normalized("skills/implement-from-plan/SKILL.md"),
        )


class TestQuickTaskContract(unittest.TestCase):
    def test_forge_issue_checks_open_pull_requests(self) -> None:
        quick_task = " ".join(
            (REPO / "skills/quick-task/SKILL.md").read_text(encoding="utf-8").split()
        )
        workflow = " ".join(
            (REPO / "contracts/WORKFLOW.md").read_text(encoding="utf-8").split()
        )
        self.assertIn("For a forge issue, search the open pull requests", quick_task)
        self.assertIn("stop to ask", quick_task)
        self.assertIn("Free-text and legacy Linear tasks skip this check", quick_task)
        self.assertIn('gh pr list --state open --search "#N"', workflow)
        self.assertIn("tea pulls list --state open", workflow)


if __name__ == "__main__":
    unittest.main()
