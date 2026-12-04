import contextlib
import importlib.util
import io
import json
import os
import pathlib
import stat
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


ess = _load("extract_session_signals", "scripts/extract-session-signals.py")


class TestSessionSanitizer(unittest.TestCase):
    def test_redacts_secrets_paths_emails_ips_urls_and_code_blocks(self) -> None:
        raw = (
            "Run /review-plan with gho_1234567890abcdefghijklmno and sk-proj-abcdefghijklmnopqrstuvwxyz1234 "
            "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijk1234567890 "
            "API_KEY=supersecretvalue999 from /Users/alice/private/repo "
            "https://github.com/acme/secret-repo alice@example.com 192.168.1.42 "
            "```python\nsecret_logic = 42\n```"
        )
        red = ess.redact_text(raw, max_chars=500)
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
            log = pathlib.Path(td) / "sess.jsonl"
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
            digest = ess.extract_jsonl_signals([log])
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
            # Dynamic path-like tool label sanitized to "unknown"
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
            s1 = pathlib.Path(td) / "a.jsonl"
            s2 = pathlib.Path(td) / "b.jsonl"
            s1.write_text(json.dumps({"role": "user", "text": "Run /review-plan on /Users/alice/app"}) + "\n", encoding="utf-8")
            s2.write_text(json.dumps({"role": "user", "text": "Run /review-plan again"}) + "\n", encoding="utf-8")

            digest = ess.extract_jsonl_signals([s1, s2], include_excerpts=True)
            self.assertTrue(digest["include_excerpts"])
            self.assertEqual(len(digest["redacted_user_excerpts"]), 2)
            self.assertEqual(digest["redacted_user_excerpts"][0]["session_id"], "session-001")
            self.assertNotIn("/Users/alice", json.dumps(digest))

    def test_separate_approval_manifest_sha256_gate_and_no_content_leak(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            staging = root / "staging"
            log = root / "synth.jsonl"
            secret_marker = "SYNTHETIC_UNIQUE_MARKER_9911"
            log.write_text(
                json.dumps({"role": "user", "text": f"{secret_marker} /review-plan"}) + "\n",
                encoding="utf-8",
            )
            digest = ess.extract_jsonl_signals([log], include_excerpts=True)

            # Writing outside staging fails without explicit acknowledgement
            outside = root / "outside.json"
            with self.assertRaises(ValueError):
                ess.write_digest_and_manifest(digest, outside, staging_root=staging)
            self.assertFalse(outside.exists())

            # Writing inside staging succeeds with 0600 permissions and unapproved sidecar manifest
            out = staging / "digest.json"
            out_path, man_path, man = ess.write_digest_and_manifest(digest, out, staging_root=staging)
            self.assertFalse(man["approved"])
            self.assertEqual(stat.S_IMODE(out_path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(man_path.stat().st_mode), 0o600)
            # Sidecar manifest itself contains zero digest excerpts
            self.assertNotIn(secret_marker, man_path.read_text(encoding="utf-8"))

            # check-approval rejects unapproved digest without printing its contents
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = ess.main(["check-approval", str(out_path)])
            self.assertEqual(rc, 1)
            self.assertEqual(json.loads(buf.getvalue())["status"], "unapproved")
            self.assertNotIn(secret_marker, buf.getvalue())

            # approve binds exact SHA-256 without printing digest contents
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = ess.main(["approve", str(out_path)])
            self.assertEqual(rc, 0)
            self.assertNotIn(secret_marker, buf.getvalue())

            # check-approval now passes (exit 0) for exact approved bytes
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = ess.main(["check-approval", str(out_path)])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(buf.getvalue())["status"], "approved")
            self.assertNotIn(secret_marker, buf.getvalue())

            # Altering even 1 byte invalidates approval (stale)
            out_path.write_bytes(out_path.read_bytes() + b" ")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = ess.main(["check-approval", str(out_path)])
            self.assertEqual(rc, 1)
            self.assertEqual(json.loads(buf.getvalue())["status"], "stale")
            self.assertNotIn(secret_marker, buf.getvalue())

            # Re-approve then revoke -> rejected again
            self.assertEqual(ess.main(["approve", str(out_path)]), 0)
            self.assertEqual(ess.main(["revoke", str(out_path)]), 0)
            res = ess.check_digest_approval(out_path)
            self.assertFalse(res["approved"])
            self.assertEqual(res["status"], "unapproved")

            # Missing manifest -> rejected
            man_path.unlink()
            res_missing = ess.check_digest_approval(out_path)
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
        red = ess.redact_text(pem_complete, max_chars=2000)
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

        pem_truncated = "before -----BEGIN EC PRIVATE KEY-----\nMHcCAQEEIPartialKeyTruncated"
        red_trunc = ess.redact_text(pem_truncated, max_chars=2000)
        self.assertNotIn("MHcCAQEEIPartial", red_trunc)
        self.assertIn("<REDACTED_PEM_KEY>", red_trunc)

    def test_filesystem_paths_and_assistant_turns_do_not_leak_into_skill_invocations(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log = pathlib.Path(td) / "paths.jsonl"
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
            digest = ess.extract_jsonl_signals([log])
            self.assertEqual(digest["skill_invocations"], {
                "review-plan": {"mentions": 1, "sessions": 1, "session_ids": ["session-001"]},
            })
            serialized = json.dumps(digest)
            for forbidden in ["acme-secret-client", "payroll-engine", "fake-assistant-skill", "secret-path", "paths.jsonl"]:
                self.assertNotIn(forbidden, serialized)

    def test_distinguishes_single_session_repetition_from_multi_session_recurrence(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td)
            single = p / "secret-client-single.jsonl"
            single.write_text(
                json.dumps({"role": "user", "text": "Run /review-plan"}) + "\n"
                + json.dumps({"role": "user", "text": "Run /review-plan again"}) + "\n",
                encoding="utf-8",
            )
            s1 = p / "secret-client-a.jsonl"
            s2 = p / "secret-client-b.jsonl"
            s1.write_text(json.dumps({"role": "user", "text": "Run /review-plan"}) + "\n", encoding="utf-8")
            s2.write_text(json.dumps({"role": "user", "text": "Run /review-plan"}) + "\n", encoding="utf-8")

            d_rep = ess.extract_jsonl_signals([single])
            d_rec = ess.extract_jsonl_signals([s1, s2])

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
            p = pathlib.Path(td)
            log = p / "session-dup.jsonl"
            log.write_text(json.dumps({"role": "user", "text": "Run /review-plan"}) + "\n", encoding="utf-8")
            alias = p / "alias.jsonl"
            alias.symlink_to(log)

            digest = ess.extract_jsonl_signals([log, log, alias])
            self.assertEqual(digest["sessions_scanned"], 1)
            self.assertEqual(digest["skill_invocations"]["review-plan"]["mentions"], 1)
            self.assertEqual(digest["skill_invocations"]["review-plan"]["sessions"], 1)
            self.assertEqual(digest["recurring_skills"], [])

    def test_private_staging_permissions_symlink_refusal_and_interrupted_write_cleanup(self) -> None:
        import os
        import stat

        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            staging_root = root / "evals" / "staging"
            nested_out = staging_root / "sub" / "digest.json"
            outside_dir = root / "user-owned-dir"
            outside_dir.mkdir()
            os.chmod(outside_dir, 0o755)

            old_umask = os.umask(0o000)
            try:
                digest = {"schema_version": 2, "include_excerpts": False, "sessions_scanned": 0}
                out_p, man_p, _ = ess.write_digest_and_manifest(
                    digest, nested_out, staging_root=staging_root, allow_outside_staging=False
                )
                # Staging dir + subdirs enforced 0700; digest + approval manifest enforced 0600
                self.assertEqual(stat.S_IMODE(staging_root.stat().st_mode), 0o700)
                self.assertEqual(stat.S_IMODE((staging_root / "sub").stat().st_mode), 0o700)
                self.assertEqual(stat.S_IMODE(out_p.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(man_p.stat().st_mode), 0o600)

                # Outside staging must NOT silently chmod unrelated user-owned directory
                outside_file = outside_dir / "out.json"
                ess.write_digest_and_manifest(
                    digest, outside_file, staging_root=staging_root, allow_outside_staging=True
                )
                self.assertEqual(stat.S_IMODE(outside_dir.stat().st_mode), 0o755)
                self.assertEqual(stat.S_IMODE(outside_file.stat().st_mode), 0o600)

                # Pre-created predictable PID temp symlink cannot redirect writes
                victim = root / "victim.txt"
                victim.write_text("untouched", encoding="utf-8")
                pred_tmp = staging_root / f".safe.json.{os.getpid()}.tmp"
                pred_tmp.symlink_to(victim)
                safe_out = staging_root / "safe.json"
                ess._write_private_bytes(safe_out, b'{"ok":true}\n')
                self.assertEqual(victim.read_text(encoding="utf-8"), "untouched")
                self.assertEqual(safe_out.read_text(encoding="utf-8"), '{"ok":true}\n')

                # Direct symlink target is refused
                sym_target = staging_root / "sym.json"
                sym_target.symlink_to(victim)
                with self.assertRaises(OSError):
                    ess._write_private_bytes(sym_target, b"bad")
                self.assertEqual(victim.read_text(encoding="utf-8"), "untouched")

                # Interrupted write cleans up its temp file
                fail_target = staging_root / "interrupted.json"
                before_entries = set(os.listdir(staging_root))
                orig_replace = ess.os.replace

                def boom(src, dst):
                    raise OSError("simulated interruption")

                ess.os.replace = boom
                try:
                    with self.assertRaises(OSError):
                        ess._write_private_bytes(fail_target, b"partial")
                finally:
                    ess.os.replace = orig_replace
                self.assertEqual(set(os.listdir(staging_root)), before_entries)
            finally:
                os.umask(old_umask)


if __name__ == "__main__":
    unittest.main()
