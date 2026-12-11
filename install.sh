#!/usr/bin/env sh
# Developer-only wrapper around the Go CLI. End users should install engentic
# via Homebrew or GitHub Releases and run `engentic install` directly.
set -eu

if [ -n "${ENGENTIC_BIN:-}" ]; then
  exec "$ENGENTIC_BIN" install "$@"
fi

if ! command -v go >/dev/null 2>&1; then
  echo "install.sh: developer wrapper requires go on PATH (or set ENGENTIC_BIN)" >&2
  exit 1
fi

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT INT TERM
(cd "$SCRIPT_DIR" && go build -o "$TMP_DIR/engentic" ./cmd/engentic)
"$TMP_DIR/engentic" install "$@"
