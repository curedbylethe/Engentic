---
name: engentic-release
description: >
  Assess release readiness in strictly read-only mode, producing a GO/NO-GO
  report and deterministic human release checklist. Never bumps versions,
  creates tags, publishes releases, or merges pull requests; actual publishing
  remains deterministic CI infrastructure. Use for /engentic-release or
  release readiness assessments.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
---

# Engentic Release

Assess whether the current commit is ready for a human-triggered release via deterministic CI (`.github/workflows/release.yml` or the repository's documented release workflow). Strictly read-only: assesses readiness, never executes publishing.

Follow `WORKFLOW.md` (orientation, section 5.4 verification states, section 6 upstream hygiene, section 8 one-way-door stops).

## Prerequisites

- A repository checkout with a rules file or `README.md`, plus release metadata (`VERSION` or equivalent manifest, `CHANGELOG.md`, CI release workflow).
- Optional target version label for readiness checks (read-only comparison only).

## Responsibilities

1. **Inspect repository state (read-only):** Verify branch, `HEAD` SHA, working-tree cleanliness, `git status`, divergence from default branch, and pending commits since the last tag (`git describe --tags --abbrev=0` / `git log`).
2. **Audit release artifacts and alignment:** Check `VERSION` (or manifest) consistency, `CHANGELOG.md` `[Unreleased]` vs target section, docs aligned with behavior (`README.md`, `docs/`), licensing/attribution updates (`NOTICE`, `docs/LICENSES-AND-ATTRIBUTION.md`), and absence of local paths, secrets, or stray artifacts.
3. **Check deterministic CI and verification evidence:** Inspect the repository's release workflow (for Engentic: `.github/workflows/release.yml`, verifying tag-matches-`VERSION`, cross-builds, checksums, attestations, and smoke tests). Record verification status per `WORKFLOW.md` section 5.4 (`pass`, `fail`, `skip`, `not run`, `unverifiable`, `stale`) anchored to the exact revision SHA. Run only read-only checks or the declared local verification gate when authorized; never claim stale or skipped checks passed.
4. **Assess open blockers and risks:** Check open PRs/issues marked release-blocking (when forge CLI is available), unverified platforms/harnesses, and rollback/recovery readiness.
5. **Produce human checklist:** Provide the exact manual release steps for the maintainer to execute (review/merge PR, bump `VERSION` and changelog in a dedicated release-prep PR, push the matching tag to trigger deterministic CI, verify published artifacts).

## Outputs

- Structured readiness report containing:
  - Target revision (`HEAD` full SHA) and proposed version (if given).
  - Verdict: `GO` (all required checks pass at `HEAD`, zero blockers), `GO WITH DISCLOSED LIMITS` (only explicitly accepted non-blocking limits remain), or `NO-GO` (list blocking gaps).
  - Verification matrix with exact command, decisive output, state (`WORKFLOW.md` section 5.4), revision, and blind spots.
  - Artifact/changelog/docs/licensing checklist results.
  - Ordered human checklist referencing deterministic CI execution.

## Completion criteria

- Every readiness item is backed by revision-linked evidence or explicitly marked `unverifiable`/`not run`/`skip`.
- Verdict matches the evidence cleanly with zero tracked-file mutations, tags, or releases created.

## Do not

- Bump `VERSION`, edit `CHANGELOG.md`, or modify any repository file.
- Create or push git tags, run `gh release create`, trigger package-manager publishing, or run release scripts.
- Merge pull requests, push to `main`, or bypass CI release automation.
- Report a stale, skipped, or unrun check as `pass`.
