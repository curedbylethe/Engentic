import hashlib
import json
import os
import pathlib
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

from cli_test_support import REPO, resolve_binary, run_installer as _run_installer

MANAGED_START = "<!-- engentic:managed-rules:start -->"
OWNERSHIP_SCHEMA_VERSION = 2


def _default_ownership_path(home: pathlib.Path) -> pathlib.Path:
    return home / ".agents" / "engentic-ownership.json"


def _apply_install(
    home: pathlib.Path,
    *,
    only: list[str] | None = None,
    ownership_path: pathlib.Path | None = None,
    backup_root: pathlib.Path | None = None,
    migrate: bool = False,
    review_token: str | None = None,
    prune_managed_broken: bool = False,
) -> dict:
    args = ["--home", str(home), "--apply"]
    if backup_root is not None:
        args.extend(["--backup-root", str(backup_root)])
    if ownership_path is not None:
        args.extend(["--ownership-file", str(ownership_path)])
    for h in only or []:
        args.extend(["--only", h])
    if migrate:
        args.append("--migrate")
    if review_token is not None:
        args.extend(["--review-token", review_token])
    if prune_managed_broken:
        args.append("--prune-managed-broken")
    res = _run_installer(*args)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or res.stdout.strip())
    return json.loads(res.stdout)


def _plan_install(
    home: pathlib.Path,
    *,
    only: list[str] | None = None,
    ownership_path: pathlib.Path | None = None,
    migrate: bool = False,
) -> dict:
    args = ["--home", str(home), "--dry-run"]
    if ownership_path is not None:
        args.extend(["--ownership-file", str(ownership_path)])
    for h in only or []:
        args.extend(["--only", h])
    if migrate:
        args.append("--migrate")
    res = _run_installer(*args)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or res.stdout.strip())
    return json.loads(res.stdout)


def _run_doctor(
    home: pathlib.Path,
    *,
    only: list[str] | None = None,
    ownership_path: pathlib.Path | None = None,
) -> dict:
    args = ["--home", str(home), "--doctor"]
    if ownership_path is not None:
        args.extend(["--ownership-file", str(ownership_path)])
    for h in only or []:
        args.extend(["--only", h])
    res = _run_installer(*args)
    return json.loads(res.stdout)


def _apply_uninstall(
    home: pathlib.Path,
    *,
    only: list[str] | None = None,
    ownership_path: pathlib.Path | None = None,
) -> dict:
    args = ["--home", str(home), "--uninstall"]
    if ownership_path is not None:
        args.extend(["--ownership-file", str(ownership_path)])
    for h in only or []:
        args.extend(["--only", h])
    res = _run_installer(*args)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or res.stdout.strip())
    return json.loads(res.stdout)


def _rollback(
    home: pathlib.Path,
    timestamp: str,
    *,
    force: bool = False,
    backup_root: pathlib.Path | None = None,
) -> dict:
    args = ["--home", str(home), "--rollback", timestamp]
    if backup_root is not None:
        args.extend(["--backup-root", str(backup_root)])
    if force:
        args.append("--force")
    res = _run_installer(*args)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or res.stdout.strip())
    return json.loads(res.stdout)


class TestInstaller(unittest.TestCase):
    @unittest.skipUnless(sys.platform in {"darwin", "linux"}, "requires Unix inline setup")
    def test_setup_restores_terminal_on_sigterm(self):
        import fcntl
        import pty
        import select
        import signal
        import struct
        import termios

        with tempfile.TemporaryDirectory() as home:
            master, slave = pty.openpty()
            try:
                fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
                saved = termios.tcgetattr(slave)
                env = dict(os.environ, HOME=home, TERM="xterm")
                with subprocess.Popen(
                    [resolve_binary()], stdin=slave, stdout=slave, stderr=slave, env=env
                ) as setup:
                    try:
                        output = b""
                        while b"Q cancel" not in output:
                            self.assertTrue(select.select([master], [], [], 5)[0], output)
                            output += os.read(master, 8192)
                        self.assertFalse(termios.tcgetattr(slave)[3] & termios.ICANON)
                        setup.terminate()
                        self.assertEqual(setup.wait(timeout=5), 128 + signal.SIGTERM)
                        restored = termios.tcgetattr(slave)
                        # The kernel can set PENDIN when canonical input resumes.
                        pending = getattr(termios, "PENDIN", 0)
                        restored[3] &= ~pending
                        saved[3] &= ~pending
                        self.assertEqual(restored, saved)
                    finally:
                        if setup.poll() is None:
                            setup.kill()
            finally:
                os.close(master)
                os.close(slave)

    def test_newer_ownership_manifest_blocks_installer_mutations(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents/backups"
            ownership = home / "custom-ownership.json"
            ownership.write_text("{}")
            install = _apply_install(home, only=["codex"], ownership_path=ownership)
            rule = home / ".codex/AGENTS.md"
            skill = home / ".agents/skills/quick-task"
            backup = pathlib.Path(install["manifest_path"])
            compatible = ownership.read_bytes()
            data = json.loads(ownership.read_bytes())
            supported_cli = OWNERSHIP_SCHEMA_VERSION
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
                    self.assertEqual((ownership.read_bytes(), rule.read_bytes(), os.readlink(skill),
                                      backup.read_bytes(), sorted(backups.iterdir())), before)

            ownership.write_bytes(compatible)
            transaction = json.loads(backup.read_bytes())
            record = transaction["ownership_backup"]
            saved = pathlib.Path(record["backup_file"])
            newer = json.dumps(data).encode()
            saved.write_bytes(newer)
            record["sha256_before"] = hashlib.sha256(newer).hexdigest()
            backup.write_text(json.dumps(transaction))
            before = (ownership.read_bytes(), rule.read_bytes(), os.readlink(skill),
                      backup.read_bytes(), sorted(backups.iterdir()))
            res_rb = _run_installer("--home", str(home), "--rollback", install["timestamp"], "--force")
            self.assertEqual(res_rb.returncode, 1, res_rb.stdout)
            self.assertIn(f"version {data['version']}", res_rb.stderr)
            self.assertEqual((ownership.read_bytes(), rule.read_bytes(), os.readlink(skill),
                              backup.read_bytes(), sorted(backups.iterdir())), before)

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
            manifest = _default_ownership_path(home)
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
            _apply_install(home, only=["codex"])
            rule = home / ".codex/AGENTS.md"
            original = rule.rename(home / "user-file")
            for diagnostic, replacement in (
                ("managed-rule-file", None),
                ("managed-rule-file", original),
                ("managed-rule-delimiters", MANAGED_START + "\n"),
                ("managed-rule-block", "# user rules\n"),
            ):
                with self.subTest(diagnostic=diagnostic, replacement=replacement):
                    if isinstance(replacement, pathlib.Path):
                        rule.symlink_to(replacement)
                    elif replacement is not None:
                        rule.write_text(replacement)
                    report = _run_doctor(home, only=["codex"])
                    self.assertEqual(report["status"], "fail")
                    self.assertIn((diagnostic, "FAIL"), [(c["check"], c["severity"]) for c in report["checks"]])
                    rule.unlink(missing_ok=True)

    def test_doctor_reports_broken_assets_and_skill_integrity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            _apply_install(home, only=["codex"])
            release_dir = (home / ".agents/engentic/current").resolve()
            (release_dir / "skills/quick-task/SKILL.md").unlink()
            (release_dir / "contracts").rename(release_dir / "moved-contracts")

            report = _run_doctor(home, only=["codex"])
            self.assertEqual(report["status"], "fail")
            failed = {c["check"] for c in report["checks"] if c["severity"] == "FAIL"}
            self.assertTrue({"skill-integrity", "shared-contracts"}.issubset(failed), failed)

    def test_doctor_warns_about_duplicate_skills_and_preserves_foreign_broken_links(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            _apply_install(home, only=["codex"])
            (home / ".codex/skills/quick-task").mkdir(parents=True)
            broken = home / ".agents/skills/foreign-skill"
            broken.symlink_to("missing-target")

            report = _run_doctor(home, only=["codex"])
            self.assertEqual(report["status"], "ok")
            warnings = {c["check"]: c["detail"] for c in report["checks"] if c["severity"] == "WARN"}
            self.assertIn("quick-task", warnings["duplicate-skill-discovery"])
            self.assertIn(str(broken), warnings["foreign-broken-symlinks"])
            self.assertEqual(os.readlink(broken), "missing-target")

    def test_uninstall_refuses_bad_rule_before_mutating_owned_state(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents/backups"
            _apply_install(home, only=["codex"])
            rule = home / ".codex/AGENTS.md"
            rule.write_text(MANAGED_START + "\n")
            skill = home / ".agents/skills/quick-task"
            link_text = os.readlink(skill)
            manifest = _default_ownership_path(home)
            ownership = manifest.read_bytes()
            backup_names = sorted(backups.iterdir())

            result = _run_installer("--home", str(home), "--uninstall", "--only", "codex")
            self.assertEqual(result.returncode, 1)
            self.assertIn("Uninstall preflight failed", result.stderr)
            self.assertIn("Malformed or duplicate engentic delimiters", result.stderr)
            self.assertEqual(rule.read_text(), MANAGED_START + "\n")
            self.assertEqual(os.readlink(skill), link_text)
            self.assertEqual(manifest.read_bytes(), ownership)
            self.assertEqual(sorted(backups.iterdir()), backup_names)

    def test_rollback_preflights_backup_checksums_and_modified_rule(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            _apply_install(home, only=["claude-code"])
            rule = home / ".codex/AGENTS.md"
            rule.parent.mkdir(parents=True)
            rule.write_text("# User rules\n")
            install = _apply_install(home, only=["codex"])
            install_manifest = pathlib.Path(install["manifest_path"])
            manifest_bytes = install_manifest.read_bytes()
            backup = json.loads(manifest_bytes)
            ownership = _default_ownership_path(home)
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
                    with self.assertRaisesRegex(RuntimeError, f"Backup checksum mismatch for {label}"):
                        _rollback(home, install["timestamp"])
                    self.assertEqual(rule.read_bytes(), installed_rule)
                    self.assertEqual(ownership.read_bytes(), ownership_bytes)
                    self.assertEqual(os.readlink(skill), link_text)
                    self.assertEqual(install_manifest.read_bytes(), manifest_bytes)
                    backup_file.write_bytes(original)

            rule.write_text("# Changed after install\n")
            with self.assertRaisesRegex(RuntimeError, "was modified after install"):
                _rollback(home, install["timestamp"])
            self.assertEqual(rule.read_text(), "# Changed after install\n")

            rule.unlink()
            with self.assertRaisesRegex(RuntimeError, "was removed or replaced after install"):
                _rollback(home, install["timestamp"])
            self.assertFalse(rule.exists())
            self.assertEqual(ownership.read_bytes(), ownership_bytes)
            self.assertEqual(os.readlink(skill), link_text)
            self.assertEqual(install_manifest.read_bytes(), manifest_bytes)

    def test_migration_rollback_refuses_missing_or_invalid_directory_backup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            target = home / ".claude/skills/quick-task"
            (target / "nested").mkdir(parents=True)
            (target / "nested/local.txt").write_text("local data")
            (target / "SKILL.md").write_text("# User skill")
            token = _plan_install(home, only=["claude-code"], migrate=True)["review_token"]
            install = _apply_install(home, only=["claude-code"], migrate=True, review_token=token)
            manifest_path = pathlib.Path(install["manifest_path"])
            manifest_bytes = manifest_path.read_bytes()
            record = json.loads(manifest_bytes)["directories"][0]
            backup_dir = pathlib.Path(record["backup_dir"])
            ownership = _default_ownership_path(home)
            ownership_bytes = ownership.read_bytes()
            link_text = os.readlink(target)

            moved = backup_dir.rename(backup_dir.with_name("moved-backup"))
            with self.assertRaisesRegex(RuntimeError, "Directory backup missing"):
                _rollback(home, install["timestamp"])
            moved.rename(backup_dir)

            nested = backup_dir / "nested"
            moved = nested.rename(nested.with_name("moved-nested"))
            nested.symlink_to(moved)
            with self.assertRaisesRegex(RuntimeError, "Invalid backup directory"):
                _rollback(home, install["timestamp"])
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
            own = _default_ownership_path(home)
            own.parent.mkdir(parents=True)
            original_ownership = b'{"version":1,"managed_files":{},"managed_symlinks":{}}\n'
            own.write_bytes(original_ownership)
            token = _plan_install(home, only=["claude-code"], migrate=True)["review_token"]
            result = _apply_install(home, only=["claude-code"], migrate=True, review_token=token)
            _rollback(home, result["timestamp"])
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
            first = _plan_install(home, only=["claude-code"], migrate=True)
            self.assertNotIn("private user content", json.dumps(first))
            self.assertNotEqual(
                first["review_token"],
                _plan_install(home, only=["claude-code", "codex"], migrate=True)["review_token"],
            )
            os.chmod(target / "SKILL.md", 0o600)
            self.assertNotEqual(
                first["review_token"],
                _plan_install(home, only=["claude-code"], migrate=True)["review_token"],
            )
            shutil.rmtree(target)
            target.symlink_to("missing-one")
            first_link = _plan_install(home, only=["claude-code"], migrate=True)["review_token"]
            target.unlink()
            target.symlink_to("missing-two")
            self.assertNotEqual(first_link, _plan_install(home, only=["claude-code"], migrate=True)["review_token"])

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
            token = _plan_install(home, only=["claude-code"], migrate=True)["review_token"]
            result = _apply_install(home, only=["claude-code"], migrate=True, review_token=token)
            moved = home / "moved"
            skills.rename(moved)
            skills.symlink_to(moved)
            with self.assertRaisesRegex(RuntimeError, "symlinked ancestor"):
                _rollback(home, result["timestamp"])
            self.assertTrue((moved / "quick-task").is_symlink())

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
            plan = _plan_install(home, only=["claude-code"], migrate=True)
            self.assertEqual(plan["migrations"][0]["type"], "relative-symlink")
            self.assertEqual(plan["migrations"][0]["equivalence"], "equivalent")
            result = _apply_install(home, only=["claude-code"], migrate=True, review_token=plan["review_token"])
            self.assertEqual(os.readlink(link), str(home / ".agents/engentic/current/skills/quick-task"))
            _rollback(home, result["timestamp"])
            self.assertFalse(os.path.isabs(os.readlink(link)))

        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            target = home / ".claude/skills/quick-task"
            target.parent.mkdir(parents=True)
            target.write_text("foreign file")
            plan = _plan_install(home, only=["claude-code"], migrate=True)
            self.assertEqual(plan["migrations"][0]["type"], "file")
            res = _run_installer("--home", str(home), "--only", "claude-code", "--migrate", "--apply",
                                 "--review-token", plan["review_token"])
            self.assertEqual(res.returncode, 1)
            self.assertEqual(target.read_text(), "foreign file")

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
            owned = json.loads(_default_ownership_path(home).read_text())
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

            # Dry-run writes nothing on a fresh HOME
            plan = _plan_install(home)
            self.assertEqual(len(plan["writes"]), 5)
            self.assertGreater(len(plan["create_symlinks"]), 0)
            self.assertEqual(plan["collisions"], [])
            self.assertFalse((home / ".claude").exists())
            self.assertFalse((home / ".agents").exists())

            # Apply installs rules, skill symlinks, shared contracts/hooks/store, and passes doctor
            res = _apply_install(home)
            self.assertEqual(res["applied_files"], 5)
            self.assertGreater(res["created_symlinks"], 0)
            self.assertTrue((home / ".agents" / "engentic" / "contracts" / "WORKFLOW.md").is_file())
            self.assertTrue((home / ".agents" / "engentic" / "hooks" / "one-way-door-guard.sh").is_file())
            self.assertTrue((home / ".agents" / "engentic" / "current" / "RELEASE.json").is_file())
            self.assertTrue((home / ".claude" / "skills" / "quick-task" / "SKILL.md").is_file())
            self.assertTrue((home / ".agents" / "skills" / "quick-task" / "SKILL.md").is_file())
            self.assertTrue((home / ".config" / "opencode" / "skills" / "quick-task" / "SKILL.md").is_file())
            for skills_dir in (".claude/skills", ".agents/skills", ".config/opencode/skills", ".gemini/config/skills", ".copilot/skills", ".cursor/skills"):
                for skill in ("project-init", "research-feature"):
                    self.assertTrue((home / skills_dir / skill / "SKILL.md").is_file())

            doc = _run_doctor(home)
            self.assertEqual(doc["status"], "ok", doc)

            # Second install is an exact no-op
            second = _apply_install(home)
            self.assertEqual(second["applied_files"], 0)
            self.assertEqual(second["created_symlinks"], 0)
            self.assertEqual(second["migrated_skills"], 0)
            self.assertIsNone(second["timestamp"])

            # Uninstall removes owned entries and created rule files cleanly
            un = _apply_uninstall(home)
            self.assertEqual(un["removed_files"], 5)
            self.assertGreater(un["removed_symlinks"], 0)
            self.assertFalse((home / ".claude" / "CLAUDE.md").exists())
            self.assertFalse((home / ".claude" / "skills" / "quick-task").exists())
            self.assertFalse((home / ".agents" / "engentic" / "contracts").exists())

            # Rollback of initial install restores clean pre-install state (after rolling back uninstall first)
            _rollback(home, un["timestamp"])
            self.assertTrue((home / ".claude" / "CLAUDE.md").is_file())
            self.assertTrue((home / ".claude" / "skills" / "quick-task").is_symlink())

            rb_init = _rollback(home, res["timestamp"])
            self.assertEqual(rb_init["restored_files"], 5)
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

            # Collision with a foreign skill sharing an engentic skill name must fail preflight cleanly
            colliding = home / ".claude" / "skills" / "quick-task"
            colliding.mkdir(parents=True)
            (colliding / "SKILL.md").write_text("# foreign quick-task\n", encoding="utf-8")

            with self.assertRaises(RuntimeError) as refusal:
                _apply_install(home, only=["claude-code"])
            self.assertIn("--migrate --dry-run", str(refusal.exception))
            self.assertIn("move the existing target manually", str(refusal.exception))
            self.assertEqual((home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8"), "# My Personal Claude Instructions\n")
            self.assertFalse(backups.exists())

            # Remove collision and install only claude-code
            shutil.rmtree(colliding)
            res = _apply_install(home, only=["claude-code"])
            self.assertEqual(res["applied_files"], 1)
            self.assertFalse((home / ".codex" / "AGENTS.md").exists())
            self.assertIn("# My Personal Claude Instructions", (home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8"))
            self.assertTrue((home / ".claude" / "skills" / "my-custom-skill" / "SKILL.md").is_file())
            self.assertTrue(foreign_dead.is_symlink())

            # Uninstall preserves foreign skill, foreign broken symlink, and personal instructions
            _apply_uninstall(home, only=["claude-code"])
            self.assertEqual((home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8"), "# My Personal Claude Instructions\n")
            self.assertTrue((home / ".claude" / "skills" / "my-custom-skill" / "SKILL.md").is_file())
            self.assertTrue(foreign_dead.is_symlink())
            self.assertFalse((home / ".claude" / "skills" / "quick-task").exists())

    def test_shell_entrypoint_dry_run_and_only_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            p = _run_installer("--dry-run", "--only", "codex", "--home", str(home), use_wrapper=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            data = json.loads(p.stdout)
            self.assertEqual(data["mode"], "dry-run")
            self.assertEqual(data["harnesses"], ["codex"])
            self.assertFalse((home / ".codex").exists())

    def test_partial_uninstall_preserves_shared_ownership_across_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            own_path = _default_ownership_path(home)

            _apply_install(home, only=["claude-code", "codex"])
            before_own = json.loads(own_path.read_text(encoding="utf-8"))
            shared_before = {
                k: v for k, v in before_own["managed_symlinks"].items() if v.get("harness") == "shared"
            }
            self.assertGreaterEqual(len(shared_before), 4)

            un = _apply_uninstall(home, only=["codex"])
            after_own = json.loads(own_path.read_text(encoding="utf-8"))
            for k, v in shared_before.items():
                self.assertEqual(after_own["managed_symlinks"].get(k), v)

            man = json.loads(pathlib.Path(un["manifest_path"]).read_text(encoding="utf-8"))
            bak_own = json.loads(pathlib.Path(man["ownership_backup"]["backup_file"]).read_text(encoding="utf-8"))
            for k, v in shared_before.items():
                self.assertEqual(bak_own["managed_symlinks"].get(k), v)

            self.assertTrue((home / ".agents" / "engentic" / "contracts" / "WORKFLOW.md").is_file())
            self.assertEqual(_run_doctor(home, only=["claude-code"])["status"], "ok")

            _rollback(home, un["timestamp"])
            restored_own = json.loads(own_path.read_text(encoding="utf-8"))
            for k, v in shared_before.items():
                self.assertEqual(restored_own["managed_symlinks"].get(k), v)
            self.assertEqual(_run_doctor(home, only=["claude-code", "codex"])["status"], "ok")

            _apply_uninstall(home, only=["claude-code"])
            self.assertTrue((home / ".agents" / "engentic" / "contracts").is_symlink())
            _apply_uninstall(home, only=["codex"])
            self.assertFalse((home / ".agents" / "engentic" / "contracts").exists())
            self.assertFalse((home / ".agents" / "engentic" / "contracts").is_symlink())

    def test_doctor_detects_symlink_target_drift_and_uninstalled_only_harness(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            _apply_install(home, only=["codex"])

            uninstalled_doc = _run_doctor(home, only=["claude-code"])
            self.assertEqual(uninstalled_doc["status"], "fail")
            self.assertTrue(any(c["check"] == "harness-not-installed" for c in uninstalled_doc["checks"]))

            other_dir = home / "other-skill"
            other_dir.mkdir()
            (other_dir / "SKILL.md").write_text("---\nname: quick-task\ndescription: x\n---\n", encoding="utf-8")
            skill_link = home / ".agents" / "skills" / "quick-task"
            skill_link.unlink()
            skill_link.symlink_to(other_dir)
            drift_doc = _run_doctor(home, only=["codex"])
            self.assertEqual(drift_doc["status"], "fail")
            self.assertTrue(any(c["check"] == "managed-symlink-drift" for c in drift_doc["checks"]))

    def test_out_of_order_rollback_is_rejected_and_reverse_chronological_succeeds(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            own_path = _default_ownership_path(home)

            res_claude = _apply_install(home, only=["claude-code"])
            res_codex = _apply_install(home, only=["codex"])

            shared_contracts = home / ".agents" / "engentic" / "contracts"
            self.assertTrue(shared_contracts.is_symlink())
            own_before = json.loads(own_path.read_text(encoding="utf-8"))
            self.assertTrue(any(v.get("harness") == "codex" for v in own_before["managed_symlinks"].values()))

            with self.assertRaises(RuntimeError) as ctx:
                _rollback(home, res_claude["timestamp"])
            self.assertIn(res_codex["timestamp"], str(ctx.exception))

            with self.assertRaises(RuntimeError):
                _rollback(home, res_claude["timestamp"], force=True)

            self.assertTrue(shared_contracts.is_symlink())
            own_after_refusal = json.loads(own_path.read_text(encoding="utf-8"))
            self.assertEqual(own_after_refusal, own_before)

            _rollback(home, res_codex["timestamp"])
            self.assertTrue(shared_contracts.is_symlink())
            self.assertEqual(_run_doctor(home, only=["claude-code"])["status"], "ok")

            with self.assertRaises(RuntimeError):
                _rollback(home, res_codex["timestamp"])

            _rollback(home, res_claude["timestamp"])
            self.assertFalse(shared_contracts.exists())
            self.assertFalse(shared_contracts.is_symlink())
            self.assertFalse(own_path.exists())

    def test_installer_backup_confidentiality_and_mode_restore_under_permissive_umask(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            backups = home / ".agents" / "backups"
            claude_md = home / ".claude" / "CLAUDE.md"
            claude_md.parent.mkdir(parents=True)
            claude_md.write_text("# User rules\n", encoding="utf-8")
            os.chmod(claude_md, 0o644)

            old_umask = os.umask(0o000)
            try:
                res = _apply_install(home, only=["claude-code"])
                bdir = backups / res["timestamp"]
                self.assertEqual(stat.S_IMODE(backups.stat().st_mode), 0o700)
                self.assertEqual(stat.S_IMODE(bdir.stat().st_mode), 0o700)
                self.assertEqual(stat.S_IMODE((bdir / "files").stat().st_mode), 0o700)
                manifest_path = pathlib.Path(res["manifest_path"])
                self.assertEqual(stat.S_IMODE(manifest_path.stat().st_mode), 0o600)
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                for rec in manifest["files"]:
                    self.assertEqual(stat.S_IMODE(pathlib.Path(rec["backup_file"]).stat().st_mode), 0o600)

                os.chmod(claude_md, 0o600)
                _rollback(home, res["timestamp"])
                self.assertEqual(stat.S_IMODE(claude_md.stat().st_mode), 0o644)
            finally:
                os.umask(old_umask)

    def test_installer_prunes_obsolete_managed_logo_generator_but_preserves_foreign_copy(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            own_path = _default_ownership_path(home)
            own_path.parent.mkdir(parents=True, exist_ok=True)

            codex_lg = home / ".agents" / "skills" / "logo-generator"
            codex_lg.parent.mkdir(parents=True, exist_ok=True)
            old_target = str(REPO / "skills" / "logo-generator")
            codex_lg.symlink_to(old_target)

            foreign_src = home / "my-custom-logo-skill"
            foreign_src.mkdir(parents=True)
            (foreign_src / "SKILL.md").write_text("---\nname: logo-generator\ndescription: custom\n---\n", encoding="utf-8")
            claude_lg = home / ".claude" / "skills" / "logo-generator"
            claude_lg.parent.mkdir(parents=True, exist_ok=True)
            claude_lg.symlink_to(foreign_src)

            own_path.write_text(json.dumps({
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
            }), encoding="utf-8")

            res = _apply_install(home, only=["codex", "claude-code"])
            self.assertGreaterEqual(res["removed_symlinks"], 1)
            self.assertFalse(codex_lg.is_symlink())
            self.assertTrue(claude_lg.is_symlink())
            self.assertEqual(os.readlink(claude_lg), str(foreign_src))
            self.assertFalse((home / ".agents" / "engentic" / "current" / "skills" / "logo-generator").exists())

    def test_migration_refuses_protected_path_inside_target(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            target = home / ".claude/skills/quick-task"
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text("custom")
            own = target / "ownership.json"
            backups = home / ".agents/backups"
            token = _plan_install(home, only=["claude-code"], ownership_path=own, migrate=True)["review_token"]
            with self.assertRaisesRegex(RuntimeError, "ownership manifest.*quick-task"):
                _apply_install(home, only=["claude-code"], migrate=True, review_token=token, ownership_path=own)
            self.assertFalse(backups.exists())
            self.assertEqual((target / "SKILL.md").read_text(), "custom")
            self.assertFalse(target.is_symlink())

            shutil.rmtree(target)
            relative = os.path.relpath(REPO / "skills/quick-task", target.parent)
            target.symlink_to(relative)
            token = _plan_install(home, only=["claude-code"], migrate=True)["review_token"]
            result = _apply_install(home, only=["claude-code"], migrate=True, review_token=token)
            self.assertTrue(target.is_symlink())
            self.assertEqual(os.readlink(target), str(home / ".agents/engentic/current/skills/quick-task"))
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
            token = _plan_install(home, only=["claude-code"], ownership_path=own, migrate=True)["review_token"]
            with self.assertRaisesRegex(RuntimeError, "ownership manifest path is inside target"):
                _apply_install(home, only=["claude-code"], migrate=True, review_token=token, ownership_path=own)
            self.assertFalse(outside.exists())
            self.assertFalse(backups.exists())
            self.assertFalse(target.is_symlink())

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
            expected_skill_target = str(home / ".agents/engentic/current/skills/quick-task")
            self.assertTrue(claude.is_symlink())
            self.assertEqual(os.readlink(claude), expected_skill_target)
            self.assertTrue(codex.is_symlink())
            self.assertEqual(os.readlink(codex), expected_skill_target)
            self.assertEqual((claude_extra / "SKILL.md").read_text(), "claude extra")
            self.assertEqual((codex_extra / "SKILL.md").read_text(), "codex extra")
            owned = json.loads(_default_ownership_path(home).read_text())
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
            expected = (REPO / "skills/engineer/SKILL.md").read_text(encoding="utf-8")
            skill_dirs = (".claude/skills", ".agents/skills", ".config/opencode/skills", ".gemini/config/skills", ".copilot/skills", ".cursor/skills")

            res = _apply_install(home)
            for skills_dir in skill_dirs:
                link = home / skills_dir / "engineer"
                self.assertTrue(link.is_symlink())
                self.assertEqual((link / "SKILL.md").read_text(encoding="utf-8"), expected)

            doc = _run_doctor(home)
            self.assertEqual(doc["status"], "ok", doc)

            un = _apply_uninstall(home)
            for skills_dir in skill_dirs:
                link = home / skills_dir / "engineer"
                self.assertFalse(link.exists() or link.is_symlink())

            _rollback(home, un["timestamp"])
            for skills_dir in skill_dirs:
                self.assertTrue((home / skills_dir / "engineer" / "SKILL.md").is_file())

            _rollback(home, res["timestamp"])
            for skills_dir in skill_dirs:
                link = home / skills_dir / "engineer"
                self.assertFalse(link.exists() or link.is_symlink())


if __name__ == "__main__":
    unittest.main()
