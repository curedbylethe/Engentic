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

## Quick start

Verify the repository with Python 3.11+ (no external packages required):

```sh
python3 -m unittest discover -s tests -v
```

Validate workflow hygiene and static harness configs without modifying any files:

```sh
python3 scripts/validate-workflow.py check-skills skills/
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
