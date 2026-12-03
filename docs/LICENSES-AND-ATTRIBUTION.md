# Upstream Licenses and Attribution

This repository adapts selected engineering workflow concepts and helper scripts from upstream references while preserving their licenses and attribution requirements.

## Copybook (`@Voxyz_ai` / `Heyvhuang/copybook-skills`)

- **Source:** https://copybook.page/tips and https://github.com/Heyvhuang/copybook-skills
- **Licenses:**
  - Original skill text and instructions: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) (`LICENSE-CONTENT` upstream).
  - Manifests, configuration, and scripts/hooks: [MIT License](https://opensource.org/licenses/MIT) (`LICENSE` upstream).
- **Specific tips adapted (with modifications noted):**
  - One-way door rules and `PreToolUse` hook (https://copybook.page/t/walk-through-two-way-doors-stop-at-one-way-doors): adapted into cross-harness defense-in-depth guardrails (`hooks/one-way-door-guard.sh`, `adapters/opencode/one-way-door-guard.ts`) with documented threat model and bypass limits.
  - Passing-check rule (https://copybook.page/t/ask-what-a-passing-check-would-miss): integrated into `contracts/WORKFLOW.md` section 5 and lifecycle PR/review gates.
  - Bug-fix loop rules (https://copybook.page/t/end-bug-fix-loops-with-4-rules): modified from unconditional 2-attempt termination into a reassessment checkpoint after two failed attempts, and widened round-2 delta reviews to include fix regressions, affected callers, and unresolved prior findings.
  - Decision tracking (https://copybook.page/t/list-every-decision-made-without-asking): adapted from mandatory HTML pages into conditional `DECISIONS.md` artifacts.
  - Persistent handoffs (https://copybook.page/t/keep-a-handoff-md-while-the-agent-works): adapted into conditional `HANDOFF.md` artifacts for multi-wave, paused, or cross-agent runs.
  - Outdated rules review (https://copybook.page/t/review-outdated-claude-md-rules-against-your-code): clarified to apply to evidence of current behavior without overriding acceptance criteria, architectural contracts, or security requirements.
  - Repeat mistakes as lint rules (https://copybook.page/t/turn-repeat-agent-mistakes-into-lint-rules): integrated into `review-plan` and `address-review` follow-up guidance.
  - State machine check (https://copybook.page/t/state-machine-check-for-wrong-transitions): adapted into read-only `skills/state-audit/` feeding `/file-issue` rather than a standalone `/goal` auto-fix loop.
  - Clickable repo map (https://copybook.page/t/have-codex-build-a-clickable-map-of-your-repo): re-architected into an on-demand untracked exporter (`scripts/export-repo-map.py`) reading `.codegraph/codegraph.db`.
  - Feature reverse engineering methodology (https://copybook.page/t/reverse-engineer-a-feature-with-rea): narrowed strictly to lightweight OSS source-based feature research (`skills/plan-from-issue/references/source-research.md`) without binary disassembler tools.
  - Skill backtesting, session mining, and `IMPOSSIBLE.md` (https://copybook.page/t/backtest-a-skill-against-your-past-sessions, https://copybook.page/t/mod-ideas-from-your-last-20-sessions, https://copybook.page/t/keep-an-impossible-md-of-failed-agent-tasks): hardened with mandatory offline deterministic sanitisation (`scripts/extract-session-signals.py`), human disclosure gate, and fresh-session fixture validation (`evals/`).
  - OpenAI five cheap-harness rules (https://copybook.page/t/check-your-agent-setup-against-openais-five-cache-rules): split into static config auditing (`scripts/audit-harness.py`) and separate per-harness runtime measurement (`scripts/measure-harness-runtime.py`).
  - Coordinator lane-brief concept (https://copybook.page/t/coordinator-skill-for-claude-code-and-codex): bounded opt-in worktree and `cmux` handoff subset only; full-access auto-merge plugin rejected.
  - Design corrections into taste rules (https://copybook.page/t/turn-design-corrections-into-rules-with-learn-taste): adapted alongside `emilkowalski/skills` into manual-first `skills/design-taste/` companion with opt-in Aporia proposal separation.

## `emilkowalski/skills` (`learn-taste`)

- **Source:** https://github.com/emilkowalski/skills
- **License:** MIT License (Copyright Emil Kowalski).
- **Usage:** Pattern adapted into `skills/design-taste/` as a manual-first companion to upstream Aporia `aporia-design` separating project-local exceptions from approval-gated Aporia proposals.

## Aporia (`curedbylethe/Aporia`)

- **Source:** https://github.com/curedbylethe/Aporia (pinned by immutable commit SHA in `contracts/APORIA-BRIDGE.md`).
- **License:** Apache License 2.0 (separate licenses apply to bundled fonts upstream).
- **Usage:** Referenced read-only as canonical upstream authority for opted-in projects and generated HTML visualizations; never altered automatically.

## Watch Out Kitty (`curedbylethe/watch-out-kitty`)

- **Source:** https://github.com/curedbylethe/watch-out-kitty
- **License:** Apache License 2.0.
- **Usage:** Invoked read-only via `wok` CLI from `scripts/audit-agent-env.py` for host process/abandonment/dev-service advisories instead of duplicating process detectors.
