# agent-kit

Model-agnostic engineering workflow, shared lifecycle contracts, deterministic validators, and harness adapters for Claude Code, Codex, and OpenCode.

## What this repository owns

- `contracts/` — Shared workflow contracts (`WORKFLOW.md`, `PLAN-FORMAT.md`, `OVERLAY-TEMPLATE.md`, `APORIA-BRIDGE.md`).
- `skills/` — Atomic, role-separated engineering skills covering issue intake, planning, wave execution, review, remediation, fast-lane tasks, documentation, design taste, state auditing, and session evaluation.
- `rules/` — Modular global instruction files (prepared for opt-in sync; never applied automatically).
- `scripts/` — Zero-dependency Python 3 standard-library validators, auditors, exporters, and offline session sanitisers.
- `hooks/` and `adapters/` — Defense-in-depth guardrails and thin harness adapters for Claude Code, Codex, OpenCode, and `cmux`.
- `schemas/` — Declarative JSON schemas paired with typed Python standard-library validators.
- `evals/` — Local fresh-session fixtures, baseline snapshots, rubrics, and failure ledger (`impossible.md`).

## Installation (opt-in, dry-run by default)

Requires Python 3.11+ (zero external dependencies) and POSIX symlinks. The installer manages uniquely delimited rule blocks inside existing harness instruction files (preserving all user-owned instructions outside the block), links skills without duplicate discovery, links shared contracts/scripts under `~/.agents/agent-kit/`, and records ownership in `~/.agents/agent-kit-ownership.json`.

```sh
# Preview proposed rule-block diffs and symlinks (modifies nothing)
./install.sh --dry-run

# Apply to all supported harnesses (claude-code, codex, opencode) with SHA-256 backup
./install.sh --apply

# Target a single harness
./install.sh --apply --only codex

# Validate managed blocks, skill symlinks, and shared contract resolvability
./install.sh --doctor

# Remove only agent-kit managed blocks and owned symlinks
./install.sh --uninstall

# Restore exact prior state from a timestamped backup under ~/.agents/backups/
./install.sh --rollback <timestamp>
```

| Harness | Managed Rule Block | Managed Skills Root |
| :--- | :--- | :--- |
| `claude-code` | `~/.claude/CLAUDE.md` | `~/.claude/skills/<skill>` |
| `codex` | `~/.codex/AGENTS.md` | `~/.agents/skills/<skill>` |
| `opencode` | `~/.config/opencode/AGENTS.md` | `~/.config/opencode/skills/<skill>` |
| Shared assets | — | `~/.agents/agent-kit/{contracts,scripts,rules,schemas}` |

- Guardrail hooks are strictly opt-in (`--with-hooks` reports snippet paths without silently modifying harness hook/MCP/plugin configs).
- Antigravity native discovery support is tracked as a follow-up.

## Quick start

Run the exact verification gate enforced by `.github/workflows/ci.yml` (Python 3.11+, zero external dependencies, no credentials or live LLM calls):

```sh
python3 -m unittest discover -s tests -v
python3 scripts/validate-workflow.py check-skills skills/
python3 evals/runner.py --all --verify-fixtures
```

Inspect local harness configuration read-only without modifying any files:

```sh
python3 scripts/audit-harness.py
```

## Plan directory resolution

Lifecycle skills resolve `<plan-root>` in this order:

1. `AGENT_KIT_PLAN_DIR` environment variable when set.
2. Legacy OpenCode plan directory (`$HOME/.opencode/plan/`) when present (backward-compatible default).
3. `$HOME/.agents/plans/` when initializing fresh on a new machine.

New forge plans and fast-lane notes are namespaced by canonical repository identity (`<plan-root>/<host>/<owner>/<repo>/PR-<N>/` and `<plan-root>/<host>/<owner>/<repo>/FASTLANE/`), resolved via `python3 scripts/validate-workflow.py resolve-plan`. Legacy flat plans (`PR-<repo>-<N>/`) are discovered read-only when `Repo:` and `Issue:` match, and legacy Linear keys retain `PR-<KEY>/`.

## Documentation and licensing

- [Upstream licenses and attribution](docs/LICENSES-AND-ATTRIBUTION.md)
- [Defense-in-depth security model](docs/SECURITY-MODEL.md)
- [Evaluation harness](evals/README.md)
