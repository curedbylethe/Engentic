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
            self.assertEqual(digest["skill_invocations"].get("plan-from-issue"), 1)
            serialized = json.dumps(digest)
            self.assertNotIn("/Users/bob", serialized)
            self.assertNotIn("mysecretvalue12345", serialized)


if __name__ == "__main__":
    unittest.main()
