---
name: project-init
description: >
  Use when initializing a repository workflow overlay or onboarding to a first
  verified task with project-init.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
---

# Initialize a project

Use the schema-v1 report from `agent-kit init` as the only source of repository
facts. Do not independently scan manifests, CI files, or other repository files
to infer facts. Do not run remote commands, access the network, install software,
or change global configuration.

## Discover

Run from the target repository root. If `agent-kit` is unavailable, explain
that the checkout launcher is `bin/agent-kit`; `docs/CLI.md` describes the
optional user-bin link and PATH setup. Stop and let the user locate the CLI;
do not install it or edit PATH for them.

Capture the report in a securely created temporary directory outside the
repository. Retain its path across tool calls and remove it when finished:

```sh
proposal_dir="$(mktemp -d)"
agent-kit init --root . > "$proposal_dir/original.json"
```

On command failure, report the error, clean up, and stop. Read the JSON. Require
`schema_version: 1` and a recognized `status`; otherwise report the problem,
clean up, and stop. When `status` is `no-overlay-needed`, explain that discovery
proposed no overlay and ask whether the user wants to author policy anyway. If
not, clean up and stop without writing an overlay.

## Prepare policy

Present `facts`, `candidates`, `unknowns`, and `conflicts` as separate labelled
groups, with their `evidence`. Identify candidates as unverified. Present any
initial `overlay.text` separately as proposed policy. Ask the user to resolve
consequential unknowns and conflicts. Trace every proposed policy to report
evidence or an explicit user answer.

A confirmed test command is not necessarily the complete verification gate. Ask
the user to confirm the complete gate; never infer it from a candidate test
command or invent a command. Default Design to `none` unless evidence cites a
design source; ask when a design choice is consequential.

Write the proposed UTF-8 overlay text to a temporary file in the same directory.
Include user-confirmed policy and any applicable discovery proposal. Do not write
`.agents/workflow.md` directly. Prepare a new proposal using the original report
and the authored text:

```sh
agent-kit init --root . --prepare "$proposal_dir/original.json" --overlay-file "$proposal_dir/overlay.md" > "$proposal_dir/prepared.json"
```

Do not refresh discovery or change the original evidence or identity. If
preparation fails, report the error, clean up, and stop.

## Approve and apply

Show the complete final `overlay.text`, `overlay.sha256`, and
`proposal_digest` from `prepared.json`. Request explicit approval of those
exact overlay bytes and digests. Wait for the user's answer. If approval is
declined or absent, clean up and stop without applying. If the proposed text or
proposal changes, prepare it again and obtain approval of the new bytes and
digests.

Only after approval, run:

```sh
agent-kit init --root . --apply "$proposal_dir/prepared.json"
```

Report the JSON result. If application is refused, report its `reason` and stop;
do not retry against a different overlay, checkout, or stale evidence. Remove
the temporary directory after success or refusal. The shared writer creates
only `.agents/workflow.md` and refuses to overwrite an existing overlay.
