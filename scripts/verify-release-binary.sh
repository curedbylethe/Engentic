#!/bin/sh
# Smoke-test a released engentic binary: check --version, then run the
# installer lifecycle (dry-run, apply, doctor, uninstall) against a
# temporary HOME. Needs only POSIX sh; no Python or Go.
set -eu

if [ "$#" -ne 2 ]; then
  echo "usage: $0 <binary> <version>" >&2
  exit 2
fi

bin="$1"
expected="$2"

if [ ! -x "$bin" ]; then
  echo "error: binary not found or not executable: $bin" >&2
  exit 1
fi

actual="$("$bin" --version)"
if [ "$actual" != "$expected" ]; then
  echo "error: version mismatch: got '$actual', want '$expected'" >&2
  exit 1
fi

tmp="$(mktemp -d)"
cleanup() {
  rm -rf "$tmp"
}
trap cleanup EXIT INT TERM

export HOME="$tmp"
export XDG_CONFIG_HOME="$tmp/.config"
export CODEX_HOME="$tmp/.codex"
unset CLAUDE_CONFIG_DIR OPENCODE_CONFIG_DIR OPENCODE_CONFIG_DIR_V2

"$bin" install --dry-run --home "$tmp"
"$bin" install --apply --home "$tmp"
"$bin" doctor --home "$tmp"
"$bin" uninstall --home "$tmp"
