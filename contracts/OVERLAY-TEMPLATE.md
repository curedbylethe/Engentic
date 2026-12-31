# Repository Workflow Overlay Template

Copy to `.agents/workflow.md` at the root of a repository and delete unused sections.

## Tracker

- Forge: GitHub (`owner/repo`) | Gitea (`https://host/owner/repo`)
- Labels: `<kind / area / priority labels>`
- Priority mapping: `P0`–`P3` (or repository-specific labels)

## Verification

- Gate: `<single command matching CI>`
- Fast loop: `<targeted test command>`
- Outside gate: `<benchmarks, manual suites, self-hosted jobs>`

## Escalate

- `<extra conditions that disqualify engentic-patch>`

## Review rules

- `<layering, forbidden constructs, runtime policy, pinned versions>`

## Docs

- `<which changes require updates to which guides, examples or release notes>`
- Prose feedback: `<none | Vale, Engentic baseline | Vale, path/to/.vale.ini>`

## Tools

- ProjectMem: `<off | local>`

## Design

- Design: `<none | Aporia (opt-in via contracts/APORIA-BRIDGE.md) | path/to/spec>`

## Conventions

- Branch prefixes: `feat/`, `fix/`, `chore/`, `refactor/`, `docs/`, `test/`
- Commit style: `<Conventional Commits | repository style>`

## Outward actions

- `<stricter push, comment, or release limits if needed>`

## Identity

- Repo-ID: <40-hex root commit, only for shallow, empty, or rewritten histories>
