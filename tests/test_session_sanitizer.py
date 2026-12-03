import importlib.util
import json
import pathlib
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

    def test_extract_jsonl_sets_unapproved_flag_and_disclosure_warning(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log = pathlib.Path(td) / "sess.jsonl"
            log.write_text(
                json.dumps({"role": "user", "text": "Please run /plan-from-issue on /Users/bob/app"}) + "\n"
                + json.dumps({"tool": "Bash", "exit_code": 1, "stderr": "token=mysecretvalue12345 failed"}) + "\n",
                encoding="utf-8",
            )
            digest = ess.extract_jsonl_signals([log])
            self.assertFalse(digest["user_approved_for_hosted_model"])
            self.assertIn("NOT a guarantee", digest["disclosure_warning"])
            self.assertEqual(digest["skill_invocations"].get("plan-from-issue"), {
                "mentions": 1,
                "sessions": 1,
                "session_ids": ["session-001"],
            })
            self.assertEqual(digest["recurring_skills"], [])
            serialized = json.dumps(digest)
            self.assertNotIn("/Users/bob", serialized)
            self.assertNotIn("mysecretvalue12345", serialized)
            self.assertNotIn("sess.jsonl", serialized)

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
            self.assertEqual(d_rec["redacted_user_excerpts"][0]["session_id"], "session-001")
            self.assertEqual(d_rec["redacted_user_excerpts"][1]["session_id"], "session-002")

            # Anonymous attribution must never expose log filenames or paths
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


if __name__ == "__main__":
    unittest.main()
