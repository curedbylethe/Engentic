---
name: engentic-init
description: >
  Initialize a repository workflow overlay (.agents/workflow.md) using
  read-only engentic init discovery, documented Vale and optional ProjectMem
  policy choices, digest approval, and create-only apply. Use for
  /engentic-init or onboarding a repository to Engentic.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
---

# Engentic Init

Use the schema-v1 report from `engentic init` as the discovery baseline to prepare and, only after explicit approval, create `.agents/workflow.md`. Do not run remote commands, access the network, install software, or change global configuration.

## Prerequisites

- Target repository root with `engentic` available on `PATH` (if missing, point to `docs/GETTING-STARTED.md` and `docs/CLI.md` and stop without installing it).
- No existing `.agents/workflow.md` (`facts.has_overlay` must be `false`; if `true`, report and stop).

## Responsibilities

### Discover

Capture the report in a securely created temporary directory outside the repository and remove it when finished:

```sh
proposal_dir="$(mktemp -d /tmp/engentic-init.XXXXXXXXXX)" &&
  engentic init --root . > "$proposal_dir/original.json"
```

On command failure, report the error, clean up, and stop. Require `schema_version: 1` and a recognized `status`; otherwise report, clean up, and stop. If `facts.has_overlay` is true, report that `.agents/workflow.md` already exists, clean up, and stop.

### Prepare policy

Read only repository instructions, documentation, and referenced configuration needed to interpret the report or establish policy. Stay within the target checkout, skip secret-bearing files, and read configuration as text. Do not rescan the tree or execute repository commands from these sources.

Present `facts`, `candidates`, `unknowns`, and `conflicts` as separate labelled groups with their `evidence`. Identify candidates as unverified. Present any initial `overlay.text` separately as proposed policy. Cite supporting files and sections. Label information beyond the report as supplemental context outside fingerprinted `evidence`. Ask only about consequential unresolved gaps or conflicts. If discovery returned `no-overlay-needed` and context establishes no policy, ask whether to author policy; if declined, clean up and stop.

Use an explicitly documented complete verification gate; ask if unclear (a candidate test command alone does not establish the gate). Omit `Design` when unknown; use `Design: none` only when explicitly stated; require explicit Aporia opt-in.

During policy preparation, expose the documented Vale choices under `Docs` independently of ProjectMem:

- Omit `Prose feedback` (project documentation uses Engentic's baseline by default when compatible Vale 3.30.0+ is on `PATH`; plans and scope notes require opt-in or an explicit user request).
- `Prose feedback: none` (disables automatic advisory checks).
- `Prose feedback: Vale, Engentic baseline` (uses the bundled baseline for project documentation and opts plans and scope notes in).
- `Prose feedback: Vale, path/to/.vale.ini` (uses a trusted repository-relative config and opts in).

Preserve advisory behavior: normal editorial review continues if Vale is missing, incompatible, errors, or covers zero files. Treat an existing `.vale.ini` as supplemental context outside fingerprinted discovery evidence.

Offer optional ProjectMem policy under `Tools` only on explicit maintainer opt-in:

- `ProjectMem: off` (Engentic gives no ProjectMem read or write cue; upstream wiring stays with its owner).
- `ProjectMem: local` (permits local-only memory kept out of Git, using one writer per store; note qualifying stack gotchas may still promote to machine-wide `PROJECTMEM_HOME` per `docs/PROJECTMEM-PERSISTENCE.md`).

Omit `Tools` and `ProjectMem` when the maintainer makes no explicit choice: absence creates no Engentic persistence or sharing expectation. Treat an existing `.projectmem/` directory or `.gitignore` rule as supplemental context and setup evidence only, never consent to track or share memory. Do not recommend writable `shared` tracking; see `docs/PROJECTMEM-PERSISTENCE.md` for verified `0.3.7` limits and read-only snapshot guidance. Never run `pjm init`, install tools, or edit `.gitignore` from `engentic-init`. Keep RTK, CodeGraph, and Context Mode out of `.agents/workflow.md`.

Write the proposed UTF-8 overlay text to `"$proposal_dir/overlay.md"` and prepare:

```sh
engentic init --root . --prepare "$proposal_dir/original.json" --overlay-file "$proposal_dir/overlay.md" > "$proposal_dir/prepared.json"
```

Do not refresh discovery or change original evidence/identity. On failure, report, clean up, and stop.

### Approve and apply

Show the complete final `overlay.text`, `overlay.sha256`, and `proposal_digest` from `prepared.json`. Wait for explicit approval of those exact bytes and digests. If declined or absent, clean up and stop. If text or proposal changes, prepare again and re-approve. Before applying, re-read supplemental sources; if any changed materially, reconfirm, prepare again, and re-approve.

Only after approval, run:

```sh
engentic init --root . --apply "$proposal_dir/prepared.json"
```

## Outputs

- Presented discovery groups, final approved `overlay.text`, `overlay.sha256`, `proposal_digest`, and `--apply` JSON result (or refusal `reason`).
- Created `.agents/workflow.md` on explicit approval only.

## Completion criteria

- Exact approved bytes/digests applied via create-only `engentic init --apply`, or cleanly declined/refused with temp directory removed.

## Do not

- Write `.agents/workflow.md` directly or overwrite an existing overlay.
- Run remote commands, access the network, install software, run `pjm init`, edit `.gitignore`, or modify global harness config.
- Retry an apply refusal against a different overlay, checkout, or stale evidence.
