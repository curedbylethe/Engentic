# Contributing to `agent-kit`

Thank you for your interest in contributing to `agent-kit`. Contributions are proportionate to an early-stage open-source developer tool: keep changes small, verifiable, and aligned with the repository's zero-dependency architecture.

## Development Environment

- **Python:** 3.11+ (standard library only; CI tests Python 3.11 and 3.12).
- **Node.js:** Required for the repository-map tests in the complete verification gate. Normal agent-kit operation does not require Node.js.
- **OS:** POSIX environment supporting symlinks (macOS or Linux).
- **Tools:** `git` (required), `gh` CLI (optional, for GitHub issue/PR workflows).

## Repository Structure and Architectural Boundaries

- `contracts/` — Canonical workflow contracts (`WORKFLOW.md`, `PLAN-FORMAT.md`, `OVERLAY-TEMPLATE.md`, `APORIA-BRIDGE.md`).
- `skills/` — Role-separated skills that reference `contracts/` instead of duplicating lifecycle rules.
- `rules/` — Modular global instruction blocks (`core.md`, `style.md`, `tools.md`).
- `scripts/` — Zero-dependency Python 3 stdlib validators, auditors, exporters, installer, and session sanitizer.
- `hooks/` and `adapters/` — Opt-in guardrails and thin harness adapters (`claude-code`, `codex`, `opencode`, `cmux`).
- `schemas/` and `evals/` — Declarative JSON schemas, deterministic fixtures (`F1`–`F11`), and evaluation runner.
- `tests/` — Standard-library `unittest` suite.

### Non-Negotiable Invariants

1. **Zero external Python dependencies:** Scripts under `scripts/` and `evals/` must import Python 3.11+ standard library modules only.
2. **Never mutate live global configs by default:** Config-touching scripts must default to read-only / `--dry-run`, require explicit `--apply`, and support reversible `--rollback`.
3. **Never mutate upstream repositories:** Do not modify external upstream checkouts (such as `Aporia` or `watch-out-kitty`).
4. **Privacy before hosted models:** Never commit real credentials, local absolute home paths, or raw session histories.
5. **Docs stay aligned with code:** Update `README.md`, `docs/`, and tests in the same commit when behavior or contracts change.

## Verification Gate

This section is the canonical verification gate. Run all of it before committing or opening a pull request:

```sh
set -e
python3 -m unittest discover -s tests -v
agent-kit validate check-skills skills/
python3 evals/runner.py --all --verify-fixtures

TMP_HOME="$(mktemp -d)"
trap 'rm -rf "$TMP_HOME"' EXIT
./install.sh --dry-run --home "$TMP_HOME"
./install.sh --apply --home "$TMP_HOME"
./install.sh --doctor --home "$TMP_HOME"
./install.sh --uninstall --home "$TMP_HOME"
```

The metadata check needs `agent-kit` on `PATH`; build it as shown under [CLI parity](#cli-parity). The installer smoke test runs the full lifecycle in an isolated temporary `HOME` and never touches your real configuration. CI runs the same steps (`.github/workflows/ci.yml`).

Run these checks when changing the unreleased Go CLI or its embedded assets. Use Go 1.26.0 or later locally. CI runs the same checks with Go 1.27.4 on Linux and macOS.

```sh
go vet ./...
go test -race ./...
GO_BUILD_DIR="$(mktemp -d)"
trap 'rm -rf "$GO_BUILD_DIR"' EXIT
for target_os in darwin linux; do
  for target_arch in amd64 arm64; do
    CGO_ENABLED=0 GOOS="$target_os" GOARCH="$target_arch" go build -trimpath \
      -o "$GO_BUILD_DIR/agent-kit-$target_os-$target_arch" ./cmd/agent-kit
  done
done
```

### Go filesystem primitives

`internal/fsx` provides atomic writes, private single-entry backups and restore,
and exclusive renames on macOS and Linux. The caller supplies existing, trusted
parent directories. Leaf symlinks are refused and may appear in parent paths.
Existing file replacement uses an atomic rename after a final type check.
The OS cannot make that rename conditional on the checked type.

### CLI parity

Run the subprocess tests through the public CLI with a candidate executable.

```sh
BUILD_DIR="$(mktemp -d)"
go build -o "$BUILD_DIR/agent-kit" ./cmd/agent-kit
AGENT_KIT_BIN="$BUILD_DIR/agent-kit" python3 -m unittest discover -s tests -v
"$BUILD_DIR/agent-kit" validate check-skills skills/
```

With `AGENT_KIT_BIN` unset, the gate uses Python. Set it to one executable
path or name. Validator CLI cases fail on a scaffold refusal. Other subprocess
tests can report a scaffold refusal as a skip. Tests of Python internals and
shell wrapper behavior use their original entry points.

Capture a Python reference from synthetic fixtures, even when a candidate
executable is configured.

```sh
python3 tests/capture_cli_goldens.py > "$BUILD_DIR/python-goldens.json"
```

The capture lists stdout, stderr, exit status, and changed files per fixture.
File contents are Base64-encoded. The parity tests rebuild both sides from
the same input, normalize paths and timestamps in stdout JSON, and compare
changed file bytes exactly. The capture also includes successful session
extraction with its time-dependent digest and approval manifest. The
session extraction test checks that the manifest and stdout match the hash
of the digest bytes written by the selected CLI.

## Proposing Changes and Workflow

1. **Open an issue** describing the problem, root cause, and acceptance criteria (or comment on an existing issue).
2. **Branch from `main`** using a conventional prefix (`feat/`, `fix/`, `chore/`, `refactor/`, `docs/`, `test/`).
3. **Write coherent commits** following Conventional Commits (`feat:`, `fix:`, `chore:`, `docs:`, `test:`), imperative mood, with no issue numbers in commit messages.
4. **Open a pull request** referencing the issue (`Closes #N`) with verification commands and outputs.
5. **Address review feedback** with focused commits and updated regression tests.

## Adding or Modifying Skills

- Define YAML frontmatter (`name`, `description`) matching `agent-kit validate check-skills skills/`.
- Reference `contracts/WORKFLOW.md` and `contracts/PLAN-FORMAT.md` instead of restating forge commands, plan-root resolution, or upstream hygiene rules inside individual skills.
- Keep optional third-party tools strictly opt-in with clean fallback behavior on vanilla harnesses.

## Security-Sensitive Changes

Changes touching `scripts/install.py`, `scripts/sync-adapters.py`, `scripts/export-repo-map.py`, `scripts/extract-session-signals.py`, or `hooks/` must include regression tests covering:
- Restrictive file/directory permissions (`0600` / `0700`) under a permissive `umask`.
- Symlink refusal and atomic temp-file cleanup on failure.
- Preservation of unrelated user-owned files and exact permission restoration on rollback.

## Third-Party Attribution

If a contribution adapts external concepts, prompts, or code:
- Verify the upstream license and exact revision before incorporating anything.
- Include verbatim upstream license text under `LICENSES/` when required.
- Update `NOTICE` and the file-level provenance table in `docs/LICENSES-AND-ATTRIBUTION.md` in the same commit.
