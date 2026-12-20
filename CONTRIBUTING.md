# Contributing to `engentic`

Thank you for your interest in contributing to `engentic`. Contributions are proportionate to an early-stage open-source developer tool: keep changes small, verifiable, and aligned with the repository's zero-dependency architecture.

## Development Environment

- **Go:** 1.26+ (CI runs Go `1.27.4` on `ubuntu-latest` and `macos-latest`).
- **Python:** 3.11+ (standard library only; used by `tests/`, `evals/`, `scripts/`; CI tests Python 3.12).
- **Node.js:** Required for the repository-map tests in the complete verification gate. Normal engentic operation does not require Node.js (and `evals/runner.py --all --verify-fixtures` / unit suite run with zero external Python packages).
- **OS:** POSIX environment supporting symlinks (macOS or Linux). Windows contributors can build and run the Go tests, but the full local verification gate below (`install.sh` lifecycle, `scripts/verify-release-binary.sh`) is POSIX-only; the Windows CI job is the Windows verification path.
- **Tools:** `git` (required), `gh` CLI (optional, for GitHub issue/PR workflows).

## Repository Structure and Architectural Boundaries

- `cmd/engentic/` and `internal/` — Go CLI entry point, embedded runtime assets, installer/ownership/rollback engine, workflow validators, offline session sanitizer, repo-map exporter, project initializer, and guard/review dispatchers.
- `contracts/` — Canonical workflow contracts (`WORKFLOW.md`, `PLAN-FORMAT.md`, `OVERLAY-TEMPLATE.md`, `APORIA-BRIDGE.md`).
- `skills/` — Role-separated skills that reference `contracts/` instead of duplicating lifecycle rules.
- `rules/` — Modular global instruction blocks (`core.md`, `style.md`, `tools.md`).
- `scripts/` — Verification, test scheduling and release helpers.
- `hooks/` and `adapters/` — Opt-in guardrails and thin harness adapters (`claude-code`, `codex`, `opencode`, `pi`, `antigravity`, `copilot`, `cursor`, `cmux`).
- `schemas/` and `evals/` — Declarative JSON schemas, deterministic fixtures (`F1`–`F14`), and evaluation runner.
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
sh scripts/verify.sh
```

The [gate](scripts/verify.sh) builds the stripped CLI, then runs three groups concurrently. It waits for all three and fails if any fails.

- Go vet and race tests use the native Go build and test caches. To force a fresh test run, use `go test -race -count=1 ./...`.
- Go tests exercise package functions and command dispatch directly. Two Python workers share one CLI binary and take whole modules from a queue. The larger evaluation suites start first.
- Skill validation, deterministic fixtures, release verification and installer checks run in sequence. The wrapper builds its own binary for the dry run and reuses the gate binary for the remaining isolated lifecycle.

Linux and macOS CI use `sh scripts/verify.sh --ci` with a plain build, a SQLite probe and fresh race tests. Ubuntu cross-builds all six targets. A newer run cancels older runs for the same PR only. See [CI scope](docs/SECURITY-MODEL.md#ci-scope) for prose-only changes.

After changing `contracts/vale.ini` or `contracts/vale/`, run `python3 scripts/test-vale.py -v` with [Vale v3.32.0](contracts/PROSE-LINT.md#install-vale). Run `python3 scripts/test-projectmem-persistence.py -v` with ProjectMem `0.3.7` to reproduce the [persistence checks](docs/PROJECTMEM-PERSISTENCE.md). Both optional checks skip without their pinned binaries.

### Local iteration

Use `python3 scripts/run-tests.py --workers 1` for serial diagnosis. Python 3.12+ supports `python3 -m unittest discover -s tests --durations 20` for profiling.

Use `python3 scripts/run-tests.py --cache` between edits to reuse passing, unskipped baseline, telemetry and release-workflow checks. The marker under `tests/__pycache__/` depends on the interpreter, runner, selected test sources, evaluation modules, baseline files, telemetry script and release workflow. The runner reports cache hits separately. CLI, Git, sandbox and other integration tests still execute. Neither mandatory gate uses this flag.

The Windows CI job runs the full eligible Go suites for workflow, audit, the
CLI, and the installer package, along with the other explicitly listed
packages.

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
      -o "$GO_BUILD_DIR/engentic-$target_os-$target_arch$ext" ./cmd/engentic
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
`cmd/engentic/testdata/python_session_manifest/`. Subprocess Python tests in
`tests/test_cli_parity.py` verify stdout, stderr, exit status, and changed file
bytes against the compiled Go binary.

## Proposing Changes and Workflow

1. **Open an issue** describing the problem, root cause, and acceptance criteria (or comment on an existing issue).
2. **Branch from `main`** using a conventional prefix (`feat/`, `fix/`, `chore/`, `refactor/`, `docs/`, `test/`).
3. **Write coherent commits** following Conventional Commits (`feat:`, `fix:`, `chore:`, `docs:`, `test:`), imperative mood, with no issue numbers in commit messages.
4. **Open a pull request** referencing the issue (`Closes #N`) with verification commands and outputs.
5. **Address review feedback** with focused commits and updated regression tests.

## Adding or Modifying Skills

- Define YAML frontmatter (`name`, `description`) matching `engentic validate check-skills skills/`.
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
