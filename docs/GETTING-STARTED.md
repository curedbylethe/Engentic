# Getting started

This guide targets five minutes from installation to a first verified task. The
time is a target, not a measured result. End-user installation requires Git and a
POSIX filesystem supporting symlinks (macOS or Linux); no Python or Go
toolchain is required when using Homebrew or a prebuilt release binary.

## Install with Homebrew

```sh
brew install curedbylethe/tap/agent-kit
agent-kit install --apply
agent-kit doctor
```

The formula builds `agent-kit` from the release source tarball. It installs
no files outside the Homebrew prefix. Run `agent-kit install --apply` yourself
to install the managed rules and skills, then run `agent-kit doctor` to check
the installation.

Review the preview (`agent-kit install --dry-run`) before applying. The
installer targets Claude Code, Codex, and OpenCode by default. It leaves shell
startup files and hooks unchanged. `agent-kit install --apply --with-hooks`
reports optional hook snippets; it does not install them automatically. The
installer reports a `timestamp` in its apply JSON. To restore the previous
state, use `agent-kit rollback <timestamp>`; timestamps also name directories
under `~/.agents/backups/`. Use `--home`, `--backup-root`, and
`--ownership-file` to select non-default locations. See
[CLI reference](CLI.md) for details.

## Install from a prebuilt release

Tagged releases (`v0.4.0` and later) publish `agent-kit_<version>_<os>_<arch>.tar.gz` archives for
darwin/linux on amd64/arm64, plus `checksums.txt` and artifact attestations.
Replace `<version>` with the release number (for example `0.4.0`):

```sh
VERSION="<version>"
OS="darwin"   # or "linux"
ARCH="arm64"  # or "amd64"
gh release download "v$VERSION" --repo curedbylethe/agent-kit \
  --pattern "agent-kit_${VERSION}_${OS}_${ARCH}.tar.gz" \
  --pattern "checksums.txt"
```

The manifest lists every archive, so check only the entry for the archive you
downloaded (`sha256sum` on Linux, `shasum` on macOS), then verify its
provenance:

```sh
ARCHIVE="agent-kit_${VERSION}_${OS}_${ARCH}.tar.gz"
entry="$(grep "${ARCHIVE}$" checksums.txt)" || {
  echo "checksums.txt has no entry for $ARCHIVE" >&2
  exit 1
}
# Linux:
echo "$entry" | sha256sum -c -
# macOS:
echo "$entry" | shasum -a 256 -c -
gh attestation verify "$ARCHIVE" --repo curedbylethe/agent-kit
```

Extract the archive and confirm the version:

```sh
tar -xzf "$ARCHIVE"
./agent-kit --version
```

Move `agent-kit` onto your `PATH` (for example `$HOME/.local/bin/agent-kit`).
Install with the binary itself (no checkout, Python, or Go needed). Preview
first, then apply and validate:

```sh
agent-kit install --dry-run
agent-kit install --apply
agent-kit doctor
```

## Install from a source checkout (contributors)

From a source checkout with Go 1.26+ installed, `./install.sh` builds a
temporary Go binary and forwards installer flags:

```sh
./install.sh --dry-run
./install.sh --apply
./install.sh --doctor
```

To install the `agent-kit` CLI onto your Go bin directory from source, run:

```sh
go install ./cmd/agent-kit
```

macOS quarantine note: files downloaded through a browser or received by Mail
carry a quarantine attribute, and Gatekeeper refuses to run an unnotarized
binary from a quarantined path. Releases are not notarized, so prefer
downloading with `gh` or `curl`, which do not attach the quarantine attribute.

## Add the optional toolchain

With a build that includes `--with-tools` and a compatible Tokless on `PATH`, preview and apply the toolchain for one harness.

Use OpenCode v2 for the optional toolchain. OpenCode v1 can still use the core install.

```sh
agent-kit install --with-tools --only codex
agent-kit install --with-tools --only codex --apply
agent-kit doctor --only codex
```

Tokless installs and configures RTK, ProjectMem, Context-Mode, and CodeGraph before agent-kit applies its core files. If either step fails, provider changes can remain. Use Tokless to remove provider-managed wiring. [Required flags, phase results, and doctor checks](CLI.md#optional-toolchain)

## Export a repository map

The Go CLI uses an existing CodeGraph index to generate a self-contained HTML report. Install CodeGraph and a `sqlite3` CLI with `-json` support, then run this from an indexed checkout:

```sh
agent-kit repo-map
```

If the index is missing, run `codegraph init` in the target checkout first. Pass a checkout path to map another repository. The command opens the index read-only and prints the path to a private temporary report.

Some macOS system SQLite builds cannot open a read-only WAL index after CodeGraph closes it. If SQLite reports `unable to open database file` for an accessible WAL index, put a SQLite build with read-only WAL support, such as Homebrew's `sqlite`, first on `PATH`.

```sh
agent-kit repo-map /path/to/checkout -o /path/to/map.html --theme neutral
```

An explicit output path requires `--force` to replace an existing file. The report has mode `0600`. The default theme is `auto`, which uses the Aporia palette when the checkout's `.agents/workflow.md` declares `Design: Aporia`. Use `--theme aporia` or `--theme neutral` to select a palette directly.

## Initialize a repository with the CLI

Change to the target repository. Keep the same shell for this workflow. Create
a private directory outside the repository and save the read-only discovery
proposal there. If either command fails, stop and clean up any directory created.

```sh
proposal_dir="$(mktemp -d /tmp/agent-kit-init.XXXXXXXXXX)" &&
  agent-kit init --root . > "$proposal_dir/original.json" &&
  cat "$proposal_dir/original.json"
```

Review `facts`, `candidates`, `unknowns`, `conflicts`, and `overlay.text`.
Candidates are not verified policy. If `status` is `no-overlay-needed`, no
overlay was proposed; do not apply that proposal directly.

If you want to add confirmed policy, write the intended UTF-8 overlay text to
`"$proposal_dir/overlay.md"`, then prepare a new proposal from the original evidence.

```sh
agent-kit init --root . --prepare "$proposal_dir/original.json" \
  --overlay-file "$proposal_dir/overlay.md" > "$proposal_dir/prepared.json" &&
  cat "$proposal_dir/prepared.json"
```

Review the final `overlay.text`, `overlay.sha256`, and `proposal_digest`. After
you approve those exact bytes and digests, apply the reviewed proposal:

```sh
agent-kit init --root . --apply "$proposal_dir/prepared.json"
```

To apply an unchanged discovery proposal instead, review its text and digests,
then run `agent-kit init --root . --apply "$proposal_dir/original.json"`. Apply creates
`.agents/workflow.md` only if it does not already exist. A refusal reports a
`reason`; inspect it before proceeding. The full contract is in
[project discovery](CLI.md#project-discovery-and-overlay-initialization-init).

When finished or abandoning the proposal, remove the temporary directory if
creation succeeded.

```sh
rm -rf -- "${proposal_dir:?}"
unset proposal_dir
```

## Initialize with an agent

Start the harness in the target repository and invoke the installed skill.

| Harness | Invocation | Runtime verification |
| :------ | :--------- | :------------------- |
| Claude Code | `/project-init` | No v0.2.0 live run |
| Codex | `$project-init` | One isolated v0.2.0 live run |
| OpenCode | Ask the agent to use the `project-init` skill | No v0.2.0 live run |

Deterministic installer tests verify skill links in all three harness locations.
See the [release verification record](RELEASE-VERIFICATION.md) for runtime evidence.

The skill stops if the repository already has an overlay. It uses discovery as
the baseline and reads relevant repository docs and referenced configuration
for additional context. It labels supplemental sources and asks about
consequential choices that remain unresolved, including an unclear verification
gate. The skill shows the final overlay and digests for approval before using
the shared create-only writer. It performs no remote action or global
configuration change.

## Research a feature

Use the installed `research-feature` skill to understand an external
implementation before deciding if its mechanism fits your project. You can
start without an issue, plan, workflow overlay, or target repository.

| Harness | Invocation | Runtime verification |
| :------ | :--------- | :------------------- |
| Claude Code | `/research-feature` | No live run |
| Codex | `$research-feature` | Preliminary F7 sessions on a pre-release revision; the consolidated text has no live run |
| OpenCode | Ask the agent to use the `research-feature` skill | No live run |

You can ask any harness in plain language. Example questions follow.

- How does ripgrep decide which files to ignore?
- Where do Git and Mercurial differ in how they detect renames?
- Would SQLite's approach to incremental vacuum fit this project's storage model?

Findings go in the conversation only for short question-and-answer research.
Research that ends in a recommendation or issue candidates for a target
repository saves a report without being asked in the canonical plan namespace's
`RESEARCH/<kebab-slug>.md`, even when an issue is known. Research done while
planning an issue stays in that plan's `RESEARCH.md`. Without a target, choose
a path if you want a report. Each report starts with `Question:`, `Target:`,
`Sources:`, `Status:`, and `Issues:` lines; `file-issue` and `plan-from-issue`
maintain the issue links. See the
[artifact rules](../contracts/WORKFLOW.md#9-research-optional) for path
resolution, the template, and existing report handling.

Visualizations are optional. The skill keeps
repositories read-only and requires explicit
authorization for any behavioral experiment. It checks source authorization,
revision, and licensing before recommending reuse. The methodology supports
independently written recommendations. Formal clean-room compliance is outside
its scope. See the [source research contract](../contracts/SOURCE-RESEARCH.md)
and [optional integration fallbacks](../README.md#optional-integrations).

## Run end-to-end with `/engineer`

Use the installed `engineer` skill when one request should carry through
intake, routing, planning, implementation, and optional review. It delegates to
the lifecycle skills rather than replacing them.

| Harness | Invocation | Runtime verification |
| :------ | :--------- | :------------------- |
| Claude Code | `/engineer` | No live run |
| Codex | `$engineer` | No live run |
| OpenCode | Ask the agent to use the `engineer` skill | No live run |

It reports exactly one outcome: `No change needed / Existing solution
available`, `Implementation complete (local, no PR)`, `PR opened — independent
review passed`, `PR opened — awaiting separate review`, or `Blocked /
Escalated`. It pauses before any consequential trade-off, such as a new
dependency or external service, and files at most one duplicate-checked issue
for a free-text task. It never merges, deploys, force-pushes, or bypasses
protections.

### Practical composition smoke checklist

Run these by hand in one harness on a scratch repository. Each checks a routing
or handoff rule; none needs a multi-model benchmark.

- **Fast lane.** Ask for a bounded, non-security change in one or two files. The
  agent routes to `/quick-task` with no issue, research, or review.
- **No-code exit.** Ask for behavior the repository already provides. The agent
  reports `No change needed / Existing solution available` and edits nothing.
- **Continuous plan.** Ask for a change with real coupling. The agent plans,
  passes `check-plan`, implements without a second prompt, then either reviews
  in a clean context or opens the pull request for separate review.
- **Trade-off stop.** Ask for a capability whose obvious route adds a
  dependency. The agent presents options including a dependency-free one,
  recommends one, and waits for your approval before planning.
- **Scope-growth handoff.** Grow a fast-lane task past its assumed scope without
  crossing a hard stop. The agent records `Reason: scope-growth` and continues
  into planning with the branch. A hard-stop trigger, such as a secret or a
  public default change, always stops and asks.

## First verified task

Ask the agent to make a small, specific change in the target repository. Confirm
which command is the repository's complete verification gate, then ask the
agent to run it and report the result. If the gate is unknown, resolve that
with the repository maintainer rather than guessing from one test command.

The fixed task used for onboarding measurements is described in the
[evaluation guide](../evals/README.md#metrics).
