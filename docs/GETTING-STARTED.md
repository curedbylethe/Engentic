# Getting started

This guide targets five minutes from installation to a first verified task. The
time is a target, not a measured result. End-user installation requires Git and a
POSIX filesystem supporting symlinks (macOS or Linux), or Windows (NTFS junctions replace symlinks and need no administrator rights). On Windows, hooks that require bash do not run; see the harness table below. No Python or Go
toolchain is required when using Homebrew or a prebuilt release binary.

For issue and pull request workflows, use an authenticated `gh` (GitHub) or
`tea` (Gitea) for the target repository.

## Install with Homebrew

```sh
brew install curedbylethe/tap/engentic
engentic
```

The formula installs the binary in the Homebrew prefix. Start `engentic` to
choose coding agents, optional tools, and whether to install the safety hook.
Confirm to install the managed rules and skills. Run `engentic doctor`
to check the installation.

Review the preview (`engentic install --dry-run`) before applying. The
installer targets Claude Code, Codex, OpenCode, Pi, Antigravity, Muse Copilot, and Cursor by default. It leaves shell
startup files and hooks unchanged. `engentic install --apply --with-hooks`
reports optional hook snippets; it does not install them automatically. The
installer reports a `timestamp` in its apply JSON. To restore the previous
state, use `engentic rollback <timestamp>`; timestamps also name directories
under `~/.agents/backups/`. Use `--home`, `--backup-root`, and
`--ownership-file` to select non-default locations. See
[CLI reference](CLI.md) for details.

## Install from a prebuilt release

Tagged releases (`v0.4.0` and later) publish `engentic_<version>_<os>_<arch>.tar.gz` archives for
darwin/linux on amd64/arm64 and `engentic_<version>_windows_<arch>.zip` archives for Windows on amd64/arm64, plus `SHA256SUMS` and artifact attestations.
Replace `<version>` with the release number. Set `MANIFEST=checksums.txt` for
releases through v0.7.0.

```sh
VERSION="<version>"
MANIFEST="SHA256SUMS"
OS="darwin"   # or "linux"
ARCH="arm64"  # or "amd64"
gh release download "v$VERSION" --repo curedbylethe/Engentic \
  --pattern "engentic_${VERSION}_${OS}_${ARCH}.tar.gz" \
  --pattern "$MANIFEST"
```

The manifest lists every archive, so check only the entry for the archive you
downloaded with `sha256sum` on Linux or `shasum` on macOS.

```sh
ARCHIVE="engentic_${VERSION}_${OS}_${ARCH}.tar.gz"
entry="$(grep "${ARCHIVE}$" "$MANIFEST")" || {
  echo "$MANIFEST has no entry for $ARCHIVE" >&2
  exit 1
}
# Linux:
echo "$entry" | sha256sum -c -
# macOS:
echo "$entry" | shasum -a 256 -c -
```

For releases after v0.7.0, verify the archive against the reusable workflow
and the release tag.

```sh
gh attestation verify "$ARCHIVE" --repo curedbylethe/Engentic \
  --signer-workflow curedbylethe/release-infra/.github/workflows/reusable-publish-goreleaser.yml \
  --signer-digest 4cfa75c00fac9b700fabbb2a6354094e939a18bf \
  --source-ref "refs/tags/v$VERSION"
```

For releases through v0.7.0, run
`gh attestation verify "$ARCHIVE" --repo curedbylethe/Engentic`.

Extract the archive and confirm the version:

```sh
tar -xzf "$ARCHIVE"
./engentic --version
```

Run the extracted binary in your terminal to start setup. You can move it to
your `PATH` (for example `$HOME/.local/bin/engentic`) and run it as `engentic`.

```sh
./engentic
```

On Windows, download the zip shown above, verify it with
`Get-FileHash engentic_<version>_windows_<arch>.zip -Algorithm SHA256`
against the release checksum manifest. Use the attestation command for your
release above with the zip filename. Then extract the archive and double-click
`engentic.exe`. To start setup from PowerShell, run:

```powershell
Expand-Archive engentic_<version>_windows_amd64.zip -DestinationPath engentic-bin
.\engentic-bin\engentic.exe
```

Windows prerequisites: a current Windows with an NTFS user profile. No
administrator rights, developer mode, bash, Python, or Go are needed.

Setup lists supported coding agents found on PATH. If the list is empty,
install a supported agent, add it to PATH, and run setup again.
For Cursor, setup looks for `cursor` or `cursor-agent`.

Use Up and Down to move, Space to toggle a checkbox, and Enter to continue.
Press `a` to clear a full list or select every item in the current list.
Press Q to cancel. Smaller terminals and terminals without inline control
support use numbered choices.

Choose Yes at the safety hook prompt to add a check for risky commands to your
selected agents. Setup installs the hook after you confirm and backs up the
settings it edits. If the installer fails while writing a hook, it tries to
restore the settings from that backup and reports any paths it could not restore.
Rollback refuses to restore hook settings through symlinked parent directories.
If Codex asks whether to trust the hook, approve it in Codex.
Use the printed backup ID with `engentic rollback <id>` to undo that setup,
including the hook changes. Setup lists eligible skill replacements before
asking for confirmation.
If some selected agents lack Tokless support, setup asks whether to install
optional tools for the supported agents and Engentic skills and rules for all
selected agents. If Tokless cannot run for any selected agent, setup offers
to install Engentic skills and rules on their own.

## Install from a source checkout (contributors)

From a source checkout with Go 1.26+ installed, `./install.sh` builds a
temporary Go binary and forwards installer flags:

```sh
./install.sh --dry-run
./install.sh --apply
./install.sh --doctor
```

To install the `engentic` CLI onto your Go bin directory from source, run:

```sh
go install ./cmd/engentic
```

macOS quarantine note: files downloaded through a browser or received by Mail
carry a quarantine attribute, and Gatekeeper refuses to run an unnotarized
binary from a quarantined path. Releases are not notarized, so prefer
downloading with `gh` or `curl`, which do not attach the quarantine attribute.

## Harness compatibility

| Harness / Integration | Implementation Status | Automated Verification (CI & Unit Tests) | Live Runtime Verification | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Claude Code** | Implemented (`~/.claude/CLAUDE.md`, `~/.claude/skills/`, `PreToolUse` hook snippet) | Verified (installer, rollback, static audit, hook tests) | Installer/doctor and direct `one-way-door-guard.sh` ask contract verified on `v0.4.0`; live isolated-HOME turn blocked by host OAuth scoping | Guardrail hooks are opt-in via `--with-hooks`. |
| **Codex** | Implemented (`~/.codex/AGENTS.md`, `~/.agents/skills/`, `PreToolUse` `--decision deny` snippet) | Verified (installer, rollback, static audit, hook tests) | `v0.4.0` isolated-HOME `current` symlink skill discovery and `AGENTS.md` loading verified; fresh non-interactive `PreToolUse` firing unverified (see [v0.4.0 verification](RELEASE-VERIFICATION.md#v040-release)) | Codex `PreToolUse` requires `--decision deny` ([security model](SECURITY-MODEL.md)). |
| **OpenCode** | Implemented (`~/.config/opencode/AGENTS.md`, `~/.config/opencode/skills/`, TypeScript guard plugin) | Verified (installer, rollback, JSONC audit tests) | `v0.4.0` isolated-HOME (`--standalone`) `current` symlink skill discovery and `one-way-door-guard.ts` block verified | Does not load Claude/Codex `hooks.json`; uses TS plugin hook. |
| **`cmux` orchestration** | Implemented (opt-in detached worktree review dispatch via `engentic review dispatch`) | Verified (mocked `cmux` CLI + real temp git worktree tests) | No live `cmux` session run | Requires `cmux` CLI when invoked; not required for core workflows. |
| **Pi** | Implemented, core-only (`~/.pi/agent/AGENTS.md`, `~/.agents/skills/`; no safety hook and no Tokless mapping in wave 1) | Verified (installer dry-run/apply/rollback, shared-root selective uninstall, static audit) | Not verified in a live Pi session | Shares `~/.agents/skills/` with Codex; planning emits one link per skill and selective uninstall leaves shared skills while the other harness remains. `doctor` reports "no safety hook". |
| **Antigravity** | Implemented, core-only (`~/.gemini/AGENTS.md`, `~/.gemini/config/skills/`; no safety hook and no Tokless mapping in wave 1) | Verified (installer dry-run/apply/rollback, static audit) | Not verified in a live Antigravity session | No documented tool-call hook surface; hook support deferred. `doctor` reports "no safety hook". |
| **Muse** | Implemented, core-only, skills-only (`~/.copilot/skills/`; no rules file, no safety hook, no Tokless mapping in wave 1) | Verified (installer dry-run/apply/rollback, static audit) | Not verified in a live Copilot session | No settled global rules file verified from official docs, so no rules target is written. `--only github-copilot` aliases to `copilot`. `doctor` reports "no safety hook". |
| **Cursor** | Implemented, core-only, skills-only (`~/.cursor/skills/`; no rules file, no safety hook, no Tokless mapping in wave 1) | Verified (installer dry-run/apply/rollback, static audit) | Not verified in a live Cursor session | No settled global rules file verified from official docs, so no rules target is written. `doctor` reports "no safety hook". |
| **T3 Code** | Not an install target | Not applicable | Not applicable | T3 Code is a control plane over provider harnesses, not a harness itself; installs into Pi, Antigravity, Claude Code, Codex, and OpenCode surface automatically. |
| **DeepSeek Harness** | Deferred | Not applicable | Not applicable | Deferred while developer-preview with announced compatibility-breaking changes. Its surfaces (`~/.dsh/AGENTS.md`, `~/.agents/skills`) fit core-only install when stable. |

On Windows, merge the Windows hook snippet variants instead of the POSIX ones: Claude Code uses the exec-form snippet (`hook-snippet.windows.json`) and Codex uses the snippet's `commandWindows` entry. Both invoke `engentic.exe hook one-way-door` directly, so `engentic.exe` must be on `PATH`. The POSIX shell wrapper (`hooks/one-way-door-guard.sh`) still requires bash and does not run on Windows. Installation, rollback, and uninstall work without bash.

## Add the optional toolchain

Run `engentic` again to add individual tools. Setup checks for a compatible
Tokless (v1.0.19 or newer) and asks before downloading it. On Windows ARM64,
the Tokless bootstrap uses the release's x64 binary through Windows emulation.

For scripts, you can preview and apply the full toolchain for one harness.

Use OpenCode v2 for the optional toolchain. OpenCode v1 can still use the core install.

```sh
engentic install --with-tools --only codex
engentic install --with-tools --only codex --apply
engentic doctor --only codex
```

Tokless installs and configures RTK, ProjectMem, Context-Mode, and CodeGraph before engentic applies its core files. If either step fails, provider changes can remain. Use Tokless to remove provider-managed wiring. [Required flags, phase results, and doctor checks](CLI.md#optional-toolchain)

### Optional integrations

Installed global rules ([`rules/tools.md`](../rules/tools.md)) provide short selection cues and fallbacks for these tools so tasks can continue with ordinary commands when an integration is unavailable or redundant. Run `engentic doctor` to inspect static wiring and phase results; see [doctor checks](CLI.md#doctor-evidence).

| Tool / Integration | Purpose | Required? | Detection | Fallback When Unavailable |
| :--- | :--- | :--- | :--- | :--- |
| **CodeGraph** (`codegraph_explore`, `codegraph`) | Call-graph queries and [offline repository maps](#export-a-repository-map) (`engentic repo-map` in the Go CLI). | No | Map export checks `.codegraph/codegraph.db`, `codegraph`, and `sqlite3` on `PATH`. | Standard file search and read tools. Map export reports missing prerequisites. |
| **Context Mode** (`ctx_*`) | Sandbox execution and indexing for large logs or multi-source analysis. | No | MCP tool presence in harness. | Standard host read/search commands. |
| **Project Memory** (`projectmem`) | Cross-session issue, attempt, fix, and decision log ([persistence limits](PROJECTMEM-PERSISTENCE.md)). | No | MCP tool presence in harness. | The repository decision log (`engentic decide`), plan directory artifacts (`HANDOFF.md`) and git history. |
| **Ponytail** (`ponytail-review`) | On-demand simplicity/bloat review discipline. | No | Skill/plugin presence in harness. | Built-in `engentic-review` and `rules/core.md` simplicity principles. |
| **RTK** (`rtk`) | Reduces shell command output. | No | Static hook or plugin check after `--with-tools`. | Ordinary shell output. |
| **Tokless** (`tokless`) | Provider for `install --with-tools` and optional CodeGraph indexing helper (`tokless index`). | No | CLI presence on `PATH`. | Skip indexing or run `codegraph init` manually. |
| **Watch Out Kitty** (`wok`) | Read-only host process and stale dev-service telemetry (`engentic audit env`). | No | `wok` CLI lookup on `PATH`. | `engentic audit env` reports `wok` unavailable and still runs git worktree and lock checks. |
| **Aporia** (`curedbylethe/Aporia`) | Opt-in upstream design system pinned by commit SHA ([Aporia bridge](../contracts/APORIA-BRIDGE.md)). | No | Explicit `Design: Aporia` in `.agents/workflow.md` or an explicit user request. | Neutral styling and standard project design rules; Aporia is never applied unless opted in. |
| **Vale** (`vale`) | Local prose suggestions for Markdown. | No | `vale --version` reports a compatible 3.x release (3.30.0 or later). | Normal editorial review. |

## Export a repository map

The Go CLI uses an existing CodeGraph index to generate a self-contained HTML report. Install CodeGraph and a `sqlite3` CLI with `-json` support, then run this from an indexed checkout:

```sh
engentic repo-map
```

If the index is missing, run `codegraph init` in the target checkout first. Pass a checkout path to map another repository. The command opens the index read-only and prints the path to a private temporary report.

Some macOS system SQLite builds cannot open a read-only WAL index after CodeGraph closes it. If SQLite reports `unable to open database file` for an accessible WAL index, put a SQLite build with read-only WAL support, such as Homebrew's `sqlite`, first on `PATH`.

```sh
engentic repo-map /path/to/checkout -o /path/to/map.html --theme neutral
```

An explicit output path requires `--force` to replace an existing file. The report has mode `0600`. The default theme is `auto`, which uses the Aporia palette when the checkout's `.agents/workflow.md` declares `Design: Aporia`. Use `--theme aporia` or `--theme neutral` to select a palette directly.

## Initialize a repository with the CLI

Change to the target repository. Keep the same shell for this workflow. Create
a private directory outside the repository and save the read-only discovery
proposal there. If either command fails, stop and clean up any directory created.

```sh
proposal_dir="$(mktemp -d /tmp/engentic-init.XXXXXXXXXX)" &&
  engentic init --root . > "$proposal_dir/original.json" &&
  cat "$proposal_dir/original.json"
```

Review `facts`, `candidates`, `unknowns`, `conflicts`, and `overlay.text`.
Candidates are not verified policy. If `status` is `no-overlay-needed`, no
overlay was proposed; do not apply that proposal directly.

If you want to add confirmed policy, write the intended UTF-8 overlay text to
`"$proposal_dir/overlay.md"`, then prepare a new proposal from the original evidence.

```sh
engentic init --root . --prepare "$proposal_dir/original.json" \
  --overlay-file "$proposal_dir/overlay.md" > "$proposal_dir/prepared.json" &&
  cat "$proposal_dir/prepared.json"
```

Review the final `overlay.text`, `overlay.sha256`, and `proposal_digest`. After
you approve those exact bytes and digests, apply the reviewed proposal:

```sh
engentic init --root . --apply "$proposal_dir/prepared.json"
```

To apply an unchanged discovery proposal instead, review its text and digests,
then run `engentic init --root . --apply "$proposal_dir/original.json"`. Apply creates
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
| Claude Code | `/engentic-init` | No live run |
| Codex | `$engentic-init` | Legacy `project-init` had one isolated v0.2.0 live run |
| OpenCode | Ask the agent to use the `engentic-init` skill | No live run |

Deterministic installer tests verify skill links in each installed harness location.
See the [release verification record](RELEASE-VERIFICATION.md) for runtime evidence.

The skill stops if the repository already has an overlay. It uses discovery as
the baseline and reads relevant repository docs and referenced configuration
for additional context. It labels supplemental sources and asks about
consequential choices that remain unresolved, including an unclear verification
gate. It also exposes optional `Docs` (`Prose feedback` for Vale) and `Tools`
(`ProjectMem: off | local`) policy choices from supplemental context without
installing tools or running `pjm init`. The skill shows the final overlay and
digests for approval before using
the shared create-only writer. It performs no remote action or global
configuration change.

## Research a feature

Use the installed `engentic-research` skill to understand an external
implementation before deciding if its mechanism fits your project. You can
start without an issue, plan, workflow overlay, or target repository.

| Harness | Invocation | Runtime verification |
| :------ | :--------- | :------------------- |
| Claude Code | `/engentic-research` | No live run |
| Codex | `$engentic-research` | Legacy `research-feature` had preliminary F7 sessions on a pre-release revision, and preliminary uncued F12 sessions on the `v0.5.2` text ([report](../evals/baselines/research-uncued-v0.5.2.md)) |
| OpenCode | Ask the agent to use the `engentic-research` skill | No live run |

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
`Sources:`, `Status:`, and `Issues:` lines; `engentic-issue` and `engentic-plan`
maintain the issue links. See the
[artifact rules](../contracts/WORKFLOW.md#9-research-optional) for path
resolution, the template, and existing report handling.

Visualizations are optional. The skill keeps
repositories read-only and requires explicit
authorization for any behavioral experiment. It checks source authorization,
revision, and licensing before recommending reuse. The methodology supports
independently written recommendations. Formal clean-room compliance is outside
its scope. See the [source research contract](../contracts/SOURCE-RESEARCH.md)
and [optional integration fallbacks](#optional-integrations).

## Engineering lifecycle

```mermaid
flowchart LR
    I["1. Issue Intake<br/>/engentic-issue"] --> P["2. Planning<br/>/engentic-plan"]
    F["Read-only research<br/>/engentic-research"] -.-> P
    D["Root-cause debug<br/>/engentic-debug"] -.-> P
    P --> V1["Deterministic Check<br/>engentic validate check-plan"]
    V1 --> IM["3. Implementation<br/>/engentic-implement"]
    IM --> R["4. Independent Review<br/>/engentic-review"]
    R --> A["5. Remediation<br/>/engentic-remediate"]
    A --> R
    R --> RL["Read-only Readiness<br/>/engentic-release"]
    RL --> H["6. Human / CI Release<br/>(never automated)"]
```

For small, single-PR changes, `/engentic-patch` runs a bounded fast lane and escalates to `/engentic-plan` if scope grows. The fast lane is for work whose files can all be named before editing; security-sensitive, public-contract, migration and irreversible changes stop and ask first.

The fast lane resolves the scope note from the issue reference or a kebab-case slug for a free-text task. For a new task, it creates a branch from a clean working tree before writing the note or editing source files. When resuming, it uses the branch recorded in the scope note.

Use `/engentic-debug` for read-only-by-default root-cause investigation and sibling-copy sweeps before editing code. Use `/engentic-release` for read-only release readiness assessment (`GO` / `NO-GO`) while deterministic CI (`.github/workflows/release.yml`) owns actual publishing.

Run `/engentic-review` and `/engentic-remediate` on fast-lane changes using the scope note as the review target. `engentic-review` also supports standalone plan-free review of working-tree changes, pull requests, Git reference ranges, and targeted files or subsystems while keeping planned/fast-lane target resolution mandatory whenever an issue or orchestrator expects one.

For inline working-tree findings, fix the findings directly and repeat the same review scope. Use `/engentic-remediate` when a matching report or PR review comment is available and the checkout is clean on the required branch.

Legacy skill names remain available as deprecated compatibility aliases; see [Skills reference](SKILLS.md) for the complete mapping and cross-harness implicit-invocation limitations (OpenCode, Pi, and Antigravity do not honor per-skill frontmatter suppression).

For either target, the review matrix names each claim's origin and the revision behind each check. A stale result needs a fresh check or proof that later changes leave it valid. The report also records up to eight investigated leads.

When a second full review is selected, both reviewers receive the same requirements and revision in fresh read-only contexts. Their findings stay hidden until both finish and are reconciled into one verified report that preserves supported one-sided findings.

Review effort follows potential harm, blast radius and verification gaps. Routine changes keep one review when review is due. An important known gap gets one bounded focused pass, and a disputed existing finding gets a counterexample check rather than another whole-change search. Critical exposure selects the independent full-review path when authorized, while a narrow destructive path needs concrete recovery evidence even if reviewers agree.

The [workflow contract](../contracts/WORKFLOW.md) defines the lifecycle rules.
The [plan format](../contracts/PLAN-FORMAT.md) defines the artifacts shared
across stages. The [concise plan example](examples/concise-plan.md) shows a
short index, two executable stages, and a comparison across the files
implementation reads. See the [CLI reference](CLI.md#command-map) for Git-root
plan resolution and read-only lookup of legacy remote-keyed plans.

## Run end-to-end with `/engentic-engineer`

From a project session, ask `Engineer #123` or give a task description.

Use the installed `engentic-engineer` skill when one request should carry through
intake, routing, planning, implementation, and optional review. It delegates to
the canonical lifecycle skills rather than replacing them.

| Harness | Invocation | Runtime verification |
| :------ | :--------- | :------------------- |
| Claude Code | `/engentic-engineer` | No live run |
| Codex | `$engentic-engineer` | No live run |
| OpenCode | Ask the agent to use the `engentic-engineer` skill | No live run |

It reports exactly one outcome: `No change needed / Existing solution
available`, `Implementation complete (local, no PR)`, `PR opened — independent
review passed`, `PR opened — awaiting separate review`, or `Blocked /
Escalated`. It proceeds with reversible choices the task leaves open and
records them and their rejected alternatives for review. New dependencies,
external services, licensing or security obligations, and unauthorized one-way
actions require approval. If nobody can answer, it uses an authorized reversible option
that meets the task when available. It files at most one duplicate-checked
issue for a free-text task. It never merges, deploys, force-pushes, or bypasses
protections.

### Practical composition smoke checklist

Run these by hand in one harness on a scratch repository. Each checks a routing
or handoff rule; none needs a multi-model benchmark.

- **Fast lane.** Ask for a bounded, non-security change in one or two files. The
  agent routes to `/engentic-patch`. With an isolated reviewer, the orchestrator
  takes over at the verified commit and opens the PR after review clears blocking findings.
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
  public default change discovered during fast-lane work, stops that work.

## Write project documentation

When your harness has Engentic rules installed, ask the agent to write or
update a README or technical document. The rules direct it to
`engentic-document`. In a skills-only setup, invoke `engentic-document`
directly. The skill follows your project's instructions, keeps first-use steps
in the README, and puts detailed reference in your existing docs. It checks
claims, examples, and links against the project.

## Check prose with Vale

When a compatible Vale binary is installed, project documentation gets local,
advisory feedback from Engentic's baseline. Set `Prose feedback` under `Docs` in
`.agents/workflow.md` to select a trusted project config or disable automatic
checks with `none`; `engentic-init` exposes these choices during onboarding. For
plans, opt in or request feedback. See the
[Vale configuration and commands](../contracts/PROSE-LINT.md).

## First verified task

Ask the agent to make a small, specific change in the target repository. Confirm
which command is the repository's complete verification gate, then ask the
agent to run it and report the result. If the gate is unknown, resolve that
with the repository maintainer rather than guessing from one test command.

The fixed task used for onboarding measurements is described in the
[evaluation guide](../evals/README.md#metrics).
