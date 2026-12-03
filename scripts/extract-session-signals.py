#!/usr/bin/env python3
"""Offline deterministic session signal extractor and redactor (Python 3 stdlib only).

CRITICAL PRIVACY BOUNDARY:
Passing automated redaction tests is NOT a guarantee against disclosure of subtle
proprietary or personal information. Every generated digest starts with
`"user_approved_for_hosted_model": false` and MUST be manually reviewed and explicitly
approved by the user before any hosted model consumes it.
"""

from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import re
from typing import Any

REDACTION_RULES: list[tuple[re.Pattern[str], str]] = [
    # Private keys / PEM blocks (standard PKCS#8 "BEGIN PRIVATE KEY", RSA/EC/OPENSSH, and truncated blocks)
    (re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----[\s\S]*?(?:-----END (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|$)"), "<REDACTED_PEM_KEY>"),
    # Common API / OAuth / GitHub / AWS / OpenAI / Anthropic tokens
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}\b"), "<REDACTED_GH_TOKEN>"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "<REDACTED_AWS_KEY>"),
    (re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b"), "<REDACTED_API_KEY>"),
    (re.compile(r"\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{12,}", re.I), "<REDACTED_AUTH_HEADER>"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), "<REDACTED_JWT>"),
    # Generic env/key assignments including JSON-quoted keys ("api_key": "...")
    (re.compile(r"(?i)\b([A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|AUTH)[A-Z0-9_]*)([\"']?\s*[=:]\s*[\"']?)(?!<REDACTED_)([^\s\"',;}{]{6,})([\"']?)"), r"\1\2<REDACTED_SECRET>\4"),
    # Fenced code blocks (strip raw source dumps)
    (re.compile(r"```[\s\S]*?```"), "<REDACTED_CODE_BLOCK>"),
    # Local home paths
    (re.compile(r"/(?:Users|home)/[A-Za-z0-9._-]+(?:/[^\s\"'`,;)]*)?"), "<REDACTED_HOME_PATH>"),
    # Private git / https repo URLs
    (re.compile(r"(?:git@[A-Za-z0-9._-]+:|https?://[A-Za-z0-9._-]+/)[^\s\"'`,;)]+\.git\b"), "<REDACTED_REPO_URL>"),
    (re.compile(r"https?://(?:github\.com|gitlab\.com)/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+"), "<REDACTED_REPO_URL>"),
    # Email addresses
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "<REDACTED_EMAIL>"),
    # IPv4 addresses
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "<REDACTED_IP>"),
]


def redact_text(text: str, max_chars: int = 240) -> str:
    cleaned = text
    for rx, repl in REDACTION_RULES:
        cleaned = rx.sub(repl, cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[: max_chars - 3] + "..."
    return cleaned


def extract_jsonl_signals(jsonl_paths: list[pathlib.Path], max_snippets: int = 40) -> dict[str, Any]:
    """Extract bounded, redacted structural signals with anonymous per-session attribution."""
    skill_mentions: dict[str, int] = {}
    skill_sessions: dict[str, set[str]] = {}
    tool_errors: list[dict[str, Any]] = []
    tool_error_sessions: dict[tuple[str, Any], set[str]] = {}
    user_snippets: list[dict[str, str]] = []
    sessions_scanned = 0
    seen_files: set[tuple[int, int] | pathlib.Path] = set()

    for fp in jsonl_paths:
        if not fp.is_file():
            continue
        try:
            st = fp.stat()
            file_key: tuple[int, int] | pathlib.Path = (st.st_dev, st.st_ino)
        except OSError:
            file_key = fp.resolve()
        if file_key in seen_files:
            continue
        seen_files.add(file_key)
        sessions_scanned += 1
        session_id = f"session-{sessions_scanned:03d}"
        for line in fp.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if not isinstance(ev, dict):
                continue

            # Detect slash-skill mentions in user text after redaction
            text = ""
            if isinstance(ev.get("text"), str):
                text = ev["text"]
            elif isinstance(ev.get("content"), str):
                text = ev["content"]
            elif isinstance(ev.get("display"), str):
                text = ev["display"]

            if text and ev.get("role", "user") == "user":
                red = redact_text(text)
                for m in re.finditer(r"(?:^|\s)/([a-z][a-z0-9-]{2,32})\b", red):
                    sk = m.group(1)
                    skill_mentions[sk] = skill_mentions.get(sk, 0) + 1
                    skill_sessions.setdefault(sk, set()).add(session_id)
                if len(user_snippets) < max_snippets and red:
                    user_snippets.append({"session_id": session_id, "excerpt": red})

            if ev.get("exit_code") not in (None, 0) or ev.get("is_error") is True:
                tool_name = redact_text(str(ev.get("tool", "unknown")), 40)
                exit_code = ev.get("exit_code")
                tool_error_sessions.setdefault((tool_name, exit_code), set()).add(session_id)
                if len(tool_errors) < max_snippets:
                    tool_errors.append({
                        "session_id": session_id,
                        "tool": tool_name,
                        "exit_code": exit_code,
                        "summary": redact_text(str(ev.get("error", ev.get("stderr", ""))), 140),
                    })

    skill_invocations: dict[str, dict[str, Any]] = {}
    recurring_skills: list[str] = []
    for sk in sorted(skill_mentions):
        sids = sorted(skill_sessions.get(sk, set()))
        skill_invocations[sk] = {
            "mentions": skill_mentions[sk],
            "sessions": len(sids),
            "session_ids": sids,
        }
        if len(sids) >= 2:
            recurring_skills.append(sk)

    recurring_tool_errors = [
        {"tool": tool_name, "exit_code": exit_code, "sessions": len(sids), "session_ids": sorted(sids)}
        for (tool_name, exit_code), sids in sorted(tool_error_sessions.items(), key=lambda x: (x[0][0], str(x[0][1])))
        if len(sids) >= 2
    ]

    return {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "user_approved_for_hosted_model": False,
        "disclosure_warning": "Automated redaction is best-effort defense in depth, NOT a guarantee against disclosure. Manually inspect this digest before approving hosted-model access.",
        "sessions_scanned": sessions_scanned,
        "skill_invocations": skill_invocations,
        "recurring_skills": recurring_skills,
        "tool_error_signals": tool_errors,
        "recurring_tool_errors": recurring_tool_errors,
        "redacted_user_excerpts": user_snippets,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline deterministic session signal extractor and redactor.")
    parser.add_argument("inputs", nargs="+", type=pathlib.Path, help="Local JSONL session log file(s)")
    parser.add_argument("-o", "--output", type=pathlib.Path, required=True, help="Output path under git-ignored evals/staging/")
    parser.add_argument("--max-snippets", type=int, default=40)
    args = parser.parse_args(argv)

    digest = extract_jsonl_signals(args.inputs, max_snippets=args.max_snippets)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(digest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote redacted digest -> {args.output} (user_approved_for_hosted_model=false; review manually before any hosted-model use)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
