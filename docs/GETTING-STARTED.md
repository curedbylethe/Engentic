# Getting started

This guide targets five minutes from installation to a first verified task. The
time is a target, not a measured result. You need Python 3.11+, Git, and an
agent-kit checkout.

## Install with zero configuration

From the agent-kit checkout, preview and install the default skills and rules:

```sh
./install.sh --dry-run
./install.sh --apply
```

Review the preview before applying. The installer targets Claude Code, Codex,
and OpenCode by default. It leaves shell startup files and hooks unchanged.
`./install.sh --apply --with-hooks` reports optional hook snippets; it does not
install them automatically. The installer reports a `timestamp` in its apply
JSON. To restore the previous state, use `./install.sh --rollback <timestamp>`;
timestamps also name directories under `~/.agents/backups/`. Use `--home`,
`--backup-root`, and `--ownership-file` to select non-default locations. See
[CLI reference](CLI.md) for details.

For this shell, put the checkout launcher on `PATH` and check the installation:

```sh
export PATH="$PWD/bin:$PATH"
agent-kit doctor
```

This changes only the current shell. For a persistent launcher, see
[PATH setup](CLI.md#path-setup).

## Initialize a repository with the CLI

Change to the target repository. Discovery is read-only and writes its JSON
proposal to the file you choose:

```sh
agent-kit init --root . > proposal.json
cat proposal.json
```

Review `facts`, `candidates`, `unknowns`, `conflicts`, and `overlay.text`.
Candidates are not verified policy. If `status` is `no-overlay-needed`, no
overlay was proposed; do not apply that proposal directly.

If you want to add confirmed policy, write the intended UTF-8 overlay text to
`overlay.md`, then prepare a new proposal without refreshing the evidence:

```sh
agent-kit init --root . --prepare proposal.json --overlay-file overlay.md > prepared.json
cat prepared.json
```

Review the final `overlay.text`, `overlay.sha256`, and `proposal_digest`. After
you approve those exact bytes and digests, apply the reviewed proposal:

```sh
agent-kit init --root . --apply prepared.json
```

To apply an unchanged discovery proposal instead, review its text and digests,
then run `agent-kit init --root . --apply proposal.json`. Apply creates
`.agents/workflow.md` only if it does not already exist. A refusal reports a
`reason`; inspect it before proceeding. The full contract is in
[project discovery](CLI.md#project-discovery-and-overlay-initialization-init).

## Initialize with an agent

Start the harness in the target repository and invoke the installed skill. These
forms are documented, not run as live harness checks here:

| Harness | Invocation | Runtime status |
| :------ | :--------- | :------------- |
| Claude Code | `/project-init` | Documented, not run |
| Codex | `$project-init` | Documented, not run |
| OpenCode | Ask the agent to use the `project-init` skill | Documented, not run |

Installer tests check the skill link in all three harness locations. They do not
prove runtime discovery. The Codex adapter still needs live verification of
direct discovery from `~/.agents/skills/`.

The skill shows evidence and proposed policy separately. It asks for missing
consequential choices and confirmation of the complete verification gate. A
candidate test command alone does not establish that gate. The skill shows the
final overlay and digests for approval before using the shared create-only
writer. It performs no remote action or global configuration change.

## First verified task

Ask the agent to make a small, specific change in the target repository. Confirm
which command is the repository's complete verification gate, then ask the
agent to run it and report the result. If the gate is unknown, resolve that
with the repository maintainer rather than guessing from one test command.

The fixed task used for onboarding measurements is described in the
[evaluation guide](../evals/README.md#metrics).
