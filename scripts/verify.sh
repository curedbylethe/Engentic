#!/bin/sh
# Run from the checkout root. CI always executes the Go tests.
set -eu
unset CLAUDE_CONFIG_DIR CODEX_HOME OPENCODE_CONFIG_DIR OPENCODE_CONFIG_DIR_V2 XDG_CONFIG_HOME
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
bin="$tmp/engentic"
mkdir "$tmp/home"
if [ "${1:-}" = --ci ]; then
    sqlite3 -json :memory: 'SELECT 1' >/dev/null
    go build -o "$bin" ./cmd/engentic
    set -- -count=1
else
    go build -ldflags="-s -w" -trimpath -o "$bin" ./cmd/engentic
    set --
fi

# Each background group inherits errexit. Reap every group before cleanup.
(
    go vet ./...
    go test -race "$@" ./...
) &
go_pid=$!
ENGENTIC_BIN="$bin" python3 scripts/run-tests.py &
python_pid=$!
(
    "$bin" validate check-skills skills/
    python3 evals/runner.py --all --verify-fixtures
    sh scripts/verify-release-binary.sh "$bin" "$(cat VERSION)"
    ENGENTIC_BIN='' ./install.sh --dry-run --home "$tmp/home"
    for action in apply doctor uninstall; do
        ENGENTIC_BIN="$bin" ./install.sh "--$action" --home "$tmp/home"
    done
) &
smoke_pid=$!

status=0
for pid in "$go_pid" "$python_pid" "$smoke_pid"; do
    wait "$pid" || status=1
done
exit "$status"
