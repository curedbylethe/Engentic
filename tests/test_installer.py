import errno
import importlib.util
import io
import json
import os
import pathlib
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

from cli_test_support import run_installer as _run_installer


def _run_python_installer(*legacy_args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(REPO / "install.sh"), *legacy_args],
        capture_output=True,
        text=True,
        check=False,
    )

REPO = pathlib.Path(__file__).resolve().parent.parent


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


inst = _load("agent_kit_install", "scripts/install.py")
sa = _load("sync_adapters", "scripts/sync-adapters.py")


class TestInstaller(unittest.TestCase):
    def test_ownership_manifest_version_compatibility(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "ownership.json"
            supported = sa.OWNERSHIP_SCHEMA_VERSION
            for fields, expected in (({"version": supported}, supported),
                                     ({"version": supported - 1}, supported - 1),
                                     ({}, supported)):
                with self.subTest(fields=fields):
                    path.write_text(json.dumps(fields))
                    self.assertEqual(sa.load_ownership_manifest(path), {
                        "version": expected, "managed_files": {}, "managed_symlinks": {},
                    })
            path.write_text(json.dumps({"version": supported + 1}))
            with self.assertRaisesRegex(ValueError, rf"version {supported + 1}.*version {supported}"):
                sa.load_ownership_manifest(path)

    def test_newer_ownership_manifest_blocks_installer_mutations(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents/backups"
            ownership = home / "custom-ownership.json"
            ownership.write_text("{}")
            install = inst.apply_install(home, backups, only=["codex"], ownership_path=ownership)
            rule = home / ".codex/AGENTS.md"
            skill = home / ".agents/skills/quick-task"
            backup = pathlib.Path(install["manifest_path"])
            compatible = ownership.read_bytes()
            data = json.loads(ownership.read_bytes())
            supported_cli = 2 if os.environ.get("AGENT_KIT_BIN") else sa.OWNERSHIP_SCHEMA_VERSION
            data["version"] = supported_cli + 1
            ownership.write_text(json.dumps(data))
            before = (ownership.read_bytes(), rule.read_bytes(), os.readlink(skill),
                      backup.read_bytes(), sorted(backups.iterdir()))
            for args in (("--apply",), ("--uninstall",),
                         ("--rollback", install["timestamp"], "--force")):
                with self.subTest(args=args):
                    result = _run_installer("--home", str(home), "--only", "codex",
                                            "--ownership-file", str(ownership), *args)
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertIn(f"version {data['version']}", result.stderr)
                    self.assertIn(f"version {supported_cli}", result.stderr)
                    self.assertIn("Use a newer agent-kit checkout", result.stderr)
                    self.assertEqual((ownership.read_bytes(), rule.read_bytes(), os.readlink(skill),
                                      backup.read_bytes(), sorted(backups.iterdir())), before)

            ownership.write_bytes(compatible)
            transaction = json.loads(backup.read_bytes())
            record = transaction["ownership_backup"]
            saved = pathlib.Path(record["backup_file"])
            newer = json.dumps(data).encode()
            saved.write_bytes(newer)
            record["sha256_before"] = sa._sha256_bytes(newer)
            backup.write_text(json.dumps(transaction))
            before = (ownership.read_bytes(), rule.read_bytes(), os.readlink(skill),
                      backup.read_bytes(), sorted(backups.iterdir()))
            with self.assertRaisesRegex(ValueError, "Use a newer agent-kit checkout"):
                sa.rollback_sync(backups, install["timestamp"], force=True)
            self.assertEqual((ownership.read_bytes(), rule.read_bytes(), os.readlink(skill),
                              backup.read_bytes(), sorted(backups.iterdir())), before)

    def test_in_place_upgrade_recovery_restores_rules_and_linked_assets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            checkout = root / "checkout"
            checkout.mkdir()
            home = root / "home"
            backups = root / "backups"
            options = {"repo_root": checkout, "only": ["codex"], "ownership_path": home / "ownership.json"}

            def git(*args: str) -> str:
                return subprocess.check_output(
                    ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
                    cwd=checkout, text=True, stderr=subprocess.PIPE,
                ).strip()

            def commit_revision(content: str) -> str:
                for relpath in ("rules/core.md", "skills/example/SKILL.md", "contracts/WORKFLOW.md",
                                "contracts/PLAN-FORMAT.md", "scripts/validate-workflow.py"):
                    path = checkout / relpath
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(content, encoding="utf-8")
                git("add", ".")
                git("commit", "-qm", content)
                return git("rev-parse", "HEAD")

            git("init", "-q")
            previous = commit_revision("previous")
            candidate = commit_revision("candidate")
            git("switch", "--detach", previous)
            inst.apply_install(home, backups, **options)
            rule = home / ".codex/AGENTS.md"
            original = rule.read_bytes()
            original_ownership = options["ownership_path"].read_bytes()
            skill = home / ".agents/skills/example/SKILL.md"
            contract = home / ".agents/agent-kit/contracts/WORKFLOW.md"
            git("switch", "--detach", candidate)
            self.assertEqual(inst.plan_install(home, **options)["collisions"], [])
            self.assertEqual(rule.read_bytes(), original)
            self.assertEqual(skill.read_text(), "candidate")
            self.assertEqual(contract.read_text(), "candidate")
            git("switch", "--detach", previous)
            self.assertEqual(inst.run_doctor(home, **options)["status"], "ok")

            git("switch", "--detach", candidate)
            upgraded = inst.apply_install(home, backups, **options)
            self.assertIn(b"candidate", rule.read_bytes())
            sa.rollback_sync(backups, upgraded["timestamp"])
            self.assertEqual(rule.read_bytes(), original)
            self.assertEqual(options["ownership_path"].read_bytes(), original_ownership)
            self.assertEqual(skill.read_text(), "candidate")
            git("switch", "--detach", previous)
            self.assertEqual(skill.read_text(), "previous")
            self.assertEqual(contract.read_text(), "previous")
            self.assertEqual(inst.run_doctor(home, **options)["status"], "ok")

    def test_invalid_migration_options_fail_before_writing(self) -> None:
        cases = [
            (("--migrate", "--doctor"), "--migrate requires --dry-run or --apply"),
            (("--migrate", "--uninstall"), "--migrate requires --dry-run or --apply"),
            (("--migrate", "--rollback", "unused"), "--migrate requires --dry-run or --apply"),
            (("--apply", "--review-token", "unused"), "--review-token requires --migrate --apply"),
            (("--migrate", "--dry-run", "--review-token", "unused"), "--review-token requires --migrate --apply"),
        ]
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            for arguments, diagnostic in cases:
                with self.subTest(arguments=arguments):
                    result = _run_installer("--home", str(home), *arguments)
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, "")
                    self.assertIn(diagnostic, result.stderr)
                    self.assertEqual(list(home.iterdir()), [])

    def test_doctor_reports_missing_and_malformed_ownership_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            manifest = sa.default_ownership_path(home)
            for content, detail in (
                (None, r"Ownership manifest not found"),
                ("{bad json", r"Expecting property name|invalid character"),
            ):
                with self.subTest(detail=detail):
                    if content is not None:
                        manifest.parent.mkdir(parents=True)
                        manifest.write_text(content)
                    result = _run_installer("--home", str(home), "--doctor")
                    self.assertEqual(result.returncode, 1)
                    report = json.loads(result.stdout)
                    self.assertEqual(report["status"], "fail")
                    self.assertEqual(len(report["checks"]), 1)
                    self.assertEqual(report["checks"][0]["check"], "ownership-manifest")
                    self.assertEqual(report["checks"][0]["severity"], "FAIL")
                    self.assertRegex(report["checks"][0]["detail"], detail)

    def test_doctor_reports_rule_file_and_block_failures(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            inst.apply_install(home, home / ".agents/backups", only=["codex"])
            rule = home / ".codex/AGENTS.md"
            original = rule.rename(home / "user-file")
            for diagnostic, replacement in (
                ("managed-rule-file", None),
                ("managed-rule-file", original),
                ("managed-rule-delimiters", sa.MANAGED_START + "\n"),
                ("managed-rule-block", "# user rules\n"),
            ):
                with self.subTest(diagnostic=diagnostic, replacement=replacement):
                    if isinstance(replacement, pathlib.Path):
                        rule.symlink_to(replacement)
                    elif replacement is not None:
                        rule.write_text(replacement)
                    report = inst.run_doctor(home, only=["codex"])
                    self.assertEqual(report["status"], "fail")
                    self.assertIn((diagnostic, "FAIL"), [(c["check"], c["severity"]) for c in report["checks"]])
                    rule.unlink(missing_ok=True)

    def test_doctor_reports_broken_assets_and_skill_integrity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            checkout = root / "checkout"
            for name in ("rules", "contracts", "scripts", "schemas"):
                shutil.copytree(REPO / name, checkout / name)
            skill_file = checkout / "skills/quick-task/SKILL.md"
            skill_file.parent.mkdir(parents=True)
            shutil.copy2(REPO / "skills/quick-task/SKILL.md", skill_file)
            home = root / "home"
            inst.apply_install(home, home / ".agents/backups", repo_root=checkout, only=["codex"])
            skill_file.unlink()
            (checkout / "contracts").rename(checkout / "moved-contracts")

            report = inst.run_doctor(home, repo_root=checkout, only=["codex"])
            self.assertEqual(report["status"], "fail")
            self.assertEqual(
                {c["check"] for c in report["checks"] if c["severity"] == "FAIL"},
                {"broken-managed-symlink", "skill-integrity", "shared-contracts"},
            )

    def test_doctor_warns_about_duplicate_skills_and_preserves_foreign_broken_links(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            inst.apply_install(home, home / ".agents/backups", only=["codex"])
            (home / ".codex/skills/quick-task").mkdir(parents=True)
            broken = home / ".agents/skills/foreign-skill"
            broken.symlink_to("missing-target")

            report = inst.run_doctor(home, only=["codex"])
            self.assertEqual(report["status"], "ok")
            warnings = {c["check"]: c["detail"] for c in report["checks"] if c["severity"] == "WARN"}
            self.assertIn("quick-task", warnings["duplicate-skill-discovery"])
            self.assertIn(str(broken), warnings["foreign-broken-symlinks"])
            self.assertEqual(os.readlink(broken), "missing-target")

    def test_uninstall_refuses_bad_rule_before_mutating_owned_state(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents/backups"
            inst.apply_install(home, backups, only=["codex"])
            rule = home / ".codex/AGENTS.md"
            rule.write_text(sa.MANAGED_START + "\n")
            skill = home / ".agents/skills/quick-task"
            link_text = os.readlink(skill)
            manifest = sa.default_ownership_path(home)
            ownership = manifest.read_bytes()
            backup_names = sorted(backups.iterdir())

            result = _run_installer("--home", str(home), "--uninstall", "--only", "codex")
            self.assertEqual(result.returncode, 1)
            self.assertIn("Uninstall preflight failed", result.stderr)
            self.assertIn("Malformed or duplicate agent-kit delimiters", result.stderr)
            self.assertEqual(rule.read_text(), sa.MANAGED_START + "\n")
            self.assertEqual(os.readlink(skill), link_text)
            self.assertEqual(manifest.read_bytes(), ownership)
            self.assertEqual(sorted(backups.iterdir()), backup_names)

    def test_rollback_preflights_backup_checksums_and_modified_rule(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents/backups"
            inst.apply_install(home, backups, only=["claude-code"])
            rule = home / ".codex/AGENTS.md"
            rule.parent.mkdir(parents=True)
            rule.write_text("# User rules\n")
            install = inst.apply_install(home, backups, only=["codex"])
            install_manifest = pathlib.Path(install["manifest_path"])
            manifest_bytes = install_manifest.read_bytes()
            backup = json.loads(manifest_bytes)
            ownership = sa.default_ownership_path(home)
            ownership_bytes = ownership.read_bytes()
            installed_rule = rule.read_bytes()
            skill = home / ".agents/skills/quick-task"
            link_text = os.readlink(skill)

            for record, label in (
                (backup["ownership_backup"], "ownership backup "),
                (backup["files"][0], ""),
            ):
                with self.subTest(backup=record["backup_file"]):
                    backup_file = pathlib.Path(record["backup_file"])
                    original = backup_file.read_bytes()
                    backup_file.write_bytes(b"tampered")
                    with self.assertRaises(ValueError) as refusal:
                        sa.rollback_sync(backups, install["timestamp"])
                    self.assertEqual(str(refusal.exception), f"Backup checksum mismatch for {label}{backup_file}")
                    self.assertEqual(rule.read_bytes(), installed_rule)
                    self.assertEqual(ownership.read_bytes(), ownership_bytes)
                    self.assertEqual(os.readlink(skill), link_text)
                    self.assertEqual(install_manifest.read_bytes(), manifest_bytes)
                    backup_file.write_bytes(original)

            rule.write_text("# Changed after install\n")
            with self.assertRaisesRegex(ValueError, "was modified after install"):
                sa.rollback_sync(backups, install["timestamp"])
            self.assertEqual(rule.read_text(), "# Changed after install\n")

            rule.unlink()
            with self.assertRaisesRegex(ValueError, "was removed or replaced after install"):
                sa.rollback_sync(backups, install["timestamp"])
            self.assertFalse(rule.exists())
            self.assertEqual(ownership.read_bytes(), ownership_bytes)
            self.assertEqual(os.readlink(skill), link_text)
            self.assertEqual(install_manifest.read_bytes(), manifest_bytes)

    def test_migration_rollback_refuses_missing_or_invalid_directory_backup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents/backups"
            target = home / ".claude/skills/quick-task"
            (target / "nested").mkdir(parents=True)
            (target / "nested/local.txt").write_text("local data")
            (target / "SKILL.md").write_text("# User skill")
            token = inst.plan_migrate(home, only=["claude-code"])["review_token"]
            install = inst.apply_install(
                home, backups, only=["claude-code"], migrate=True, review_token=token
            )
            manifest_path = pathlib.Path(install["manifest_path"])
            manifest_bytes = manifest_path.read_bytes()
            record = json.loads(manifest_bytes)["directories"][0]
            backup_dir = pathlib.Path(record["backup_dir"])
            ownership = sa.default_ownership_path(home)
            ownership_bytes = ownership.read_bytes()
            link_text = os.readlink(target)

            moved = backup_dir.rename(backup_dir.with_name("moved-backup"))
            with self.assertRaisesRegex(ValueError, "Directory backup missing"):
                sa.rollback_sync(backups, install["timestamp"])
            moved.rename(backup_dir)

            nested = backup_dir / "nested"
            moved = nested.rename(nested.with_name("moved-nested"))
            nested.symlink_to(moved)
            with self.assertRaisesRegex(ValueError, "Invalid backup directory"):
                sa.rollback_sync(backups, install["timestamp"])
            self.assertEqual(os.readlink(target), link_text)
            self.assertEqual(ownership.read_bytes(), ownership_bytes)
            self.assertEqual(manifest_path.read_bytes(), manifest_bytes)

    def test_migration_rollback_restores_modes_link_text_and_ownership(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            target = home / ".claude/skills/quick-task"
            target.mkdir(parents=True)
            skill_file = target / "SKILL.md"
            skill_file.write_text("custom")
            os.chmod(skill_file, 0o640)
            (target / "relative-link").symlink_to("../../outside")
            own = home / ".agents/agent-kit-ownership.json"
            own.parent.mkdir(parents=True)
            original_ownership = b'{"version":1,"managed_files":{},"managed_symlinks":{}}\n'
            own.write_bytes(original_ownership)
            token = inst.plan_migrate(home, only=["claude-code"])["review_token"]
            result = inst.apply_install(home, home / ".agents/backups", only=["claude-code"],
                                        migrate=True, review_token=token)
            inst.sa.rollback_sync(home / ".agents/backups", result["timestamp"])
            self.assertEqual(own.read_bytes(), original_ownership)
            self.assertEqual(skill_file.read_text(), "custom")
            self.assertEqual(skill_file.stat().st_mode & 0o777, 0o640)
            self.assertEqual(os.readlink(target / "relative-link"), "../../outside")

    def test_review_token_binds_modes_harnesses_and_link_text(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            skills = home / ".claude/skills"
            skills.mkdir(parents=True)
            target = skills / "quick-task"
            target.mkdir()
            (target / "SKILL.md").write_text("private user content")
            os.chmod(target / "SKILL.md", 0o644)
            first = inst.plan_migrate(home, only=["claude-code"])
            self.assertNotIn("private user content", json.dumps(first))
            self.assertNotEqual(first["review_token"], inst.plan_migrate(home, only=["claude-code", "codex"])["review_token"])
            os.chmod(target / "SKILL.md", 0o600)
            self.assertNotEqual(first["review_token"], inst.plan_migrate(home, only=["claude-code"])["review_token"])
            shutil.rmtree(target)
            target.symlink_to("missing-one")
            first_link = inst.plan_migrate(home, only=["claude-code"])["review_token"]
            target.unlink()
            target.symlink_to("missing-two")
            self.assertNotEqual(first_link, inst.plan_migrate(home, only=["claude-code"])["review_token"])

    def test_migration_rechecks_review_token_after_backups(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            target = home / ".claude/skills/quick-task"
            target.mkdir(parents=True)
            skill_file = target / "SKILL.md"
            skill_file.write_text("original")
            token = inst.plan_migrate(home, only=["claude-code"])["review_token"]
            write_manifest = inst.sa._write_manifest
            def change_after_manifest(path, manifest):
                write_manifest(path, manifest)
                skill_file.write_text("changed during backup")
            with mock.patch.object(inst.sa, "_write_manifest", side_effect=change_after_manifest):
                with self.assertRaisesRegex(RuntimeError, "changed after preview"):
                    inst.apply_install(home, home / ".agents/backups", only=["claude-code"],
                                       migrate=True, review_token=token)
            self.assertFalse(target.is_symlink())
            self.assertEqual(skill_file.read_text(), "changed during backup")
            self.assertFalse((home / ".claude/CLAUDE.md").exists())

    def test_migration_requires_matching_preview_token(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            target = home / ".claude/skills/quick-task"
            target.mkdir(parents=True)
            skill_file = target / "SKILL.md"
            skill_file.write_text("original")
            args = ("--home", str(home), "--only", "claude-code", "--migrate")
            preview = _run_installer(*args, "--dry-run")
            self.assertEqual(preview.returncode, 0, preview.stderr)
            token = json.loads(preview.stdout)["review_token"]
            self.assertEqual(token, json.loads(_run_installer(*args, "--dry-run").stdout)["review_token"])
            for extra in ((), ("--review-token", "wrong")):
                result = _run_installer(*args, "--apply", *extra)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((home / ".agents/backups").exists())
            skill_file.write_text("changed")
            result = _run_installer(*args, "--apply", "--review-token", token)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(skill_file.read_text(), "changed")
            self.assertFalse((home / ".agents/backups").exists())
            new_token = json.loads(_run_installer(*args, "--dry-run").stdout)["review_token"]
            result = _run_installer(*args, "--apply", "--review-token", new_token)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(target.is_symlink())

    def test_migration_rollback_refuses_new_symlinked_ancestor(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            skills = home / ".claude/skills"
            target = skills / "quick-task"
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text("custom")
            result = inst.apply_install(home, home / ".agents/backups", only=["claude-code"], migrate=True,
                                       review_token=inst.plan_migrate(home, only=["claude-code"])["review_token"])
            moved = home / "moved"
            skills.rename(moved)
            skills.symlink_to(moved)
            with self.assertRaisesRegex(ValueError, "symlinked ancestor"):
                inst.sa.rollback_sync(home / ".agents/backups", result["timestamp"])
            self.assertTrue((moved / "quick-task").is_symlink())

    def test_migration_reports_retained_original_if_cleanup_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            target = home / ".claude/skills/quick-task"
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text("custom")
            original = shutil.rmtree
            def fail_staged(path, *args, **kwargs):
                if pathlib.Path(path).name.startswith(".agent-kit-migration-"):
                    raise PermissionError("simulated cleanup failure")
                return original(path, *args, **kwargs)
            with mock.patch.object(inst.shutil, "rmtree", side_effect=fail_staged):
                result = inst.apply_install(home, home / ".agents/backups", only=["claude-code"], migrate=True,
                                       review_token=inst.plan_migrate(home, only=["claude-code"])["review_token"])
            staged = pathlib.Path(result["retained_migration_directories"][0])
            self.assertEqual((staged / "SKILL.md").read_text(), "custom")
            inst.sa.rollback_sync(home / ".agents/backups", result["timestamp"])
            self.assertEqual((target / "SKILL.md").read_text(), "custom")
            self.assertFalse(staged.exists())

    def test_migration_restores_original_when_symlink_creation_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            target = home / ".claude/skills/quick-task"
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text("custom")
            original = pathlib.Path.symlink_to
            def fail_target(path, *args, **kwargs):
                if path == target:
                    raise OSError("simulated link failure")
                return original(path, *args, **kwargs)
            with mock.patch.object(pathlib.Path, "symlink_to", fail_target):
                with self.assertRaisesRegex(OSError, "simulated link failure"):
                    inst.apply_install(home, home / ".agents/backups", only=["claude-code"], migrate=True,
                                       review_token=inst.plan_migrate(home, only=["claude-code"])["review_token"])
            self.assertEqual((target / "SKILL.md").read_text(), "custom")
            self.assertEqual(list(target.parent.glob(".agent-kit-migration-*")), [])

    def test_migration_aborts_when_directory_changes_during_backup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            target = home / ".claude/skills/quick-task"
            target.mkdir(parents=True)
            skill_file = target / "SKILL.md"
            skill_file.write_text("original")
            backup = inst.sa._create_private_backup_directory
            def change_after_backup(path, dest):
                result = backup(path, dest)
                skill_file.write_text("changed during backup")
                return result
            with mock.patch.object(inst.sa, "_create_private_backup_directory", side_effect=change_after_backup):
                with self.assertRaisesRegex(RuntimeError, "changed during backup"):
                    inst.apply_install(home, home / ".agents/backups", only=["claude-code"], migrate=True,
                                       review_token=inst.plan_migrate(home, only=["claude-code"])["review_token"])
            self.assertFalse(target.is_symlink())
            self.assertEqual(skill_file.read_text(), "changed during backup")
            self.assertFalse((home / ".claude/CLAUDE.md").exists())

    def test_migration_scope_equivalence_and_preview_immutability(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            codex = home / ".agents/skills/quick-task"
            codex.parent.mkdir(parents=True)
            shutil.copytree(REPO / "skills/quick-task", codex, symlinks=True)
            claude = home / ".claude/skills/quick-task"
            claude.mkdir(parents=True)
            (claude / "SKILL.md").write_text("claude customization")
            extra = codex.parent / "my-custom-skill"
            extra.mkdir()
            (extra / "SKILL.md").write_text("unrelated")
            def snapshot():
                return {str(p.relative_to(home)): (p.lstat().st_mode, os.readlink(p) if p.is_symlink()
                                                   else p.read_bytes() if p.is_file() else None)
                        for p in home.rglob("*")}
            before = snapshot()
            preview = _run_installer("--home", str(home), "--only", "codex", "--migrate", "--dry-run")
            self.assertEqual(preview.returncode, 0, preview.stderr)
            self.assertEqual(json.loads(preview.stdout)["migrations"][0]["equivalence"], "equivalent")
            self.assertEqual(before, snapshot())
            applied = _run_installer("--home", str(home), "--only", "codex", "--migrate", "--apply",
                                     "--review-token", json.loads(preview.stdout)["review_token"])
            self.assertEqual(applied.returncode, 0, applied.stderr)
            self.assertTrue(codex.is_symlink())
            self.assertEqual((claude / "SKILL.md").read_text(), "claude customization")
            self.assertEqual((extra / "SKILL.md").read_text(), "unrelated")

    def test_migration_equivalence_compares_file_modes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            target = home / ".claude/skills/quick-task"
            shutil.copytree(REPO / "skills/quick-task", target, symlinks=True)
            (target / "SKILL.md").chmod(0o600)
            preview = _run_installer("--home", str(home), "--only", "claude-code", "--migrate", "--dry-run")
            self.assertEqual(preview.returncode, 0, preview.stderr)
            self.assertEqual(json.loads(preview.stdout)["migrations"][0]["equivalence"], "different")

    def test_migration_refuses_symlinked_skill_parent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            outside = home / "outside"
            (outside / "quick-task").mkdir(parents=True)
            (outside / "quick-task/SKILL.md").write_text("outside")
            (home / ".claude").mkdir()
            (home / ".claude/skills").symlink_to(outside)
            result = _run_installer("--home", str(home), "--only", "claude-code", "--migrate", "--apply")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("symlinked ancestor", result.stderr)
            self.assertEqual((outside / "quick-task/SKILL.md").read_text(), "outside")

    def test_migration_preview_identifies_links_and_refuses_unsafe_targets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            skills = home / ".claude/skills"
            skills.mkdir(parents=True)
            link = skills / "quick-task"
            link.symlink_to(os.path.relpath(REPO / "skills/quick-task", skills.resolve()))
            result = inst.plan_migrate(home, only=["claude-code"])
            self.assertEqual(result["migrations"][0]["type"], "relative-symlink")
            self.assertEqual(result["migrations"][0]["equivalence"], "equivalent")
            result = inst.apply_install(home, home / ".agents/backups", only=["claude-code"], migrate=True,
                                       review_token=inst.plan_migrate(home, only=["claude-code"])["review_token"])
            self.assertEqual(os.readlink(link), str(REPO / "skills/quick-task"))
            inst.sa.rollback_sync(home / ".agents/backups", result["timestamp"])
            self.assertFalse(os.path.isabs(os.readlink(link)))

        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            target = home / ".claude/skills/quick-task"
            target.parent.mkdir(parents=True)
            target.write_text("foreign file")
            plan = inst.plan_migrate(home, only=["claude-code"])
            self.assertEqual(plan["migrations"][0]["type"], "file")
            with self.assertRaises(FileExistsError):
                inst.apply_install(home, home / ".agents/backups", only=["claude-code"], migrate=True,
                                       review_token=inst.plan_migrate(home, only=["claude-code"])["review_token"])
            self.assertEqual(target.read_text(), "foreign file")

    def test_migration_failure_restores_all_prior_install_changes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            target = home / ".claude/skills/quick-task"
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text("custom")
            original = inst.sa._atomic_write_bytes
            def fail_rule(path, *args, **kwargs):
                if path == home / ".claude/CLAUDE.md":
                    raise OSError("simulated failure")
                return original(path, *args, **kwargs)
            with mock.patch.object(inst.sa, "_atomic_write_bytes", side_effect=fail_rule):
                with self.assertRaisesRegex(OSError, "simulated failure"):
                    inst.apply_install(home, home / ".agents/backups", only=["claude-code"], migrate=True,
                                       review_token=inst.plan_migrate(home, only=["claude-code"])["review_token"])
            self.assertFalse(target.is_symlink())
            self.assertEqual((target / "SKILL.md").read_text(), "custom")
            self.assertFalse((home / ".agents/agent-kit-ownership.json").exists())

    def test_migration_preview_apply_and_rollback_preserve_custom_skill(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            target = home / ".claude/skills/quick-task"
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text("custom content")
            foreign = home / ".claude/skills/my-custom-skill"
            foreign.mkdir()
            (foreign / "SKILL.md").write_text("unrelated")
            dead = home / ".claude/skills/dead-skill"
            dead.symlink_to("missing-target")
            preview = _run_installer("--home", str(home), "--only", "claude-code", "--migrate", "--dry-run")
            self.assertEqual(preview.returncode, 0, preview.stderr)
            migration = json.loads(preview.stdout)["migrations"][0]
            self.assertEqual((migration["path"], migration["type"], migration["equivalence"]),
                             (str(target), "directory", "different"))
            self.assertEqual((target / "SKILL.md").read_text(), "custom content")
            applied = _run_installer("--home", str(home), "--only", "claude-code", "--migrate", "--apply",
                                     "--review-token", json.loads(preview.stdout)["review_token"])
            self.assertEqual(applied.returncode, 0, applied.stderr)
            self.assertTrue(target.is_symlink())
            owned = json.loads((home / ".agents/agent-kit-ownership.json").read_text())
            self.assertIn(str(target), owned["managed_symlinks"])
            self.assertEqual((foreign / "SKILL.md").read_text(), "unrelated")
            self.assertEqual(os.readlink(dead), "missing-target")
            timestamp = json.loads(applied.stdout)["timestamp"]
            rolled = _run_installer("--home", str(home), "--rollback", timestamp)
            self.assertEqual(rolled.returncode, 0, rolled.stderr)
            self.assertEqual((target / "SKILL.md").read_text(), "custom content")
            self.assertFalse(target.is_symlink())
            self.assertEqual((foreign / "SKILL.md").read_text(), "unrelated")
            self.assertEqual(os.readlink(dead), "missing-target")

    def test_fresh_home_install_doctor_idempotency_uninstall_and_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"

            # Dry-run writes nothing on a fresh HOME
            plan = inst.plan_install(home, repo_root=REPO)
            self.assertEqual(len(plan["writes"]), 3)
            self.assertGreater(len(plan["create_symlinks"]), 0)
            self.assertEqual(plan["collisions"], [])
            self.assertFalse((home / ".claude").exists())
            self.assertFalse((home / ".agents").exists())

            # Apply installs rules, skill symlinks, shared contracts/scripts, and passes doctor
            res = inst.apply_install(home, backups, repo_root=REPO)
            self.assertEqual(res["applied_files"], 3)
            self.assertGreater(res["created_symlinks"], 0)
            self.assertTrue((home / ".agents" / "agent-kit" / "contracts" / "WORKFLOW.md").is_file())
            self.assertTrue((home / ".agents" / "agent-kit" / "scripts" / "validate-workflow.py").is_file())
            self.assertTrue((home / ".claude" / "skills" / "quick-task" / "SKILL.md").is_file())
            self.assertTrue((home / ".agents" / "skills" / "quick-task" / "SKILL.md").is_file())
            self.assertTrue((home / ".config" / "opencode" / "skills" / "quick-task" / "SKILL.md").is_file())
            for skills_dir in (".claude/skills", ".agents/skills", ".config/opencode/skills"):
                for skill in ("project-init", "research-feature"):
                    self.assertTrue((home / skills_dir / skill / "SKILL.md").is_file())

            doc = inst.run_doctor(home, repo_root=REPO)
            self.assertEqual(doc["status"], "ok", doc)

            # Second install is an exact no-op
            second = inst.apply_install(home, backups, repo_root=REPO)
            self.assertEqual(second["applied_files"], 0)
            self.assertEqual(second["created_symlinks"], 0)
            self.assertEqual(second["migrated_skills"], 0)
            self.assertIsNone(second["timestamp"])

            # Uninstall removes owned entries and created rule files cleanly
            un = inst.apply_uninstall(home, backups)
            self.assertEqual(un["removed_files"], 3)
            self.assertGreater(un["removed_symlinks"], 0)
            self.assertFalse((home / ".claude" / "CLAUDE.md").exists())
            self.assertFalse((home / ".claude" / "skills" / "quick-task").exists())
            self.assertFalse((home / ".agents" / "agent-kit" / "contracts").exists())

            # Rollback of initial install restores clean pre-install state (after rolling back uninstall first)
            sa.rollback_sync(backups, un["timestamp"])
            self.assertTrue((home / ".claude" / "CLAUDE.md").is_file())
            self.assertTrue((home / ".claude" / "skills" / "quick-task").is_symlink())

            rb_init = sa.rollback_sync(backups, res["timestamp"])
            self.assertEqual(rb_init["restored_files"], 3)
            self.assertGreater(rb_init["removed_created_symlinks"], 0)
            self.assertFalse((home / ".claude" / "CLAUDE.md").exists())
            self.assertFalse((home / ".claude" / "skills" / "quick-task").exists())

    def test_existing_home_preserves_foreign_content_and_refuses_collisions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            (home / ".claude" / "skills" / "my-custom-skill").mkdir(parents=True)
            (home / ".claude" / "skills" / "my-custom-skill" / "SKILL.md").write_text("# custom\n", encoding="utf-8")
            (home / ".claude" / "CLAUDE.md").write_text("# My Personal Claude Instructions\n", encoding="utf-8")
            foreign_dead = home / ".claude" / "skills" / "foreign-dead"
            foreign_dead.symlink_to(home / "does-not-exist")

            # Collision with a foreign skill sharing an agent-kit skill name must fail preflight cleanly
            colliding = home / ".claude" / "skills" / "quick-task"
            colliding.mkdir(parents=True)
            (colliding / "SKILL.md").write_text("# foreign quick-task\n", encoding="utf-8")

            with self.assertRaises(FileExistsError) as refusal:
                inst.apply_install(home, backups, repo_root=REPO, only=["claude-code"])
            self.assertIn("--migrate --dry-run", str(refusal.exception))
            self.assertIn("move the existing target manually", str(refusal.exception))
            self.assertEqual((home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8"), "# My Personal Claude Instructions\n")
            self.assertFalse(backups.exists())

            # Remove collision and install only claude-code
            shutil.rmtree(colliding)
            res = inst.apply_install(home, backups, repo_root=REPO, only=["claude-code"])
            self.assertEqual(res["applied_files"], 1)
            self.assertFalse((home / ".codex" / "AGENTS.md").exists())
            self.assertIn("# My Personal Claude Instructions", (home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8"))
            self.assertTrue((home / ".claude" / "skills" / "my-custom-skill" / "SKILL.md").is_file())
            self.assertTrue(foreign_dead.is_symlink())

            # Uninstall preserves foreign skill, foreign broken symlink, and personal instructions
            inst.apply_uninstall(home, backups, only=["claude-code"])
            self.assertEqual((home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8"), "# My Personal Claude Instructions\n")
            self.assertTrue((home / ".claude" / "skills" / "my-custom-skill" / "SKILL.md").is_file())
            self.assertTrue(foreign_dead.is_symlink())
            self.assertFalse((home / ".claude" / "skills" / "quick-task").exists())

    def test_moved_checkout_produces_actionable_doctor_failure(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            fake_repo = root / "agent-kit-copy"
            for sub in ("rules", "contracts", "scripts", "schemas"):
                shutil.copytree(REPO / sub, fake_repo / sub)
            (fake_repo / "skills" / "quick-task").mkdir(parents=True)
            shutil.copy2(REPO / "skills" / "quick-task" / "SKILL.md", fake_repo / "skills" / "quick-task" / "SKILL.md")

            home = root / "home"
            backups = home / ".agents" / "backups"
            inst.apply_install(home, backups, repo_root=fake_repo, only=["codex"])
            self.assertEqual(inst.run_doctor(home, repo_root=fake_repo, only=["codex"])["status"], "ok")

            # Simulate moving/deleting the checkout
            shutil.rmtree(fake_repo)
            doc = inst.run_doctor(home, repo_root=fake_repo, only=["codex"])
            self.assertEqual(doc["status"], "fail")
            self.assertTrue(
                any(c["severity"] == "FAIL" and "checkout moved or deleted" in c["detail"] for c in doc["checks"]),
                doc,
            )

    def test_shell_entrypoint_dry_run_and_only_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            p = subprocess.run(
                [str(REPO / "install.sh"), "--dry-run", "--only", "codex", "--home", str(home)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p.returncode, 0, p.stderr)
            data = json.loads(p.stdout)
            self.assertEqual(data["mode"], "dry-run")
            self.assertEqual(data["harnesses"], ["codex"])
            self.assertFalse((home / ".codex").exists())

    def test_rollback_of_replaced_managed_symlinks_restores_previous_targets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            repo_a = root / "checkout-a"
            repo_b = root / "checkout-b"
            for repo_copy in (repo_a, repo_b):
                for sub in ("rules", "contracts", "scripts", "schemas"):
                    shutil.copytree(REPO / sub, repo_copy / sub)
                (repo_copy / "skills" / "quick-task").mkdir(parents=True)
                shutil.copy2(
                    REPO / "skills" / "quick-task" / "SKILL.md",
                    repo_copy / "skills" / "quick-task" / "SKILL.md",
                )

            home = root / "home"
            backups = home / ".agents" / "backups"

            # Initial install from checkout A
            inst.apply_install(home, backups, repo_root=repo_a, only=["codex"])
            skill_link = home / ".agents" / "skills" / "quick-task"
            asset_link = home / ".agents" / "agent-kit" / "contracts"
            self.assertEqual(os.readlink(skill_link), str((repo_a / "skills" / "quick-task").resolve()))
            self.assertEqual(os.readlink(asset_link), str((repo_a / "contracts").resolve()))

            # Re-install from checkout B replaces managed symlinks
            upd = inst.apply_install(home, backups, repo_root=repo_b, only=["codex"])
            self.assertGreater(upd["updated_symlinks"], 0)
            self.assertEqual(os.readlink(skill_link), str((repo_b / "skills" / "quick-task").resolve()))
            self.assertEqual(os.readlink(asset_link), str((repo_b / "contracts").resolve()))

            # Manifest records one before/after transaction per symlink path
            manifest = json.loads(pathlib.Path(upd["manifest_path"]).read_text(encoding="utf-8"))
            self.assertIn("symlinks", manifest)
            paths = [s["path"] for s in manifest["symlinks"]]
            self.assertEqual(len(paths), len(set(paths)))
            skill_rec = next(s for s in manifest["symlinks"] if s["path"] == str(skill_link))
            self.assertEqual(skill_rec["before_target"], str((repo_a / "skills" / "quick-task").resolve()))
            self.assertEqual(skill_rec["after_target"], str((repo_b / "skills" / "quick-task").resolve()))

            # Rollback WITHOUT --force restores previous targets cleanly
            rb = sa.rollback_sync(backups, upd["timestamp"])
            self.assertGreaterEqual(rb["restored_symlinks"], 2)
            self.assertEqual(rb["removed_created_symlinks"], 0)
            self.assertTrue(skill_link.is_symlink())
            self.assertTrue(asset_link.is_symlink())
            self.assertEqual(os.readlink(skill_link), str((repo_a / "skills" / "quick-task").resolve()))
            self.assertEqual(os.readlink(asset_link), str((repo_a / "contracts").resolve()))
            self.assertEqual(inst.run_doctor(home, repo_root=repo_a, only=["codex"])["status"], "ok")

            # Re-apply from checkout B, then simulate a user repointing skill_link to a third directory
            upd2 = inst.apply_install(home, backups, repo_root=repo_b, only=["codex"])
            third_dir = root / "third-skill-dir"
            third_dir.mkdir()
            skill_link.unlink()
            skill_link.symlink_to(third_dir)

            # Without --force, rollback refuses to overwrite post-install manual change
            with self.assertRaises(ValueError):
                sa.rollback_sync(backups, upd2["timestamp"])
            self.assertEqual(os.readlink(skill_link), str(third_dir))

            # With --force, rollback restores symlink pointing to directory (must not fail on is_dir())
            sa.rollback_sync(backups, upd2["timestamp"], force=True)
            self.assertEqual(os.readlink(skill_link), str((repo_a / "skills" / "quick-task").resolve()))

    def test_partial_uninstall_preserves_shared_ownership_across_rollback_and_without_temp_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            own_path = sa.default_ownership_path(home)

            inst.apply_install(home, backups, repo_root=REPO, only=["claude-code", "codex"])
            before_own = sa.load_ownership_manifest(own_path)
            shared_before = {
                k: v for k, v in before_own["managed_symlinks"].items() if v.get("harness") == "shared"
            }
            self.assertGreaterEqual(len(shared_before), 4)

            # Intercept save_ownership_manifest on inst.sa to ensure partial uninstall NEVER writes a manifest missing shared links
            orig_save = inst.sa.save_ownership_manifest
            observed_saves: list[dict] = []

            def spy_save(path, manifest):
                if path == own_path:
                    observed_saves.append(json.loads(json.dumps(manifest)))
                return orig_save(path, manifest)

            inst.sa.save_ownership_manifest = spy_save
            try:
                un = inst.apply_uninstall(home, backups, only=["codex"])
            finally:
                inst.sa.save_ownership_manifest = orig_save

            # Exactly one write to own_path, and it retained all shared asset ownership records
            self.assertEqual(len(observed_saves), 1)
            for snap in observed_saves:
                for k, v in shared_before.items():
                    self.assertEqual(snap["managed_symlinks"].get(k), v)

            # Backup ownership.json also contains full pre-uninstall shared entries
            man = json.loads(pathlib.Path(un["manifest_path"]).read_text(encoding="utf-8"))
            bak_own = json.loads(pathlib.Path(man["ownership_backup"]["backup_file"]).read_text(encoding="utf-8"))
            for k, v in shared_before.items():
                self.assertEqual(bak_own["managed_symlinks"].get(k), v)

            # Shared assets remain intact for claude-code; doctor passes for claude-code
            self.assertTrue((home / ".agents" / "agent-kit" / "contracts" / "WORKFLOW.md").is_file())
            self.assertEqual(inst.run_doctor(home, repo_root=REPO, only=["claude-code"])["status"], "ok")

            # Rollback of partial uninstall restores BOTH codex AND full shared ownership
            sa.rollback_sync(backups, un["timestamp"])
            restored_own = sa.load_ownership_manifest(own_path)
            for k, v in shared_before.items():
                self.assertEqual(restored_own["managed_symlinks"].get(k), v)
            self.assertEqual(inst.run_doctor(home, repo_root=REPO, only=["claude-code", "codex"])["status"], "ok")

            # Uninstalling claude-code then codex removes shared assets ONLY when the last harness is uninstalled
            inst.apply_uninstall(home, backups, only=["claude-code"])
            self.assertTrue((home / ".agents" / "agent-kit" / "contracts").is_symlink())
            inst.apply_uninstall(home, backups, only=["codex"])
            self.assertFalse((home / ".agents" / "agent-kit" / "contracts").exists())
            self.assertFalse((home / ".agents" / "agent-kit" / "contracts").is_symlink())

    def test_moved_checkout_reinstall_with_prune_managed_broken_keeps_updated_ownership(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            repo_a = root / "checkout-a"
            repo_b = root / "checkout-b"
            for repo_copy in (repo_a, repo_b):
                for sub in ("rules", "contracts", "scripts", "schemas"):
                    shutil.copytree(REPO / sub, repo_copy / sub)
                (repo_copy / "skills" / "quick-task").mkdir(parents=True)
                shutil.copy2(
                    REPO / "skills" / "quick-task" / "SKILL.md",
                    repo_copy / "skills" / "quick-task" / "SKILL.md",
                )

            home = root / "home"
            backups = home / ".agents" / "backups"
            inst.apply_install(home, backups, repo_root=repo_a, only=["codex"])
            shutil.rmtree(repo_a)

            # Re-install from checkout B with --prune-managed-broken must re-link AND preserve ownership
            res = inst.apply_install(home, backups, repo_root=repo_b, only=["codex"], prune_managed_broken=True)
            self.assertGreater(res["updated_symlinks"], 0)
            self.assertEqual(res["removed_symlinks"], 0)
            own = sa.load_ownership_manifest(sa.default_ownership_path(home))
            skill_link = str(home / ".agents" / "skills" / "quick-task")
            self.assertIn(skill_link, own["managed_symlinks"])
            self.assertEqual(
                own["managed_symlinks"][skill_link]["link_target"],
                str((repo_b / "skills" / "quick-task").resolve()),
            )
            self.assertEqual(inst.run_doctor(home, repo_root=repo_b, only=["codex"])["status"], "ok")

    def test_doctor_detects_symlink_target_drift_and_uninstalled_only_harness(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            inst.apply_install(home, backups, repo_root=REPO, only=["codex"])

            # Asking doctor about an uninstalled harness fails instead of false-passing
            uninstalled_doc = inst.run_doctor(home, repo_root=REPO, only=["claude-code"])
            self.assertEqual(uninstalled_doc["status"], "fail")
            self.assertTrue(any(c["check"] == "harness-not-installed" for c in uninstalled_doc["checks"]))

            # Manually repointing a managed symlink to a different valid dir fails with drift check
            other_dir = home / "other-skill"
            other_dir.mkdir()
            (other_dir / "SKILL.md").write_text("---\nname: quick-task\ndescription: x\n---\n", encoding="utf-8")
            skill_link = home / ".agents" / "skills" / "quick-task"
            skill_link.unlink()
            skill_link.symlink_to(other_dir)
            drift_doc = inst.run_doctor(home, repo_root=REPO, only=["codex"])
            self.assertEqual(drift_doc["status"], "fail")
            self.assertTrue(any(c["check"] == "managed-symlink-drift" for c in drift_doc["checks"]))

    def test_out_of_order_rollback_is_rejected_and_reverse_chronological_succeeds(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            own_path = sa.default_ownership_path(home)

            # First install claude-code, then install codex
            res_claude = inst.apply_install(home, backups, repo_root=REPO, only=["claude-code"])
            res_codex = inst.apply_install(home, backups, repo_root=REPO, only=["codex"])

            shared_contracts = home / ".agents" / "agent-kit" / "contracts"
            self.assertTrue(shared_contracts.is_symlink())
            own_before = sa.load_ownership_manifest(own_path)
            self.assertTrue(any(v.get("harness") == "codex" for v in own_before["managed_symlinks"].values()))

            # Attempting to roll back the older claude-code install before codex must fail
            with self.assertRaises(ValueError) as ctx:
                sa.rollback_sync(backups, res_claude["timestamp"])
            self.assertIn(res_codex["timestamp"], str(ctx.exception))

            # Even --force must not bypass reverse-chronological ordering
            with self.assertRaises(ValueError):
                sa.rollback_sync(backups, res_claude["timestamp"], force=True)

            # Shared assets and codex ownership remain untouched
            self.assertTrue(shared_contracts.is_symlink())
            own_after_refusal = sa.load_ownership_manifest(own_path)
            self.assertEqual(own_after_refusal, own_before)

            # Rolling back in reverse-chronological order (codex first, then claude-code) succeeds cleanly
            sa.rollback_sync(backups, res_codex["timestamp"])
            self.assertTrue(shared_contracts.is_symlink())
            self.assertEqual(inst.run_doctor(home, repo_root=REPO, only=["claude-code"])["status"], "ok")

            # Rolling back an already rolled-back backup is rejected
            with self.assertRaises(ValueError):
                sa.rollback_sync(backups, res_codex["timestamp"])

            # Now rolling back claude-code succeeds and removes shared assets cleanly
            sa.rollback_sync(backups, res_claude["timestamp"])
            self.assertFalse(shared_contracts.exists())
            self.assertFalse(shared_contracts.is_symlink())
            self.assertFalse(own_path.exists())

    def test_installer_backup_confidentiality_and_mode_restore_under_permissive_umask(self) -> None:
        import stat as stat_mod

        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            claude_md = home / ".claude" / "CLAUDE.md"
            claude_md.parent.mkdir(parents=True)
            claude_md.write_text("# User rules\n", encoding="utf-8")
            os.chmod(claude_md, 0o644)

            old_umask = os.umask(0o000)
            try:
                res = inst.apply_install(home, backups, repo_root=REPO, only=["claude-code"])
                bdir = backups / res["timestamp"]
                self.assertEqual(stat_mod.S_IMODE(backups.stat().st_mode), 0o700)
                self.assertEqual(stat_mod.S_IMODE(bdir.stat().st_mode), 0o700)
                self.assertEqual(stat_mod.S_IMODE((bdir / "files").stat().st_mode), 0o700)
                manifest_path = pathlib.Path(res["manifest_path"])
                self.assertEqual(stat_mod.S_IMODE(manifest_path.stat().st_mode), 0o600)
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                for rec in manifest["files"]:
                    self.assertEqual(stat_mod.S_IMODE(pathlib.Path(rec["backup_file"]).stat().st_mode), 0o600)

                os.chmod(claude_md, 0o600)
                sa.rollback_sync(backups, res["timestamp"])
                self.assertEqual(stat_mod.S_IMODE(claude_md.stat().st_mode), 0o644)
            finally:
                os.umask(old_umask)

    def test_installer_prunes_obsolete_managed_logo_generator_but_preserves_foreign_copy(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            own_path = sa.default_ownership_path(home)

            # Simulate an older managed logo-generator symlink on codex (now broken/obsolete)
            codex_lg = home / ".agents" / "skills" / "logo-generator"
            codex_lg.parent.mkdir(parents=True, exist_ok=True)
            old_target = str(REPO / "skills" / "logo-generator")
            codex_lg.symlink_to(old_target)

            # Simulate an unrelated user-owned logo-generator installation on claude-code
            foreign_src = home / "my-custom-logo-skill"
            foreign_src.mkdir(parents=True)
            (foreign_src / "SKILL.md").write_text("---\nname: logo-generator\ndescription: custom\n---\n", encoding="utf-8")
            claude_lg = home / ".claude" / "skills" / "logo-generator"
            claude_lg.parent.mkdir(parents=True, exist_ok=True)
            claude_lg.symlink_to(foreign_src)

            sa.save_ownership_manifest(
                own_path,
                {
                    "version": 1,
                    "repo_root": str(REPO),
                    "managed_files": {},
                    "managed_symlinks": {
                        str(codex_lg): {
                            "harness": "codex",
                            "kind": "skill",
                            "link_target": old_target,
                        }
                    },
                },
            )

            res = inst.apply_install(home, backups, repo_root=REPO, only=["codex", "claude-code"])
            # Managed obsolete logo-generator symlink removed; foreign user-owned symlink preserved
            self.assertEqual(res["removed_symlinks"], 1)
            self.assertFalse(codex_lg.is_symlink())
            self.assertTrue(claude_lg.is_symlink())
            self.assertEqual(os.readlink(claude_lg), str(foreign_src))
            # Installer never installs logo-generator
            self.assertFalse(any(p.name == "logo-generator" for p in inst.discover_repo_skills(REPO)))

    def test_link_bin_apply_is_opt_in_idempotent_and_recorded(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            home = root / "home"
            bin_link = home / ".local" / "bin" / "agent-kit"
            expected_target = str((REPO / "bin" / "agent-kit").resolve())

            first = _run_python_installer("--apply", "--link-bin", "--home", str(home))
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(first.stderr, "")
            self.assertGreater(json.loads(first.stdout)["created_symlinks"], 0)
            self.assertTrue(bin_link.is_symlink())
            self.assertEqual(os.readlink(bin_link), expected_target)

            own = sa.load_ownership_manifest(sa.default_ownership_path(home))
            self.assertEqual(
                own["managed_symlinks"][str(bin_link)],
                {"harness": "shared", "kind": "bin", "link_target": expected_target},
            )

            doc = _run_python_installer("--doctor", "--home", str(home))
            self.assertEqual(doc.returncode, 0, doc.stdout)
            doc_data = json.loads(doc.stdout)
            self.assertEqual(doc_data["status"], "ok", doc_data)
            self.assertTrue(any(c["check"] == "managed-symlinks" for c in doc_data["checks"]), doc_data)

            second = _run_python_installer("--apply", "--link-bin", "--home", str(home))
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(second.stderr, "")
            self.assertEqual(json.loads(second.stdout)["created_symlinks"], 0)
            self.assertEqual(os.readlink(bin_link), expected_target)

            # Without --link-bin, default apply creates no bin link or ownership entry
            plain_home = root / "plain-home"
            plain = _run_python_installer("--apply", "--home", str(plain_home))
            self.assertEqual(plain.returncode, 0, plain.stderr)
            plain_link = plain_home / ".local" / "bin" / "agent-kit"
            self.assertFalse(plain_link.exists())
            self.assertFalse(plain_link.is_symlink())
            plain_own = sa.load_ownership_manifest(sa.default_ownership_path(plain_home))
            self.assertFalse(any(v.get("kind") == "bin" for v in plain_own["managed_symlinks"].values()))

    def test_link_bin_dry_run_and_foreign_collision_refusal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            bin_link = home / ".local" / "bin" / "agent-kit"

            dry = _run_python_installer("--dry-run", "--link-bin", "--home", str(home))
            self.assertEqual(dry.returncode, 0, dry.stderr)
            data = json.loads(dry.stdout)
            planned = [s for s in data["create_symlinks"] if s["path"] == str(bin_link)]
            self.assertEqual(len(planned), 1, data["create_symlinks"])
            self.assertEqual(planned[0]["harness"], "shared")
            self.assertEqual(planned[0]["kind"], "bin")
            self.assertEqual(planned[0]["link_target"], str((REPO / "bin" / "agent-kit").resolve()))
            self.assertFalse((home / ".local").exists())

            bin_link.parent.mkdir(parents=True)
            bin_link.write_text("foreign bin tool\n", encoding="utf-8")
            refused = _run_python_installer("--apply", "--link-bin", "--home", str(home))
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn("ERROR: Refusing install due to non-owned target collisions", refused.stderr)
            self.assertIn(str(bin_link), refused.stderr)
            self.assertIn("existing non-owned file or directory at target path", refused.stderr)
            self.assertEqual(bin_link.read_text(encoding="utf-8"), "foreign bin tool\n")
            self.assertFalse((home / ".agents" / "backups").exists())

    def test_doctor_detects_missing_bin_link_and_moved_checkout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            home = root / "home"
            bin_link = home / ".local" / "bin" / "agent-kit"

            applied = _run_python_installer("--apply", "--link-bin", "--home", str(home))
            self.assertEqual(applied.returncode, 0, applied.stderr)
            ok = _run_python_installer("--doctor", "--home", str(home))
            self.assertEqual(ok.returncode, 0, ok.stdout)

            bin_link.unlink()
            missing = _run_python_installer("--doctor", "--home", str(home))
            self.assertNotEqual(missing.returncode, 0)
            missing_data = json.loads(missing.stdout)
            self.assertEqual(missing_data["status"], "fail")
            self.assertTrue(
                any(
                    c["severity"] == "FAIL" and c["check"] == "managed-symlink" and str(bin_link) in c["detail"]
                    for c in missing_data["checks"]
                ),
                missing_data,
            )

            restored = _run_python_installer("--apply", "--link-bin", "--home", str(home))
            self.assertEqual(restored.returncode, 0, restored.stderr)
            own_path = sa.default_ownership_path(home)
            own = sa.load_ownership_manifest(own_path)
            stale_root = str(root / "gone-checkout")
            own["repo_root"] = stale_root
            sa.save_ownership_manifest(own_path, own)

            moved = _run_python_installer("--doctor", "--home", str(home))
            self.assertNotEqual(moved.returncode, 0)
            moved_data = json.loads(moved.stdout)
            moved_details = [c["detail"] for c in moved_data["checks"] if c["check"] == "checkout-moved"]
            self.assertEqual(len(moved_details), 1, moved_data)
            detail = moved_details[0]
            self.assertTrue(
                detail.startswith(f"checkout moved: run ./install.sh --apply --link-bin --home {home}"),
                detail,
            )
            self.assertIn(stale_root, detail)
            self.assertIn(str(REPO.resolve()), detail)

            # No bin entry in ownership: doctor omits --link-bin from the reinstall command
            plain_home = root / "plain-home"
            plain_apply = _run_python_installer("--apply", "--home", str(plain_home))
            self.assertEqual(plain_apply.returncode, 0, plain_apply.stderr)
            plain_own_path = sa.default_ownership_path(plain_home)
            plain_own = sa.load_ownership_manifest(plain_own_path)
            plain_own["repo_root"] = stale_root
            sa.save_ownership_manifest(plain_own_path, plain_own)
            plain_moved = _run_python_installer("--doctor", "--home", str(plain_home))
            self.assertNotEqual(plain_moved.returncode, 0)
            plain_detail = next(
                c["detail"]
                for c in json.loads(plain_moved.stdout)["checks"]
                if c["check"] == "checkout-moved"
            )
            self.assertTrue(
                plain_detail.startswith(f"checkout moved: run ./install.sh --apply --home {plain_home}"),
                plain_detail,
            )
            self.assertNotIn("--link-bin", plain_detail)

    def test_moved_checkout_recovery_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            home = root / "home"
            old = root / "old"
            new = root / "new"
            bin_link = home / ".local" / "bin" / "agent-kit"
            old.mkdir()
            archive = subprocess.run(
                ["git", "archive", "HEAD"], cwd=REPO, capture_output=True, check=True
            ).stdout
            with tarfile.open(fileobj=io.BytesIO(archive)) as tf:
                tf.extractall(old)

            installed = subprocess.run(
                [str(old / "install.sh"), "--apply", "--link-bin", "--home", str(home)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(installed.returncode, 0, installed.stderr)
            old_launcher = str(old.resolve() / "bin" / "agent-kit")
            self.assertEqual(os.readlink(bin_link), old_launcher)

            old.rename(new)
            new_launcher = str(new.resolve() / "bin" / "agent-kit")
            broken = subprocess.run(
                ["/bin/sh", str(bin_link), "--version"], capture_output=True, text=True, check=False
            )
            self.assertNotEqual(broken.returncode, 0)

            def run_new(*args: str) -> subprocess.CompletedProcess[str]:
                return subprocess.run(
                    [str(new / "install.sh"), *args], capture_output=True, text=True, check=False
                )

            moved = run_new("--doctor", "--home", str(home))
            self.assertNotEqual(moved.returncode, 0)
            self.assertTrue(
                any(
                    c["check"] == "checkout-moved"
                    for c in json.loads(moved.stdout)["checks"]
                )
            )

            recovered = run_new("--apply", "--link-bin", "--home", str(home))
            self.assertEqual(recovered.returncode, 0, recovered.stderr)
            self.assertEqual(os.readlink(bin_link), new_launcher)
            repaired = subprocess.run(
                [str(bin_link), "--version"], capture_output=True, text=True, check=False
            )
            self.assertEqual(repaired.returncode, 0, repaired.stderr)
            self.assertEqual(repaired.stdout.strip(), (new / "VERSION").read_text().strip())
            self.assertEqual(run_new("--doctor", "--home", str(home)).returncode, 0)

            rolled_back = run_new(
                "--rollback", json.loads(recovered.stdout)["timestamp"], "--home", str(home)
            )
            self.assertEqual(rolled_back.returncode, 0, rolled_back.stderr)
            self.assertEqual(os.readlink(bin_link), old_launcher)
            own = sa.load_ownership_manifest(sa.default_ownership_path(home))
            self.assertEqual(own["repo_root"], str(old.resolve()))
            still_moved = run_new("--doctor", "--home", str(home))
            self.assertNotEqual(still_moved.returncode, 0)
            self.assertTrue(
                any(
                    c["check"] == "checkout-moved"
                    for c in json.loads(still_moved.stdout)["checks"]
                )
            )

    def test_doctor_quotes_home_in_moved_checkout_recovery_command(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            home = root / "my home"
            applied = _run_python_installer("--apply", "--home", str(home))
            self.assertEqual(applied.returncode, 0, applied.stderr)
            own_path = sa.default_ownership_path(home)
            own = sa.load_ownership_manifest(own_path)
            own["repo_root"] = str(root / "gone-checkout")
            sa.save_ownership_manifest(own_path, own)

            moved = _run_python_installer("--doctor", "--home", str(home))
            self.assertNotEqual(moved.returncode, 0)
            detail = next(
                c["detail"]
                for c in json.loads(moved.stdout)["checks"]
                if c["check"] == "checkout-moved"
            )
            self.assertIn(f"--home {shlex.quote(str(home))}", detail)
            self.assertNotIn(f"--home {home} ", detail)

    def test_doctor_recovery_preserves_only_selection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            home = root / "home"
            applied = _run_python_installer("--apply", "--only", "codex", "--home", str(home))
            self.assertEqual(applied.returncode, 0, applied.stderr)
            own_path = sa.default_ownership_path(home)
            own = sa.load_ownership_manifest(own_path)
            own["repo_root"] = str(root / "gone-checkout")
            sa.save_ownership_manifest(own_path, own)

            moved = _run_python_installer("--doctor", "--home", str(home))
            self.assertNotEqual(moved.returncode, 0)
            detail = next(
                c["detail"]
                for c in json.loads(moved.stdout)["checks"]
                if c["check"] == "checkout-moved"
            )
            self.assertIn("--only codex", detail)
            self.assertNotIn("--only claude-code", detail)
            self.assertNotIn("--only opencode", detail)

    def test_doctor_recovery_preserves_custom_ownership_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            home = root / "home"
            own_path = root / "custom ownership.json"
            applied = _run_python_installer(
                "--apply", "--ownership-file", str(own_path), "--home", str(home)
            )
            self.assertEqual(applied.returncode, 0, applied.stderr)
            own = sa.load_ownership_manifest(own_path)
            own["repo_root"] = str(root / "gone-checkout")
            sa.save_ownership_manifest(own_path, own)

            moved = _run_python_installer(
                "--doctor", "--ownership-file", str(own_path), "--home", str(home)
            )
            self.assertNotEqual(moved.returncode, 0)
            detail = next(
                c["detail"]
                for c in json.loads(moved.stdout)["checks"]
                if c["check"] == "checkout-moved"
            )
            self.assertIn(
                f"--ownership-file {shlex.quote(str(own_path))}", detail
            )

    def test_link_bin_uninstall_removes_owned_link_but_preserves_foreign(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            home = root / "home"
            bin_link = home / ".local" / "bin" / "agent-kit"

            applied = _run_python_installer("--apply", "--link-bin", "--home", str(home))
            self.assertEqual(applied.returncode, 0, applied.stderr)
            timestamp = json.loads(applied.stdout)["timestamp"]
            self.assertTrue(timestamp)

            # Rollback of the apply removes the created bin link and its ownership record
            rolled_back = _run_python_installer("--rollback", timestamp, "--home", str(home))
            self.assertEqual(rolled_back.returncode, 0, rolled_back.stderr)
            rb_data = json.loads(rolled_back.stdout)
            self.assertGreater(rb_data["removed_created_symlinks"], 0)
            self.assertFalse(bin_link.is_symlink())
            self.assertFalse(sa.default_ownership_path(home).is_file())

            # Re-apply, add a foreign file next to the bin link, then uninstall
            reapplied = _run_python_installer("--apply", "--link-bin", "--home", str(home))
            self.assertEqual(reapplied.returncode, 0, reapplied.stderr)
            foreign_file = bin_link.parent / "my-tool"
            foreign_file.write_text("mine\n", encoding="utf-8")
            uninstalled = _run_python_installer("--uninstall", "--home", str(home))
            self.assertEqual(uninstalled.returncode, 0, uninstalled.stderr)
            self.assertFalse(bin_link.is_symlink())
            self.assertFalse(bin_link.exists())
            self.assertEqual(foreign_file.read_text(encoding="utf-8"), "mine\n")
            own = sa.load_ownership_manifest(sa.default_ownership_path(home))
            self.assertNotIn(str(bin_link), own["managed_symlinks"])

            # A user-replaced foreign symlink at the bin path is skipped, not removed
            reinstalled = _run_python_installer("--apply", "--link-bin", "--home", str(home))
            self.assertEqual(reinstalled.returncode, 0, reinstalled.stderr)
            foreign_target = root / "foreign-tool"
            foreign_target.mkdir()
            bin_link.unlink()
            bin_link.symlink_to(foreign_target)
            skipped = _run_python_installer("--uninstall", "--home", str(home))
            self.assertEqual(skipped.returncode, 0, skipped.stderr)
            skip_data = json.loads(skipped.stdout)
            self.assertTrue(
                any(
                    s["path"] == str(bin_link) and "symlink target changed" in s["reason"]
                    for s in skip_data["skipped_symlinks"]
                ),
                skip_data,
            )
            self.assertTrue(bin_link.is_symlink())
            self.assertEqual(os.readlink(bin_link), str(foreign_target))

    def test_link_bin_does_not_adopt_preexisting_matching_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            home = root / "home"
            bin_link = home / ".local" / "bin" / "agent-kit"
            bin_link.parent.mkdir(parents=True)
            bin_link.symlink_to(REPO / "bin" / "agent-kit")

            applied = _run_python_installer("--apply", "--link-bin", "--home", str(home))
            self.assertEqual(applied.returncode, 0, applied.stderr)
            data = json.loads(applied.stdout)
            self.assertIn(str(bin_link), data["preexisting_unmanaged_links"])
            own = sa.load_ownership_manifest(sa.default_ownership_path(home))
            self.assertNotIn(str(bin_link), own["managed_symlinks"])

            uninstalled = _run_python_installer("--uninstall", "--home", str(home))
            self.assertEqual(uninstalled.returncode, 0, uninstalled.stderr)
            self.assertTrue(bin_link.is_symlink())
            self.assertEqual(os.readlink(bin_link), str(REPO / "bin" / "agent-kit"))

    def test_link_bin_reports_redirected_managed_link_as_drift(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            home = root / "home"
            bin_link = home / ".local" / "bin" / "agent-kit"
            applied = _run_python_installer("--apply", "--link-bin", "--home", str(home))
            self.assertEqual(applied.returncode, 0, applied.stderr)

            wrapper = root / "wrapper"
            wrapper.write_text("#!/bin/sh\n", encoding="utf-8")
            bin_link.unlink()
            bin_link.symlink_to(wrapper)

            reapplied = _run_python_installer("--apply", "--link-bin", "--home", str(home))
            self.assertEqual(reapplied.returncode, 0, reapplied.stderr)
            data = json.loads(reapplied.stdout)
            self.assertIn(str(bin_link), [item["path"] for item in data["drifted_managed_links"]])
            self.assertEqual(os.readlink(bin_link), str(wrapper))
            doctor = _run_python_installer("--doctor", "--home", str(home))
            self.assertNotEqual(doctor.returncode, 0)
            self.assertTrue(
                any(
                    c["check"] == "managed-symlink-drift" and str(bin_link) in c["detail"]
                    for c in json.loads(doctor.stdout)["checks"]
                )
            )

            # A stale recorded target does not license rewriting a redirected launcher.
            own_path = sa.default_ownership_path(home)
            own = sa.load_ownership_manifest(own_path)
            own["managed_symlinks"][str(bin_link)]["link_target"] = str(root / "old" / "bin" / "agent-kit")
            sa.save_ownership_manifest(own_path, own)
            preserved = _run_python_installer("--apply", "--link-bin", "--home", str(home))
            self.assertEqual(preserved.returncode, 0, preserved.stderr)
            preserved_data = json.loads(preserved.stdout)
            self.assertIn(
                str(bin_link), [item["path"] for item in preserved_data["drifted_managed_links"]]
            )
            self.assertEqual(os.readlink(bin_link), str(wrapper))

    def test_migration_overlap_predicate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td).resolve()
            target = root / ".claude/skills/quick-task"
            identity = inst._target_identity(target)
            self.assertEqual(identity, target)
            for protected in (identity / "agent-kit-ownership.json",
                              identity / "backups/2026T000000Z",
                              identity / "checkout/rules"):
                self.assertTrue(inst._within(identity, inst._target_identity(protected)))
            self.assertFalse(inst._within(identity, pathlib.Path("/srv/agent-kit")))
            self.assertFalse(inst._within(identity, identity.parent))

            link = root / "quick-task"
            link.symlink_to(REPO / "skills/quick-task")
            linked_identity = inst._target_identity(link)
            self.assertEqual(linked_identity, link)
            self.assertFalse(inst._within(REPO.resolve(), linked_identity))

    def test_migration_refuses_protected_path_inside_target(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            target = home / ".claude/skills/quick-task"
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text("custom")
            own = target / "ownership.json"
            backups = home / ".agents/backups"
            token = inst.plan_migrate(home, only=["claude-code"], ownership_path=own)["review_token"]
            with self.assertRaisesRegex(ValueError, "ownership manifest.*quick-task"):
                inst.apply_install(home, backups, only=["claude-code"], migrate=True,
                                   review_token=token, ownership_path=own)
            self.assertFalse(backups.exists())
            self.assertEqual((target / "SKILL.md").read_text(), "custom")
            self.assertFalse(target.is_symlink())

            # A target that is itself a symlink into the repo is not an overlap.
            shutil.rmtree(target)
            relative = os.path.relpath(REPO / "skills/quick-task", target.parent)
            target.symlink_to(relative)
            token = inst.plan_migrate(home, only=["claude-code"])["review_token"]
            result = inst.apply_install(home, backups, only=["claude-code"], migrate=True,
                                        review_token=token)
            self.assertTrue(target.is_symlink())
            self.assertEqual(os.readlink(target), str(REPO / "skills/quick-task"))
            self.assertEqual(result["migrated_skills"], 1)

    def test_migration_refuses_symlinked_ownership_inside_target(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            target = home / ".claude/skills/quick-task"
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text("custom")
            outside = home / "outside-ownership.json"
            own = target / "ownership.json"
            own.symlink_to(outside)
            backups = home / ".agents/backups"
            token = inst.plan_migrate(home, only=["claude-code"], ownership_path=own)["review_token"]
            with self.assertRaisesRegex(ValueError, "ownership manifest path is inside target"):
                inst.apply_install(home, backups, only=["claude-code"], migrate=True,
                                   review_token=token, ownership_path=own)
            self.assertFalse(outside.exists())
            self.assertFalse(backups.exists())
            self.assertFalse(target.is_symlink())

    def test_migration_recovery_skips_concurrently_modified_target(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            claude = home / ".claude/skills/quick-task"
            codex = home / ".agents/skills/quick-task"
            for path, content in ((claude, "claude original"), (codex, "codex original")):
                path.mkdir(parents=True)
                (path / "SKILL.md").write_text(content)
            foreign = home / "foreign-skill"
            foreign.mkdir()
            (foreign / "SKILL.md").write_text("foreign")
            backups = home / ".agents/backups"
            token = inst.plan_migrate(home, only=["claude-code", "codex"])["review_token"]
            write = inst.sa._atomic_write_bytes

            def fail_rule(path, *args, **kwargs):
                if pathlib.Path(path) == home / ".claude/CLAUDE.md":
                    codex.unlink()
                    codex.symlink_to(foreign)
                    raise OSError("simulated rule write failure")
                return write(path, *args, **kwargs)

            with mock.patch.object(inst.sa, "_atomic_write_bytes", side_effect=fail_rule):
                with self.assertRaisesRegex(RuntimeError, "left concurrently modified targets") as caught:
                    inst.apply_install(home, backups, only=["claude-code", "codex"],
                                       migrate=True, review_token=token)
            message = str(caught.exception)
            self.assertIn(str(codex), message)
            self.assertIn(str(backups), message)
            self.assertTrue(claude.is_dir())
            self.assertEqual((claude / "SKILL.md").read_text(), "claude original")
            self.assertTrue(codex.is_symlink())
            self.assertEqual(os.readlink(codex), str(foreign))

    def test_migration_interrupt_during_cleanup_keeps_completed_status(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            target = home / ".claude/skills/quick-task"
            target.mkdir(parents=True)
            skill_file = target / "SKILL.md"
            skill_file.write_text("original")
            backups = home / ".agents/backups"
            token = inst.plan_migrate(home, only=["claude-code"])["review_token"]
            rmtree = shutil.rmtree

            def interrupt(path, *args, **kwargs):
                staged = pathlib.Path(path)
                if staged.name.startswith(".agent-kit-migration-"):
                    (staged / "SKILL.md").unlink()
                    raise KeyboardInterrupt("simulated interrupt")
                return rmtree(path, *args, **kwargs)

            with mock.patch.object(inst.shutil, "rmtree", side_effect=interrupt):
                with self.assertRaises(KeyboardInterrupt):
                    inst.apply_install(home, backups, only=["claude-code"],
                                       migrate=True, review_token=token)
            self.assertTrue(target.is_symlink())
            backup_dir = next(p for p in backups.iterdir() if p.is_dir())
            manifest = json.loads((backup_dir / "manifest.json").read_text())
            self.assertEqual(manifest["status"], "completed")
            sa.rollback_sync(backups, manifest["timestamp"])
            self.assertFalse(target.is_symlink())
            self.assertEqual(skill_file.read_text(), "original")

    def test_migration_rollback_retry_after_failed_directory_rename(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            target = home / ".claude/skills/quick-task"
            target.mkdir(parents=True)
            skill_file = target / "SKILL.md"
            skill_file.write_text("original")
            backups = home / ".agents/backups"
            result = inst.apply_install(home, backups, only=["claude-code"], migrate=True,
                                        review_token=inst.plan_migrate(home, only=["claude-code"])["review_token"])
            manifest_path = pathlib.Path(result["manifest_path"])
            replace = sa.os.replace

            def fail_target(src, dst, *args, **kwargs):
                if pathlib.Path(dst) == target:
                    raise OSError("simulated rename failure")
                return replace(src, dst, *args, **kwargs)

            with mock.patch.object(sa.os, "replace", side_effect=fail_target):
                with self.assertRaisesRegex(OSError, "simulated rename failure"):
                    sa.rollback_sync(backups, result["timestamp"])
            self.assertTrue(target.is_symlink())
            self.assertEqual(json.loads(manifest_path.read_text())["status"], "rolling_back")
            sa.rollback_sync(backups, result["timestamp"])
            self.assertFalse(target.is_symlink())
            self.assertEqual(skill_file.read_text(), "original")

    def test_directory_restore_preserves_symlink_when_replace_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            target = home / ".claude/skills/quick-task"
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text("original")
            backups = home / ".agents/backups"
            result = inst.apply_install(home, backups, only=["claude-code"], migrate=True,
                                        review_token=inst.plan_migrate(home, only=["claude-code"])["review_token"])
            replace = sa.os.replace

            def reject(src, dst, *args, **kwargs):
                if pathlib.Path(dst) == target:
                    raise OSError(errno.ENOTDIR, "simulated macOS rejection")
                return replace(src, dst, *args, **kwargs)

            with mock.patch.object(sa.os, "replace", side_effect=reject):
                with self.assertRaises(OSError):
                    sa.rollback_sync(backups, result["timestamp"])
            self.assertTrue(target.is_symlink())
            self.assertEqual(os.readlink(target), str(REPO / "skills/quick-task"))
            self.assertFalse(list(target.parent.glob(".quick-task.agent-kit-replace-*")))
            sa.rollback_sync(backups, result["timestamp"])
            self.assertEqual((target / "SKILL.md").read_text(), "original")

    def test_migration_cross_harness_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            codex_dir = home / ".agents/skills"
            codex_dir.mkdir(parents=True)
            codex = codex_dir / "quick-task"
            codex.mkdir()
            codex_file = codex / "SKILL.md"
            codex_file.write_text("codex original")
            os.chmod(codex_file, 0o640)
            os.chmod(codex, 0o750)
            claude_dir = home / ".claude/skills"
            claude_dir.mkdir(parents=True)
            relative = os.path.relpath(codex, claude_dir)
            claude = claude_dir / "quick-task"
            claude.symlink_to(relative)
            claude_extra = claude_dir / "my-claude-skill"
            claude_extra.mkdir()
            (claude_extra / "SKILL.md").write_text("claude extra")
            codex_extra = codex_dir / "my-codex-skill"
            codex_extra.mkdir()
            (codex_extra / "SKILL.md").write_text("codex extra")

            args = ("--home", str(home), "--migrate", "--only", "claude-code", "--only", "codex")
            preview = _run_installer(*args, "--dry-run")
            self.assertEqual(preview.returncode, 0, preview.stderr)
            applied = _run_installer(*args, "--apply",
                                     "--review-token", json.loads(preview.stdout)["review_token"])
            self.assertEqual(applied.returncode, 0, applied.stderr)
            data = json.loads(applied.stdout)
            self.assertEqual(data["migrated_skills"], 2)
            expected_skill_target = (
                str(home / ".agents/agent-kit/current/skills/quick-task")
                if os.environ.get("AGENT_KIT_BIN")
                else str(REPO / "skills/quick-task")
            )
            self.assertTrue(claude.is_symlink())
            self.assertEqual(os.readlink(claude), expected_skill_target)
            self.assertTrue(codex.is_symlink())
            self.assertEqual(os.readlink(codex), expected_skill_target)
            self.assertEqual((claude_extra / "SKILL.md").read_text(), "claude extra")
            self.assertEqual((codex_extra / "SKILL.md").read_text(), "codex extra")
            owned = json.loads((home / ".agents/agent-kit-ownership.json").read_text())
            self.assertIn(str(claude), owned["managed_symlinks"])
            self.assertIn(str(codex), owned["managed_symlinks"])

            rolled = _run_installer("--home", str(home), "--rollback", data["timestamp"])
            self.assertEqual(rolled.returncode, 0, rolled.stderr)
            self.assertEqual(os.readlink(claude), relative)
            self.assertTrue(codex.is_dir())
            self.assertEqual(codex_file.read_text(), "codex original")
            self.assertEqual(codex_file.stat().st_mode & 0o777, 0o640)
            self.assertEqual(codex.stat().st_mode & 0o777, 0o750)
            self.assertEqual((claude_extra / "SKILL.md").read_text(), "claude extra")
            self.assertEqual((codex_extra / "SKILL.md").read_text(), "codex extra")


    def test_engineer_skill_installs_across_harnesses_and_rolls_back(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            expected = (REPO / "skills/engineer/SKILL.md").read_text(encoding="utf-8")
            skill_dirs = (".claude/skills", ".agents/skills", ".config/opencode/skills")

            res = inst.apply_install(home, backups, repo_root=REPO)
            for skills_dir in skill_dirs:
                link = home / skills_dir / "engineer"
                self.assertTrue(link.is_symlink())
                self.assertEqual((link / "SKILL.md").read_text(encoding="utf-8"), expected)

            doc = inst.run_doctor(home, repo_root=REPO)
            self.assertEqual(doc["status"], "ok", doc)

            un = inst.apply_uninstall(home, backups)
            for skills_dir in skill_dirs:
                link = home / skills_dir / "engineer"
                self.assertFalse(link.exists() or link.is_symlink())

            sa.rollback_sync(backups, un["timestamp"])
            for skills_dir in skill_dirs:
                self.assertTrue((home / skills_dir / "engineer" / "SKILL.md").is_file())

            sa.rollback_sync(backups, res["timestamp"])
            for skills_dir in skill_dirs:
                link = home / skills_dir / "engineer"
                self.assertFalse(link.exists() or link.is_symlink())


if __name__ == "__main__":
    unittest.main()
