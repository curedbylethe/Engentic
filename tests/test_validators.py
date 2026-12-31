import json
import os
import pathlib
import re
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
        review = read("skills/engentic-review/SKILL.md")
        address = read("skills/engentic-remediate/SKILL.md")
        for entry_point in (review, address):
            self.assertIn("Review target resolution", entry_point)
            self.assertIn("`PLAN-FORMAT.md`", entry_point)
        self.assertIn("`Files:`", review)
        self.assertIn("`Acceptance:`", review)
        self.assertIn("skip the full-plan conformance checks", review)
        self.assertIn("add a `Status:` line", address)
        self.assertIn("With a fast-lane note, stop after updating the report", address)

    def test_saved_review_records_blocking_findings_at_reviewed_commit(self):
        def read(path):
            return " ".join((REPO / path).read_text(encoding="utf-8").split())

        plan_format = read("contracts/PLAN-FORMAT.md")
        self.assertEqual(plan_format.count("`blocking: <count>`"), 1)
        for clause in (
            "In each new planned or fast-lane review report, write `blocking: <count>`.",
            "one unquoted non-negative integer in decimal digits",
            "number of blocking findings at the reviewed commit",
            "An uncommitted change cannot add or clear a blocking finding at that commit.",
            "`0` means the review found no blocking findings",
            'Treat a missing or invalid value as "not recorded".',
            "Existing reports remain valid without the field. Leave their front matter unchanged during remediation.",
        ):
            self.assertIn(clause, plan_format)

        review = read("skills/engentic-review/SKILL.md")
        report_step = review.split("### Step 6", 1)[1].split("### Step 7", 1)[0]
        saved_report = report_step.split("**Mode A:**", 1)[1].split("**Mode B:**", 1)[0]
        self.assertIn("`REVIEW-<head-sha>.md` or `<note-stem>.REVIEW-<head-sha>.md`", saved_report)
        self.assertIn("`base`, `date`, `blocking`, `criteria_not_met`", saved_report)
        self.assertIn("Use the committed tree at `head` for the verdict and its blocking count.", saved_report)
        self.assertIn("Match `blocking` to that count.", saved_report)
        self.assertIn("Label working-tree findings and fixes as uncommitted.", saved_report)

        remediate = read("skills/engentic-remediate/SKILL.md")
        self.assertIn("Leave the review front matter unchanged", remediate)

    def test_saved_review_counts_acceptance_criteria_not_met(self):
        def read(path):
            return " ".join((REPO / path).read_text(encoding="utf-8").split())

        plan_format = read("contracts/PLAN-FORMAT.md")
        for clause in (
            "In each new planned or fast-lane review report, also write `criteria_not_met: <count>`.",
            "Use the same number format as `blocking`.",
            "Count acceptance criteria at the reviewed commit with a verdict of `partly met`, `unmet`, or `unverifiable`.",
            "Exclude repository rules and claims added by the reviewer.",
            "Existing reports remain valid without this count.",
        ):
            self.assertIn(clause, plan_format)

        review = read("skills/engentic-review/SKILL.md")
        report_step = review.split("### Step 6", 1)[1].split("### Step 7", 1)[0]
        saved_report = report_step.split("**Mode A:**", 1)[1].split("**Mode B:**", 1)[0]
        self.assertIn(
            "Set `criteria_not_met` to the number of acceptance criteria "
            "in Step 4 with a verdict other than `met` at `head`.",
            saved_report,
        )


class TestOpenReviewFindings(unittest.TestCase):
    def test_skills_point_to_the_shared_rule_at_the_step_that_needs_it(self):
        def read(path):
            return (REPO / path).read_text(encoding="utf-8")

        orientation = read("contracts/WORKFLOW.md").split("\n## 5. ", 1)[1].split("\n## 6. ", 1)[0]
        self.assertIn("\n9. **Open review findings:**", orientation)
        pointer = "`WORKFLOW.md` section 5, item 9"
        for skill, start, end in (
            ("review", "## Step 5", "## Outputs"),
            ("remediate", "### Step 1", "### Step 2"),
            ("implement", "### Step 7", "### Step 8"),
            ("patch", "### Step 4", "### Step 5"),
        ):
            with self.subTest(skill=skill):
                text = read(f"skills/engentic-{skill}/SKILL.md")
                self.assertIn(pointer, text.split(start, 1)[1].split(end, 1)[0])
        patch = read("skills/engentic-patch/SKILL.md")
        self.assertLess(patch.index(pointer), patch.index("Push and open the PR"))

    def test_each_deferred_form_states_whether_the_finding_stays_open(self):
        workflow = (REPO / "contracts/WORKFLOW.md").read_text(encoding="utf-8")
        rule = " ".join(workflow.split("**Open review findings:**", 1)[1].split("\n## ", 1)[0].split())
        effects = dict(re.findall(r"- (?:Plain )?`(deferred[^`]*)` (closes|leaves)", rule))
        self.assertEqual(effects, {
            "deferred — accepted by the maintainer: <reason>": "closes",
            "deferred — downgraded by the maintainer: <reason>": "leaves",
            "deferred — #N": "closes",
            "deferred — <reason>": "closes",
            "deferred": "leaves",
        })

    def test_pull_request_lookup_runs_and_returns_the_description(self):
        workflow = (REPO / "contracts/WORKFLOW.md").read_text(encoding="utf-8")
        row = next(line for line in workflow.splitlines() if line.startswith("| View a PR "))
        self.assertRegex(row, r"--json \S*\bbody\b")
        self.assertNotIn("--comments", row)  # gh rejects --comments together with --json

    def test_pull_request_steps_offer_refs_as_well_as_closes(self):
        for skill in ("implement", "patch"):
            with self.subTest(skill=skill):
                text = (REPO / f"skills/engentic-{skill}/SKILL.md").read_text(encoding="utf-8")
                line = next(line for line in text.splitlines() if "`Closes #N`" in line)
                self.assertIn("`Refs #N`", line)

    def test_only_remediation_may_edit_the_pull_request_description(self):
        review = (REPO / "skills/engentic-review/SKILL.md").read_text(encoding="utf-8")
        workflow = " ".join((REPO / "contracts/WORKFLOW.md").read_text(encoding="utf-8").split())
        self.assertIn("Do not edit the description.", review)
        self.assertIn("Invoking `engentic-review` authorizes one comment.", workflow)
        self.assertIn("`engentic-remediate` may also correct outdated review claims", workflow)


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


class TestBranchFileContract(unittest.TestCase):
    def test_planned_and_fastlane_branch_records(self):
        def read(path):
            return " ".join((REPO / path).read_text(encoding="utf-8").split())

        implement = read("skills/engentic-implement/SKILL.md")
        self.assertIn("Write only the branch name in `BRANCH`, on one line.", implement)
        plan_format = read("contracts/PLAN-FORMAT.md")
        self.assertIn("`engentic-implement` writes `BRANCH` when it creates the branch.", plan_format)
        self.assertIn("`engentic-patch` writes the `Branch:` header in its fast-lane scope note.", plan_format)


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
        for skill in ("engentic-research", "engentic-plan"):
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
        self.assertIn("open only matching reports", contract)
        self.assertIn("Compare the direct implementation and alternatives", contract)
        self.assertIn("at minimum scope", contract)
        self.assertIn(
            "Cover question, provenance, license, mechanism, architecture, "
            "evidence-backed findings, target applicability, alternatives, "
            "recommendation, and open questions.",
            contract,
        )

        file_issue = (REPO / "skills/engentic-issue/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("append it once to that report's `Issues:` line", file_issue)

        plan_from_issue = (REPO / "skills/engentic-plan/SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("`Research: <slug>`", plan_from_issue)

        plan_format = (REPO / "contracts/PLAN-FORMAT.md").read_text(encoding="utf-8")
        self.assertIn("Standalone research reports live", plan_format)
        self.assertIn("The same files remain required for each issue plan.", plan_format)
        self.assertIn(
            "issue-specific research done during targeted investigation", plan_format
        )
        self.assertNotIn("saved by `research-feature`", plan_format)

        combined = " ".join(
            (REPO / path).read_text(encoding="utf-8")
            for path in ("skills/engentic-research/SKILL.md", "contracts/SOURCE-RESEARCH.md")
        )
        self.assertGreaterEqual(len(combined.split()), 915)
        self.assertLessEqual(len(combined.split()), 1011)

    def test_fastlane_research_header_uses_planning_match(self) -> None:
        patch = (REPO / "skills/engentic-patch/SKILL.md").read_text(encoding="utf-8")
        template = patch.split("```md\n# <task>\n", 1)[1].split("\n```", 1)[0]
        self.assertIn("Research: <slug>", template.splitlines()[:24])
        self.assertIn("the exact match in `engentic-plan`", patch)
        self.assertIn("Omit the line if no report matches.", patch)

    def test_research_backlinks_and_revisions(self) -> None:
        contract = (REPO / "contracts/SOURCE-RESEARCH.md").read_text(encoding="utf-8")
        for expected in (
            "add its `Research: <slug>` line once to the existing plan index or scope note",
            "`Status: current; revised by <slug>`",
            "state which conclusions changed",
            "Keep links to superseded reports",
            "label the evidence as superseded",
        ):
            self.assertIn(expected, contract)
        for skill in ("engentic-issue", "engentic-research"):
            text = (REPO / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("**Report links**", text)
            self.assertIn("engentic/contracts/SOURCE-RESEARCH.md", text)

    def test_review_and_pull_request_use_linked_research(self) -> None:
        review = (REPO / "skills/engentic-review/SKILL.md").read_text(encoding="utf-8")
        mode_a = review.split("## Step 2", 1)[1].split("- **Mode B:**", 1)[0]
        for expected in (
            "Read reports linked by `Research:`",
            "claims that depend on them",
            "missing or superseded",
        ):
            self.assertIn(expected, mode_a)
        for skill in ("engentic-implement", "engentic-patch"):
            text = (REPO / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("When linked research explains the direction", text)
            self.assertIn("state its consequence in one sentence", text)
            self.assertIn("Omit report names, slugs, and paths", text)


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
            "engentic-engineer",
            "engentic-plan",
            "engentic-patch",
            "engentic-implement",
            "engentic-review",
            "engentic-remediate",
        ]
        for skill in required_skills:
            text = (REPO / "skills" / skill / "SKILL.md").read_text(encoding="utf-8").lower()
            self.assertIn("matches_remote", text, f"{skill} must reference matches_remote checkout verification")
            self.assertIn("repo-id", text, f"{skill} must verify the repository identity")


class TestDocumentationContract(unittest.TestCase):
    def test_documentation_scope_reaches_skills_only_workflows(self):
        workflow = (REPO / "contracts/WORKFLOW.md").read_text(encoding="utf-8")
        orientation = workflow.split("## 5. ", 1)[1].split("## 6. ", 1)[0]
        self.assertIn("`engentic-document`", orientation)
        self.assertIn("leave documentation unchanged", orientation)
        review = (REPO / "skills/engentic-review/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("misplaced detail", review)

    def test_installer_recovery_stays_in_reference(self):
        readme = (REPO / "README.md").read_text(encoding="utf-8")
        self.assertNotRegex(readme, r"(?i)managed (?:rule )?markers[^.]*\bCRLF\b")
        self.assertIn("docs/CLI.md", readme)
        cli = (REPO / "docs/CLI.md").read_text(encoding="utf-8")
        self.assertRegex(cli, r"LF, CRLF,? (?:and|or) CR")
        self.assertRegex(cli, r"(?i)marker.{0,30}own line")

    def test_installed_rules_route_readme_and_technical_docs(self):
        rules = (REPO / "rules/core.md").read_text(encoding="utf-8")
        self.assertIn("project README or technical docs, load the installed `engentic-document` skill", rules)
        skill = (REPO / "skills/engentic-document/SKILL.md").read_text(encoding="utf-8")
        for heading in ("### README", "### Technical docs", "### Verify the edits"):
            self.assertIn(heading, skill)

    def test_documentation_skill_preserves_editorial_and_vale_contract(self):
        skill = " ".join((REPO / "skills/engentic-document/SKILL.md").read_text(encoding="utf-8").split())
        for clause in (
            "For an explanation, describe",
            "Use active voice",
            "descriptive link text",
            "Never present planned work as available",
            "3–5 realistic cold-reader questions",
            "under `docs/` and link to it",
            "when available unless the overlay sets `Prose feedback: none`",
            "engentic/contracts/PROSE-LINT.md",
        ):
            with self.subTest(clause=clause):
                self.assertIn(clause, skill)


class TestEngineerContract(unittest.TestCase):
    def test_stage_status_contract_and_owner(self) -> None:
        plan_format = self._normalized("contracts/PLAN-FORMAT.md")
        statuses = plan_format.split("## Stage statuses", 1)[1].split("## ", 1)[0]
        self.assertEqual(
            re.findall(r"\| `([a-z ]+)` \|", statuses),
            ["pending", "in progress", "complete", "blocked"],
        )
        self.assertIn("Start every stage in a new plan at `pending`.", statuses)
        for rule in (
            "Stage status: tracked",
            "| `complete` | The stage's own verification passed on the integrated commit and still applies. |",
            "Keep older plans as written",
            "`engentic-remediate` returns a completed stage to `in progress`",
            "Restore `complete` only after that stage's own verification passes on the integrated commit.",
        ):
            with self.subTest(rule=rule):
                self.assertIn(rule, statuses)
        for rule in (
            'A missing or unknown status means "not recorded".',
            'Treat every status in a plan without the tracking marker as "not recorded".',
        ):
            with self.subTest(rule=rule):
                self.assertIn(rule, statuses)
        self.assertIn("`engentic-implement` owns status updates", statuses)
        plan = self._normalized("skills/engentic-plan/SKILL.md")
        implement = self._normalized("skills/engentic-implement/SKILL.md")
        remediate = self._normalized("skills/engentic-remediate/SKILL.md")
        for name, skill in (("plan", plan), ("implement", implement), ("remediate", remediate)):
            with self.subTest(skill=name):
                self.assertIn('the "Stage statuses" section of `PLAN-FORMAT.md`', skill)
                self.assertNotIn("../../contracts/PLAN-FORMAT.md#stage-statuses", skill)
        self.assertIn("Initialize stage statuses and add the tracking marker", plan)
        self.assertIn("for plans with the tracking marker", implement)
        self.assertIn("Leave plans without the tracking marker out of status updates.", statuses)
        self.assertIn("reopen the stage immediately", remediate)
        self.assertIn("Restore a reopened stage's completion only when", remediate)
        self.assertNotIn("or `README.md` status", remediate)
        for rule in (
            "the orchestrator alone updates the stage list",
            "Set a stage to `in progress` when work starts or resumes",
            "to `blocked` when an unresolved blocker prevents it from proceeding",
            "Mark a stage `complete` as soon as its own verification passes on the integrated commit",
            "Reconcile statuses at each wave boundary before starting the next wave",
            "A worker's worktree result alone is insufficient",
            "immediately return that stage to `in progress`",
            "If a stage still needs CI verification, leave it `in progress` and name the pending check in the final report.",
            "Stage verification that runs only after the PR opens may be pending. Name the pending check in the PR.",
        ):
            with self.subTest(rule=rule):
                self.assertIn(rule, implement)

        completion = implement.split("## Completion criteria", 1)[1].split("## ", 1)[0]
        self.assertIn(
            "Every acceptance criterion and stage definition of done is verified with evidence, "
            "except checks that run only after the PR opens or need the maintainer. The PR names those checks as pending.",
            completion,
        )

    def _normalized(self, rel: str) -> str:
        return " ".join((REPO / rel).read_text(encoding="utf-8").split())

    def test_engineer_skill_is_thin_and_covers_contract(self) -> None:
        skill = REPO / "skills" / "engentic-engineer" / "SKILL.md"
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
        self.assertIn("`engentic-engineer`", workflow)
        self.assertIn("Consequential Trade-Off Approval Gate", workflow)
        self.assertIn("No change needed / Existing solution available", workflow)
        quick_task = self._normalized("skills/engentic-patch/SKILL.md")
        self.assertIn("Reason: scope-growth", quick_task)
        self.assertIn("Reason: hard-stop", quick_task)
        self.assertIn(
            "scope-growth",
            self._normalized("skills/engentic-plan/SKILL.md"),
        )
        self.assertIn(
            "/engentic-review",
            self._normalized("skills/engentic-implement/SKILL.md"),
        )
    def test_trade_off_gate_allows_reversible_choices_without_approval(self) -> None:
        workflow = self._normalized("contracts/WORKFLOW.md")
        gate = workflow.split("**Consequential Trade-Off Approval Gate:**", 1)[1]
        gate = gate.split("**No-code completion:**", 1)[0]
        for clause in (
            "proceed with the recommended option within the authorized scope",
            "Record the choice, rationale, and rejected alternatives with `engentic decide add`",
            "summarize the choice in the final report for review",
            "Ask before adopting a new dependency, external service, licensing or security obligation",
            "or taking a one-way action outside the task's authorization",
            "If the session is non-interactive or the question tool fails, continue with an authorized reversible option",
            "A failed question or silence grants no approval",
        ):
            with self.subTest(clause=clause):
                self.assertIn(clause, gate)
        engineer = self._normalized("skills/engentic-engineer/SKILL.md")
        self.assertIn("When no required confirmation blocks work, continue automatically", engineer)
        implement = self._normalized("skills/engentic-implement/SKILL.md")
        self.assertIn("the affected work still requires approval", implement)
        self.assertIn("Continue authorized reversible work when no other stop applies", implement)
        quick_task = self._normalized("skills/engentic-patch/SKILL.md")
        self.assertIn("trade-off requiring approval under WORKFLOW.md section 8", quick_task)
        self.assertNotIn("unresolved trade-off", quick_task)
        plan = self._normalized("skills/engentic-plan/SKILL.md")
        self.assertIn(
            "Record autonomous and approved trade-offs with `engentic decide add --task <issue-or-slug>`",
            plan,
        )

    def test_decision_task_association(self) -> None:
        engineer = self._normalized("skills/engentic-engineer/SKILL.md")
        research = engineer.split("**Research:**", 1)[1].split("- **Issue, plan, implement:**", 1)[0]
        self.assertIn("`engentic decide add --task <issue-or-slug>`", research)
        workflow = self._normalized("contracts/WORKFLOW.md")
        log = workflow.split("### Decision log", 1)[1].split("### Review target resolution", 1)[0]
        self.assertIn("Name the originating task even for a repository-wide decision.", log)
        self.assertIn("`engentic-implement` and `engentic-patch` can rely on branch inference.", log)

    def test_engineer_uses_status_on_resume_and_before_pr(self) -> None:
        raw = (REPO / "skills/engentic-engineer/SKILL.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(raw.split()), 486)
        self.assertLessEqual(len(raw.splitlines()), 53)
        self.assertLessEqual(len(raw.encode("utf-8")), 3700)

        engineer = " ".join(raw.split())
        resume = engineer.split("**Resume:**", 1)[1].split("- **Triage:**", 1)[0]
        for clause in (
            "run `engentic status` first, with `--issue`/`--slug` when known; if unmatched, retry without it; accept only the same task.",
            "If the CLI lacks `status`, fall back to `resolve-plan` (both lanes, §3), `check-plan --repo-root .`, `BRANCH`, `REVIEW-*.md`, `git status`",
            "Check `engentic decide list`, `git log`, needed files (`DEPENDENCIES.md`, `HANDOFF.md`, `OPEN-QUESTIONS.md`, plan/note, review)",
            "Status is recorded evidence, not proof of passing checks or independent review.",
            "Resume at the matching phase, or triage if no task matches",
        ):
            with self.subTest(section="resume", clause=clause):
                self.assertIn(clause, resume)

        review = engineer.split("**Review:**", 1)[1].split("## Outputs", 1)[0]
        for clause in (
            "Before a PR, run `engentic status` (same selector/fallback), read its review",
            "read its review, unconfirmed fixes, changed files",
            "on missing/stale review or unsettled blockers (§5.9):",
            'fresh-context isolation (`fork_turns: "none"` in Codex)',
            "run planned/fast-lane `engentic-review` at green `HEAD`",
            "cap `engentic-remediate` at two rounds on blocking findings only",
            "once none remain, settle open findings and finish fast-lane PR steps",
            "stop if blockers remain after two rounds or failures repeat",
            "without isolation, hand the open PR to a separate reviewer",
        ):
            with self.subTest(section="review", clause=clause):
                self.assertIn(clause, review)

        for skill_path in sorted((REPO / "skills").glob("engentic-*/SKILL.md")):
            if skill_path.parent.name == "engentic-engineer":
                continue
            with self.subTest(skill=skill_path.parent.name):
                self.assertNotIn("engentic status", skill_path.read_text(encoding="utf-8"))


class TestPullRequestDecisionContract(unittest.TestCase):
    def test_pull_request_steps_refer_to_shared_decision_rule(self) -> None:
        for skill, step in (("engentic-implement", 8), ("engentic-patch", 4)):
            with self.subTest(skill=skill):
                text = (REPO / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
                pr_step = text.split(f"\n### Step {step} ", 1)[1].split("\n##", 1)[0]
                pr_step = " ".join(pr_step.split())
                self.assertIn("consequential choices", pr_step)
                pointer = 'the **Summarize** rule under "Decision log" in `WORKFLOW.md`'
                self.assertIn(pointer, pr_step)
                self.assertLess(pr_step.index(pointer), pr_step.index("Lint"))

        plan = (REPO / "contracts/PLAN-FORMAT.md").read_text(encoding="utf-8")
        decision_item = next(line for line in plan.splitlines() if line.startswith("- Decisions "))
        self.assertIn("**Summarize** rule under [Decision log](WORKFLOW.md#decision-log)", decision_item)
        self.assertNotIn("Summarize the plan's decisions", decision_item)

    def test_pull_request_rule_guides_selection_and_summary(self) -> None:
        workflow = (REPO / "contracts/WORKFLOW.md").read_text(encoding="utf-8")
        log = workflow.split("\n### Decision log\n", 1)[1].split("\n### ", 1)[0]
        rule = log.partition("\n- **Summarize** ")[2].split("\n- ", 1)[0]
        self.assertTrue(rule, "Decision log must define the pull request rule")
        rule = " ".join(rule.split())
        for clause in (
            "consequential choices in the pull request description",
            "Give each choice",
            "the main rejected option if there was one",
            "and the reason",
            "One or two sentences per choice",
            "`engentic decide list --task <issue-or-slug>`",
            "If the installed command lacks `--task`",
            "the unfiltered current list",
            "Leave routine choices in the log",
            "Never present a superseded decision as current",
            "State each choice once",
            'add no heading or "none" line',
            "Omit local report names and decision log IDs",
        ):
            with self.subTest(clause=clause):
                self.assertIn(clause, rule)


class TestSubagentLaneContract(unittest.TestCase):
    def _normalized(self, rel: str) -> str:
        return " ".join((REPO / rel).read_text(encoding="utf-8").split())

    def test_workflow_caps_subagent_model_and_effort(self) -> None:
        workflow = self._normalized("contracts/WORKFLOW.md")
        for expected in (
            "**Subagent model and effort.**",
            "A subagent never runs on a higher model tier or at a higher effort than its parent.",
            "| `engentic-plan` and `engentic-issue` reconnaissance | `reduced` |",
            "| `engentic-implement` writer whose stage is low on all five signals | `reduced` |",
            "fixers and every other writer; `engentic-review` lanes, `engentic-engineer` review, `engentic-research` streams | `inherit` |",
            "An `inherit` lane passes no model and no effort.",
            "An omitted value inherits only when neither the agent type nor a harness default sets it;",
            "otherwise use a type that sets neither, or pass the parent's value per call.",
            "keeps `inherit` when any signal is high for the lane's own work",
            "The same model at its lowest supported effort.",
            "with an explicit effort at or below the parent's effort name",
            "or that model's lowest effort when the parent's effort is unknown.",
            "Claude `haiku` < `sonnet` < `opus` < `fable`",
            "OpenAI `luna` < `terra` < `sol` < `astra`",
            "an unknown parent model allows only the first move.",
            "Set effort whenever the model changes",
            "`reasoning_effort`",
            "`list_agent_models`",
            "`[effort=...]`",
            "Other harnesses pass nothing; Copilot and some Pi extensions then use their own default model.",
            "Never edit agent definitions or global configuration to lower a lane.",
            "`$CLAUDE_EFFORT`",
            "comparing names is deliberate, so a lower tier never runs at a higher effort name even when it costs less per token.",
            "a subagent default the user set (Codex `[agents] default_subagent_reasoning_effort`, Claude Code `CLAUDE_CODE_SUBAGENT_MODEL_FORCE`) applies as set, even above the parent.",
        ):
            self.assertIn(expected, workflow)

    def test_review_dispatch_carries_caller_effort(self) -> None:
        text = self._normalized("skills/engentic-implement/SKILL.md")
        self.assertIn("put the caller's model and effort in `--reviewer-cmd`", text)
        self.assertIn("`claude --model <model> --effort <level>`", text)
        self.assertIn("`codex -m <model> -c model_reasoning_effort=<level>`", text)
        for rel in ("docs/CLI.md", "adapters/cmux/README.md"):
            doc = self._normalized(rel)
            self.assertIn("effort alone starts the reviewer on the user's default model", doc, rel)
            self.assertIn("Codex 0.177 has no dedicated effort flag", doc, rel)
            self.assertIn("`-p <profile>`", doc, rel)
        self.assertIn("An existing `--target-surface` or another vendor's harness keeps its own settings.", text)

    def test_reduced_lane_skills_point_at_contract(self) -> None:
        for skill in ("engentic-plan", "engentic-issue", "engentic-implement"):
            text = self._normalized(f"skills/{skill}/SKILL.md")
            self.assertIn("`reduced` lane", text, skill)
            self.assertIn("(`WORKFLOW.md` section 8)", text, skill)


class TestQuickTaskContract(unittest.TestCase):
    def test_forge_issue_checks_open_pull_requests(self) -> None:
        quick_task = " ".join(
            (REPO / "skills/engentic-patch/SKILL.md").read_text(encoding="utf-8").split()
        )
        workflow = " ".join(
            (REPO / "contracts/WORKFLOW.md").read_text(encoding="utf-8").split()
        )
        self.assertIn("For a forge issue, search the open pull requests", quick_task)
        self.assertIn("stop to ask", quick_task)
        self.assertIn("Free-text and legacy Linear tasks skip this check", quick_task)
        self.assertIn('gh pr list --state open --search "#N"', workflow)
        self.assertIn("tea pulls list --state open", workflow)


class TestIndependentReviewContract(unittest.TestCase):
    def _normalized(self, rel: str) -> str:
        return " ".join((REPO / rel).read_text(encoding="utf-8").split())

    def test_review_plan_reconciles_two_independent_full_reviews(self) -> None:
        skill = self._normalized("skills/engentic-review/SKILL.md")
        step3 = skill.split("## Responsibilities (Step 3", 1)[1].split("## Step 4", 1)[0]
        self.assertIn("#two-independent-full-reviews", step3)
        for clause in (
            "same requirements, base and reviewed revision", "fresh read-only subagents",
            "hidden until both finish", "skip Steps 6–7", "single-context fallback",
            "same missing guard", "both witnesses", "unsafe lookup and a swallowed error",
            "one-sided data-loss finding", "guarded crash", "disputed remedy",
            "missing check", "outside the eight-lead cap", "Incomplete coverage",
            "at most one authorized PR comment", "different revisions", "`inherit`",
        ):
            self.assertIn(clause, skill)


class TestReviewRoutingContract(unittest.TestCase):
    def _normalized(self, rel: str) -> str:
        return " ".join((REPO / rel).read_text(encoding="utf-8").split())

    def test_review_plan_routes_extra_review_by_consequence(self) -> None:
        skill = self._normalized("skills/engentic-review/SKILL.md")
        for expected in (
            "Grade each change with the existing `WORKFLOW.md` section 8 signals (complexity, uncertainty, coupling, risk and reversibility), not file count.",
            "Read the overlay's `Review rules` and `Verification` sections for repository rules and current checks.",
            "Keep review optional where it is optional today, and preserve approval stops, checks and reviewer limits.",
            "State the selected level and its reason briefly in the existing report; no new configuration system, mandatory report, trajectory capture or live experiment is needed.",
            "**Routine:** bounded callers, easy rollback and a relevant current passing check.",
            "Keep one independent requirements-aware review when review is due, and stop once its candidates are verified.",
            "File count alone never triggers duplication.",
            "**Important:** a shared consumer, changed default, cross-platform behavior or known verification gap.",
            "Focus one bounded second pass on the affected callers, invariant and missing boundary case, including relevant failed or skipped checks.",
            "Example: a CLI exit-code change consumed by CI with only happy-path coverage.",
            "Use available check evidence and stop once the gap is resolved or explicitly reported.",
            "If the uncertainty concerns only an existing finding, test its prediction against the strongest counterexample.",
            "Avoid another whole-change search solely to settle a dispute.",
            "**Critical:** broad or uncertain exposure, or plausible irreversible loss.",
            "Select independent whole-change searches and consolidate them per `## Two independent full reviews` when authorized and available.",
            "For a narrow destructive path, require concrete recovery evidence even if both reviewers agree.",
            "Example: overwriting an existing user configuration without a proven restore path.",
            "Reviewer agreement never downgrades a one-way door.",
            "Reassess when new callers, stale checks or irreversible effects surface.",
            "Treat unknown reach as at least important and plausible irreversible loss as critical until bounded.",
            "Surface unresolved critical risks to the owner with the missing evidence.",
            "Never imply that an unavailable second review took place.",
        ):
            self.assertIn(expected, skill)

        workflow = self._normalized("contracts/WORKFLOW.md")
        self.assertIn(
            "choose the smallest useful extra review from potential harm, blast radius and verification gaps",
            workflow,
        )
        self.assertIn("this paragraph adds no review step and removes none.", workflow)

    def test_review_plan_has_deterministic_routing_examples(self) -> None:
        skill = self._normalized("skills/engentic-review/SKILL.md")
        for example in (
            "- Routine multi-file rename: ten files renamed with bounded callers, easy rollback and a relevant passing check keep one independent review; file count does not add a second.",
            "- One-line destructive change: overwriting an existing user configuration without a proven restore path is critical and needs concrete recovery evidence even when both reviewers agree.",
            "- Unrelated skipped check: a skipped test unrelated to the change does not raise severity; a stale, skipped or absent relevant check cannot count as passing.",
            "- Important verification gap: a CLI exit-code change consumed by CI with only happy-path coverage gets one bounded focused pass on the affected caller and boundary case.",
            "- Disputed finding: a disputed existing finding is tested against its strongest counterexample; no second whole-change search runs solely to settle the dispute.",
        ):
            self.assertIn(example, skill)

    def test_review_routing_docs_match_skill(self) -> None:
        docs = self._normalized("docs/GETTING-STARTED.md")
        self.assertIn(
            "Review effort follows potential harm, blast radius and verification gaps.",
            docs,
        )
        self.assertIn(
            "Critical exposure selects the independent full-review path when authorized, while a narrow destructive path needs concrete recovery evidence even if reviewers agree.",
            docs,
        )
        changelog = self._normalized("CHANGELOG.md")
        self.assertIn(
            "Review effort follows potential harm, blast radius and verification gaps. Routine changes keep one review, important gaps get one bounded focused pass, and critical paths get independent full searches or concrete recovery evidence.",
            changelog,
        )


class TestToolGuidanceContract(unittest.TestCase):
    def _normalized(self, rel: str) -> str:
        return " ".join((REPO / rel).read_text(encoding="utf-8").split())

    def test_rules_tools_covers_five_tools_fallbacks_and_reuse(self) -> None:
        text = self._normalized("rules/tools.md")
        self.assertLessEqual(len(text.split()), 260)
        for clause in (
            "Transparent rewrite on covered shell paths.",
            "Use the normal shell entry point.",
            "Narrow noisy queries or fetch a relevant raw excerpt",
            "Prefer when `.codegraph/` covers the checkout for indexed callers, dependencies, and blast radius.",
            "Use focused search and source reads when missing, stale, or incomplete.",
            "for large uncertain output and multi-source analysis.",
            "Use host tools for small reads, edits, and Git writes.",
            "Filter locally if unavailable.",
            "eligible edited prose under the advisory policy and trusted config",
            "unavailable, incompatible, failing, or covering zero files.",
            "Keep plan and scope-note opt-in.",
            "prior lessons change the next action or verified evidence merits keeping under repo policy",
            "Reuse adequate summaries or canonical records.",
            "Routine work needs no write.",
            "Never log secrets, tokens, or raw transcripts.",
            "Reuse answers already gathered.",
            "Follow up only for a material gap",
            "Avoid automatic chains of graph, log, and memory lookups for one fact.",
            "ponytail-review",
        ):
            with self.subTest(clause=clause):
                self.assertIn(clause, text)

    def test_installed_codex_rules_embed_updated_tools_guidance(self) -> None:
        raw_tools = (REPO / "rules/tools.md").read_text(encoding="utf-8").strip()
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            proc = run_cli("install", "--home", str(home), "--apply", "--only", "codex")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            installed = (home / ".codex" / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn(raw_tools, installed)

    def test_getting_started_links_doctor_evidence(self) -> None:
        docs = self._normalized("docs/GETTING-STARTED.md")
        self.assertIn("rules/tools.md", docs)
        self.assertIn("CLI.md#doctor-evidence", docs)


class TestRepositoryToolPolicyContract(unittest.TestCase):
    def _normalized(self, rel: str) -> str:
        return " ".join((REPO / rel).read_text(encoding="utf-8").split())

    def test_project_init_and_contracts_expose_vale_and_projectmem_policy(self) -> None:
        skill = self._normalized("skills/engentic-init/SKILL.md")
        for clause in (
            "Omit `Prose feedback`",
            "Prose feedback: none",
            "Prose feedback: Vale, Engentic baseline",
            "Prose feedback: Vale, path/to/.vale.ini",
            "independently of ProjectMem",
            "Preserve advisory behavior",
            "supplemental context outside fingerprinted discovery evidence",
            "ProjectMem: off",
            "ProjectMem: local",
            "absence creates no Engentic persistence or sharing expectation",
            "never consent to track or share memory",
            "Do not recommend writable `shared` tracking",
            "Never run `pjm init`",
            "Keep RTK, CodeGraph, and Context Mode out of `.agents/workflow.md`.",
        ):
            with self.subTest(clause=clause):
                self.assertIn(clause, skill)

        template = self._normalized("contracts/OVERLAY-TEMPLATE.md")
        self.assertIn("## Tools", template)
        self.assertIn("ProjectMem: `<off | local>`", template)
        self.assertNotIn("shared", template)

        workflow = self._normalized("contracts/WORKFLOW.md")
        self.assertIn("optional explicit ProjectMem policy (`off` or `local`)", workflow)

        persistence = self._normalized("docs/PROJECTMEM-PERSISTENCE.md")
        for fact in (
            "0.3.7",
            "FileNotFoundError",
            "PROJECTMEM_HOME/global/library_gotchas.jsonl",
            "pjm regenerate",
            "Do not recommend writable `shared` tracking",
            "read-only",
        ):
            with self.subTest(fact=fact):
                self.assertIn(fact, persistence)

        cli_docs = self._normalized("docs/CLI.md")
        self.assertIn("ProjectMem: off | local", cli_docs)
        self.assertNotIn("targets the 8 sections", cli_docs)

        getting_started = self._normalized("docs/GETTING-STARTED.md")
        self.assertIn("PROJECTMEM-PERSISTENCE.md", getting_started)
        self.assertIn("engentic-init` exposes these choices", getting_started)


class TestSkillEcosystemRefactor(unittest.TestCase):
    CANONICAL = {
        "engentic-engineer",
        "engentic-plan",
        "engentic-implement",
        "engentic-review",
        "engentic-remediate",
        "engentic-patch",
        "engentic-issue",
        "engentic-research",
        "engentic-debug",
        "engentic-init",
        "engentic-release",
        "engentic-document",
        "engentic-audit",
        "engentic-curate",
        "engentic-eval",
    }
    REMOVED_ALIASES = {
        "engineer",
        "plan-from-issue",
        "implement-from-plan",
        "review-plan",
        "address-review",
        "quick-task",
        "file-issue",
        "research-feature",
        "project-init",
        "app-documentation",
        "state-audit",
        "design-taste",
        "skill-eval",
    }

    def _norm(self, rel: str) -> str:
        return " ".join((REPO / rel).read_text(encoding="utf-8").split())

    def test_canonical_and_alias_sets_and_check_skills(self) -> None:
        skills_dir = REPO / "skills"
        dirs = {p.name for p in skills_dir.iterdir() if p.is_dir() and (p / "SKILL.md").is_file()}
        self.assertEqual(dirs, self.CANONICAL)
        for name in self.CANONICAL:
            self.assertRegex(name, r"^engentic-[a-z]+$")
            raw = (skills_dir / name / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn(f"\nname: {name}\n", raw)
            for heading in ("## Prerequisites", "## Responsibilities", "## Outputs", "## Completion criteria", "## Do not"):
                self.assertIn(heading, raw, f"{name} missing {heading}")

        res = run_cli("validate", "check-skills", str(skills_dir))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("check-skills: PASS", res.stdout)

    def test_no_stale_legacy_directives_in_canonical_skills_rules_or_contracts(self) -> None:
        import re

        legacy_pattern = re.compile(
            r"(?:/|\$|`)(" + "|".join(re.escape(k) for k in sorted(self.REMOVED_ALIASES)) + r")(?=`|\b)"
        )
        targets = [REPO / "rules" / "core.md", *sorted((REPO / "contracts").glob("*.md"))]
        targets.extend(REPO / "skills" / name / "SKILL.md" for name in sorted(self.CANONICAL))
        for path in targets:
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(legacy_pattern.search(text), f"stale legacy ref in {path.relative_to(REPO)}")

    def test_orchestrator_review_debug_and_release_contracts(self) -> None:
        engineer = self._norm("skills/engentic-engineer/SKILL.md")
        self.assertLessEqual(len(engineer.split()), 500)
        for skill in ("engentic-patch", "engentic-debug", "engentic-research", "engentic-issue", "engentic-plan", "engentic-implement", "engentic-review", "engentic-remediate"):
            self.assertIn(skill, engineer)
        for gate in ("check-plan", "Repo-ID", "matches_remote", "engentic decide list", "engentic decide add", 'fork_turns: "none"'):
            self.assertIn(gate, engineer)

        review = self._norm("skills/engentic-review/SKILL.md")
        for clause in (
            "Mode A — Planned or fast-lane target",
            "Hard orchestration guard:",
            "never silently downgrade to Mode B",
            "Mode B — Standalone / plan-free target",
            "Working-tree changes",
            "Pull request",
            "Git reference range",
            "Targeted files, directories, subsystems",
            "verified requirement",
            "inferred intent",
            "agent assumption",
            "Never promote unverified `inferred intent` to `[blocking]`",
        ):
            self.assertIn(clause, review)

        debug = self._norm("skills/engentic-debug/SKILL.md")
        for clause in (
            "Read-only by default",
            "Reproduce deterministically",
            "falsifiable hypotheses",
            "reassessment checkpoint",
            "sibling",
            "engentic-patch",
            "engentic-plan",
            "engentic-issue",
        ):
            self.assertIn(clause, debug)

        release = self._norm("skills/engentic-release/SKILL.md")
        for clause in (
            "Strictly read-only",
            "GO",
            "NO-GO",
            ".github/workflows/release.yml",
            "Bump `VERSION`",
            "gh release create",
            "Merge pull requests",
            "never executes publishing",
        ):
            self.assertIn(clause, release)

    def test_orchestrated_patch_hands_off_before_push(self) -> None:
        engineer = self._norm("skills/engentic-engineer/SKILL.md")
        patch = self._norm("skills/engentic-patch/SKILL.md")
        self.assertIn("delegate to `engentic-patch`. Request a verified-commit handoff if fresh-context isolation is available.", engineer)
        self.assertIn("once none remain, settle open findings", engineer)
        branch = patch.index("Create branch `<prefix>/<short-slug>`")
        edit = patch.index("Touch only listed files")
        commit = patch.index("Commit per meaningful change")
        handoff = patch.index("return the scope note and verified `HEAD` before pushing or opening a PR")
        self.assertLess(branch, patch.index("For a new task, write one file"))
        self.assertLess(branch, edit)
        self.assertLess(patch.index("require a clean working tree"), branch)
        self.assertLess(edit, commit)
        self.assertLess(commit, handoff)
        self.assertIn("allow the resolved note as the only untracked file", patch)
        self.assertIn("When resuming with a recorded `Branch:`, require that branch before editing.", patch)
        self.assertLess(handoff, patch.index("Push and open the PR"))

    def test_patch_resolves_scope_note_from_task_source(self) -> None:
        patch = self._norm("skills/engentic-patch/SKILL.md")
        self.assertNotIn("`engentic validate resolve-plan --lane fastlane`", patch)
        self.assertIn("For a forge issue or legacy Linear key, run `engentic validate resolve-plan --lane fastlane --issue <ref>`.", patch)
        self.assertIn("For free text, derive a short kebab-case slug and run `engentic validate resolve-plan --lane fastlane --slug <slug>`.", patch)
        self.assertIn("resolve checkout identity separately if a legacy response omits it", patch)

    def test_inline_review_with_no_remediation_target_repeats_scope(self) -> None:
        review = self._norm("skills/engentic-review/SKILL.md")
        self.assertIn("only when it can find a matching report or PR review comment and the checkout is clean on the required branch", review)
        self.assertIn("fixing the findings directly and repeating the same review scope", review)

    def test_antigravity_hook_note_matches_vendor_docs(self) -> None:
        import json

        manifest = json.loads(self._norm("adapters/antigravity/manifest.json"))
        self.assertEqual(manifest["safety_hook"], "none (core-only)")
        self.assertIn("Antigravity documents tool-call hooks", manifest["notes"])
        self.assertIn("Engentic does not install an Antigravity safety-hook adapter", manifest["notes"])
        self.assertNotIn("No tool-call hook surface documented", manifest["notes"])
        getting_started = self._norm("docs/GETTING-STARTED.md")
        antigravity = next(line for line in getting_started.splitlines() if "**Antigravity**" in line)
        self.assertIn("Antigravity documents tool-call hooks", antigravity)
        self.assertIn("Engentic does not install an Antigravity safety-hook adapter", antigravity)
        self.assertIn("no safety hook, and no Tokless mapping in wave 1", antigravity)
        self.assertNotIn("No documented tool-call hook surface", antigravity)

    def test_skills_doc_matches_ecosystem_and_harnesses(self) -> None:
        doc = self._norm("docs/SKILLS.md")
        for name in self.CANONICAL:
            self.assertIn(name, doc)
        for harness in ("Claude Code", "Codex", "OpenCode", "Pi", "Antigravity", "Muse Copilot", "Cursor"):
            self.assertIn(harness, doc)
        self.assertIn("docs/SKILLS.md", self._norm("README.md"))
        self.assertIn("SKILLS.md", self._norm("docs/GETTING-STARTED.md"))


if __name__ == "__main__":
    unittest.main()
