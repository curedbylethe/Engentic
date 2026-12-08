#!/usr/bin/env bash
# Defense-in-depth PreToolUse guard for Claude Code and Codex.
# NOT an enforceable security boundary — see docs/SECURITY-MODEL.md.
#
# Harness decision contract:
# - Claude Code (default: --decision ask): returns permissionDecision "ask" to prompt interactively.
# - Codex (--decision deny): Codex PreToolUse does NOT support "ask" (an unsupported value logs a
#   hook failure and continues the tool call). Pass --decision deny in Codex hooks.json to block.
#
# Adapted from Copybook one-way-door PreToolUse hook (https://copybook.page/t/walk-through-two-way-doors-stop-at-one-way-doors)
# Upstream script license: MIT License (Copybook / @Voxyz_ai).

set -euo pipefail

DECISION="ask"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --decision)
      DECISION="${2:-}"
      # A missing value leaves DECISION empty, which fails safe to deny below.
      if [[ $# -gt 1 ]]; then shift 2; else shift; fi
      ;;
    --decision=*)
      DECISION="${1#*=}"
      shift
      ;;
    *)
      DECISION="deny"
      shift
      ;;
  esac
done

if [[ "$DECISION" != "ask" && "$DECISION" != "deny" ]]; then
  echo '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"One-way-door guard received unsupported --decision value; failing safe to deny."}}'
  exit 0
fi

# Never store the binary's absolute path in harness configuration: package
# managers move it on upgrade. Look it up on every call instead.
find_agent_kit() {
  local candidate header
  for candidate in "$(command -v agent-kit || true)" /opt/homebrew/bin/agent-kit \
    /usr/local/bin/agent-kit /home/linuxbrew/.linuxbrew/bin/agent-kit "${HOME:-}/.local/bin/agent-kit"; do
    [[ -n "$candidate" && -f "$candidate" && -x "$candidate" ]] || continue
    header=""
    LC_ALL=C IFS= read -r -n 4 header <"$candidate" || true
    # Accept only ELF and Mach-O (thin or universal) executables. Bash runs any
    # other file as a script: the Python launcher, which has no hook command,
    # or an empty file, which would exit 0 and allow every call.
    case "$header" in
      $'\x7fELF' | $'\xcf\xfa\xed\xfe' | $'\xca\xfe\xba\xbe')
        printf '%s\n' "$candidate"
        return 0
        ;;
    esac
  done
  return 1
}

if AGENT_KIT="$(find_agent_kit)"; then
  # Not exec: if the binary cannot run or crashes, still print a decision.
  "$AGENT_KIT" hook one-way-door --decision "$DECISION" && exit 0
  printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"%s","permissionDecisionReason":"One-way-door guard could not run agent-kit; interrupting by default."}}\n' "$DECISION"
  exit 0
fi

# Transition fallback until the Go binary ships; removed in the v0.4.0 cut-over.
if command -v python3 >/dev/null 2>&1; then
  exec python3 -c '
import json, re, sys

decision = sys.argv[1]
raw = sys.stdin.read()

def emit_block(reason: str) -> None:
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }))

try:
    data = json.loads(raw)
except Exception:
    emit_block("One-way-door guard could not parse tool payload; interrupting before continuing.")
    raise SystemExit(0)

if not isinstance(data, dict) or not isinstance(data.get("tool_name"), str):
    emit_block("One-way-door guard received unexpected payload shape; interrupting first.")
    raise SystemExit(0)

tool = data["tool_name"]
ti = data.get("tool_input") or {}
if not isinstance(ti, dict):
    emit_block("One-way-door guard received non-object tool_input; interrupting first.")
    raise SystemExit(0)

PROTECTED_PATH_RE = re.compile(
    r"(?:^|[/\s\"'\''=])(?:\.claude|\.codex|\.config/opencode|\.agents/skills|Aporia)(?:/|$|\s|[\"'\''])"
)

if tool in {"Edit", "Write", "MultiEdit", "apply_patch"}:
    target = str(ti.get("file_path") or ti.get("path") or ti.get("patch") or "")
    if PROTECTED_PATH_RE.search(target):
        emit_block("One-way door (defense in depth): edit targets Aporia or global agent configuration. Confirm first.")
    raise SystemExit(0)

if tool != "Bash":
    raise SystemExit(0)

cmd = ti.get("command")
if not isinstance(cmd, str) or not cmd.strip():
    emit_block("One-way-door guard received empty Bash command; interrupting first.")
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
        emit_block(reason)
        raise SystemExit(0)
' "$DECISION"
else
  printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"%s","permissionDecisionReason":"One-way-door guard needs python3 to inspect commands; interrupting by default."}}\n' "$DECISION"
fi
