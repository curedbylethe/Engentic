import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

from cli_test_support import run_cli

REPO = pathlib.Path(__file__).resolve().parent.parent
REQUIRED_STAGE_HEADINGS = (
    "Scope",
    "Acceptance criteria covered",
    "Dependencies",
    "Gaps resolved here",
    "Context",
    "Verification",
    "What the agent must not do",
    "Definition of done",
    "Open questions carried",
)


def run_required_validator(test, *args, **kwargs):
    return run_cli("validate", *args, **kwargs)


def assert_validator_parity(test, *args):
    return run_required_validator(test, *args)


def _git_plan_identity(repo: pathlib.Path) -> dict:
    res = run_cli("validate", "resolve-plan", "--repo-root", str(repo), "--issue", "#1", "--no-legacy")
    if res.returncode != 0:
        raise ValueError(res.stderr.strip() or res.stdout.strip())
    return json.loads(res.stdout)["identity"]


def _plan_namespace(plans: pathlib.Path, identity: dict) -> pathlib.Path:
    return plans / f"{identity['name']}-{identity['root12']}"


def _resolve_plan_path(
    plans: pathlib.Path,
    issue_ref: str | None = None,
    remote_url: str | None = None,
    *,
    lane: str = "plan",
    free_text_slug: str | None = None,
    repo_root: pathlib.Path | None = None,
) -> dict:
    args = ["validate", "resolve-plan", "--plan-root", str(plans), "--lane", lane]
    if repo_root is not None:
        args.extend(["--repo-root", str(repo_root)])
    if issue_ref is not None:
        args.extend(["--issue", issue_ref])
    if remote_url is not None:
        args.extend(["--remote", remote_url])
    if free_text_slug is not None:
        args.extend(["--slug", free_text_slug])
    res = run_cli(*args)
    if res.returncode != 0:
        raise ValueError(res.stderr.strip() or res.stdout.strip())
    return json.loads(res.stdout)


def _discover_plan_by_branch(
    plans: pathlib.Path,
    branch: str,
    remote_url: str | None = None,
    repo_root: pathlib.Path | None = None,
) -> pathlib.Path | None:
    args = ["validate", "resolve-plan", "--plan-root", str(plans), "--branch", branch]
    if repo_root is not None:
        args.extend(["--repo-root", str(repo_root)])
    if remote_url is not None:
        args.extend(["--remote", remote_url])
    res = run_cli(*args)
    if res.returncode != 0:
        raise ValueError(res.stderr.strip() or res.stdout.strip())
    data = json.loads(res.stdout)
    return pathlib.Path(data["path"])


def _migrate_plans(
    plans: pathlib.Path,
    repo_root: pathlib.Path,
    remote_url: str | None = None,
    *,
    apply: bool = False,
) -> list[dict]:
    args = ["validate", "migrate-plans", "--plan-root", str(plans), "--repo-root", str(repo_root)]
    if remote_url is not None:
        args.extend(["--remote", remote_url])
    if apply:
        args.append("--apply")
    res = run_cli(*args)
    if res.returncode != 0 and not res.stdout.strip():
        raise ValueError(res.stderr.strip())
    return json.loads(res.stdout)


def _check_plan_dir(plan: pathlib.Path, repo_root: pathlib.Path | None = None) -> list[str]:
    args = ["validate", "check-plan", str(plan)]
    if repo_root is not None:
        args.extend(["--repo-root", str(repo_root)])
    res = run_cli(*args)
    if res.returncode == 0:
        return []
    return [line for line in res.stderr.splitlines() if line.strip()]


def _check_skills_dir(skills_dir: pathlib.Path) -> list[str]:
    res = run_cli("validate", "check-skills", str(skills_dir))
    if res.returncode == 0:
        return []
    return [line for line in res.stderr.splitlines() if line.strip()]


def _lint_upstream_text(text: str) -> list[str]:
    with tempfile.NamedTemporaryFile("w", suffix=".md", encoding="utf-8", delete=False) as tf:
        tf.write(text)
        path = pathlib.Path(tf.name)
    try:
        res = run_cli("validate", "lint-upstream", str(path))
        if res.returncode == 0:
            return []
        return [line for line in res.stderr.splitlines() if line.strip()]
    finally:
        path.unlink(missing_ok=True)


def _validate_typed_artifact(kind: str, payload: dict) -> list[str]:
    with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as tf:
        json.dump(payload, tf)
        path = pathlib.Path(tf.name)
    try:
        res = run_cli("validate", "validate-artifact", kind, str(path))
        if res.returncode == 0:
            return []
        return [line for line in res.stderr.splitlines() if line.strip()]
    finally:
        path.unlink(missing_ok=True)


def _init_no_remote_repo(root: pathlib.Path) -> pathlib.Path:
    repo = root / "no-remote-repo"
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
         "commit", "--allow-empty", "-qm", "first"],
        check=True,
    )
    return repo


class TestFastlaneReview(unittest.TestCase):
    def test_branch_and_issue_resolve_same_fastlane_note(self):
        with tempfile.TemporaryDirectory() as temp:
            plans = pathlib.Path(temp)
            remote = "git@github.com:o/r.git"
            resolved = _resolve_plan_path(plans, "#5", remote, lane="fastlane")
            note = pathlib.Path(resolved["path"])
            repo_id = resolved["identity"]["repo_id"]
            note.parent.mkdir(parents=True)
            branch = "fix/small-change"
            headers = f"Repo-ID: {repo_id}\nRepo: {remote}\nSource: o/r#5\nBranch: {branch}\n"
            note.write_text(headers, encoding="utf-8")
            args = ("resolve-plan", "--plan-root", str(plans), "--remote", remote, "--branch", branch)

            def branch_result(*options):
                return run_required_validator(self, *args, "--lane", "fastlane", *options)

            branch_lookup = branch_result()
            self.assertEqual(branch_lookup.returncode, 0, branch_lookup.stderr)
            self.assertEqual(json.loads(branch_lookup.stdout)["path"], str(note))
            self.assertEqual(_resolve_plan_path(plans, "#5", remote, lane="fastlane")["path"], str(note))
            self.assertIn("No plan directory matches", run_required_validator(self, *args).stderr)

            report = note.with_name("issue-5.REVIEW-a1b2c3d.md")
            report.write_text(headers, encoding="utf-8")
            self.assertEqual(json.loads(branch_result().stdout)["path"], str(note))

            legacy = plans / "github.com" / "o" / "r" / "FASTLANE" / "PR-5.md"
            legacy.parent.mkdir(parents=True)
            legacy_headers = headers.replace(f"Branch: {branch}", "Review detail\n" * 30 + f"Branch: {branch}")
            legacy.write_text(legacy_headers, encoding="utf-8")
            self.assertIn("Ambiguous fast-lane notes", branch_result().stderr)
            self.assertEqual(json.loads(branch_result("--no-legacy").stdout)["path"], str(note))

            note.write_text(headers.replace(repo_id, "0" * 40), encoding="utf-8")
            self.assertIn("Repo-ID does not match", branch_result().stderr)
            note.write_text(headers.replace("o/r#5", "other/r#5"), encoding="utf-8")
            self.assertIn("issue belongs to another repository", branch_result().stderr)

            note.unlink()
            self.assertEqual(json.loads(branch_result().stdout)["path"], str(legacy))
            self.assertEqual(_resolve_plan_path(plans, "#5", remote, lane="fastlane")["path"], str(legacy))
            self.assertIn("No fast-lane note matches", branch_result("--no-legacy").stderr)
            legacy.write_text(headers.replace(remote, "git@github.com:other/r.git"), encoding="utf-8")
            self.assertIn("No fast-lane note matches", branch_result().stderr)

    def test_linear_fastlane_branch_uses_repo_identity_without_origin(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            repo = _init_no_remote_repo(root)
            plans = root / "plans"
            repo_id = _git_plan_identity(repo)["repo_id"]
            resolved = _resolve_plan_path(plans, "CUR-42", lane="fastlane", repo_root=repo)
            note = pathlib.Path(resolved["path"])
            note.parent.mkdir(parents=True)
            headers = f"Repo-ID: {repo_id}\nRepo: none\nSource: CUR-42\nBranch: fix/small\n"
            note.write_text(headers, encoding="utf-8")
            args = ("resolve-plan", "--plan-root", str(plans), "--repo-root", str(repo),
                    "--branch", "fix/small", "--lane", "fastlane")
            result = run_required_validator(self, *args)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["path"], str(note))

            note.write_text(headers.replace(repo_id, "0" * 40), encoding="utf-8")
            result = run_required_validator(self, *args)
            self.assertNotEqual(result.returncode, 0)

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


class TestGitPlanIdentity(unittest.TestCase):
    def test_resume_fastlane_issue_note(self):
        with tempfile.TemporaryDirectory() as temp:
            plans = pathlib.Path(temp)
            remote = "git@github.com:o/r.git"
            note = pathlib.Path(_resolve_plan_path(plans, "#5", remote, lane="fastlane")["path"])
            note.parent.mkdir(parents=True)
            note.write_text("Repo: git@github.com:o/r.git\nSource: o/r#5\n")
            self.assertEqual(_resolve_plan_path(plans, "#5", remote, lane="fastlane")["path"], str(note))
            with self.assertRaisesRegex(ValueError, "--slug"):
                _resolve_plan_path(plans, "#5", "git@github.com:fork/r.git", lane="fastlane")

    def test_cli_accepts_local_clone_origins(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            for index, origin in enumerate((str(REPO), REPO.as_uri())):
                with self.subTest(origin=origin):
                    clone = root / str(index)
                    subprocess.run(["git", "clone", "-q", "--no-checkout", origin, str(clone)], check=True)
                    for command, args in (("resolve-plan", ["--issue", "#5"]), ("migrate-plans", [])):
                        invocation = (command, "--repo-root", str(clone),
                                      "--plan-root", str(root / "plans"), *args)
                        result = run_required_validator(self, *invocation)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        output = json.loads(result.stdout)
                        if command == "resolve-plan":
                            self.assertIsNone(output["matches_remote"])
                            self.assertEqual(output["identity"]["repo_id"], _git_plan_identity(REPO)["repo_id"])
                        else:
                            self.assertEqual(output, [])
                        explicit = run_required_validator(self, *invocation, "--remote", origin)
                        self.assertEqual(explicit.returncode, 1, explicit.stdout)

    def test_namespace_ignores_longer_repository_name(self):
        with tempfile.TemporaryDirectory() as temp:
            plans = pathlib.Path(temp)
            repo = _init_no_remote_repo(plans / "src")
            identity = _git_plan_identity(repo)
            (plans / f"{identity['name']}-tools-bbbbbbbbbbbb").mkdir()
            resolved = _resolve_plan_path(plans, issue_ref="#1", repo_root=repo)
            self.assertEqual(pathlib.Path(resolved["path"]).parent, plans / f"{identity['name']}-{identity['root12']}")

    def test_migration_preserves_fastlane_review_frontmatter(self):
        with tempfile.TemporaryDirectory() as temp:
            plans = pathlib.Path(temp)
            lane = plans / "github.com" / "o" / "r" / "FASTLANE"
            lane.mkdir(parents=True)
            review = lane / "REVIEW-abcdef0.md"
            content = "---\nhead: abcdef0\n---\n\n# Review\nRepo: git@github.com:o/r.git\n"
            review.write_text(content)
            gaps = lane / "GAPS.md"
            gaps.write_text("# Gaps\n")
            note = lane / "refactor.md"
            note.write_text("Repo: git@github.com:o/r.git\nSource: refactor\n")
            remote = "git@github.com:o/r.git"
            for apply in (False, True):
                items = _migrate_plans(plans, REPO, remote, apply=apply)
                self.assertEqual([pathlib.Path(item["from"]).name for item in items], [note.name])
                self.assertEqual(review.read_text(), content)
                self.assertEqual(gaps.read_text(), "# Gaps\n")
            self.assertEqual(items[0]["action"], "moved")

    def test_branch_lookup_skips_foreign_legacy_plans(self):
        with tempfile.TemporaryDirectory() as temp:
            plans = pathlib.Path(temp)
            remote = "git@github.com:o/r.git"
            for name, metadata in (
                ("PR-other-4", "Repo: none"),
                ("PR-CUR-42", "Repo: none"),
                ("PR-r-5", "Repo: git@github.com:other/r.git\nRepo-ID: " + "b" * 40),
                ("PR-CUR-43", "Repo: git@github.com:o/r.git\nRepo-ID: " + "b" * 40),
                ("PR-r-6", "Repo: git@github.com:o/r.git"),
            ):
                candidate = plans / name
                candidate.mkdir()
                (candidate / "README.md").write_text(metadata + "\n")
                (candidate / "BRANCH").write_text("fix/demo\n")
            self.assertEqual(_discover_plan_by_branch(plans, "fix/demo", remote), plans / "PR-r-6")

    def test_migrated_bare_issue_refuses_fork(self):
        with tempfile.TemporaryDirectory() as temp:
            plans = pathlib.Path(temp)
            repo = _init_no_remote_repo(plans / "src")
            old = plans / "github.com" / "upstream" / "r" / "PR-3"
            old.mkdir(parents=True)
            (old / "README.md").write_text("Repo: git@github.com:upstream/r.git\nIssue: #3\n")
            (old / "BRANCH").write_text("fix/demo\n")
            remote = "git@github.com:upstream/r.git"
            item, = _migrate_plans(plans, repo, remote, apply=True)
            self.assertEqual(item["action"], "moved")
            self.assertEqual(_resolve_plan_path(plans, "#3", remote, repo_root=repo)["path"], item["to"])
            self.assertEqual(_discover_plan_by_branch(plans, "fix/demo", None, repo_root=repo), pathlib.Path(item["to"]))
            fork = "git@github.com:fork/r.git"
            with self.subTest(lookup="issue"), self.assertRaisesRegex(ValueError, "--slug"):
                _resolve_plan_path(plans, "#3", fork, repo_root=repo)
            with self.subTest(lookup="branch"), self.assertRaisesRegex(ValueError, "--slug"):
                _discover_plan_by_branch(plans, "fix/demo", fork, repo_root=repo)

    def test_foreign_flat_items_do_not_block_migration(self):
        with tempfile.TemporaryDirectory() as temp:
            plans = pathlib.Path(temp)
            old = plans / "github.com" / "o" / "r"
            for metadata, remote in (
                (old / "PR-3" / "README.md", "o/r"),
                (plans / "PR-r-3" / "README.md", "other/r"),
                (old / "FASTLANE" / "PR-3.md", "o/r"),
                (plans / "FASTLANE" / "r-3.md", "other/r"),
            ):
                metadata.parent.mkdir(parents=True, exist_ok=True)
                metadata.write_text(f"Repo: git@github.com:{remote}.git\nIssue: #3\n")
            remote = "git@github.com:o/r.git"
            self.assertEqual([item["action"] for item in _migrate_plans(plans, REPO, remote)], ["move", "move"])
            self.assertEqual([item["action"] for item in _migrate_plans(plans, REPO, remote, apply=True)], ["moved", "moved"])
            self.assertTrue((plans / "PR-r-3").is_dir())
            self.assertTrue((plans / "FASTLANE" / "r-3.md").is_file())
            self.assertEqual(_migrate_plans(plans, REPO, remote, apply=True), [])

    def test_branch_cli_classifies_legacy_by_full_path(self):
        with tempfile.TemporaryDirectory() as temp:
            plans = pathlib.Path(temp) / "demo"
            for directory, expected in (
                (plans / "PR-demo-1", "legacy"),
                (plans / "github.com" / "o" / "demo" / "PR-1", "legacy-namespaced"),
            ):
                with self.subTest(expected=expected):
                    directory.mkdir(parents=True)
                    (directory / "README.md").write_text("Repo: git@github.com:o/demo.git\n")
                    (directory / "BRANCH").write_text(f"{expected}\n")
                    result = run_required_validator(
                        self, "resolve-plan", "--plan-root", str(plans),
                        "--branch", expected, "--remote", "git@github.com:o/demo.git", check=True,
                    )
                    self.assertEqual(json.loads(result.stdout)["source"], expected)

    def test_migrate_plans_preview_apply_and_collision(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            repo = root / "checkout"
            repo.mkdir()
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "--allow-empty", "-qm", "first"], check=True)
            plans = root / "plans"
            old = plans / "github.com" / "o" / "r" / "PR-3"
            old.mkdir(parents=True)
            (old / "README.md").write_text("Repo: git@github.com:o/r.git\nIssue: o/r#3\n")
            remote = "git@github.com:o/r.git"
            preview = _migrate_plans(plans, repo, remote)
            self.assertEqual(preview[0]["action"], "move")
            self.assertTrue(old.is_dir())
            target = pathlib.Path(preview[0]["to"])
            target.mkdir(parents=True)
            self.assertEqual(_migrate_plans(plans, repo, remote, apply=True)[0]["action"], "target-exists")
            self.assertTrue(old.is_dir())
            target.rmdir()
            self.assertEqual(_migrate_plans(plans, repo, remote, apply=True)[0]["action"], "moved")
            self.assertFalse(old.exists())
            self.assertIn("Repo-ID: ", (target / "README.md").read_text())
            self.assertEqual(_migrate_plans(plans, repo, remote, apply=True), [])

    def test_migration_refuses_symlinked_destination_parent(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            repo = root / "checkout"
            repo.mkdir()
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "--allow-empty", "-qm", "first"], check=True)
            plans = root / "plans"
            source = plans / "github.com" / "o" / "r" / "PR-3"
            source.mkdir(parents=True)
            (source / "README.md").write_text("Repo: git@github.com:o/r.git\nIssue: #3\n")
            identity = _git_plan_identity(repo)
            outside = root / "outside"
            outside.mkdir()
            (plans / f"{identity['name']}-{identity['root12']}").symlink_to(outside, target_is_directory=True)
            result = _migrate_plans(plans, repo, "git@github.com:o/r.git", apply=True)
            self.assertNotEqual(result[0]["action"], "moved")
            self.assertTrue(source.is_dir())
            self.assertEqual(list(outside.iterdir()), [])

    def test_migration_preview_refuses_duplicate_targets(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            repo = root / "checkout"
            repo.mkdir()
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "--allow-empty", "-qm", "first"], check=True)
            plans = root / "plans"
            for path in (plans / "github.com" / "o" / "r" / "PR-3", plans / "PR-r-3"):
                path.mkdir(parents=True)
                (path / "README.md").write_text("Repo: git@github.com:o/r.git\nIssue: #3\n")
            actions = [item["action"] for item in _migrate_plans(plans, repo, "git@github.com:o/r.git")]
            self.assertEqual(actions, ["target-collision", "target-collision"])

    def test_migration_uses_research_target_header(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            repo = root / "checkout"
            repo.mkdir()
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "--allow-empty", "-qm", "first"], check=True)
            plans = root / "plans"
            reports = plans / "github.com" / "o" / "r" / "RESEARCH"
            reports.mkdir(parents=True)
            (reports / "good.md").write_text("Target: o/r@" + "a" * 40 + "\n")
            (reports / "foreign.md").write_text("Target: other/r@" + "a" * 40 + "\n")
            args = ("migrate-plans", "--plan-root", str(plans), "--repo-root", str(repo),
                    "--remote", "git@github.com:o/r.git")
            preview = assert_validator_parity(self, *args)
            self.assertEqual(preview.returncode, 0)
            refused, expected = json.loads(preview.stdout)
            self.assertEqual([refused["action"], expected["action"]], ["repo-mismatch", "move"])
            good = reports / "good.md"
            original = good.read_bytes()
            target = pathlib.Path(expected["to"])
            self.assertFalse(target.exists())

            applied = run_required_validator(self, *args, "--apply")
            self.assertEqual(applied.returncode, 1)
            self.assertEqual(json.loads(applied.stdout), [refused, expected | {"action": "moved"}])
            self.assertTrue((reports / "foreign.md").exists())
            self.assertFalse(good.exists())
            repo_id = _git_plan_identity(repo)["repo_id"]
            self.assertEqual(target.read_bytes(), f"Repo-ID: {repo_id}\n".encode() + original)

    def test_namespace_reuses_suffix_and_detects_changed_history(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            repo = _init_no_remote_repo(root / "src")
            identity = _git_plan_identity(repo)
            plans = root / "plans"
            plans.mkdir()
            existing = plans / ("oldname-" + identity["root12"])
            existing.mkdir()
            res_existing = _resolve_plan_path(plans, issue_ref="#1", repo_root=repo)
            self.assertEqual(pathlib.Path(res_existing["path"]).parent, existing)
            existing.rmdir()
            (plans / f"{identity['name']}-{'b' * 12}").mkdir()
            with self.assertRaisesRegex(ValueError, "history|History"):
                _resolve_plan_path(plans, issue_ref="#1", repo_root=repo)
            res_new = json.loads(run_cli(
                "validate", "resolve-plan", "--plan-root", str(plans), "--repo-root", str(repo),
                "--issue", "#1", "--new-identity",
            ).stdout)
            self.assertEqual(pathlib.Path(res_new["path"]).parent, plans / f"{identity['name']}-{identity['root12']}")

    def test_legacy_namespaced_discovery_is_read_only(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            old = root / "github.com" / "o" / "r" / "PR-7"
            old.mkdir(parents=True)
            (old / "README.md").write_text("Repo: git@github.com:o/r.git\nIssue: o/r#7\n")
            before = list(root.rglob("*"))
            result = _resolve_plan_path(root, issue_ref="#7", remote_url="git@github.com:o/r.git")
            self.assertEqual(result["source"], "legacy-namespaced")
            self.assertEqual(result["path"], str(old))
            self.assertEqual(list(root.rglob("*")), before)

    def test_check_plan_accepts_identity_without_remote_header(self):
        with tempfile.TemporaryDirectory() as temp:
            plan = _write_plan(pathlib.Path(temp), _stage_text("- a", "Context", "- c\n"))
            (plan / "README.md").write_text("Repo-ID: " + "a" * 40 + "\nIssue: #1\nGaps: none\nOpen questions: none\n")
            self.assertFalse(any("header" in error for error in _check_plan_dir(plan)))
            (plan / "README.md").write_text("Repo-ID: bad\nIssue: #1\nGaps: none\nOpen questions: none\n")
            self.assertTrue(any("invalid 'Repo-ID:'" in error for error in _check_plan_dir(plan)))

    def test_plan_paths_without_remote(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = pathlib.Path(temp) / "repo"
            repo.mkdir()
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "--allow-empty", "-qm", "first"], check=True)
            plans = pathlib.Path(temp) / "plans"
            result = _resolve_plan_path(plans, issue_ref="#5", repo_root=repo)
            self.assertEqual(pathlib.Path(result["path"]).name, "issue-5")
            self.assertEqual(result["issue_header"], "#5")
            self.assertEqual(pathlib.Path(_resolve_plan_path(plans, lane="plan", free_text_slug="idea", repo_root=repo)["path"]).name, "idea")
            self.assertEqual(pathlib.Path(_resolve_plan_path(plans, lane="fastlane", issue_ref="#5", repo_root=repo)["path"]).name, "issue-5.md")
            self.assertEqual(pathlib.Path(_resolve_plan_path(plans, lane="research", free_text_slug="idea", repo_root=repo)["path"]).name, "idea.md")
            plan = pathlib.Path(result["path"])
            plan.mkdir(parents=True)
            (plan / "README.md").write_text(f"Repo-ID: {result['identity']['repo_id']}\nIssue: upstream/repo#5\n")
            (plan / "BRANCH").write_text("feature/test\n")
            self.assertEqual(_discover_plan_by_branch(plans, "feature/test", None, repo), plan)
            with self.assertRaisesRegex(ValueError, "--slug"):
                _resolve_plan_path(plans, issue_ref="#5", remote_url="git@github.com:fork/repo.git", repo_root=repo)
            with self.assertRaisesRegex(ValueError, "--slug"):
                _discover_plan_by_branch(plans, "feature/test", "git@github.com:fork/repo.git", repo)
            for reference in (("--issue", "#5"), ("--branch", "feature/test")):
                args = ("resolve-plan", "--plan-root", str(plans), "--repo-root", str(repo), *reference)
                refused = assert_validator_parity(self, *args, "--remote", "git@github.com:fork/repo.git")
                self.assertEqual(refused.returncode, 1)
                self.assertIn("--slug", refused.stderr)
                accepted = assert_validator_parity(self, *args, "--remote", "git@github.com:upstream/repo.git")
                self.assertEqual(json.loads(accepted.stdout)["path"], str(plan))
            self.assertEqual(_resolve_plan_path(plans, issue_ref="#5", remote_url="git@github.com:upstream/repo.git", repo_root=repo)["path"], str(plan))
            with self.assertRaises(ValueError):
                _resolve_plan_path(plans, lane="plan", free_text_slug="issue-5", repo_root=repo)

    def test_clone_worktree_move_and_shallow(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            repo = root / "repo"
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            for message in ("first", "second"):
                subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "--allow-empty", "-qm", message], check=True)
            expected = _git_plan_identity(repo)["repo_id"]
            clone, worktree, shallow = root / "clone", root / "worktree", root / "shallow"
            subprocess.run(["git", "clone", "-q", str(repo), str(clone)], check=True)
            subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", str(worktree)], check=True)
            subprocess.run(["git", "clone", "-q", "--depth", "1", repo.as_uri(), str(shallow)], check=True)
            self.assertEqual(_git_plan_identity(clone)["repo_id"], expected)
            self.assertEqual(_git_plan_identity(worktree)["name"], "repo")
            self.assertEqual(_git_plan_identity(worktree)["repo_id"], expected)

            plans = root / "plans"

            def resolve(checkout, *flags):
                return assert_validator_parity(
                    self, "resolve-plan", "--plan-root", str(plans),
                    "--repo-root", str(checkout), "--issue", "#5", *flags,
                )

            clone_plan = json.loads(resolve(clone).stdout)
            pathlib.Path(clone_plan["path"]).parent.mkdir(parents=True)
            worktree_plan = json.loads(resolve(worktree).stdout)
            self.assertEqual(worktree_plan["identity"]["repo_id"], expected)
            self.assertEqual(worktree_plan["path"], clone_plan["path"])
            moved = root / "moved"
            shutil.move(clone, moved)
            self.assertEqual(_git_plan_identity(moved)["repo_id"], expected)
            self.assertEqual(json.loads(resolve(moved).stdout)["path"], clone_plan["path"])
            with self.assertRaisesRegex(ValueError, "unshallow"):
                _git_plan_identity(shallow)
            unpinned = resolve(shallow)
            self.assertEqual(unpinned.returncode, 1)
            self.assertIn("unshallow", unpinned.stderr)
            overlay = shallow / ".agents" / "workflow.md"
            overlay.parent.mkdir()
            overlay.write_text("## Identity\n- Repo-ID: " + expected + "\n")
            self.assertEqual(_git_plan_identity(shallow)["repo_id"], expected)
            pinned = json.loads(resolve(shallow).stdout)
            self.assertEqual(pinned["identity"]["source"], "pinned")
            self.assertEqual(pinned["path"], clone_plan["path"])

            pathlib.Path(clone_plan["path"]).parent.rmdir()
            (plans / ("repo-" + "0" * 12)).mkdir()
            changed = resolve(repo)
            self.assertEqual(changed.returncode, 1)
            self.assertIn("History root changed", changed.stderr)
            self.assertEqual(json.loads(resolve(repo, "--new-identity").stdout)["identity"]["repo_id"], expected)

    def test_root_identity_and_pin(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = pathlib.Path(temp) / "repo"
            repo.mkdir()
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            with self.assertRaisesRegex(ValueError, "Repo-ID"):
                _git_plan_identity(repo)
            overlay = repo / ".agents" / "workflow.md"
            overlay.parent.mkdir()
            overlay.write_text("## Identity\n- Repo-ID: " + "a" * 40 + "\n")
            self.assertEqual(_git_plan_identity(repo)["repo_id"], "a" * 40)
            overlay.unlink()
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "--allow-empty", "-qm", "first"], check=True)
            identity = _git_plan_identity(repo)
            self.assertEqual(len(identity["repo_id"]), 40)
            self.assertEqual(identity["source"], "git")
            overlay.write_text("## Identity\n- Repo-ID: " + "a" * 40 + "\n")
            self.assertEqual(_git_plan_identity(repo)["repo_id"], "a" * 40)
            overlay.write_text("## Identity\n- Repo-ID: invalid\n")
            with self.assertRaisesRegex(ValueError, "Repo-ID"):
                _git_plan_identity(repo)


def _stage_text(scope_line: str, context_heading: str, context_lines: str, tail: str = "") -> str:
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
        f"{tail}"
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


class TestValidatorCLIParity(unittest.TestCase):
    def test_identity_url_and_reference_corpus(self):
        cases = (
            ("git@github.com:Owner/Repo.git", "#3"),
            ("https://GITHUB.COM:443/OWNER/REPO.git", "OWNER/REPO#0003"),
            ("ssh://git@git.example:2222/owner/team/repo.git", "owner/team/repo#3"),
            ("git@git.example:owner/team/repo.git", "https://git.example/owner/team/repo/issues/3"),
            ("https://git.example/owner/team/repo", "https://git.example/owner/team/repo/-/issues/3"),
            ("https://git.example/Owner/Repo", "https://git.example/other/repo/issues/3"),
            ("https://github.com/o/r?param=yes#fragment", "#3"),
            ("https://github.com/o/r%2Egit", "#3"),
            ("git@github.com:o/../r.git", "#3"),
            ("https://[::1]:80/o/r", "#3"),
            ("https://user[foo@github.com/o/r", "#3"),
            ("https://user／foo@github.com/o/r", "#3"),
            ("https://user℀foo@github.com/o/r", "#3"),
            ("https://user%2Ffoo@github.com/o/r", "#3"),
            ("https://github.com/o/r", "https://user]foo@github.com/o/r/issues/3"),
            ("https://github.com/o/r", "https://user＠foo@github.com/o/r/issues/3"),
            ("ssh://git@git.example/o/r.git", "https://git.example/o/r/issues/3?query=yes#comment"),
            ("https://github.com/o/r", "https://api.github.com/repos/o/r/issues/3"),
            ("https://github.com/o/r", "https://github.com/o/r/pull/3"),
            ("https://github.com/o/r", "CUR-42"),
        )
        with tempfile.TemporaryDirectory() as temp:
            for remote, issue in cases:
                with self.subTest(remote=remote, issue=issue):
                    assert_validator_parity(
                        self,
                        "resolve-plan", "--plan-root", temp, "--repo-root", str(REPO),
                        "--remote", remote, "--issue", issue,
                    )

    def test_validator_diagnostics(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            note = root / "note.md"
            note.write_text("Use STAGE-01 from OPEN-QUESTIONS.md.\n")
            assert_validator_parity(self, "lint-upstream", str(note))
            note.write_text("Ship SHA-256 support.\n")
            assert_validator_parity(self, "lint-upstream", str(note))
            assert_validator_parity(self, "check-skills", str(REPO / "skills"))
            broken_skill = root / "bad" / "SKILL.md"
            broken_skill.parent.mkdir()
            broken_skill.write_text("---\nname: different\n---\n")
            assert_validator_parity(self, "check-skills", str(root))
            for kind, data in (
                ("handoff", {"head_sha": "NOT_HEX"}),
                ("decisions", {"decisions": [None]}),
                ("aporia-proposal", {"approved": True}),
                ("eval-fixture", {"expected": []}),
            ):
                with self.subTest(kind=kind):
                    artifact = root / "artifact.json"
                    artifact.write_text(json.dumps(data))
                    assert_validator_parity(self, "validate-artifact", kind, str(artifact))
            checkout = _write_checkout(root)
            plan = _write_plan(root, _stage_text(
                "`gone/thing.py` exclusive to this stage.",
                "Context",
                "`absent/place.go:2`\n",
            ))
            assert_validator_parity(self, "check-plan", str(plan))
            assert_validator_parity(self, "check-plan", "--repo-root", str(checkout), str(plan))
            readme = plan / "README.md"
            readme.write_text("")
            empty = assert_validator_parity(self, "check-plan", str(plan))
            self.assertIn("README.md missing 'Issue:' header", empty.stderr)
            readme.unlink()
            absent = assert_validator_parity(self, "check-plan", str(plan))
            self.assertIn("Missing required plan file: README.md", absent.stderr)
            self.assertNotIn("README.md missing", absent.stderr)

    def test_migration_preview_apply_and_no_replace(self):
        remote = "git@github.com:o/r.git"
        with tempfile.TemporaryDirectory() as temp:
            plans = pathlib.Path(temp)
            source = plans / "github.com" / "o" / "r" / "PR-3"
            source.mkdir(parents=True)
            content = b"Repo: git@github.com:o/r.git\nIssue: o/r#3\n"
            (source / "README.md").write_bytes(content)
            args = ("migrate-plans", "--plan-root", temp, "--repo-root", str(REPO), "--remote", remote)
            preview = assert_validator_parity(self, *args)
            item, = json.loads(preview.stdout)
            self.assertEqual(item["action"], "move")
            self.assertEqual((source / "README.md").read_bytes(), content)
            target = pathlib.Path(item["to"])
            self.assertFalse(target.exists())

            for invalid_options in (("-apply",), ("--apply", "--")):
                invalid = run_required_validator(self, *args, *invalid_options)
                self.assertEqual(invalid.returncode, 2, invalid.stderr)
                self.assertFalse(target.exists())
                self.assertEqual((source / "README.md").read_bytes(), content)

            for malformed in ("https://user[foo@github.com/o/r", "https://user／foo@github.com/o/r"):
                bad_args = (*args[:-1], malformed, "--apply")
                refused = assert_validator_parity(self, *bad_args)
                self.assertEqual(refused.returncode, 1)
                self.assertFalse(target.exists())
                self.assertEqual((source / "README.md").read_bytes(), content)

            target.mkdir(parents=True)
            sentinel = target / "keep"
            sentinel.write_bytes(b"existing destination")
            blocked = assert_validator_parity(self, *args, "--apply")
            self.assertEqual(blocked.returncode, 1)
            self.assertEqual(sentinel.read_bytes(), b"existing destination")
            self.assertEqual((source / "README.md").read_bytes(), content)
            sentinel.unlink()
            target.rmdir()

            moved = run_required_validator(self, *args, "--apply", check=True)
            self.assertEqual(json.loads(moved.stdout)[0]["action"], "moved")
            self.assertFalse(source.exists())
            self.assertIn("Repo-ID:", (target / "README.md").read_text(encoding="utf-8"))
            assert_validator_parity(self, *args)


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
    def test_lint_upstream_flags_local_paths_and_allows_public_tokens(self) -> None:
        clean = "Verified SHA-256 and UTF-8 handling in PR #12.\n"
        self.assertEqual(_lint_upstream_text(clean), [])
        dirty = "See ~/local and /Users/alice/foo plus REVIEW-abc123.md and CUR-42.\n"
        errs = _lint_upstream_text(dirty)
        self.assertGreaterEqual(len(errs), 4)

    def test_check_skills_passes_repo_skills(self) -> None:
        self.assertEqual(_check_skills_dir(REPO / "skills"), [])

    def test_check_plan_detects_cycles_and_exclusive_conflicts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td)
            (p / "README.md").write_text("Repo: git@github.com:o/r.git\nIssue: #1\n")
            (p / "GAPS.md").write_text("# Gaps\n")
            (p / "OPEN-QUESTIONS.md").write_text("# Open Questions\n")
            body_tpl = (
                "# Stage {n}\nrequires: stage {dep}\n"
                "## Scope\n`shared.py` exclusive\n"
                "## Acceptance criteria covered\n- a\n"
                "## Dependencies\n- d\n"
                "## Gaps resolved here\n- g\n"
                "## Context\n- c\n"
                "## Verification\n- v\n"
                "## What the agent must not do\n- x\n"
                "## Definition of done\n- d\n"
                "## Open questions carried\n- o\n"
            )
            (p / "STAGE-01-a.md").write_text(body_tpl.format(n="01", dep="02"))
            (p / "STAGE-02-b.md").write_text(body_tpl.format(n="02", dep="01"))
            errs = _check_plan_dir(p)
            self.assertTrue(any("Cyclic stage dependency" in e for e in errs))
            assert_validator_parity(self, "check-plan", str(p))

            # Remove cycle -> now exclusive conflict on shared.py should surface
            (p / "STAGE-01-a.md").write_text(body_tpl.format(n="01", dep="none"))
            (p / "STAGE-02-b.md").write_text(body_tpl.format(n="02", dep="none"))
            errs2 = _check_plan_dir(p)
            self.assertTrue(any("exclusive file ownership conflict" in e for e in errs2))
            assert_validator_parity(self, "check-plan", str(p))

    def test_check_plan_gaps_and_questions_optional_behind_readme_markers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td)
            header = "Repo: git@github.com:o/r.git\nIssue: #1\nStages: STAGE-01\n"
            sections = "".join(f"## {h}\n- x\n" for h in REQUIRED_STAGE_HEADINGS)
            (p / "STAGE-01-a.md").write_text("# Stage 01\nrequires: none\n" + sections)
            (p / "README.md").write_text(header + "Gaps: none\nOpen questions: None.\n")
            self.assertEqual(_check_plan_dir(p), [])

            # "none" in unrelated prose is not a marker.
            (p / "README.md").write_text(header + "Open questions: none\nWe found none of the gaps: none.\n")
            errs = _check_plan_dir(p)
            self.assertEqual(len(errs), 1)
            self.assertIn("GAPS.md", errs[0])

            (p / "README.md").write_text(header + "Gaps: none\n")
            errs = _check_plan_dir(p)
            self.assertEqual(len(errs), 1)
            self.assertIn("OPEN-QUESTIONS.md", errs[0])

            # A paragraph after the heading is not a declaration.
            (p / "README.md").write_text(header + "Open questions:\n\nNone of the migration decisions are resolved.\n")
            errs = _check_plan_dir(p)
            self.assertEqual(len(errs), 2)
            self.assertTrue(any("GAPS.md" in e for e in errs))
            self.assertTrue(any("OPEN-QUESTIONS.md" in e for e in errs))

            # Files present: no marker needed (plans written before the markers).
            (p / "README.md").write_text(header)
            (p / "GAPS.md").write_text("# Gaps\n")
            (p / "OPEN-QUESTIONS.md").write_text("# Open Questions\n")
            self.assertEqual(_check_plan_dir(p), [])

            # An artifact that exists overrides the README declaration; each file is reported on its own.
            (p / "README.md").write_text(header + "Gaps: none\nOpen questions: none\n")
            errs = _check_plan_dir(p)
            self.assertEqual(len(errs), 2)
            self.assertTrue(any("GAPS.md exists" in e and "delete the README line" in e for e in errs))
            self.assertTrue(any("OPEN-QUESTIONS.md exists" in e for e in errs))

    def test_check_plan_handles_plural_deps_transitive_order_and_shared_conflicts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td)
            (p / "README.md").write_text("Repo: git@github.com:o/r.git\nIssue: #1\n")
            (p / "GAPS.md").write_text("# Gaps\n")
            (p / "OPEN-QUESTIONS.md").write_text("# Open Questions\n")
            tpl = (
                "# Stage {n}\nrequires: {dep}\n"
                "## Scope\n`{fname}` {mode}\n"
                "## Acceptance criteria covered\n- a\n"
                "## Dependencies\n- d\n"
                "## Gaps resolved here\n- g\n"
                "## Context\n- c\n"
                "## Verification\n- v\n"
                "## What the agent must not do\n- x\n"
                "## Definition of done\n- d\n"
                "## Open questions carried\n- o\n"
            )
            # Transitive chain STAGE-01 <- STAGE-02 <- STAGE-03 (plural/hyphenated refs): NO conflict
            (p / "STAGE-01-a.md").write_text(tpl.format(n="01", dep="none", fname="core.py", mode="exclusive"))
            (p / "STAGE-02-b.md").write_text(tpl.format(n="02", dep="STAGE-01", fname="mid.py", mode="shared"))
            (p / "STAGE-03-c.md").write_text(tpl.format(n="03", dep="stages 1, 2", fname="core.py", mode="exclusive"))
            self.assertEqual(_check_plan_dir(p), [])

            assert_validator_parity(self, "check-plan", str(p))

            # Parallel shared file edit without dependency MUST conflict
            (p / "STAGE-04-d.md").write_text(tpl.format(n="04", dep="none", fname="mid.py", mode="shared"))
            errs = _check_plan_dir(p)
            self.assertTrue(any("shared file ownership conflict" in e and "mid.py" in e for e in errs))
            assert_validator_parity(self, "check-plan", str(p))

    def test_check_plan_repo_root_resolves_stage_citations(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            checkout = _write_checkout(base)
            plan_holder = base / "plans"
            plan_holder.mkdir()

            def check(stage: str) -> list[str]:
                (plan_holder / "plan" / "STAGE-01-a.md").write_text(stage)
                return _check_plan_dir(plan_holder / "plan", checkout)

            # Without the argument, a missing citation is not checked.
            missing_scope = _stage_text("`gone/thing.py` exclusive to this stage.", "Context", "")
            plan = _write_plan(plan_holder, missing_scope)
            self.assertEqual(_check_plan_dir(plan), [])

            # Existing paths and new files under an existing directory pass.
            self.assertEqual(
                check(_stage_text(
                    "`pkg/tool.py` exclusive to this stage.",
                    "Context",
                    "- `pkg/tool.py:12`\n- `pkg/tool.py#L1-L4`\n- `notes/new.md`\n",
                )),
                [],
            )

            # A missing parent is reported with the stage filename and raw citation.
            errs = check(_stage_text("`gone/thing.py` exclusive to this stage.", "Context", ""))
            self.assertEqual(len(errs), 1)
            self.assertIn("STAGE-01-a.md", errs[0])
            self.assertIn("gone/thing.py", errs[0])
            self.assertIn("does not resolve", errs[0])

            # The long Context heading is recognized, and a missing citation is reported there.
            errs = check(_stage_text(
                "`pkg/tool.py` exclusive to this stage.",
                "Context the implementing agent needs",
                "- `gone/ctx.py`\n",
            ))
            self.assertEqual(len(errs), 1)
            self.assertIn("gone/ctx.py", errs[0])

            # A parent that is a file does not satisfy the immediate-parent rule.
            errs = check(_stage_text("`pkg/tool.py` exclusive to this stage.", "Context", "- `blocker.py/inner.py`\n"))
            self.assertEqual(len(errs), 1)
            self.assertIn("blocker.py/inner.py", errs[0])

            # Ignored forms: URLs, placeholders, globs, absolute, home-relative, escaping, drive paths.
            ignored = (
                "- `https://example.com/gone/url.py`\n"
                "- `<plan-root>/gone/placeholder.py`\n"
                "- `gone/*.py`\n"
                "- `/gone/abs.py`\n"
                "- `~/gone/home.py`\n"
                "- `../outside.py`\n"
                "- `C:/gone/drive.py`\n"
                "- `pkg/tool.py`\n"
            )
            self.assertEqual(check(_stage_text("`pkg/tool.py` exclusive to this stage.", "Context", ignored)), [])

            # A citation after the Context section is out of scope.
            tail = "## Later\n- `gone/after.py`\n"
            self.assertEqual(check(_stage_text("`pkg/tool.py` exclusive to this stage.", "Context", "", tail)), [])

            # Two citations on one line: only the missing one is reported.
            errs = check(_stage_text(
                "`pkg/tool.py` exclusive to this stage.",
                "Context",
                "- `pkg/tool.py` and `gone/two.py`\n",
            ))
            self.assertEqual(len(errs), 1)
            self.assertIn("gone/two.py", errs[0])

            # A citation seen as both ownership and context on one line yields one diagnostic.
            duplicate = "- `gone/dup.py` exclusive to this stage.\n"
            errs = check(_stage_text("`pkg/tool.py` exclusive to this stage.", "Context", duplicate))
            self.assertEqual(len(errs), 1)

            # A fenced block's `#` comment does not end Context scanning.
            fenced = "```bash\n# deploy note\n```\n- `gone/after_fence.py`\n"
            errs = check(_stage_text("`pkg/tool.py` exclusive to this stage.", "Context", fenced))
            self.assertEqual(len(errs), 1)
            self.assertIn("gone/after_fence.py", errs[0])

            # A path that exists only in the working directory fails against the checkout.
            errs = check(_stage_text("`pkg/tool.py` exclusive to this stage.", "Context", "- `contracts/PLAN-FORMAT.md`\n"))
            self.assertEqual(len(errs), 1)
            self.assertIn("contracts/PLAN-FORMAT.md", errs[0])

            # `./` command invocations are not cited paths.
            commands = (
                "- `./install.sh --dry-run --home /tmp/test`\n"
                "- `./pkg/tool.py check-plan plans/demo`\n"
                "- `./pkg/tool.py`\n"
            )
            self.assertEqual(check(_stage_text("`pkg/tool.py` exclusive to this stage.", "Context", commands)), [])

            # A `./` path containing spaces is still checked.
            errs = check(_stage_text("`pkg/tool.py` exclusive to this stage.", "Context", "- `./space dir/file.md`\n"))
            self.assertEqual(len(errs), 1)
            self.assertIn("space dir/file.md", errs[0])

    def test_check_plan_cli_repo_root_flag(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            checkout = _write_checkout(base)
            plan = _write_plan(base, _stage_text("`gone/thing.py` exclusive to this stage.", "Context", ""))
            legacy = run_required_validator(self, "check-plan", str(plan))
            self.assertEqual(legacy.returncode, 0)
            self.assertIn("check-plan: PASS", legacy.stdout)
            self.assertEqual(legacy.stderr, "")

            flagged = run_required_validator(self, "check-plan", str(plan), "--repo-root", str(checkout))
            self.assertEqual(flagged.returncode, 1)
            self.assertIn("gone/thing.py", flagged.stderr)

            invalid = run_required_validator(self, "check-plan", str(plan), "--repo-root", str(base / "absent"))
            self.assertEqual(invalid.returncode, 1)
            self.assertIn("Repository root is not a directory", invalid.stderr)

            # A relative root resolves from the caller's working directory.
            workdir = base / "work"
            workdir.mkdir()
            relative = run_required_validator(
                self, "check-plan", str(plan), "--repo-root",
                os.path.relpath(checkout, workdir), cwd=workdir,
            )
            self.assertEqual(relative.returncode, 1)
            self.assertIn("gone/thing.py", relative.stderr)

    def test_typed_artifact_validators(self) -> None:
        self.assertEqual(
            _validate_typed_artifact(
                "handoff",
                {
                    "repo": "o/r",
                    "branch": "feat/x",
                    "head_sha": "abcdef1",
                    "active_stage": "STAGE-01",
                    "verification_status": "pass",
                    "next_exact_step": "run review",
                },
            ),
            [],
        )
        self.assertTrue(_validate_typed_artifact("handoff", {"head_sha": "NOT_HEX"}))
        self.assertEqual(
            _validate_typed_artifact(
                "aporia-proposal",
                {
                    "classification": "aporia-candidate",
                    "scope_tag": "UI",
                    "rule_text": "Keep focus ring 2px",
                    "rationale": "Accessibility",
                    "evidence": ["session-1"],
                    "approved": False,
                },
            ),
            [],
        )
        self.assertTrue(
            _validate_typed_artifact(
                "aporia-proposal",
                {
                    "classification": "aporia-candidate",
                    "scope_tag": "UI",
                    "rule_text": "x",
                    "rationale": "y",
                    "evidence": ["e"],
                    "approved": True,
                },
            )
        )

    def test_plan_identity_separates_forks_and_equates_ssh_https(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            p1 = _resolve_plan_path(root, issue_ref="#42", remote_url="git@github.com:curedbylethe/cmux.git")
            p2 = _resolve_plan_path(root, issue_ref="#42", remote_url="https://github.com/CuredByLethe/cmux/")
            p3 = _resolve_plan_path(root, issue_ref="#42", remote_url="ssh://git@github.com:22/curedbylethe/cmux.git")
            fork = _resolve_plan_path(root, issue_ref="#42", remote_url="https://github.com/another-owner/cmux.git")
            self.assertEqual(p1["path"], p2["path"])
            self.assertEqual(p1["path"], p3["path"])
            self.assertEqual(p1["path"], fork["path"])
            self.assertNotEqual(p1["issue_header"], fork["issue_header"])
            self.assertEqual(p1["path"], str(_plan_namespace(root, _git_plan_identity(REPO)) / "issue-42"))
            self.assertEqual(fork["path"], str(_plan_namespace(root, _git_plan_identity(REPO)) / "issue-42"))

            # Custom forge host with non-default port and nested groups
            gitea = _resolve_plan_path(
                root,
                issue_ref="https://git.corp.example:3000/team/sub/cmux/issues/7",
                remote_url="https://git.corp.example:3000/team/sub/cmux.git",
            )
            self.assertEqual(
                gitea["path"],
                str(_plan_namespace(root, _git_plan_identity(REPO)) / "issue-7"),
            )

            # Fast-lane free text and legacy Linear key
            fl = _resolve_plan_path(
                root,
                remote_url="git@github.com:curedbylethe/cmux.git",
                lane="fastlane",
                free_text_slug="fix-parser",
            )
            self.assertEqual(fl["path"], str(_plan_namespace(root, _git_plan_identity(REPO)) / "FASTLANE" / "fix-parser.md"))
            lin = _resolve_plan_path(root, issue_ref="CUR-42")
            self.assertEqual(lin["path"], str(root / "PR-CUR-42"))

    def test_research_report_path_reuses_canonical_repository_identity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            remote = "git@github.com:curedbylethe/cmux.git"
            legacy = root / "FASTLANE" / "cmux-retry-policy.md"
            legacy.parent.mkdir()
            legacy.write_text(f"Repo: {remote}\n", encoding="utf-8")
            options = {"remote_url": remote, "free_text_slug": "retry-policy"}

            result = _resolve_plan_path(root, lane="research", **options)

            expected = _plan_namespace(root, _git_plan_identity(REPO)) / "RESEARCH" / "retry-policy.md"
            self.assertEqual(result["path"], str(expected))
            self.assertEqual(result["canonical_path"], str(expected))
            self.assertEqual(result["kind"], "forge-research")
            self.assertEqual(result["lane"], "research")
            self.assertEqual(result["source"], "canonical")
            self.assertEqual(result["identity"]["canonical_id"], "github.com/curedbylethe/cmux")
            self.assertFalse(expected.parent.exists())

            for overrides in (
                {"free_text_slug": "../x"},
                {"free_text_slug": "Retry-policy"},
                {"free_text_slug": None},
                {"remote_url": "not-a-remote"},
            ):
                with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                    _resolve_plan_path(root, lane="research", **(options | overrides))
            for issue_ref in ("#42", "CUR-42"):
                with self.subTest(issue_ref=issue_ref), self.assertRaisesRegex(
                    ValueError, r"Standalone research uses --lane research --slug.*issue-<N>/RESEARCH\.md"
                ):
                    _resolve_plan_path(root, issue_ref=issue_ref, lane="research", **options)

    def test_plan_identity_rejects_malformed_and_traversal_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            for bad_remote in [
                "",
                "not-a-remote",
                "https://github.com/onlyowner",
                "https://github.com/../evil/repo.git",
                "git@github.com:owner/../../etc.git",
                "ftp://github.com/owner/repo.git",
                "https://github.com/owner/repo\nnewline.git",
            ]:
                if bad_remote == "":
                    res = run_cli("validate", "resolve-plan", "--plan-root", str(root), "--issue", "#1", "--remote", "")
                    if res.returncode != 0:
                        continue
                with self.assertRaises(ValueError, msg=f"Should reject {bad_remote!r}"):
                    _resolve_plan_path(root, issue_ref="#1", remote_url=bad_remote)
            with self.assertRaises(ValueError):
                _resolve_plan_path(
                    root,
                    remote_url="git@github.com:o/r.git",
                    lane="fastlane",
                    free_text_slug="../escape",
                )

    def test_legacy_flat_plan_discovery_checks_repo_and_issue_match(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            legacy = root / "PR-cmux-42"
            legacy.mkdir()
            (legacy / "README.md").write_text(
                "Repo: https://github.com/curedbylethe/cmux.git\nIssue: #42\n",
                encoding="utf-8",
            )
            # Same repo via SSH discovers legacy flat plan read-only
            matched = _resolve_plan_path(root, issue_ref="#42", remote_url="git@github.com:curedbylethe/cmux.git")
            self.assertEqual(matched["source"], "legacy")
            self.assertEqual(matched["path"], str(legacy))
            self.assertEqual(matched["canonical_path"], str(_plan_namespace(root, _git_plan_identity(REPO)) / "issue-42"))

            # Different fork hitting same legacy flat path fails with clear diagnostic
            with self.assertRaises(ValueError):
                _resolve_plan_path(root, issue_ref="#42", remote_url="git@github.com:other-owner/cmux.git")

            # Branch discovery resolves unique match and rejects ambiguity
            (legacy / "BRANCH").write_text("fix/demo\n", encoding="utf-8")
            found = _discover_plan_by_branch(root, "fix/demo", "git@github.com:curedbylethe/cmux.git")
            self.assertEqual(found, legacy)
            canonical = root / "github.com" / "curedbylethe" / "cmux" / "PR-42"
            canonical.mkdir(parents=True)
            (canonical / "README.md").write_text(
                "Repo: git@github.com:curedbylethe/cmux.git\nIssue: #42\n",
                encoding="utf-8",
            )
            (canonical / "BRANCH").write_text("fix/demo\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                _discover_plan_by_branch(root, "fix/demo", "git@github.com:curedbylethe/cmux.git")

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

    def test_check_plan_rejects_unknown_deps_duplicate_ids_self_deps_and_malformed_syntax(self) -> None:
        tpl = (
            "# Stage {n}\n{dep_line}\n"
            "## Scope\n`{fname}` {mode}\n"
            "## Acceptance criteria covered\n- a\n"
            "## Dependencies\n- d\n"
            "## Gaps resolved here\n- g\n"
            "## Context\n- c\n"
            "## Verification\n- v\n"
            "## What the agent must not do\n- x\n"
            "## Definition of done\n- d\n"
            "## Open questions carried\n- o\n"
        )
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td)
            (p / "README.md").write_text(
                "Repo: git@github.com:o/r.git\nIssue: #1\n\n## Stages\n- STAGE-01-alpha.md\n",
                encoding="utf-8",
            )
            (p / "GAPS.md").write_text("# Gaps\n", encoding="utf-8")
            (p / "OPEN-QUESTIONS.md").write_text("# Open Questions\n", encoding="utf-8")

            # Unknown dependency stage 99
            (p / "STAGE-01-alpha.md").write_text(
                tpl.format(n="01", dep_line="requires: stage 99", fname="a.py", mode="exclusive"),
                encoding="utf-8",
            )
            errs = _check_plan_dir(p)
            self.assertTrue(any("unknown dependency STAGE-99" in e for e in errs), errs)

            # Self-dependency
            (p / "STAGE-01-alpha.md").write_text(
                tpl.format(n="01", dep_line="requires: stage 1", fname="a.py", mode="exclusive"),
                encoding="utf-8",
            )
            errs = _check_plan_dir(p)
            self.assertTrue(any("self-dependency on STAGE-01" in e for e in errs), errs)

            # Malformed dependency declaration
            (p / "STAGE-01-alpha.md").write_text(
                tpl.format(n="01", dep_line="requires: banana", fname="a.py", mode="exclusive"),
                encoding="utf-8",
            )
            errs = _check_plan_dir(p)
            self.assertTrue(any("Malformed dependency declaration" in e for e in errs), errs)

            # Duplicate numeric stage ID regardless of slug
            (p / "STAGE-01-alpha.md").write_text(
                tpl.format(n="01", dep_line="requires: none", fname="a.py", mode="exclusive"),
                encoding="utf-8",
            )
            (p / "STAGE-01-beta.md").write_text(
                tpl.format(n="01", dep_line="requires: none", fname="b.py", mode="exclusive"),
                encoding="utf-8",
            )
            errs = _check_plan_dir(p)
            self.assertTrue(any("Duplicate stage ID STAGE-01" in e for e in errs), errs)

    def test_check_plan_validates_readme_index_reciprocity_and_normalized_paths(self) -> None:
        tpl = (
            "# Stage {n}\n{dep_line}\n"
            "## Scope\n`{fname}` {mode}\n"
            "## Acceptance criteria covered\n- a\n"
            "## Dependencies\n- d\n"
            "## Gaps resolved here\n- g\n"
            "## Context\n- c\n"
            "## Verification\n- v\n"
            "## What the agent must not do\n- x\n"
            "## Definition of done\n- d\n"
            "## Open questions carried\n- o\n"
        )
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td)
            (p / "GAPS.md").write_text("# Gaps\n", encoding="utf-8")
            (p / "OPEN-QUESTIONS.md").write_text("# Open Questions\n", encoding="utf-8")
            (p / "README.md").write_text(
                "Repo: git@github.com:o/r.git\nIssue: #1\n\n## Stages\n"
                "- STAGE-00 omitted (no prerequisites)\n"
                "- STAGE-01-a.md\n"
                "- STAGE-02-b.md\n",
                encoding="utf-8",
            )
            (p / "STAGE-01-a.md").write_text(
                tpl.format(n="01", dep_line="requires: none; required by: stage 2.", fname="./src//app.py", mode="shared"),
                encoding="utf-8",
            )
            (p / "STAGE-02-b.md").write_text(
                tpl.format(n="02", dep_line="requires: stage 1; required by: none.", fname="src/app.py", mode="shared"),
                encoding="utf-8",
            )
            self.assertEqual(_check_plan_dir(p), [])

            # Break reciprocity: STAGE-01 says required by: none while STAGE-02 requires stage 1
            (p / "STAGE-01-a.md").write_text(
                tpl.format(n="01", dep_line="requires: none; required by: none.", fname="./src//app.py", mode="shared"),
                encoding="utf-8",
            )
            errs = _check_plan_dir(p)
            self.assertTrue(any("Reciprocal dependency mismatch" in e for e in errs), errs)

            # Unserialized normalized path conflict: ./src//app.py vs src/app.py
            (p / "STAGE-02-b.md").write_text(
                tpl.format(n="02", dep_line="requires: none; required by: none.", fname="src/app.py", mode="shared"),
                encoding="utf-8",
            )
            errs = _check_plan_dir(p)
            self.assertTrue(any("shared file ownership conflict on 'src/app.py'" in e for e in errs), errs)

            # README index drift: extra phantom stage + missing stage
            (p / "README.md").write_text(
                "Repo: git@github.com:o/r.git\nIssue: #1\n\n## Stages\n- STAGE-01-a.md\n- STAGE-03-missing.md\n",
                encoding="utf-8",
            )
            errs = _check_plan_dir(p)
            self.assertTrue(any("STAGE-03-missing.md" in e for e in errs), errs)
            self.assertTrue(any("missing STAGE-02" in e for e in errs), errs)

    def test_qualified_issue_refs_and_urls_preserve_and_validate_repo_identity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)

            # Qualified owner/repo#N preserves its repo identity on the remote's forge host
            fork_ref = _resolve_plan_path(
                root,
                issue_ref="another-owner/cmux#42",
                remote_url="git@github.com:curedbylethe/cmux.git",
            )
            self.assertEqual(fork_ref["path"], str(_plan_namespace(root, _git_plan_identity(REPO)) / "issue-42"))
            self.assertEqual(fork_ref["identity"]["canonical_id"], "github.com/another-owner/cmux")

            # Nested subgroup qualified ref preserves subgroup path on custom forge host/port
            nested_ref = _resolve_plan_path(
                root,
                issue_ref="team/sub/cmux#7",
                remote_url="https://git.corp.example:3000/other/app.git",
            )
            self.assertEqual(
                nested_ref["path"],
                str(_plan_namespace(root, _git_plan_identity(REPO)) / "issue-7"),
            )

            no_remote = _init_no_remote_repo(root)

            # Qualified ref without remote_url must fail because forge host is unknown
            with self.assertRaises(ValueError):
                _resolve_plan_path(root, issue_ref="another-owner/cmux#42", remote_url=None, repo_root=no_remote)

            # Full issue URL preserves host/port/owner/repo even when remote_url points elsewhere
            url_cross = _resolve_plan_path(
                root,
                issue_ref="https://github.com/another-owner/cmux/issues/42",
                remote_url="git@github.com:curedbylethe/cmux.git",
            )
            self.assertEqual(url_cross["path"], str(_plan_namespace(root, _git_plan_identity(REPO)) / "issue-42"))
            self.assertEqual(url_cross["identity"]["canonical_id"], "github.com/another-owner/cmux")

            # Full issue/PR URL resolves cleanly even without remote_url
            url_only = _resolve_plan_path(
                root,
                issue_ref="https://git.corp.example:3000/team/sub/cmux/pull/9",
                remote_url=None,
                repo_root=no_remote,
            )
            self.assertEqual(
                url_only["path"],
                str(_plan_namespace(root, _git_plan_identity(no_remote)) / "issue-9"),
            )
            self.assertEqual(url_only["identity"]["canonical_id"], "git.corp.example_3000/team/sub/cmux")

            # Malformed, traversal, or invalid-scheme qualified refs and URLs must be rejected
            for bad_issue in [
                "../evil/repo#42",
                "owner/../evil#42",
                "singleword#42",
                "/owner/repo#42",
                "owner//repo#42",
                "owner/repo#0",
                "owner/repo#abc",
                "ftp://github.com/o/r/issues/42",
                "not-a-url/issues/42",
                "https://github.com/../evil/repo/issues/42",
                "https://github.com/onlyowner/issues/42",
                "https://github.com/o/r/issues/42/extra",
                "https://evil..host/o/r/issues/42",
            ]:
                with self.assertRaises(ValueError, msg=f"Should reject {bad_issue!r}"):
                    _resolve_plan_path(
                        root,
                        issue_ref=bad_issue,
                        remote_url="git@github.com:curedbylethe/cmux.git",
                    )

            # Legacy flat plan whose Issue: header points to another repo must be rejected
            legacy = root / "PR-cmux-42"
            legacy.mkdir()
            (legacy / "README.md").write_text(
                "Repo: https://github.com/curedbylethe/cmux.git\nIssue: another-owner/cmux#42\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                _resolve_plan_path(root, issue_ref="#42", remote_url="git@github.com:curedbylethe/cmux.git")

    def test_resolve_plan_reports_remote_match_while_preserving_cross_repo_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)

            same_repo = _resolve_plan_path(
                root,
                issue_ref="curedbylethe/cmux#42",
                remote_url="https://github.com/CuredByLethe/cmux.git",
            )
            self.assertTrue(same_repo["matches_remote"])
            self.assertEqual(same_repo["identity"]["canonical_id"], "github.com/curedbylethe/cmux")

            cross_fork = _resolve_plan_path(
                root,
                issue_ref="another-owner/cmux#42",
                remote_url="git@github.com:curedbylethe/cmux.git",
            )
            self.assertFalse(cross_fork["matches_remote"])
            self.assertEqual(cross_fork["path"], str(_plan_namespace(root, _git_plan_identity(REPO)) / "issue-42"))

            cross_url = _resolve_plan_path(
                root,
                issue_ref="https://github.com/another-owner/cmux/issues/42",
                remote_url="git@github.com:curedbylethe/cmux.git",
            )
            self.assertFalse(cross_url["matches_remote"])
            self.assertEqual(cross_url["path"], str(_plan_namespace(root, _git_plan_identity(REPO)) / "issue-42"))

            no_remote = _init_no_remote_repo(root)
            url_no_remote = _resolve_plan_path(
                root,
                issue_ref="https://github.com/another-owner/cmux/issues/42",
                remote_url=None,
                repo_root=no_remote,
            )
            self.assertIsNone(url_no_remote["matches_remote"])
            self.assertEqual(url_no_remote["path"], str(_plan_namespace(root, _git_plan_identity(no_remote)) / "issue-42"))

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
        self.assertEqual(_check_skills_dir(REPO / "skills"), [])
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


class TestSubagentLaneContract(unittest.TestCase):
    def _normalized(self, rel: str) -> str:
        return " ".join((REPO / rel).read_text(encoding="utf-8").split())

    def test_workflow_caps_subagent_model_and_effort(self) -> None:
        workflow = self._normalized("contracts/WORKFLOW.md")
        for expected in (
            "**Subagent model and effort.**",
            "A subagent never runs on a higher model tier or at a higher effort than its parent.",
            "| `plan-from-issue` and `file-issue` reconnaissance | `reduced` |",
            "| `implement-from-plan` writer whose stage is low on all five signals | `reduced` |",
            "fixers and every other writer; `review-plan` lanes, `engineer` review, `research-feature` streams | `inherit` |",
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
        text = self._normalized("skills/implement-from-plan/SKILL.md")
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
        for skill in ("plan-from-issue", "file-issue", "implement-from-plan"):
            text = self._normalized(f"skills/{skill}/SKILL.md")
            self.assertIn("`reduced` lane", text, skill)
            self.assertIn("(`WORKFLOW.md` section 8)", text, skill)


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
