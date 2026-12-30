# Licensing and Third-Party Provenance

Original contributions to `engentic` are licensed under the **Apache License 2.0** (see [`LICENSE`](../LICENSE) and [`NOTICE`](../NOTICE)).

Third-party material incorporated or adapted in this repository **retains its original upstream license**; the root Apache 2.0 license does not relicense third-party content. Full upstream license texts are stored verbatim in [`LICENSES/`](../LICENSES/).

## File-Level Provenance Inventory

| Repository Paths | Upstream Source & Verified Revision | Applicable License | Modifications Made by `engentic` |
| :--- | :--- | :--- | :--- |
| `tests/testdata/legacy-hooks/` | Copybook ([one-way-door tip](https://copybook.page/t/walk-through-two-way-doors-stop-at-one-way-doors)) | [MIT License](../LICENSES/MIT-Copybook.txt) | Historical files used only to verify upgrades and cleanup. |
| `contracts/WORKFLOW.md`, `contracts/PLAN-FORMAT.md`, `skills/engentic-review/SKILL.md`, `skills/engentic-remediate/SKILL.md`, `skills/engentic-implement/SKILL.md`, `contracts/SOURCE-RESEARCH.md` | Copybook (`Heyvhuang/copybook-skills`, verified at `25ffb4b74269976595672f086fd5eee63656369b`) — tips listed below | [CC BY 4.0](../LICENSES/CC-BY-4.0.txt) | Integrated passing-check blind spots, bounded reassessment checkpoints (replacing unconditional 2-attempt termination), delta-plus-regression reviews, conditional `DECISIONS.md` and `HANDOFF.md` artifacts, code-over-stale-docs scoping, and OSS source-only research. |
| `skills/engentic-audit/SKILL.md` | Copybook — [state-machine check](https://copybook.page/t/state-machine-check-for-wrong-transitions) | [CC BY 4.0](../LICENSES/CC-BY-4.0.txt) | Adapted into a read-only forensic skill that files issues via `/engentic-issue` rather than running an autonomous fix loop. |
| `internal/repomap/`, `cmd/engentic/` (`repo-map`) | Copybook — [clickable repo map](https://copybook.page/t/have-codex-build-a-clickable-map-of-your-repo) | [CC BY 4.0](../LICENSES/CC-BY-4.0.txt) (concept) / Apache 2.0 (original implementation) | Re-architected from scratch in Go stdlib as an on-demand untracked HTML exporter reading `.codegraph/codegraph.db` with private temporary-file safety. |
| `internal/session/`, `cmd/engentic/` (`session`), `skills/engentic-eval/SKILL.md`, `evals/` | Copybook — [backtest](https://copybook.page/t/backtest-a-skill-against-your-past-sessions), [mod ideas](https://copybook.page/t/mod-ideas-from-your-last-20-sessions), [IMPOSSIBLE.md](https://copybook.page/t/keep-an-impossible-md-of-failed-agent-tasks) | [CC BY 4.0](../LICENSES/CC-BY-4.0.txt) (concepts) / Apache 2.0 (original implementation) | Hardened with mandatory offline deterministic extraction, structural-stats default, SHA-256-bound approval manifest, and deterministic fixture verification. |
| `internal/audit/`, `cmd/engentic/` (`audit`), `scripts/measure-harness-runtime.py` | Copybook — [five cache rules](https://copybook.page/t/check-your-agent-setup-against-openais-five-cache-rules) | [CC BY 4.0](../LICENSES/CC-BY-4.0.txt) (concept) / Apache 2.0 (original implementation) | Split into JSONC-safe static config auditing in Go and separate per-harness runtime telemetry measurement. |
| `internal/cmux/`, `cmd/engentic/` (`review dispatch`), `adapters/cmux/README.md` | Copybook — [coordinator skill](https://copybook.page/t/coordinator-skill-for-claude-code-and-codex) | [CC BY 4.0](../LICENSES/CC-BY-4.0.txt) (concept) / Apache 2.0 (original implementation) | Bounded to opt-in detached worktree and `cmux` review dispatch; full-access auto-merge orchestration excluded. |
| `skills/engentic-curate/SKILL.md` | `emilkowalski/skills` (`learn-taste`, verified at `f2a50de0df80919bea4a498af1c7d2b38bce5ebf`) and Copybook ([learn-taste](https://copybook.page/t/turn-design-corrections-into-rules-with-learn-taste)) | [MIT License](../LICENSES/MIT-Emil-Kowalski.txt) & [CC BY 4.0](../LICENSES/CC-BY-4.0.txt) | Adapted into a manual-first companion separating project-local exceptions from approval-gated upstream Aporia proposals. |
| `internal/workflow/` (stage path citation resolution) | `RinDig/icm-architect` (`scripts/links.py`, verified at `8bc2f5610d3843b3ffa31a142effe6b6337fef3c`) — [links.py](https://github.com/RinDig/icm-architect/blob/8bc2f5610d3843b3ffa31a142effe6b6337fef3c/scripts/links.py#L11-L15) | [MIT License](https://github.com/RinDig/icm-architect/blob/8bc2f5610d3843b3ffa31a142effe6b6337fef3c/LICENSE) | Only the resolution rule is reused: a stable reference must exist, and a not-yet-written output passes when its folder exists. The implementation is original. |
| `internal/workflow/` (`verify-citations`), `scripts/verify-citations.py` | `RinDig/icm-architect` (`scripts/quotes.py`, verified at `8bc2f5610d3843b3ffa31a142effe6b6337fef3c`) — [quotes.py](https://github.com/RinDig/icm-architect/blob/8bc2f5610d3843b3ffa31a142effe6b6337fef3c/scripts/quotes.py#L1-L22) | [MIT License](https://github.com/RinDig/icm-architect/blob/8bc2f5610d3843b3ffa31a142effe6b6337fef3c/LICENSE) | Only the idea of checking quoted lines against their cited sources is reused. The implementation is original and reads cited blobs with `git show`, adding no fetch or execution step. |
| `.goreleaser.yaml` | [release-infra GoReleaser example](https://github.com/curedbylethe/release-infra/blob/3706a3f4c7e9c432612aa397995cc427269566e7/examples/go-custom-reproducible/.goreleaser.yaml) | [MIT License](../LICENSES/MIT-release-infra.txt) | Added a link to this inventory. |
| All other original files (`cmd/engentic/`, `internal/install/`, `internal/fsx/`, `internal/initproj/`, `internal/pycompat/`, `internal/workflow/`, `rules/`, `schemas/`, `tests/`, docs) | Original `engentic` work | [Apache License 2.0](../LICENSE) | N/A |

## Upstream Details

### Copybook (`@Voxyz_ai` / `Heyvhuang/copybook-skills`)

- **Source:** https://copybook.page/tips and https://github.com/Heyvhuang/copybook-skills
- **Verified upstream commit:** `25ffb4b74269976595672f086fd5eee63656369b`
- **Copyright:** Copyright (c) 2026 Vox (`@Voxyz_ai`)
- **Licenses:**
  - Skill text and instructions: [CC BY 4.0](../LICENSES/CC-BY-4.0.txt) (`LICENSE-CONTENT` upstream).
  - Manifests, configuration, and historical hook fixtures: [MIT License](../LICENSES/MIT-Copybook.txt) (`LICENSE` upstream).

### `emilkowalski/skills` (`learn-taste`)

- **Source:** https://github.com/emilkowalski/skills
- **Verified upstream commit:** `f2a50de0df80919bea4a498af1c7d2b38bce5ebf`
- **Copyright:** Copyright (c) 2026 Emil Kowalski
- **License:** [MIT License](../LICENSES/MIT-Emil-Kowalski.txt) (`LICENSE` upstream).

## External References & Optional CLI Integrations (Not Vendored)

The following integrations use separately installed projects. Their source code is distributed by their respective upstreams.

### Tokless toolchain

`engentic install --with-tools --apply` delegates installation to Tokless. When no compatible Tokless is present, an approved bootstrap downloads the Tokless binary itself from the upstream releases. Tokless resolves tool versions at install time. The revisions below identify the licenses for the versions installed during the [native verification run](RELEASE-VERIFICATION.md#v041-tokless-integration).

| Project | Reference revision | Upstream license |
| :-- | :-- | :-- |
| [Tokless](https://github.com/HoangP8/tokless/tree/2a9f07800c34cb79b10d9e809fa3c8857015bdf2) | v1.0.19 | MIT |
| [RTK](https://github.com/rtk-ai/rtk/tree/v1.3.0) | v1.3.0 | Full edition includes an Apache-2.0 CLI and filters plus a BUSL-1.1 compression engine. The `rtk-oss` edition is Apache-2.0. |
| [ProjectMem](https://github.com/riponcm/projectmem/tree/v0.3.7) | v0.3.7 | MIT |
| [Context-Mode](https://www.npmjs.com/package/context-mode/v/2.2.12) | v2.2.12 | Elastic License 2.0 (source-available) |
| [CodeGraph](https://github.com/colbymchenry/codegraph/tree/v1.6.7) | v1.6.7 | MIT |
| [Caveman](https://github.com/JuliusBrussee/caveman) | Instruction text in Tokless v1.0.19 | Apache-2.0 |
| [Ponytail](https://github.com/DietrichGebert/ponytail) | Instruction text in Tokless v1.0.19 | MIT |

### Aporia (`curedbylethe/Aporia`)

- **Source:** https://github.com/curedbylethe/Aporia (pinned by immutable commit SHA in [`contracts/APORIA-BRIDGE.md`](../contracts/APORIA-BRIDGE.md))
- **Upstream license:** Apache License 2.0 (separate licenses apply to bundled fonts upstream)
- **Relationship:** Read-only external authority for opted-in repositories declaring `Design: Aporia`; never mutated automatically.

### Watch Out Kitty (`curedbylethe/watch-out-kitty`)

- **Source:** https://github.com/curedbylethe/watch-out-kitty
- **Upstream license:** Apache License 2.0
- **Relationship:** Optional read-only CLI integration (`wok`) invoked by `engentic audit env` (`internal/audit/`) when present on `PATH`.

## Go Module Dependencies

- [BurntSushi/toml v1.5.0](https://github.com/BurntSushi/toml/tree/v1.5.0) decodes
  TOML manifests for the native initializer. [MIT license](../LICENSES/MIT-TOML.txt).
- [yuin/goldmark v1.8.8](https://github.com/yuin/goldmark/tree/v1.8.8) renders record Markdown and tables under the MIT License. See [MIT-Goldmark.txt](../LICENSES/MIT-Goldmark.txt).
- [rivo/uniseg v0.4.7](https://github.com/rivo/uniseg/tree/v0.4.7) measures terminal
  display widths and identifies grapheme boundaries for doctor output.
  Its [MIT license](../LICENSES/MIT-uniseg.txt) ships in release archives
  under `LICENSES/` and in [`NOTICE`](../NOTICE).
- [golang.org/x/sys v0.49.0](https://pkg.go.dev/golang.org/x/sys@v0.49.0) provides
  the macOS and Linux system calls for exclusive renames and private
  filesystem operations. The module is distributed under its
  [BSD 3-Clause license](../LICENSES/BSD-3-Clause-x-sys.txt).

Release archives ship `LICENSE`, `NOTICE`, and the four linked-dependency
license texts above under `LICENSES/` (`BSD-3-Clause-x-sys.txt`,
`MIT-Goldmark.txt`, `MIT-TOML.txt`, `MIT-uniseg.txt`).
