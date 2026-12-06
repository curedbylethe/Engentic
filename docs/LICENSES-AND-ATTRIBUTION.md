# Licensing and Third-Party Provenance

Original contributions to `agent-kit` are licensed under the **Apache License 2.0** (see [`LICENSE`](../LICENSE) and [`NOTICE`](../NOTICE)).

Third-party material incorporated or adapted in this repository **retains its original upstream license**; the root Apache 2.0 license does not relicense third-party content. Full upstream license texts are stored verbatim in [`LICENSES/`](../LICENSES/).

## File-Level Provenance Inventory

| Repository Paths | Upstream Source & Verified Revision | Applicable License | Modifications Made by `agent-kit` |
| :--- | :--- | :--- | :--- |
| `hooks/one-way-door-guard.sh`, `adapters/opencode/one-way-door-guard.ts`, `adapters/claude-code/hook-snippet.json`, `adapters/codex/hook-snippet.json` | Copybook (`Heyvhuang/copybook-skills`, verified at `25ffb4b74269976595672f086fd5eee63656369b`) — [one-way-door tip](https://copybook.page/t/walk-through-two-way-doors-stop-at-one-way-doors) | [MIT License](../LICENSES/MIT-Copybook.txt) (scripts/hooks) & [CC BY 4.0](../LICENSES/CC-BY-4.0.txt) (rule text) | Adapted into cross-harness defense-in-depth guardrails with documented bypass scenarios and harness-specific permission precedence (`docs/SECURITY-MODEL.md`). |
| `contracts/WORKFLOW.md`, `contracts/PLAN-FORMAT.md`, `skills/review-plan/SKILL.md`, `skills/address-review/SKILL.md`, `skills/implement-from-plan/SKILL.md`, `contracts/SOURCE-RESEARCH.md` | Copybook (`Heyvhuang/copybook-skills`, verified at `25ffb4b74269976595672f086fd5eee63656369b`) — tips listed below | [CC BY 4.0](../LICENSES/CC-BY-4.0.txt) | Integrated passing-check blind spots, bounded reassessment checkpoints (replacing unconditional 2-attempt termination), delta-plus-regression reviews, conditional `DECISIONS.md` and `HANDOFF.md` artifacts, code-over-stale-docs scoping, and OSS source-only research. |
| `skills/state-audit/SKILL.md` | Copybook — [state-machine check](https://copybook.page/t/state-machine-check-for-wrong-transitions) | [CC BY 4.0](../LICENSES/CC-BY-4.0.txt) | Adapted into a read-only forensic skill that files issues via `/file-issue` rather than running an autonomous fix loop. |
| `scripts/export-repo-map.py` | Copybook — [clickable repo map](https://copybook.page/t/have-codex-build-a-clickable-map-of-your-repo) | [CC BY 4.0](../LICENSES/CC-BY-4.0.txt) (concept) / Apache 2.0 (original Python implementation) | Re-architected from scratch in Python stdlib as an on-demand untracked HTML exporter reading `.codegraph/codegraph.db` with private temporary-file safety. |
| `scripts/extract-session-signals.py`, `skills/skill-eval/SKILL.md`, `evals/` | Copybook — [backtest](https://copybook.page/t/backtest-a-skill-against-your-past-sessions), [mod ideas](https://copybook.page/t/mod-ideas-from-your-last-20-sessions), [IMPOSSIBLE.md](https://copybook.page/t/keep-an-impossible-md-of-failed-agent-tasks) | [CC BY 4.0](../LICENSES/CC-BY-4.0.txt) (concepts) / Apache 2.0 (original Python implementation) | Hardened with mandatory offline deterministic extraction, structural-stats default, SHA-256-bound approval manifest, and deterministic fixture verification. |
| `scripts/audit-harness.py`, `scripts/measure-harness-runtime.py` | Copybook — [five cache rules](https://copybook.page/t/check-your-agent-setup-against-openais-five-cache-rules) | [CC BY 4.0](../LICENSES/CC-BY-4.0.txt) (concept) / Apache 2.0 (original Python implementation) | Split into JSONC-safe static config auditing and separate per-harness runtime telemetry measurement. |
| `adapters/cmux/dispatch-review.py`, `adapters/cmux/README.md` | Copybook — [coordinator skill](https://copybook.page/t/coordinator-skill-for-claude-code-and-codex) | [CC BY 4.0](../LICENSES/CC-BY-4.0.txt) (concept) / Apache 2.0 (original Python implementation) | Bounded to opt-in detached worktree and `cmux` review dispatch; full-access auto-merge orchestration excluded. |
| `skills/design-taste/SKILL.md` | `emilkowalski/skills` (`learn-taste`, verified at `f2a50de0df80919bea4a498af1c7d2b38bce5ebf`) and Copybook ([learn-taste](https://copybook.page/t/turn-design-corrections-into-rules-with-learn-taste)) | [MIT License](../LICENSES/MIT-Emil-Kowalski.txt) & [CC BY 4.0](../LICENSES/CC-BY-4.0.txt) | Adapted into a manual-first companion separating project-local exceptions from approval-gated upstream Aporia proposals. |
| All other original files (`scripts/install.py`, `scripts/sync-adapters.py`, `scripts/validate-workflow.py`, `scripts/audit-agent-env.py`, `rules/`, `schemas/`, `tests/`, docs) | Original `agent-kit` work | [Apache License 2.0](../LICENSE) | N/A |

## Upstream Details

### Copybook (`@Voxyz_ai` / `Heyvhuang/copybook-skills`)

- **Source:** https://copybook.page/tips and https://github.com/Heyvhuang/copybook-skills
- **Verified upstream commit:** `25ffb4b74269976595672f086fd5eee63656369b`
- **Copyright:** Copyright (c) 2026 Vox (`@Voxyz_ai`)
- **Licenses:**
  - Skill text and instructions: [CC BY 4.0](../LICENSES/CC-BY-4.0.txt) (`LICENSE-CONTENT` upstream).
  - Manifests, configuration, and scripts/hooks: [MIT License](../LICENSES/MIT-Copybook.txt) (`LICENSE` upstream).

### `emilkowalski/skills` (`learn-taste`)

- **Source:** https://github.com/emilkowalski/skills
- **Verified upstream commit:** `f2a50de0df80919bea4a498af1c7d2b38bce5ebf`
- **Copyright:** Copyright (c) 2026 Emil Kowalski
- **License:** [MIT License](../LICENSES/MIT-Emil-Kowalski.txt) (`LICENSE` upstream).

## External References & Optional CLI Integrations (Not Vendored)

The following projects are referenced externally or invoked read-only via CLI when installed by the user. None of their source code is vendored in `agent-kit`, so no redistribution obligations are introduced by referencing them:

### Tokless toolchain (installed by `--with-tools`)

`install --with-tools` asks a separately installed Tokless to download and wire the tools below. agent-kit vendors none of them and stays under Apache-2.0. Each tool keeps its own terms, and some are not open source. Review them before you install. This list was checked against the cited revisions and is not legal advice.

| Project | Revision checked | License |
| :-- | :-- | :-- |
| [Tokless](https://github.com/HoangP8/tokless) | v1.0.18 | MIT |
| [RTK](https://github.com/rtk-ai/rtk) | v1.3.0 | Full edition: Apache-2.0 CLI and filters plus a BUSL-1.1 compression engine. `rtk-oss`: Apache-2.0 only; it uses the same executable name. |
| [ProjectMem](https://github.com/riponcm/projectmem) | v0.3.7 | MIT |
| [Context-Mode](https://github.com/mksglu/context-mode) | v2.2.7 | Elastic License 2.0 (source-available, not OSI-approved) |
| [CodeGraph](https://github.com/colbymchenry/codegraph) | v1.6.7 | MIT |

Run `rtk --version` to see which RTK edition Tokless installed.

### Aporia (`curedbylethe/Aporia`)

- **Source:** https://github.com/curedbylethe/Aporia (pinned by immutable commit SHA in [`contracts/APORIA-BRIDGE.md`](../contracts/APORIA-BRIDGE.md))
- **Upstream license:** Apache License 2.0 (separate licenses apply to bundled fonts upstream)
- **Relationship:** Read-only external authority for opted-in repositories declaring `Design: Aporia`; never mutated automatically.

### Watch Out Kitty (`curedbylethe/watch-out-kitty`)

- **Source:** https://github.com/curedbylethe/watch-out-kitty
- **Upstream license:** Apache License 2.0
- **Relationship:** Optional read-only CLI integration (`wok`) invoked by `scripts/audit-agent-env.py` when present on `PATH`.
