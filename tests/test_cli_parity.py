import base64
import hashlib
import json
import os
import pathlib
import subprocess
import tempfile
import unittest

from capture_cli_goldens import CASES, capture_case
from cli_test_support import REPO, assert_result, run_cli, run_installer

GOLDENS_PATH = REPO / "tests" / "testdata" / "python_cli_goldens.json"


class TestCliRunner(unittest.TestCase):
    def test_default_resolves_go_binary(self):
        result = run_cli("--version")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), (REPO / "VERSION").read_text(encoding="utf-8").strip())

    def test_installer_modes_forward_to_public_subcommands(self):
        from unittest.mock import patch

        for command, legacy, args in (
            ("install", ("--apply",), ("--apply",)),
            ("uninstall", ("--uninstall",), ()),
            ("doctor", ("--doctor",), ()),
            ("rollback", ("--rollback", "timestamp"), ("timestamp",)),
        ):
            with self.subTest(command=command), patch("cli_test_support.run_cli") as run:
                run_installer("--home", "/fixture", *legacy)
                leading = args if command == "rollback" else ()
                trailing = () if command == "rollback" else args
                self.assertEqual(run.call_args.args, (command, *leading, "--home", "/fixture", *trailing))


class TestGoldenComparison(unittest.TestCase):
    def test_normalizes_json_but_preserves_file_bytes(self):
        baseline = {
            "fixture_root": "/other/temp",
            "checkout": "/checkout",
            "stdout": '{"path":"/other/temp/home","timestamp":"<timestamp>","value":2}\n',
            "exit_code": 0,
            "files": {"overlay": "YQ0K"},
        }
        candidate = {**baseline, "fixture_root": "/tmp/case", "stdout": '{ "value": 2, "timestamp": "20261209T010203Z", "path": "/tmp/case/home" }'}
        assert_result(self, baseline, candidate)
        with self.assertRaises(AssertionError):
            assert_result(self, baseline, {**candidate, "files": {"overlay": "YQo="}})
        with self.assertRaises(AssertionError):
            assert_result(self, baseline, {**candidate, "exit_code": 1})
        with self.assertRaises(AssertionError):
            assert_result(self, baseline, {**candidate, "stdout": candidate["stdout"].replace("2,", "3,")})


class TestGoldenFixtures(unittest.TestCase):
    def test_frozen_python_goldens_match_go_cli(self):
        goldens = json.loads(GOLDENS_PATH.read_text(encoding="utf-8"))
        for name in CASES:
            if name == "session-extract":
                continue
            with self.subTest(fixture=name), tempfile.TemporaryDirectory() as temp:
                root = pathlib.Path(temp).resolve() / "fixture"
                actual = capture_case(name, root)
                if name == "version":
                    self.assertEqual(actual["exit_code"], 0, actual["stderr"])
                    self.assertEqual(actual["stdout"], (REPO / "VERSION").read_text(encoding="utf-8"))
                    continue
                expected = goldens[name]
                self.assertEqual(expected["exit_code"], int(name == "session-refusal"), expected["stderr"])
                if name == "init-apply":
                    self.assertIn(".agents/workflow.md", actual["files"])
                if name == "hook":
                    hook = json.loads(actual["stdout"])["hookSpecificOutput"]
                    self.assertEqual(hook["permissionDecision"], "deny")
                if name.startswith("resolve-"):
                    self.assertEqual(json.loads(actual["stdout"])["matches_remote"], name != "resolve-foreign")
                assert_result(self, expected, actual)

    def test_init_propose_prepare_apply_and_refuse_on_same_checkout(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            root = directory / "repo"
            root.mkdir()
            for args in (("init", "-q"), ("remote", "add", "origin", "git@github.com:Owner/Repo.git")):
                subprocess.run(("git", *args), cwd=root, check=True, capture_output=True)
            (root / "pyproject.toml").write_text(
                '[project]\nname = "deck"\n[tool.pytest.ini_options]\naddopts = "-q"\n',
                encoding="utf-8",
            )
            (root / "Cargo.toml").write_text(
                '[package]\nname = "deck"\n[workspace]\nmembers = []\n',
                encoding="utf-8",
            )
            overlay = directory / "reviewed.md"
            overlay.write_bytes("## Verification\n\n- Gate for café 🚀\n".encode())
            proposal = directory / "proposal.json"
            original = directory / "original.json"
            args = ("init", "--root", str(root))

            def invoke(*flags, code=0):
                result = run_cli(*args, *flags)
                self.assertEqual(result.returncode, code, result.stderr)
                return json.loads(result.stdout) if result.stdout else None

            orig_proposal = invoke()
            original.write_text(json.dumps(orig_proposal), encoding="utf-8")
            prepare_args = ("--prepare", str(original), "--overlay-file", str(overlay))
            prepared = invoke(*prepare_args)
            proposal.write_text(json.dumps(prepared), encoding="utf-8")
            result = invoke("--apply", str(proposal))
            self.assertEqual(result["status"], "created")
            self.assertEqual(result["overlay_sha256"], prepared["overlay"]["sha256"])
            output = root / ".agents" / "workflow.md"
            self.assertEqual(output.read_bytes(), overlay.read_bytes())
            refusal = invoke("--apply", str(proposal), code=1)
            self.assertEqual(refusal["reason"], "overlay-exists")

            self.assertIsNone(invoke("--prepare", str(original), code=2))
            self.assertIsNone(invoke("--apply", str(proposal), *prepare_args, code=2))

    def test_saved_init_proposal_comparison_across_fixture_roots(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            expected = capture_case("init-proposal", pathlib.Path(first).resolve() / "fixture")
            actual = capture_case("init-proposal", pathlib.Path(second).resolve() / "fixture")
            assert_result(self, expected, actual)
            proposal = json.loads(actual["stdout"])
            proposal["proposal_digest"] = "0" * 64
            with self.assertRaises(AssertionError):
                assert_result(self, expected, {**actual, "stdout": json.dumps(proposal)})

    def test_installer_migration_rollback_review_token_and_newer_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            home = root / "home"
            rule = home / ".claude" / "CLAUDE.md"
            rule.parent.mkdir(parents=True)
            original_rule = b"# Personal rules\r\n\r\nKeep me.\r\n"
            rule.write_bytes(original_rule)
            os.chmod(rule, 0o640)

            codex_skill = home / ".agents" / "skills" / "quick-task"
            codex_skill.mkdir(parents=True)
            skill_file = codex_skill / "SKILL.md"
            skill_file.write_text("custom codex skill\n", encoding="utf-8")
            os.chmod(skill_file, 0o640)
            os.chmod(codex_skill, 0o750)
            (codex_skill / "rel-link").symlink_to("../../outside")

            claude_skills = home / ".claude" / "skills"
            claude_skills.mkdir(parents=True)
            rel_target = os.path.relpath(codex_skill, claude_skills)
            claude_skill = claude_skills / "quick-task"
            claude_skill.symlink_to(rel_target)

            opencode_skills = home / ".config" / "opencode" / "skills"
            opencode_skills.mkdir(parents=True)
            abs_dir = root / "foreign-opencode-skill"
            abs_dir.mkdir()
            (abs_dir / "SKILL.md").write_text("abs foreign\n", encoding="utf-8")
            opencode_skill = opencode_skills / "quick-task"
            opencode_skill.symlink_to(abs_dir)

            def invoke(*args, code=0):
                result = run_cli(*args)
                self.assertEqual(result.returncode, code, result.stderr)
                return json.loads(result.stdout) if result.stdout else None

            preview = invoke("install", "--home", str(home), "--migrate", "--dry-run")
            applied = invoke(
                "install", "--home", str(home), "--migrate", "--apply",
                "--review-token", preview["review_token"],
            )
            self.assertEqual(applied["migrated_skills"], 3)
            self.assertTrue(codex_skill.is_symlink())
            self.assertTrue(claude_skill.is_symlink())
            self.assertTrue(opencode_skill.is_symlink())

            rb = invoke("rollback", applied["timestamp"], "--home", str(home))
            self.assertGreater(rb["restored_files"], 0)
            self.assertEqual(rb["restored_directories"], 1)
            self.assertEqual(rule.read_bytes(), original_rule)
            self.assertEqual(rule.stat().st_mode & 0o777, 0o640)
            self.assertTrue(codex_skill.is_dir() and not codex_skill.is_symlink())
            self.assertEqual(codex_skill.stat().st_mode & 0o777, 0o750)
            self.assertEqual(skill_file.read_text(encoding="utf-8"), "custom codex skill\n")
            self.assertEqual(skill_file.stat().st_mode & 0o777, 0o640)
            self.assertEqual(os.readlink(codex_skill / "rel-link"), "../../outside")
            self.assertEqual(os.readlink(claude_skill), rel_target)
            self.assertEqual(os.readlink(opencode_skill), str(abs_dir))

            preview2 = invoke("install", "--home", str(home), "--migrate", "--dry-run")
            applied2 = invoke(
                "install", "--home", str(home), "--migrate", "--apply",
                "--review-token", preview2["review_token"],
            )
            self.assertEqual(applied2["migrated_skills"], 3)
            own_path = home / ".agents" / "agent-kit-ownership.json"
            own = json.loads(own_path.read_text(encoding="utf-8"))
            self.assertEqual(own["version"], 2)

            # Read-only commands work on v3 manifest while Go mutations refuse v3.
            own["version"] = 3
            own_path.write_text(json.dumps(own), encoding="utf-8")
            dry = invoke("install", "--dry-run", "--home", str(home))
            self.assertEqual(dry["mode"], "dry-run")
            doc = invoke("doctor", "--home", str(home))
            self.assertEqual(doc["status"], "ok")
            for cmd in (
                ("install", "--apply", "--home", str(home)),
                ("uninstall", "--home", str(home)),
                ("rollback", applied2["timestamp"], "--home", str(home), "--force"),
            ):
                refused = run_cli(*cmd)
                self.assertEqual(refused.returncode, 1, refused.stdout)
                self.assertIn("version 3", refused.stderr)

    def test_go_migrates_python_v1_install_and_rolls_back(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            home = root / "home"
            old_checkout = root / "old-checkout"
            (old_checkout / "scripts").mkdir(parents=True)
            (old_checkout / "bin").mkdir(parents=True)
            (old_checkout / "bin" / "agent-kit").write_text("#!/bin/sh\n", encoding="utf-8")
            for sub in ("contracts", "rules", "schemas"):
                (old_checkout / sub).mkdir()
            (old_checkout / "contracts" / "WORKFLOW.md").write_text("# wf\n", encoding="utf-8")

            bin_link = home / ".local" / "bin" / "agent-kit"
            bin_link.parent.mkdir(parents=True)
            bin_link.symlink_to(old_checkout / "bin" / "agent-kit")
            scripts_link = home / ".agents" / "agent-kit" / "scripts"
            scripts_link.parent.mkdir(parents=True)
            scripts_link.symlink_to(old_checkout / "scripts")
            contracts_link = home / ".agents" / "agent-kit" / "contracts"
            contracts_link.symlink_to(old_checkout / "contracts")

            own_path = home / ".agents" / "agent-kit-ownership.json"
            own_path.write_text(json.dumps({
                "version": 1,
                "repo_root": str(old_checkout),
                "managed_files": {},
                "managed_symlinks": {
                    str(bin_link): {"harness": "shared", "kind": "bin", "link_target": str(old_checkout / "bin" / "agent-kit")},
                    str(scripts_link): {"harness": "shared", "kind": "asset", "link_target": str(old_checkout / "scripts")},
                    str(contracts_link): {"harness": "shared", "kind": "asset", "link_target": str(old_checkout / "contracts")},
                },
            }), encoding="utf-8")

            current_link = home / ".agents" / "agent-kit" / "current"
            bin_target_before = os.readlink(bin_link)
            scripts_target_before = os.readlink(scripts_link)

            pre_doc = run_cli("doctor", "--home", str(home))
            pre_checks = json.loads(pre_doc.stdout)["checks"]
            self.assertTrue(
                any(c["check"] == "materialized-release" and c["severity"] == "WARN" for c in pre_checks),
                pre_checks,
            )

            go_apply = run_cli("install", "--apply", "--home", str(home))
            self.assertEqual(go_apply.returncode, 0, go_apply.stderr)
            go_data = json.loads(go_apply.stdout)
            self.assertTrue(go_data["timestamp"])
            self.assertTrue(current_link.is_symlink())
            self.assertFalse(scripts_link.exists() or scripts_link.is_symlink())
            self.assertFalse(bin_link.exists() or bin_link.is_symlink())
            migrated_own = json.loads(own_path.read_text(encoding="utf-8"))
            self.assertEqual(migrated_own["version"], 2)
            self.assertNotIn("repo_root", migrated_own)

            post_doc = run_cli("doctor", "--home", str(home))
            self.assertEqual(post_doc.returncode, 0, post_doc.stdout)
            post_checks = json.loads(post_doc.stdout)["checks"]
            self.assertTrue(
                any(c["check"] == "materialized-release" and c["severity"] == "PASS" for c in post_checks),
                post_checks,
            )

            rb = run_cli("rollback", go_data["timestamp"], "--home", str(home))
            self.assertEqual(rb.returncode, 0, rb.stderr)
            self.assertEqual(os.readlink(bin_link), bin_target_before)
            self.assertEqual(os.readlink(scripts_link), scripts_target_before)
            self.assertFalse(current_link.exists() or current_link.is_symlink())
            self.assertFalse((home / ".agents" / "agent-kit" / "releases").exists())
            self.assertEqual(json.loads(own_path.read_text(encoding="utf-8"))["version"], 1)

    def test_session_extraction_writes_a_digest_and_matching_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp).resolve() / "fixture"
            session = capture_case("session-extract", root)
            self.assertEqual(session["exit_code"], 0, session["stderr"])
            files = session["files"]
            self.assertEqual(set(files), {"digest.json", "digest.json.approval.json"})
            digest = base64.b64decode(files["digest.json"]["base64"])
            manifest = json.loads(base64.b64decode(files["digest.json.approval.json"]["base64"]))
            digest_hash = hashlib.sha256(digest).hexdigest()
            self.assertEqual(digest_hash, manifest["digest_sha256"])
            self.assertEqual(json.loads(session["stdout"])["digest_sha256"], digest_hash)
            self.assertEqual(json.loads(digest)["sessions_scanned"], 1)
            self.assertFalse(manifest["approved"])
