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

Use the schema-v1 report from `agent-kit init` as the discovery baseline. Do not
run remote commands, access the network, install software, or change global
configuration.

## Discover

Run from the target repository root. If `agent-kit` is unavailable, explain
that the checkout launcher is `bin/agent-kit`; `docs/CLI.md` describes the
optional user-bin link and PATH setup. Stop and let the user locate the CLI;
do not install it or edit PATH for them.

Capture the report in a securely created temporary directory outside the
repository. Retain its path across tool calls and remove it when finished:

```sh
proposal_dir="$(mktemp -d /tmp/agent-kit-init.XXXXXXXXXX)" &&
  agent-kit init --root . > "$proposal_dir/original.json"
```

On command failure, report the error, clean up, and stop. Read the JSON. Require
`schema_version: 1` and a recognized `status`; otherwise report the problem,
clean up, and stop. If `facts.has_overlay` is true, report that
`.agents/workflow.md` already exists, clean up, and stop.

## Prepare policy

Read only repository instructions, documentation, and referenced configuration
needed to interpret the report or establish policy. Stay within the target
checkout, skip secret-bearing files, and read configuration as text. Do not
rescan the tree or execute repository commands from these sources.

Present `facts`, `candidates`, `unknowns`, and `conflicts` as separate labelled
groups, with their `evidence`. Identify candidates as unverified. Present any
initial `overlay.text` separately as proposed policy. Cite the file and section
that supports each policy. Label information beyond the report as supplemental
context and identify sources outside its fingerprinted `evidence`. Ask only
about consequential gaps or conflicts still unresolved after reading the sources.
If discovery returned `no-overlay-needed` and the context establishes no
policy to propose, ask whether the user wants to author policy. If declined,
clean up and stop.

Use an explicitly documented complete verification gate. If it is unclear,
ask the user to confirm it. A candidate test command alone does not establish
the gate. Omit the Design section when policy is unknown. Use `Design: none`
only when the repository or user says so explicitly. Require explicit Aporia
opt-in.

Write the proposed UTF-8 overlay text to a temporary file in the same directory.
Include documented policy, explicit user answers, and any applicable discovery
proposal. Do not write `.agents/workflow.md` directly. Prepare a new proposal
using the original report and the authored text:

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
digests. Before applying, re-read any supplemental sources outside the
fingerprinted evidence that informed the approved text. If a source changed
in a way that affects policy, reconfirm the policy, prepare again, and obtain
approval of the updated proposal.

Only after approval, run:

```sh
agent-kit init --root . --apply "$proposal_dir/prepared.json"
```

Report the JSON result. If application is refused, report its `reason` and stop;
do not retry against a different overlay, checkout, or stale evidence. Remove
the temporary directory after success or refusal. The shared writer creates
only `.agents/workflow.md` and refuses to overwrite an existing overlay.
