import base64
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from capture_cli_goldens import CASES, capture_case
from cli_test_support import assert_result, run_cli, run_installer


class TestCliRunner(unittest.TestCase):
    def test_python_default(self):
        with patch.dict(os.environ, {}, clear=True):
            result = run_cli("--version")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.strip())

    def test_alternate_executable_with_spaces_runs_from_other_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            alternate = root / "alternate binary"
            alternate.symlink_to(sys.executable)
            with patch.dict(os.environ, {"AGENT_KIT_BIN": str(alternate)}):
                result = run_cli("-c", "print('alternate')", cwd=root)
        self.assertEqual((result.returncode, result.stdout), (0, "alternate\n"))

    def test_only_exact_scaffold_refusal_skips(self):
        stub = "agent-kit: validate check-plan is not implemented in the Go scaffold\n"
        with patch.dict(os.environ, {"AGENT_KIT_BIN": sys.executable}), \
                patch("cli_test_support.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 1, "", stub)
            with self.assertRaises(unittest.SkipTest):
                run_cli("validate", "check-plan")
            run.return_value = subprocess.CompletedProcess([], 1, "", stub + "unexpected error\n")
            self.assertEqual(run_cli("validate", "check-plan").returncode, 1)
            run.return_value = subprocess.CompletedProcess([], 1, "", stub)
            self.assertEqual(run_cli("install").returncode, 1)


    def test_unregistered_hook_is_an_explicit_skip(self):
        with patch.dict(os.environ, {"AGENT_KIT_BIN": sys.executable}), \
                patch("cli_test_support.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 2, "", 'agent-kit: unknown command "hook"\n')
            with self.assertRaises(unittest.SkipTest):
                run_cli("hook", "one-way-door", "--decision", "deny")

    def test_installer_modes_forward_to_public_subcommands(self):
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
                self.assertEqual(run.call_args.kwargs["python_args"], ("--home", "/fixture", *legacy))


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
    def test_python_fixture_results_match_selected_cli(self):
        for name in CASES:
            if name == "session-extract":
                continue
            with self.subTest(fixture=name), tempfile.TemporaryDirectory() as temp:
                root = pathlib.Path(temp).resolve() / "fixture"
                expected = capture_case(name, root)
                self.assertEqual(expected["exit_code"], int(name == "session-refusal"), expected["stderr"])
                if name == "init-apply":
                    self.assertIn(".agents/workflow.md", expected["files"])
                if name == "hook":
                    hook = json.loads(expected["stdout"])["hookSpecificOutput"]
                    self.assertEqual(hook["permissionDecision"], "deny")
                if name.startswith("resolve-"):
                    self.assertEqual(json.loads(expected["stdout"])["matches_remote"], name != "resolve-foreign")
                shutil.rmtree(root)
                actual = capture_case(name, root, baseline=False)
                assert_result(self, expected, actual)

    def test_saved_init_proposal_comparison_across_fixture_roots(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            expected = capture_case("init-proposal", pathlib.Path(first).resolve() / "fixture")
            actual = capture_case("init-proposal", pathlib.Path(second).resolve() / "fixture")
            assert_result(self, expected, actual)
            proposal = json.loads(actual["stdout"])
            proposal["proposal_digest"] = "0" * 64
            with self.assertRaises(AssertionError):
                assert_result(self, expected, {**actual, "stdout": json.dumps(proposal)})

    def test_session_extraction_writes_a_digest_and_matching_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp).resolve() / "fixture"
            session = capture_case("session-extract", root, baseline=False)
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
