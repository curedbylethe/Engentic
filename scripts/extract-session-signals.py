#!/usr/bin/env python3
"""Offline deterministic session signal extractor, redactor, and approval gate (Python 3 stdlib only).

CRITICAL PRIVACY BOUNDARY:
- Default extraction emits bounded structural statistics ONLY (no user excerpts, no raw
  error summaries, no raw transcripts). Excerpts require explicit --include-excerpts.
- Passing automated redaction tests is NOT a guarantee against disclosure of subtle
  proprietary or personal information.
- Approval metadata is stored in a separate minimal sidecar manifest (<digest>.approval.json)
  bound to the SHA-256 of the exact manually reviewed digest bytes. Hosted-model workflows
  MUST run `check-approval <digest>` and confirm exit 0 BEFORE reading the digest.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import pathlib
import re
import sys
import tempfile
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_STAGING_ROOT = REPO_ROOT / "evals" / "staging"
SCHEMA_VERSION = 2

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

SAFE_TOOL_LABEL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,39}$")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: pathlib.Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ensure_private_staging_dir(target_dir: pathlib.Path, staging_root: pathlib.Path) -> None:
    """Create and enforce 0700 on agent-kit-managed staging_root and subdirs inside it only."""
    resolved_root = staging_root.resolve()
    staging_root.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(staging_root, 0o700)
    except OSError:
        pass
    resolved_dir = target_dir.resolve()
    try:
        rel = resolved_dir.relative_to(resolved_root)
    except ValueError:
        return
    cur = resolved_root
    for part in rel.parts:
        cur = cur / part
        cur.mkdir(exist_ok=True)
        try:
            os.chmod(cur, 0o700)
        except OSError:
            pass


def _write_private_bytes(path: pathlib.Path, data: bytes) -> None:
    """Write bytes atomically with exclusive mkstemp and owner-only (0600) permissions."""
    if path.is_symlink():
        raise OSError(f"Refusing to write to symlink path: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = pathlib.Path(tmp_name)
    try:
        try:
            os.fchmod(fd, 0o600)
        except (AttributeError, OSError):
            pass
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if path.is_symlink():
            raise OSError(f"Refusing to write to symlink path: {path}")
        os.replace(tmp_path, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    except BaseException:
        if tmp_path.exists() or tmp_path.is_symlink():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def sanitize_tool_label(raw: Any) -> str:
    """Restrict dynamic tool labels to a safe bounded identifier, never paths or free text."""
    if not isinstance(raw, str):
        return "unknown"
    candidate = raw.strip()
    if not candidate or "/" in candidate or "\\" in candidate or "@" in candidate or " " in candidate:
        return "unknown"
    if not SAFE_TOOL_LABEL_RE.fullmatch(candidate):
        return "unknown"
    return candidate


def redact_text(text: str, max_chars: int = 240) -> str:
    cleaned = text
    for rx, repl in REDACTION_RULES:
        cleaned = rx.sub(repl, cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[: max_chars - 3] + "..."
    return cleaned


def approval_manifest_path(digest_path: pathlib.Path) -> pathlib.Path:
    return pathlib.Path(f"{digest_path}.approval.json")


def _is_within_dir(path: pathlib.Path, directory: pathlib.Path) -> bool:
    try:
        path.resolve().relative_to(directory.resolve())
        return True
    except ValueError:
        return False


def extract_jsonl_signals(
    jsonl_paths: list[pathlib.Path],
    max_snippets: int = 40,
    include_excerpts: bool = False,
) -> dict[str, Any]:
    """Extract bounded structural signals with anonymous per-session attribution.

    Natural-language user excerpts and redacted error summaries are omitted by default
    and included only when include_excerpts=True.
    """
    skill_mentions: dict[str, int] = {}
    skill_sessions: dict[str, set[str]] = {}
    tool_error_counts: dict[tuple[str, int | None], int] = {}
    tool_error_sessions: dict[tuple[str, int | None], set[str]] = {}
    tool_error_excerpts: list[dict[str, Any]] = []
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
                if include_excerpts and len(user_snippets) < max_snippets and red:
                    user_snippets.append({"session_id": session_id, "excerpt": red})

            raw_exit = ev.get("exit_code")
            if raw_exit not in (None, 0) or ev.get("is_error") is True:
                tool_name = sanitize_tool_label(ev.get("tool"))
                exit_code = raw_exit if isinstance(raw_exit, int) and not isinstance(raw_exit, bool) else None
                key = (tool_name, exit_code)
                tool_error_counts[key] = tool_error_counts.get(key, 0) + 1
                tool_error_sessions.setdefault(key, set()).add(session_id)
                if include_excerpts and len(tool_error_excerpts) < max_snippets:
                    tool_error_excerpts.append({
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

    all_tool_errors = [
        {
            "tool": tool_name,
            "exit_code": exit_code,
            "occurrences": tool_error_counts[(tool_name, exit_code)],
            "sessions": len(sids),
            "session_ids": sorted(sids),
        }
        for (tool_name, exit_code), sids in sorted(
            tool_error_sessions.items(),
            key=lambda x: (x[0][0], "" if x[0][1] is None else str(x[0][1])),
        )
    ]
    recurring_tool_errors = [row for row in all_tool_errors if row["sessions"] >= 2]

    digest: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now(),
        "include_excerpts": bool(include_excerpts),
        "disclosure_warning": (
            "Automated redaction is best-effort defense in depth, NOT a guarantee against disclosure. "
            "Manually inspect this digest and approve its exact SHA-256 in the separate approval manifest "
            "before any hosted-model access."
        ),
        "sessions_scanned": sessions_scanned,
        "skill_invocations": skill_invocations,
        "recurring_skills": recurring_skills,
        "tool_error_counts": all_tool_errors,
        "recurring_tool_errors": recurring_tool_errors,
    }
    if include_excerpts:
        digest["tool_error_excerpts"] = tool_error_excerpts
        digest["redacted_user_excerpts"] = user_snippets
    return digest


def write_digest_and_manifest(
    digest: dict[str, Any],
    output_path: pathlib.Path,
    staging_root: pathlib.Path = DEFAULT_STAGING_ROOT,
    allow_outside_staging: bool = False,
) -> tuple[pathlib.Path, pathlib.Path, dict[str, Any]]:
    """Write digest and unapproved minimal sidecar manifest with restrictive permissions."""
    if not allow_outside_staging and not _is_within_dir(output_path, staging_root):
        raise ValueError(
            f"Refusing to write digest outside private git-ignored staging directory ({staging_root}). "
            "Write under evals/staging/ or pass --allow-outside-staging explicitly."
        )
    if _is_within_dir(output_path, staging_root):
        _ensure_private_staging_dir(output_path.parent, staging_root)
    digest_bytes = (json.dumps(digest, indent=2) + "\n").encode("utf-8")
    _write_private_bytes(output_path, digest_bytes)

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "digest_file": output_path.name,
        "digest_sha256": _sha256_bytes(digest_bytes),
        "include_excerpts": bool(digest.get("include_excerpts", False)),
        "approved": False,
        "approved_at": None,
    }
    manifest_path = approval_manifest_path(output_path)
    _write_private_bytes(manifest_path, (json.dumps(manifest, indent=2) + "\n").encode("utf-8"))
    return output_path, manifest_path, manifest


def approve_digest(digest_path: pathlib.Path) -> dict[str, Any]:
    """Bind explicit approval to the exact current SHA-256 bytes of digest_path."""
    if not digest_path.is_file():
        raise FileNotFoundError(f"Digest file not found: {digest_path}")
    raw = digest_path.read_bytes()
    parsed = json.loads(raw.decode("utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError("Digest JSON root must be an object")

    sha = _sha256_bytes(raw)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "digest_file": digest_path.name,
        "digest_sha256": sha,
        "include_excerpts": bool(parsed.get("include_excerpts", False)),
        "approved": True,
        "approved_at": _utc_now(),
    }
    manifest_path = approval_manifest_path(digest_path)
    _write_private_bytes(manifest_path, (json.dumps(manifest, indent=2) + "\n").encode("utf-8"))
    return {
        "status": "approved",
        "approved": True,
        "digest_file": digest_path.name,
        "manifest_file": manifest_path.name,
        "digest_sha256": sha,
        "include_excerpts": manifest["include_excerpts"],
    }


def revoke_digest(digest_path: pathlib.Path) -> dict[str, Any]:
    """Revoke approval in the sidecar manifest without printing digest contents."""
    manifest_path = approval_manifest_path(digest_path)
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            manifest = {}
    else:
        manifest = {"schema_version": SCHEMA_VERSION, "digest_file": digest_path.name}
    manifest["approved"] = False
    manifest["approved_at"] = None
    _write_private_bytes(manifest_path, (json.dumps(manifest, indent=2) + "\n").encode("utf-8"))
    return {
        "status": "revoked",
        "approved": False,
        "digest_file": digest_path.name,
        "manifest_file": manifest_path.name,
    }


def check_digest_approval(digest_path: pathlib.Path) -> dict[str, Any]:
    """Verify separate approval manifest against exact digest bytes without exposing digest contents."""
    if not digest_path.is_file():
        return {"status": "missing_digest", "approved": False, "digest_file": digest_path.name}
    manifest_path = approval_manifest_path(digest_path)
    if not manifest_path.is_file():
        return {"status": "missing_manifest", "approved": False, "digest_file": digest_path.name}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return {"status": "invalid_manifest", "approved": False, "digest_file": digest_path.name}
    if not isinstance(manifest, dict):
        return {"status": "invalid_manifest", "approved": False, "digest_file": digest_path.name}

    actual_sha = _sha256_file(digest_path)
    recorded_sha = manifest.get("digest_sha256")
    if manifest.get("approved") is not True:
        return {
            "status": "unapproved",
            "approved": False,
            "digest_file": digest_path.name,
            "digest_sha256": actual_sha,
            "include_excerpts": bool(manifest.get("include_excerpts", False)),
        }
    if not isinstance(recorded_sha, str) or recorded_sha != actual_sha:
        return {
            "status": "stale",
            "approved": False,
            "digest_file": digest_path.name,
            "digest_sha256": actual_sha,
            "expected_sha256": recorded_sha,
        }
    return {
        "status": "approved",
        "approved": True,
        "digest_file": digest_path.name,
        "digest_sha256": actual_sha,
        "include_excerpts": bool(manifest.get("include_excerpts", False)),
        "approved_at": manifest.get("approved_at"),
    }


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    known_cmds = {"extract", "approve", "revoke", "check-approval"}
    if raw_argv and raw_argv[0] not in known_cmds and not raw_argv[0].startswith("-h") and raw_argv[0] != "--help":
        raw_argv = ["extract"] + raw_argv

    parser = argparse.ArgumentParser(
        description="Offline deterministic session signal extractor and separate approval gate."
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ext = sub.add_parser("extract", help="Extract bounded structural signals into private staging")
    p_ext.add_argument("inputs", nargs="+", type=pathlib.Path, help="Local JSONL session log file(s)")
    p_ext.add_argument("-o", "--output", type=pathlib.Path, required=True, help="Output path under evals/staging/")
    p_ext.add_argument("--include-excerpts", action="store_true", help="Opt in to redacted user/error excerpts")
    p_ext.add_argument("--max-snippets", type=int, default=40)
    p_ext.add_argument("--allow-outside-staging", action="store_true", help="Explicitly permit output outside evals/staging/")

    p_app = sub.add_parser("approve", help="Approve exact manually reviewed digest bytes by SHA-256")
    p_app.add_argument("digest", type=pathlib.Path)

    p_rev = sub.add_parser("revoke", help="Revoke approval for a digest")
    p_rev.add_argument("digest", type=pathlib.Path)

    p_chk = sub.add_parser("check-approval", help="Verify approval status and SHA-256 without printing digest contents")
    p_chk.add_argument("digest", type=pathlib.Path)

    args = parser.parse_args(raw_argv)

    try:
        if args.cmd == "extract":
            digest = extract_jsonl_signals(
                args.inputs,
                max_snippets=args.max_snippets,
                include_excerpts=args.include_excerpts,
            )
            out_path, man_path, man = write_digest_and_manifest(
                digest,
                args.output,
                allow_outside_staging=args.allow_outside_staging,
            )
            print(json.dumps({
                "status": "extracted_unapproved",
                "digest_path": str(out_path),
                "manifest_path": str(man_path),
                "digest_sha256": man["digest_sha256"],
                "include_excerpts": man["include_excerpts"],
                "approved": False,
            }, indent=2))
            return 0
        if args.cmd == "approve":
            print(json.dumps(approve_digest(args.digest), indent=2))
            return 0
        if args.cmd == "revoke":
            print(json.dumps(revoke_digest(args.digest), indent=2))
            return 0
        if args.cmd == "check-approval":
            res = check_digest_approval(args.digest)
            print(json.dumps(res, indent=2))
            return 0 if res.get("approved") is True else 1
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
