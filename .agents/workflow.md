# Repository Workflow Overlay

## Tracker

- Forge: GitHub (`curedbylethe/agent-kit`), CLI `gh`.
- Labels: use existing repository labels (`enhancement`, `bug`, `documentation`, `accessibility`); record kind (`chore`, `test`, `refactor`) and priority (`P0`–`P3`) in the issue body where no matching label exists.

## Verification

- Gate: the complete local gate in [`CONTRIBUTING.md`](../CONTRIBUTING.md#verification-gate) — Go vet and race tests, Python unit suite, skill metadata check, deterministic evaluation fixtures, release-binary check, and isolated-HOME installer smoke test.
- Outside gate: live multi-model LLM evaluation sessions (`evals/runner.py --materialize` + manual fresh-session runs).

## Review rules

- Remaining Python scripts under `scripts/`, `evals/`, and `tests/` must import Python standard library modules only.
- Scripts that touch harness configs must default to `--dry-run` and support `--rollback`.
- No secrets, tokens, auth files, or local absolute home paths in tracked files or tests.
- All third-party adaptations must be credited in `docs/LICENSES-AND-ATTRIBUTION.md`.

## Docs

- Update `README.md`, `docs/SECURITY-MODEL.md`, or `docs/LICENSES-AND-ATTRIBUTION.md` in the same commit when adding scripts, guardrails, or upstream attributions.
- Update `CHANGELOG.md` when a change affects users.

## Design

- Design: Aporia (opt-in for generated HTML reports and architecture visualizations only; resolved via `contracts/APORIA-BRIDGE.md`).

## Conventions

- Branch prefixes: `feat/`, `fix/`, `chore/`, `refactor/`, `docs/`, `test/`.
- Commit style: Conventional Commits (`feat:`, `fix:`, `chore:`, `refactor:`, `docs:`, `test:`), imperative mood, no issue numbers in commit messages.

## Outward actions

- Do not merge PRs, push to `main` without explicit authorization, or apply global harness configuration edits automatically.
