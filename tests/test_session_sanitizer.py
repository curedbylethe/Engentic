import json
import os
import pathlib
import stat
import subprocess
import tempfile
import unittest

from cli_test_support import run_cli


def _init_staging_repo(root: pathlib.Path) -> pathlib.Path:
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    (root / ".gitignore").write_text("/evals/staging/\n", encoding="utf-8")
    staging = root / "evals" / "staging"
    return staging


def _extract(
    inputs: list[pathlib.Path],
    output: pathlib.Path,
    *,
    cwd: pathlib.Path,
    include_excerpts: bool = False,
    allow_outside_staging: bool = False,
) -> dict:
    args = ["session", "extract", *(str(p) for p in inputs), "-o", str(output)]
    if include_excerpts:
        args.append("--include-excerpts")
    if allow_outside_staging:
        args.append("--allow-outside-staging")
    res = run_cli(*args, cwd=cwd)
    assert res.returncode == 0, res.stderr
    return json.loads(output.read_text(encoding="utf-8"))


class TestSessionSanitizer(unittest.TestCase):
    def test_redacts_secrets_paths_emails_ips_urls_and_code_blocks(self) -> None:
        raw = (
            "Run /review-plan with gho_1234567890abcdefghijklmno and sk-proj-abcdefghijklmnopqrstuvwxyz1234 "
            "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijk1234567890 "
            "API_KEY=supersecretvalue999 from /Users/alice/private/repo "
            "https://github.com/acme/secret-repo alice@example.com 192.168.1.42 "
            "```python\nsecret_logic = 42\n```"
        )
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            log = root / "sess.jsonl"
            out = root / "digest.json"
            log.write_text(json.dumps({"role": "user", "text": raw}) + "\n", encoding="utf-8")
            digest = _extract([log], out, cwd=root, include_excerpts=True, allow_outside_staging=True)
        red = digest["redacted_user_excerpts"][0]["excerpt"]
        for forbidden in [
            "gho_1234",
            "sk-proj-",
            "eyJhbGci",
            "supersecretvalue999",
            "/Users/alice",
            "acme/secret-repo",
            "alice@example.com",
            "192.168.1.42",
            "secret_logic",
        ]:
            self.assertNotIn(forbidden, red, f"Leak survived redaction: {forbidden}")
        self.assertIn("<REDACTED_GH_TOKEN>", red)
        self.assertIn("<REDACTED_HOME_PATH>", red)
        self.assertIn("<REDACTED_CODE_BLOCK>", red)

    def test_default_output_is_structural_only_with_no_excerpts_or_raw_error_summaries(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            log = root / "sess.jsonl"
            out = root / "digest.json"
            log.write_text(
                json.dumps({"role": "user", "text": "Proprietary prose about /plan-from-issue on /Users/bob/app"}) + "\n"
                + json.dumps({
                    "tool": "Bash",
                    "exit_code": 1,
                    "stderr": "token=mysecretvalue12345 failed on customer payroll table",
                }) + "\n"
                + json.dumps({
                    "tool": "/Users/bob/bin/custom-secret-tool",
                    "exit_code": 2,
                    "stderr": "boom",
                }) + "\n",
                encoding="utf-8",
            )
            digest = _extract([log], out, cwd=root, allow_outside_staging=True)
            self.assertFalse(digest["include_excerpts"])
            self.assertNotIn("user_approved_for_hosted_model", digest)
            self.assertNotIn("redacted_user_excerpts", digest)
            self.assertNotIn("tool_error_excerpts", digest)
            self.assertIn("NOT a guarantee", digest["disclosure_warning"])
            self.assertEqual(digest["skill_invocations"].get("plan-from-issue"), {
                "mentions": 1,
                "sessions": 1,
                "session_ids": ["session-001"],
            })
            tool_names = [row["tool"] for row in digest["tool_error_counts"]]
            self.assertIn("Bash", tool_names)
            self.assertIn("unknown", tool_names)
            serialized = json.dumps(digest)
            for forbidden in [
                "Proprietary prose",
                "customer payroll table",
                "/Users/bob",
                "custom-secret-tool",
                "mysecretvalue12345",
                "sess.jsonl",
            ]:
                self.assertNotIn(forbidden, serialized)

    def test_opt_in_include_excerpts_adds_redacted_excerpts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            s1 = root / "a.jsonl"
            s2 = root / "b.jsonl"
            out = root / "digest.json"
            s1.write_text(json.dumps({"role": "user", "text": "Run /review-plan on /Users/alice/app"}) + "\n", encoding="utf-8")
            s2.write_text(json.dumps({"role": "user", "text": "Run /review-plan again"}) + "\n", encoding="utf-8")

            digest = _extract([s1, s2], out, cwd=root, include_excerpts=True, allow_outside_staging=True)
            self.assertTrue(digest["include_excerpts"])
            self.assertEqual(len(digest["redacted_user_excerpts"]), 2)
            self.assertEqual(digest["redacted_user_excerpts"][0]["session_id"], "session-001")
            self.assertNotIn("/Users/alice", json.dumps(digest))

    def test_separate_approval_manifest_sha256_gate_and_no_content_leak(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td).resolve()
            staging = _init_staging_repo(root)
            log = root / "synth.jsonl"
            secret_marker = "SYNTHETIC_UNIQUE_MARKER_9911"
            log.write_text(
                json.dumps({"role": "user", "text": f"{secret_marker} /review-plan"}) + "\n",
                encoding="utf-8",
            )

            # Writing outside staging fails without explicit acknowledgement
            outside = root / "outside.json"
            refused = run_cli("session", "extract", str(log), "-o", str(outside), "--include-excerpts", cwd=root)
            self.assertEqual(refused.returncode, 1)
            self.assertFalse(outside.exists())

            # Writing inside staging succeeds with 0600 permissions and unapproved sidecar manifest
            out_path = staging / "digest.json"
            man_path = staging / "digest.json.approval.json"
            _extract([log], out_path, cwd=root, include_excerpts=True)
            man = json.loads(man_path.read_text(encoding="utf-8"))
            self.assertFalse(man["approved"])
            self.assertEqual(stat.S_IMODE(out_path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(man_path.stat().st_mode), 0o600)
            self.assertNotIn(secret_marker, man_path.read_text(encoding="utf-8"))

            # check-approval rejects unapproved digest without printing its contents
            unapp = run_cli("session", "check-approval", str(out_path), cwd=root)
            self.assertEqual(unapp.returncode, 1)
            self.assertEqual(json.loads(unapp.stdout)["status"], "unapproved")
            self.assertNotIn(secret_marker, unapp.stdout)

            # approve binds exact SHA-256 without printing digest contents
            app = run_cli("session", "approve", str(out_path), cwd=root)
            self.assertEqual(app.returncode, 0, app.stderr)
            self.assertNotIn(secret_marker, app.stdout)

            # check-approval now passes (exit 0) for exact approved bytes
            ok = run_cli("session", "check-approval", str(out_path), cwd=root)
            self.assertEqual(ok.returncode, 0, ok.stderr)
            self.assertEqual(json.loads(ok.stdout)["status"], "approved")
            self.assertNotIn(secret_marker, ok.stdout)

            # Altering even 1 byte invalidates approval (stale)
            out_path.write_bytes(out_path.read_bytes() + b" ")
            stale = run_cli("session", "check-approval", str(out_path), cwd=root)
            self.assertEqual(stale.returncode, 1)
            self.assertEqual(json.loads(stale.stdout)["status"], "stale")
            self.assertNotIn(secret_marker, stale.stdout)

            # Re-approve then revoke -> rejected again
            self.assertEqual(run_cli("session", "approve", str(out_path), cwd=root).returncode, 0)
            self.assertEqual(run_cli("session", "revoke", str(out_path), cwd=root).returncode, 0)
            revoked = run_cli("session", "check-approval", str(out_path), cwd=root)
            self.assertEqual(revoked.returncode, 1)
            res = json.loads(revoked.stdout)
            self.assertFalse(res["approved"])
            self.assertEqual(res["status"], "unapproved")

            # Missing manifest -> rejected
            man_path.unlink()
            missing = run_cli("session", "check-approval", str(out_path), cwd=root)
            self.assertEqual(missing.returncode, 1)
            res_missing = json.loads(missing.stdout)
            self.assertFalse(res_missing["approved"])
            self.assertEqual(res_missing["status"], "missing_manifest")

    def test_redacts_pkcs8_truncated_pem_json_secrets_github_pat_aws_and_basic_auth(self) -> None:
        pem_complete = (
            "-----BEGIN PRIVATE KEY-----\nMIIEvgIBADANBgkqhkiG9w0BAQEFAASCBKgwggSk\n"
            "-----END PRIVATE KEY-----\n"
            '{"api_key": "my_live_secret_value_123", "token": "another_secret_987654"} '
            "github_pat_11ABCDEF1234567890_secretpart1234567890 "
            "AKIAIOSFODNN7EXAMPLE "
            "Authorization: Basic dXNlcjpzZWNyZXRwYXNzd29yZA=="
        )
        pem_truncated = "before -----BEGIN EC PRIVATE KEY-----\nMHcCAQEEIPartialKeyTruncated"
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            log = root / "secrets.jsonl"
            out = root / "digest.json"
            log.write_text(
                json.dumps({"role": "user", "text": pem_complete}) + "\n"
                + json.dumps({"role": "user", "text": pem_truncated}) + "\n",
                encoding="utf-8",
            )
            digest = _extract([log], out, cwd=root, include_excerpts=True, allow_outside_staging=True)
        red = digest["redacted_user_excerpts"][0]["excerpt"]
        red_trunc = digest["redacted_user_excerpts"][1]["excerpt"]
        for forbidden in [
            "MIIEvgIBADAN",
            "my_live_secret_value_123",
            "another_secret_987654",
            "github_pat_11ABCDEF",
            "AKIAIOSFODNN7EXAMPLE",
            "dXNlcjpzZWNyZXRwYXNzd29yZA",
        ]:
            self.assertNotIn(forbidden, red, f"Leak survived redaction: {forbidden}")
        self.assertIn("<REDACTED_PEM_KEY>", red)
        self.assertIn("<REDACTED_SECRET>", red)
        self.assertIn("<REDACTED_GH_TOKEN>", red)
        self.assertIn("<REDACTED_AWS_KEY>", red)
        self.assertIn("<REDACTED_AUTH_HEADER>", red)
        self.assertNotIn("MHcCAQEEIPartial", red_trunc)
        self.assertIn("<REDACTED_PEM_KEY>", red_trunc)

    def test_filesystem_paths_and_assistant_turns_do_not_leak_into_skill_invocations(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            log = root / "paths.jsonl"
            out = root / "digest.json"
            log.write_text(
                json.dumps({
                    "role": "user",
                    "text": "Inspect /Users/alice/acme-secret-client/payroll-engine and run /review-plan",
                }) + "\n"
                + json.dumps({
                    "role": "assistant",
                    "text": "Assistant mentioned /fake-assistant-skill and /etc/secret-path",
                }) + "\n",
                encoding="utf-8",
            )
            digest = _extract([log], out, cwd=root, allow_outside_staging=True)
            self.assertEqual(digest["skill_invocations"], {
                "review-plan": {"mentions": 1, "sessions": 1, "session_ids": ["session-001"]},
            })
            serialized = json.dumps(digest)
            for forbidden in ["acme-secret-client", "payroll-engine", "fake-assistant-skill", "secret-path", "paths.jsonl"]:
                self.assertNotIn(forbidden, serialized)

    def test_distinguishes_single_session_repetition_from_multi_session_recurrence(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            single = root / "secret-client-single.jsonl"
            single.write_text(
                json.dumps({"role": "user", "text": "Run /review-plan"}) + "\n"
                + json.dumps({"role": "user", "text": "Run /review-plan again"}) + "\n",
                encoding="utf-8",
            )
            s1 = root / "secret-client-a.jsonl"
            s2 = root / "secret-client-b.jsonl"
            s1.write_text(json.dumps({"role": "user", "text": "Run /review-plan"}) + "\n", encoding="utf-8")
            s2.write_text(json.dumps({"role": "user", "text": "Run /review-plan"}) + "\n", encoding="utf-8")

            d_rep = _extract([single], root / "rep.json", cwd=root, allow_outside_staging=True)
            d_rec = _extract([s1, s2], root / "rec.json", cwd=root, allow_outside_staging=True)

            self.assertEqual(d_rep["skill_invocations"]["review-plan"]["mentions"], 2)
            self.assertEqual(d_rep["skill_invocations"]["review-plan"]["sessions"], 1)
            self.assertEqual(d_rep["recurring_skills"], [])

            self.assertEqual(d_rec["skill_invocations"]["review-plan"]["mentions"], 2)
            self.assertEqual(d_rec["skill_invocations"]["review-plan"]["sessions"], 2)
            self.assertEqual(d_rec["recurring_skills"], ["review-plan"])

            for blob in (json.dumps(d_rep), json.dumps(d_rec)):
                self.assertNotIn("secret-client", blob)
                self.assertNotIn(".jsonl", blob)

    def test_duplicate_input_paths_and_symlinks_count_as_one_session(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            log = root / "session-dup.jsonl"
            log.write_text(json.dumps({"role": "user", "text": "Run /review-plan"}) + "\n", encoding="utf-8")
            alias = root / "alias.jsonl"
            alias.symlink_to(log)

            digest = _extract([log, log, alias], root / "digest.json", cwd=root, allow_outside_staging=True)
            self.assertEqual(digest["sessions_scanned"], 1)
            self.assertEqual(digest["skill_invocations"]["review-plan"]["mentions"], 1)
            self.assertEqual(digest["skill_invocations"]["review-plan"]["sessions"], 1)
            self.assertEqual(digest["recurring_skills"], [])

    def test_private_staging_permissions_and_symlink_refusal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td).resolve()
            staging_root = _init_staging_repo(root)
            log = root / "event.jsonl"
            log.write_text(json.dumps({"role": "user", "text": "Run /review-plan"}) + "\n", encoding="utf-8")
            nested_out = staging_root / "sub" / "digest.json"
            outside_dir = root / "user-owned-dir"
            outside_dir.mkdir()
            os.chmod(outside_dir, 0o755)

            old_umask = os.umask(0o000)
            try:
                _extract([log], nested_out, cwd=root)
                man_p = staging_root / "sub" / "digest.json.approval.json"
                self.assertEqual(stat.S_IMODE(staging_root.stat().st_mode), 0o700)
                self.assertEqual(stat.S_IMODE((staging_root / "sub").stat().st_mode), 0o700)
                self.assertEqual(stat.S_IMODE(nested_out.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(man_p.stat().st_mode), 0o600)

                # Outside staging must NOT silently chmod unrelated user-owned directory
                outside_file = outside_dir / "out.json"
                _extract([log], outside_file, cwd=root, allow_outside_staging=True)
                self.assertEqual(stat.S_IMODE(outside_dir.stat().st_mode), 0o755)
                self.assertEqual(stat.S_IMODE(outside_file.stat().st_mode), 0o600)

                # Direct symlink target is refused
                victim = root / "victim.txt"
                victim.write_text("untouched", encoding="utf-8")
                sym_target = staging_root / "sym.json"
                sym_target.symlink_to(victim)
                refused = run_cli("session", "extract", str(log), "-o", str(sym_target), cwd=root)
                self.assertEqual(refused.returncode, 1)
                self.assertEqual(victim.read_text(encoding="utf-8"), "untouched")
            finally:
                os.umask(old_umask)


if __name__ == "__main__":
    unittest.main()
