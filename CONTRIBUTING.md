# Contributing to `agent-kit`

Thank you for your interest in contributing to `agent-kit`. Contributions are proportionate to an early-stage open-source developer tool: keep changes small, verifiable, and aligned with the repository's zero-dependency architecture.

## Development Environment

- **Go:** 1.26+ (CI runs Go `1.27.4` on `ubuntu-latest` and `macos-latest`).
- **Python:** 3.11+ (standard library only; used by `tests/`, `evals/`, `scripts/verify-citations.py`, and `scripts/measure-harness-runtime.py`; CI tests Python 3.12).
- **Node.js:** Required for the repository-map tests in the complete verification gate. Normal agent-kit operation does not require Node.js (and `evals/runner.py --all --verify-fixtures` / unit suite run with zero external Python packages).
- **OS:** POSIX environment supporting symlinks (macOS or Linux). Windows contributors can build and run the Go tests, but the full local verification gate below (`install.sh` lifecycle, `scripts/verify-release-binary.sh`) is POSIX-only; the Windows CI job is the Windows verification path.
- **Tools:** `git` (required), `gh` CLI (optional, for GitHub issue/PR workflows).

## Repository Structure and Architectural Boundaries

- `cmd/agent-kit/` and `internal/` — Go CLI entry point, embedded runtime assets, installer/ownership/rollback engine, workflow validators, offline session sanitizer, repo-map exporter, project initializer, and guard/review dispatchers.
- `contracts/` — Canonical workflow contracts (`WORKFLOW.md`, `PLAN-FORMAT.md`, `OVERLAY-TEMPLATE.md`, `APORIA-BRIDGE.md`).
- `skills/` — Role-separated skills that reference `contracts/` instead of duplicating lifecycle rules.
- `rules/` — Modular global instruction blocks (`core.md`, `style.md`, `tools.md`).
- `scripts/` — Zero-dependency contributor/release helpers (`verify-citations.py`, `measure-harness-runtime.py`, `verify-release-binary.sh`).
- `hooks/` and `adapters/` — Opt-in guardrails and thin harness adapters (`claude-code`, `codex`, `opencode`, `cmux`).
- `schemas/` and `evals/` — Declarative JSON schemas, deterministic fixtures (`F1`–`F11`), and evaluation runner.
- `tests/` — Standard-library `unittest` suite exercising CLI subcommands, wrappers, and eval mechanics.

### Non-Negotiable Invariants

1. **Zero external Python dependencies:** Scripts under `scripts/` and `evals/` must import Python 3.11+ standard library modules only.
2. **Never mutate live global configs by default:** Config-touching commands must default to read-only / `--dry-run`, require explicit `--apply`, and support reversible `--rollback`.
3. **Never mutate upstream repositories:** Do not modify external upstream checkouts (such as `Aporia` or `watch-out-kitty`).
4. **Privacy before hosted models:** Never commit real credentials, local absolute home paths, or raw session histories.
5. **Docs stay aligned with code:** Update `README.md`, `docs/`, and tests in the same commit when behavior or contracts change.

## Verification Gate

This section is the canonical verification gate. Run all of it before committing or opening a pull request:

```sh
set -e
go vet ./...
go test -race ./...

TMP_BIN="$(mktemp -d)"
TMP_HOME="$(mktemp -d)"
trap 'rm -rf "$TMP_BIN" "$TMP_HOME"' EXIT

go build -ldflags="-s -w" -trimpath \
  -o "$TMP_BIN/agent-kit" ./cmd/agent-kit
AGENT_KIT_BIN="$TMP_BIN/agent-kit" python3 -m unittest discover -s tests -v
"$TMP_BIN/agent-kit" validate check-skills skills/
python3 evals/runner.py --all --verify-fixtures
sh scripts/verify-release-binary.sh "$TMP_BIN/agent-kit" "$(cat VERSION)"

./install.sh --dry-run --home "$TMP_HOME"
./install.sh --apply --home "$TMP_HOME"
./install.sh --doctor --home "$TMP_HOME"
./install.sh --uninstall --home "$TMP_HOME"
```

The Python `unittest` suite automatically builds a temporary `./cmd/agent-kit` binary if `AGENT_KIT_BIN` is unset. The installer and release-binary smoke tests run the full lifecycle in an isolated temporary `HOME` and never touch your real configuration. CI runs the same steps on Linux and macOS (`.github/workflows/ci.yml`).

The Windows CI job runs the full eligible Go suites for workflow, audit, and
the CLI, along with the other explicitly listed packages. Installer package
tests use the Windows-specific selection.

For release cross-builds, build `darwin/amd64`, `darwin/arm64`, `linux/amd64`, `linux/arm64`, `windows/amd64`, and `windows/arm64` with `CGO_ENABLED=0`:

```sh
GO_BUILD_DIR="$(mktemp -d)"
trap 'rm -rf "$GO_BUILD_DIR"' EXIT
for target_os in darwin linux windows; do
  for target_arch in amd64 arm64; do
    ext=""
    if [ "$target_os" = windows ]; then ext=".exe"; fi
    CGO_ENABLED=0 GOOS="$target_os" GOARCH="$target_arch" go build -trimpath \
      -ldflags="-s -w" \
      -o "$GO_BUILD_DIR/agent-kit-$target_os-$target_arch$ext" ./cmd/agent-kit
  done
done
```

### Go filesystem primitives

`internal/fsx` provides atomic writes, private single-entry backups and restore,
and exclusive renames on macOS, Linux, and Windows. Leaf reparse points (symlinks and junctions) are refused on Windows, and requested modes map to the read-only bit only. The caller supplies existing, trusted
parent directories. Leaf symlinks are refused and may appear in parent paths.
Existing file replacement uses an atomic rename after a final type check.
The OS cannot make that rename conditional on the checked type.

### Static golden baselines

The Go CLI and session sanitizer are verified against static golden baselines
captured under `tests/testdata/python_cli_goldens.json`,
`internal/session/testdata/python_redact_goldens.json`, and
`cmd/agent-kit/testdata/python_session_manifest/`. Subprocess Python tests in
`tests/test_cli_parity.py` verify stdout, stderr, exit status, and changed file
bytes against the compiled Go binary.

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

Changes touching `internal/install/`, `internal/fsx/`, `internal/repomap/`, `internal/session/`, `internal/guard/`, `internal/projectinit/`, or `hooks/` must include regression tests covering:
- Restrictive file/directory permissions (`0600` / `0700`) under a permissive `umask`.
- Symlink refusal and atomic temp-file cleanup on failure.
- Preservation of unrelated user-owned files and exact permission restoration on rollback.

## Third-Party Attribution

If a contribution adapts external concepts, prompts, or code:
- Verify the upstream license and exact revision before incorporating anything.
- Include verbatim upstream license text under `LICENSES/` when required.
- Update `NOTICE` and the file-level provenance table in `docs/LICENSES-AND-ATTRIBUTION.md` in the same commit.
