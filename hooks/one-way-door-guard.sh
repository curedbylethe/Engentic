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

printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"%s","permissionDecisionReason":"One-way-door guard needs agent-kit to inspect commands; interrupting by default."}}\n' "$DECISION"
exit 0
