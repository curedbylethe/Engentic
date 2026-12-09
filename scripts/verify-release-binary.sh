#!/bin/sh
# Smoke-test a released agent-kit binary: check --version, then run the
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

HOME="$tmp" "$bin" install --dry-run --home "$tmp"
HOME="$tmp" "$bin" install --apply --home "$tmp"
HOME="$tmp" "$bin" doctor --home "$tmp"
HOME="$tmp" "$bin" uninstall --home "$tmp"
