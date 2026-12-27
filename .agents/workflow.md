# Repository Workflow Overlay

## Tracker

- Forge: GitHub (`curedbylethe/Engentic`), CLI `gh`.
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

## Release methodology

Only maintainers initiate releases. Agents can use `/engentic-release` for read-only readiness checks. Never dispatch a release, bump `VERSION`, edit generated notes, merge, tag or publish as an agent.

1. Configure the Actions secret `RELEASE_TOKEN` with Contents and Pull requests write access to Engentic. It must be able to push release branches and tags. For Homebrew PRs, configure `TAP_TOKEN` with the same permissions on `curedbylethe/homebrew-tap` only.
2. Check that CI passes on `main` and that the Unreleased section is empty. Preview with `gh workflow run release-prep.yml --ref main -f bump_or_version=patch -f dry_run=true`. Inspect the **Release Prep** log. To preview a patch locally, install the pinned shared tooling, authenticate `gh` with Contents and Pull requests read access to Engentic, and run `GITHUB_TOKEN="$(gh auth token)" release-preview patch`.
3. In **Actions > Release Prep > Run workflow**, select `main`, choose `patch` (default), `minor`, `major` or a stable `X.Y.Z` version such as `1.2.3`, and leave dry run off. Both Actions modes require version numbers without leading zeros, prerelease labels, or build metadata. The equivalent patch command is `gh workflow run release-prep.yml --ref main -f bump_or_version=patch`.
4. Review the generated `release/vX.Y.Z` PR. Check that release-it updated `VERSION`, that git-cliff preserved history in `CHANGELOG.md`, and that CI passed. Merge only when ready to publish. The merge triggers validation and tagging of the merge commit. Tagging requires a stable `release/vX.Y.Z` branch. Publication requires a stable `vX.Y.Z` tag that matches `VERSION`.
5. Check **Release** for six archives, two standalone Windows executables, `SHA256SUMS`, attestations and Linux, macOS and Windows smoke tests. GoReleaser publishes the matching changelog section. After all smoke tests pass, check the optional tap PR for `Formula/engentic.rb`.
6. If tagging or publication fails, inspect the remote tag and release first. Fix the cause and use **Re-run failed jobs** on the original run. Never move a published tag or request another bump to retry distribution.

## Pull request writing

Use a user-facing title and a `## Release notes` section. Include `## Breaking changes` and `## Migration` when needed. Use `breaking-change` for incompatible changes and `changelog:skip` only for internal changes. Never combine both. Labels and commit types never determine the release version bump.
