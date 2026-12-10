# agent-kit

[![CI](https://github.com/curedbylethe/agent-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/curedbylethe/agent-kit/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

A model-agnostic engineering harness for AI coding agents.

AI coding agents can generate complex code quickly, but raw code generation is not a reliable engineering process. Without explicit stage boundaries, agents skip verification, silently alter unrelated files, loop on failing fixes, or leak local session data into hosted prompts.

`agent-kit` separates issue definition, planning, implementation, independent review, and remediation into governed, reproducible stages—backed by a standalone Go binary, reversible harness configuration management, and privacy-conscious evaluation.

## Engineering Lifecycle

```mermaid
flowchart LR
    I["1. Issue Intake<br/>/file-issue"] --> P["2. Planning<br/>/plan-from-issue"]
    F["Read-only research<br/>/research-feature"] -.-> P
    P --> V1["Deterministic Check<br/>agent-kit validate check-plan"]
    V1 --> IM["3. Implementation<br/>/implement-from-plan"]
    IM --> R["4. Independent Review<br/>/review-plan"]
    R --> A["5. Remediation<br/>/address-review"]
    A --> R
    R --> H["6. Human-Approved Merge<br/>(never automated)"]
```

For small, single-PR changes, `/quick-task` runs a bounded fast lane and escalates to `/plan-from-issue` if scope grows. The fast lane is for work whose files can all be named before editing; security-sensitive, public-contract, migration and irreversible changes stop and ask first.

Run `/review-plan` and `/address-review` on fast-lane changes using the scope note as the review target. Both skills use a per-head report beside the note.

`/engineer` runs the whole lifecycle from one request. It routes a bounded task to the fast lane, exits without code when an existing solution already meets the goal, and otherwise keeps research, planning, implementation, and optional isolated review in one pass.

Plan resolution uses the Git root commit, including in repositories without a forge remote and clones with local origins. Existing remote-keyed plans remain discoverable read-only.

## Architectural Layers

`agent-kit` keeps four distinct layers separate so prompt instructions are never confused with hard enforcement:

| Layer | Repository Location | Role | Enforcement Model |
| :--- | :--- | :--- | :--- |
| **Agent instructions** | `contracts/`, `skills/`, `rules/` | Shared lifecycle contracts (`WORKFLOW.md`, `PLAN-FORMAT.md`) and role-separated skills. | Soft guidance read by the model; contracts live in one place rather than duplicated per skill. |
| **Deterministic CLI & validators** | `cmd/agent-kit/`, `internal/`, `schemas/` | Standalone Go binary (`validate`, `init`, `audit`, `repo-map`, `session`, `hook`, `review dispatch`) plus contributor Python stdlib tools (`scripts/verify-citations.py`, `evals/`). | Hard, reproducible local checks run by humans, agents, and CI with zero external runtime dependencies. |
| **Harness adapters & installer** | `cmd/agent-kit/`, `internal/install/`, `adapters/`, `install.sh` | Dry-run-by-default installer managing delimited rule blocks, skill symlinks through `~/.agents/agent-kit/current`, ownership tracking, private SHA-256 backups, and reverse-chronological rollback. | Reversible local file management; never silently edits MCP, plugin, or hook settings. |
| **Defense-in-depth guardrails vs. security boundaries** | `hooks/`, `adapters/*/`, `docs/SECURITY-MODEL.md` | Optional `PreToolUse` / plugin hooks interrupting accidental irreversible commands. | **Ergonomic speedbump only.** Real enforcement lives in native harness deny rules, OS sandboxes, and GitHub branch protection. |

## Real-World Example (from `agent-kit` History)

During hardening prior to `v0.1.0`, **PR #14** (`fix: harden config ownership, privacy gates, plan validation, evals, installer, and CI`) exercised this lifecycle end to end on `agent-kit` itself:

1. **Scoped hardening commits (historical, rewritten `main`):**
   - Delimited rule-block ownership and backup tracking ([`de096f8`](https://github.com/curedbylethe/agent-kit/commit/de096f8))
   - Separate SHA-256-bound approval manifest and structural-stats default for session digests ([`e35487b`](https://github.com/curedbylethe/agent-kit/commit/e35487b))
   - Canonical repository-identity plan namespacing and graph-drift rejection ([`020156d`](https://github.com/curedbylethe/agent-kit/commit/020156d), [`2f1c56f`](https://github.com/curedbylethe/agent-kit/commit/2f1c56f))
   - Reversible daily-driver installer, `doctor`, and GitHub Actions verification gate ([`b31cf6d`](https://github.com/curedbylethe/agent-kit/commit/b31cf6d), [`bb33182`](https://github.com/curedbylethe/agent-kit/commit/bb33182))
2. **Independent review and remediation commits (historical, rewritten `main`):**
   - Review findings uncovered partial-uninstall ownership edge cases, detached worktree review resolution, and out-of-order rollback risks, which were fixed in follow-up commits ([`3918a95`](https://github.com/curedbylethe/agent-kit/commit/3918a95), [`7877d4b`](https://github.com/curedbylethe/agent-kit/commit/7877d4b), [`bace521`](https://github.com/curedbylethe/agent-kit/commit/bace521), [`bf8640f`](https://github.com/curedbylethe/agent-kit/commit/bf8640f)) before human merge.

Fast loop for local iteration (see [`CONTRIBUTING.md`](CONTRIBUTING.md#verification-gate) for the complete release gate, Go checks, and isolated-HOME smoke test):

```sh
set -e
go test -race ./...
python3 -m unittest discover -s tests -v
agent-kit validate check-skills skills/
python3 evals/runner.py --all --verify-fixtures
```

The standalone `agent-kit` Go binary embeds the repository version and runtime assets.
It runs `install`, `uninstall`, `rollback`, `doctor`, `init`, `validate`, `audit`, `audit env`, `repo-map`, `hook one-way-door`, `session`, and `review dispatch` directly with no Python runtime dependency. `agent-kit install --apply` materializes embedded assets into an immutable store under `~/.agents/agent-kit/releases/<version>-<digest12>/` selected by a `current` symlink, migrates v0.3.x Python installations to manifest version 2 (removing owned `scripts` and verified owned `$HOME/.local/bin/agent-kit` launcher links with rollback), and removes the store on `uninstall`. `agent-kit doctor` reports stale materialized releases, stale or hand-edited managed rule blocks, stale skill sets, `PATH` shadowing, and hook commands pointing outside `$HOME/.agents/agent-kit/hooks/`.

Plan validation can also resolve the repository paths a plan's stage files cite:
`agent-kit validate check-plan <plan-dir> --repo-root .` is
opt-in and exits non-zero on an unresolved path. See the
[Plan Format](contracts/PLAN-FORMAT.md#repository-path-check).

Saved research reports can be checked against local checkouts:

```sh
agent-kit validate verify-citations <report.md> --checkout owner/repo=/path/to/checkout
```

`agent-kit validate verify-citations` checks each `owner/repo@<sha>:<path>#L<a>-L<b>` citation with `git show`, exits non-zero on a missing file or an out-of-range line, and never fetches, builds, or runs the checkout's code (`scripts/verify-citations.py` stays as a standalone contributor helper). A repository with no supplied checkout or an unavailable revision is reported as unchecked.

## Harness Compatibility Matrix

| Harness / Integration | Implementation Status | Automated Verification (CI & Unit Tests) | Live Runtime Verification | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Claude Code** | Implemented (`~/.claude/CLAUDE.md`, `~/.claude/skills/`, `PreToolUse` hook snippet) | Verified (installer, rollback, static audit, hook tests) | Installer/doctor and direct `one-way-door-guard.sh` ask contract verified on `v0.4.0`; live isolated-HOME turn blocked by host OAuth scoping | Guardrail hooks are opt-in via `--with-hooks`. |
| **Codex** | Implemented (`~/.codex/AGENTS.md`, `~/.agents/skills/`, `PreToolUse` `--decision deny` snippet) | Verified (installer, rollback, static audit, hook tests) | `v0.4.0` isolated-HOME `current` symlink skill discovery and `AGENTS.md` loading verified; fresh non-interactive `PreToolUse` firing unverified (see [v0.4.0 verification](docs/RELEASE-VERIFICATION.md#v040-release)) | Codex `PreToolUse` requires `--decision deny` (`docs/SECURITY-MODEL.md`). |
| **OpenCode** | Implemented (`~/.config/opencode/AGENTS.md`, `~/.config/opencode/skills/`, TypeScript guard plugin) | Verified (installer, rollback, JSONC audit tests) | `v0.4.0` isolated-HOME (`--standalone`) `current` symlink skill discovery and `one-way-door-guard.ts` block verified | Does not load Claude/Codex `hooks.json`; uses TS plugin hook. |
| **`cmux` orchestration** | Implemented (opt-in detached worktree review dispatch via `agent-kit review dispatch`) | Verified (mocked `cmux` CLI + real temp git worktree tests) | No live `cmux` session run | Requires `cmux` CLI when invoked; not required for core workflows. |
| **Antigravity** | **Planned (not yet implemented)** | Not applicable | Not applicable | Native Antigravity discovery is deferred. |

## Prerequisites

- **End users (Homebrew / GitHub Releases):** `git` and a POSIX filesystem supporting symlinks (macOS or Linux). No Python or Go toolchain required.
- **Building from a source checkout (`./install.sh`):** Go **1.26+** and `git`.
- **Contributors running tests, evals, or helper scripts:** Python **3.11+** (zero external dependencies; standard library only) and Node.js (for `repo-map` tests).
- **Recommended for forge workflows:** `gh` (GitHub CLI) or `tea` (Gitea CLI), authenticated for the target repository.

### Optional Integrations

Claude Code, Codex, and OpenCode work with the core install alone. To add RTK, ProjectMem, Context-Mode, and CodeGraph, preview `agent-kit install --with-tools`. Applying that plan delegates tool installation and wiring to a separately installed Tokless. [Optional toolchain](docs/CLI.md#optional-toolchain)

| Tool / Integration | Purpose | Required? | Detection | Fallback When Unavailable |
| :--- | :--- | :--- | :--- | :--- |
| **CodeGraph** (`codegraph_explore`, `codegraph`) | Call-graph queries and [offline repository maps](docs/GETTING-STARTED.md#export-a-repository-map) (`agent-kit repo-map` in the Go CLI). | No | Map export checks `.codegraph/codegraph.db`, `codegraph`, and `sqlite3` on `PATH`. | Standard file search and read tools. Map export reports missing prerequisites. |
| **Context Mode** (`ctx_*`) | Sandbox execution and indexing for large logs or multi-source analysis. | No | MCP tool presence in harness. | Standard host read/search commands. |
| **Project Memory** (`projectmem`) | Cross-session issue, attempt, fix, and decision log. | No | MCP tool presence in harness. | Plan directory artifacts (`DECISIONS.md`, `HANDOFF.md`) and git history. |
| **Ponytail** (`ponytail-review`) | On-demand simplicity/bloat review discipline. | No | Skill/plugin presence in harness. | Built-in `review-plan` and `rules/core.md` simplicity principles. |
| **RTK** (`rtk`) | Reduces shell command output. | No | Static hook or plugin check after `--with-tools`. | Ordinary shell output. |
| **Tokless** (`tokless`) | Provider for `install --with-tools` and optional CodeGraph indexing helper (`tokless index`). | No | CLI presence on `PATH`. | Skip indexing or run `codegraph init` manually. |
| **Watch Out Kitty** (`wok`) | Read-only host process and stale dev-service telemetry (`agent-kit audit env`). | No | `wok` CLI lookup on `PATH`. | `agent-kit audit env` reports `wok` unavailable and still runs git worktree and lock checks. |
| **Aporia** (`curedbylethe/Aporia`) | Opt-in upstream design system pinned by commit SHA (`contracts/APORIA-BRIDGE.md`). | No | Explicit `Design: Aporia` in `.agents/workflow.md`. | Neutral styling and standard project design rules; Aporia is never applied unless opted in. |

## Installation (Opt-In, Dry-Run by Default)

Install the standalone Go binary via Homebrew (recommended), or download a prebuilt archive with checksums and attestations from GitHub Releases (see [Install from a prebuilt release](docs/GETTING-STARTED.md#install-from-a-prebuilt-release)):

```sh
brew install curedbylethe/tap/agent-kit
agent-kit install --apply
agent-kit doctor
```

From a source checkout (requires Go 1.26+), `./install.sh` builds and invokes a temporary `agent-kit` binary directly.

The installer manages uniquely delimited rule blocks (`<!-- agent-kit:managed-rules:start/end -->`) inside harness instruction files. Apply keeps existing user text and line endings, including CRLF. Uninstall keeps blank lines on both sides of a middle block. If the block ends the file, uninstall leaves one final line break after preceding user text. When only whitespace remains, uninstall deletes files created by agent-kit and preserves the whitespace in pre-existing files. Rollback restores the backed-up bytes.

The installer materializes embedded skills and shared assets under `~/.agents/agent-kit/releases/<version>-<digest12>/` selected by a `current` symlink, records ownership in `~/.agents/agent-kit-ownership.json`, and stores owner-only (`0700`/`0600`) SHA-256 backups under `~/.agents/backups/`.
If the manifest uses a newer schema version than the binary supports, the installer refuses to proceed. Use a newer release that supports the manifest version shown in the error.
For an in-place upgrade from `v0.3.x`, see the [changelog upgrade instructions](CHANGELOG.md#upgrading-from-v03x).

```sh
# 1. Preview proposed diffs and symlinks without modifying disk
agent-kit install --dry-run

# 2. Apply to all supported harnesses (claude-code, codex, opencode)
agent-kit install --apply

# Or target a single harness
agent-kit install --apply --only codex

# Preview and explicitly migrate colliding skill installations
agent-kit install --migrate --dry-run
# Set REVIEW_TOKEN to the review_token value printed by the preview
agent-kit install --migrate --apply --review-token "$REVIEW_TOKEN"

# 3. Validate managed blocks, symlinks, and shared contract resolution
agent-kit doctor

# 4. Remove only agent-kit managed blocks and owned symlinks
agent-kit uninstall

# 5. Restore exact prior files, permissions, and symlinks from a backup timestamp
agent-kit rollback <timestamp>
```

An ordinary apply refuses non-owned targets that collide with managed paths.
Migration replaces colliding agent-kit skill names in the selected harnesses and
also claims already-correct non-owned skill links into the ownership manifest.
The preview reports each collision's type, proposed action, and
whether its contents or link destination appear equivalent. Equivalence does
not authorize replacement. Copy the preview's `review_token` into `REVIEW_TOKEN`
before applying. The installer refuses a missing or stale token; run the preview
again if the selected harnesses or collision state changes. Migration refuses other collisions and regular
files at skill paths. Move those paths manually, then run ordinary apply.

Migration stores private backups before replacement. Apply reports the number of
migrated skills in `migrated_skills`. Use the returned timestamp with `--rollback`
to restore the originals and prior ownership. If apply reports
`retained_migration_directories`, inspect those paths before removing them; they
contain staged originals that could not be cleaned up safely. After an interrupted
migration, use the backup timestamp with `--rollback` to recover.

Inspect local harness and environment state with the read-only audits (`agent-kit audit` and `agent-kit audit env`; see [CLI audit reference](docs/CLI.md#read-only-audits-audit)):

```sh
agent-kit audit
agent-kit audit env
```

### CLI

`agent-kit` is a standalone compiled Go binary. See [agent-kit CLI](docs/CLI.md) for
the full command map, exit codes, and PATH setup.

```sh
agent-kit --help
agent-kit --version
agent-kit install --dry-run
agent-kit uninstall --home "$HOME"
agent-kit rollback <timestamp>
agent-kit doctor
agent-kit audit --json
agent-kit audit env --json
agent-kit validate check-skills skills/
agent-kit init --root .
```

See [Getting started](docs/GETTING-STARTED.md#initialize-a-repository-with-the-cli)
to save, review, and apply an initialization proposal.

The binary embeds `VERSION` at build time; `agent-kit --version` prints that version string.
From a source checkout without a global install, either build and install onto `PATH` (`go install ./cmd/agent-kit`) or invoke `./install.sh` (installer commands only).

## Documentation

- [Getting started](docs/GETTING-STARTED.md) — installation, project initialization, and a first verified task.
- [agent-kit CLI](docs/CLI.md) — command map, exit codes, bootstrap, PATH setup, and moved-checkout recovery.
- [Security Policy](SECURITY.md) — supported versions, vulnerability reporting, and filesystem/privacy guarantees.
- [Defense-in-Depth Security Model](docs/SECURITY-MODEL.md) — guardrail bypass scenarios, harness permission precedence, and session privacy boundary.
- [Workflow Contract](contracts/WORKFLOW.md) & [Plan Format](contracts/PLAN-FORMAT.md) — canonical lifecycle rules and plan directory specification.
- [Source Research](contracts/SOURCE-RESEARCH.md) — evidence, authorization, and applicability for external feature research.
- [Evaluation Harness](evals/README.md) — deterministic fixtures, baselines, and matched-control protocol.
- [Release Verification](docs/RELEASE-VERIFICATION.md) — gate results, onboarding measurements, v0.3.0 evaluation evidence, v0.3.1 release evidence, and verification limits.
- [Contributing Guide](CONTRIBUTING.md) — development setup, verification gate, and contribution rules.
- [Licensing and Third-Party Provenance](docs/LICENSES-AND-ATTRIBUTION.md) — Apache 2.0 root license, `NOTICE`, and upstream MIT / CC BY 4.0 attributions.
