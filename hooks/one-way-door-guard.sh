#!/usr/bin/env bash
# Defense-in-depth PreToolUse guard for Claude Code and Codex.
# NOT an enforceable security boundary — see docs/SECURITY-MODEL.md.
#
# Adapted from Copybook one-way-door PreToolUse hook (https://copybook.page/t/walk-through-two-way-doors-stop-at-one-way-doors)
# Upstream script license: MIT License (Copybook / @Voxyz_ai).
# Modified to read stdin directly (avoiding ARG_MAX crashes on large Write/Edit payloads),
# handle destructive git reset/clean and rm variants, and guard Aporia/global config paths.

set -euo pipefail

if command -v python3 >/dev/null 2>&1; then
  exec python3 -c '
import json, re, sys

raw = sys.stdin.read()

def emit_ask(reason: str) -> None:
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": reason,
        }
    }))

try:
    data = json.loads(raw)
except Exception:
    emit_ask("One-way-door guard could not parse tool payload; asking before continuing.")
    raise SystemExit(0)

if not isinstance(data, dict) or not isinstance(data.get("tool_name"), str):
    emit_ask("One-way-door guard received unexpected payload shape; asking first.")
    raise SystemExit(0)

tool = data["tool_name"]
ti = data.get("tool_input") or {}
if not isinstance(ti, dict):
    emit_ask("One-way-door guard received non-object tool_input; asking first.")
    raise SystemExit(0)

PROTECTED_PATH_RE = re.compile(
    r"(?:^|[/\s\"'\''=])(?:\.claude|\.codex|\.config/opencode|\.agents/skills|Aporia)(?:/|$|\s|[\"'\''])"
)

if tool in {"Edit", "Write", "MultiEdit", "apply_patch"}:
    target = str(ti.get("file_path") or ti.get("path") or ti.get("patch") or "")
    if PROTECTED_PATH_RE.search(target):
        emit_ask("One-way door (defense in depth): edit targets Aporia or global agent configuration. Confirm first.")
    raise SystemExit(0)

if tool != "Bash":
    raise SystemExit(0)

cmd = ti.get("command")
if not isinstance(cmd, str) or not cmd.strip():
    emit_ask("One-way-door guard received empty Bash command; asking first.")
    raise SystemExit(0)

PATTERNS = [
    (
        re.compile(r"(?:^|[\s;&|(`/])git(?:\s+(?:-[cC]\s+\S+|--?[A-Za-z][\w-]*(?:=\S+)?))*\s+push(?:\s[^;&|\n]*?)?\s[\"'\'']?(?:--force(?:-with-lease|-if-includes)?(?:=\S*)?|-[A-Za-z]*f[A-Za-z]*|\+\S+)(?=$|[\s;&|)[\"'\''])"),
        "One-way door: git force push or +refspec push. Confirm before pushing.",
    ),
    (
        re.compile(r"(?:^|[\s;&|(`/])git(?:\s+(?:-[cC]\s+\S+|--?[A-Za-z][\w-]*(?:=\S+)?))*\s+reset(?:\s[^;&|\n]*?)?\s--hard(?=$|[\s;&|)[\"'\''])"),
        "One-way door: git reset --hard discards uncommitted work. Confirm first.",
    ),
    (
        re.compile(r"(?:^|[\s;&|(`/])git(?:\s+(?:-[cC]\s+\S+|--?[A-Za-z][\w-]*(?:=\S+)?))*\s+clean(?:\s[^;&|\n]*?)?\s(?:-[A-Za-z]*f[A-Za-z]*|--force)(?=$|[\s;&|)[\"'\''])"),
        "One-way door: git clean -f/--force deletes untracked files. Confirm first.",
    ),
    (
        re.compile(r"(?:^|[\s;&|(`/])(?:vercel|netlify|flyctl|wrangler)(?:@\S*)?(?:\s[^;&|\n]*?)?\s[\"'\'']?(?:--prod(?:=\S*)?|--target(?:=|\s+)[\"'\'']?production|promote|deploy)(?=$|[\s;&|)[\"'\''])"),
        "One-way door: production deployment command. Confirm before deploying.",
    ),
    (
        re.compile(r"(?:^|[\s;&|(`/])rm\s+(?:-[A-Za-z]*(?:r[A-Za-z]*f|f[A-Za-z]*r)[A-Za-z]*|(?:-[rR]|--recursive)\s+(?:-f|--force)|(?:-f|--force)\s+(?:-[rR]|--recursive))\s+(?:/|~|\$HOME|\.\.)"),
        "One-way door: recursive forced deletion targeting root, home, or parent path. Confirm first.",
    ),
    (
        re.compile(r"(?:>|>>|\btee\b|\bsed\s+-i\b|\bcp\b|\bmv\b|\brm\b|\bln\s+-s?f\b)[^\n]*(?:^|[/\s\"'\''=])(?:\.claude|\.codex|\.config/opencode|\.agents/skills|Aporia)(?:/|$|\s|[\"'\''])"),
        "One-way door: shell command modifies Aporia or global agent configuration. Confirm first.",
    ),
]

for rx, reason in PATTERNS:
    if rx.search(cmd):
        emit_ask(reason)
        raise SystemExit(0)
'
else
  echo '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"ask","permissionDecisionReason":"One-way-door guard needs python3 to inspect commands; asking by default."}}'
fi
