# Getting started

This guide walks from a clean machine to one completed, verified task, then explains what setup changes, where artifacts live, and how optional features work. No Python or Go toolchain is required when using Homebrew or a prebuilt release binary.

## Quickstart: your first verified task

### 1. Check prerequisites

- **Local tasks:** `git`, at least one supported coding agent on `PATH`, and macOS, Linux (POSIX filesystem supporting symlinks), or Windows with an NTFS user profile (NTFS junctions replace symlinks and require no administrator rights, Developer Mode, Bash, Python, or Go).
- **Remote issue and pull request workflows (optional):** authenticated `gh` (`gh auth status`) for GitHub or `tea` (`tea login list`) for Gitea, plus push access to the repository. Local-only tasks work without forge authentication.

Interactive setup detects these executables on `PATH`: `claude` (Claude Code), `codex` (Codex), `opencode` or `opencode-native` (OpenCode), `pi` (Pi), `agy` or `antigravity` (Antigravity), `copilot` (Muse Copilot), and `cursor-agent` or `cursor` (Cursor).

### 2. Install `engentic`

#### Install with Homebrew

On macOS or Linux with Homebrew:

```sh
brew install curedbylethe/tap/engentic
```

#### Install from a prebuilt release

Tagged releases publish `engentic_<version>_<os>_<arch>.tar.gz` archives for `darwin` and `linux` (`amd64` and `arm64`), `engentic_<version>_windows_<arch>.exe` standalone executables for Windows (`amd64` and `arm64`), matching `engentic_<version>_windows_<arch>.zip` archives (with `LICENSE`, `NOTICE`, and dependency `LICENSES/`), a `SHA256SUMS` manifest, and GitHub artifact attestations. Releases through `v0.7.0` use `checksums.txt` instead of `SHA256SUMS`.

Find the latest version number on [GitHub Releases](https://github.com/curedbylethe/Engentic/releases/latest).

**macOS and Linux (direct download without `gh`):**

Pick `OS` (`darwin` or `linux`) and `ARCH` (`arm64` for Apple Silicon or ARM64 Linux; `amd64` for Intel/x86_64):

```sh
VERSION="1.0.1"  # Replace with the latest release tag without the leading "v"
MANIFEST="SHA256SUMS"
OS="darwin"      # or "linux"
ARCH="arm64"     # or "amd64"
ARCHIVE="engentic_${VERSION}_${OS}_${ARCH}.tar.gz"
BASE_URL="https://github.com/curedbylethe/Engentic/releases/download/v${VERSION}"

curl -fLO "${BASE_URL}/${ARCHIVE}" &&
  curl -fLO "${BASE_URL}/${MANIFEST}"
```

Verify the SHA-256 checksum, then extract the binary, install it onto a directory in your `PATH`, and confirm the version. Every step is chained with `&&` so a missing manifest entry or checksum mismatch stops before `tar`, `install`, or `engentic` runs, even when `set -e` is off.

*macOS:*

```sh
{ [ -n "${ARCHIVE:-}" ] && entry="$(grep "  ${ARCHIVE}$" "$MANIFEST")" || {
  echo "${MANIFEST:-SHA256SUMS} has no entry for ${ARCHIVE:-<unset ARCHIVE>}" >&2
  false
}; } &&
  printf '%s\n' "$entry" | shasum -a 256 -c - &&
  tar -xzf "$ARCHIVE" &&
  mkdir -p "$HOME/.local/bin" &&
  install -m 0755 engentic "$HOME/.local/bin/engentic" &&
  export PATH="$HOME/.local/bin:$PATH" &&
  engentic --version
```

*Linux:*

```sh
{ [ -n "${ARCHIVE:-}" ] && entry="$(grep "  ${ARCHIVE}$" "$MANIFEST")" || {
  echo "${MANIFEST:-SHA256SUMS} has no entry for ${ARCHIVE:-<unset ARCHIVE>}" >&2
  false
}; } &&
  printf '%s\n' "$entry" | sha256sum -c - &&
  tar -xzf "$ARCHIVE" &&
  mkdir -p "$HOME/.local/bin" &&
  install -m 0755 engentic "$HOME/.local/bin/engentic" &&
  export PATH="$HOME/.local/bin:$PATH" &&
  engentic --version
```

Add `export PATH="$HOME/.local/bin:$PATH"` to your shell startup file if `$HOME/.local/bin` is not already on `PATH`.

*macOS quarantine note:* files downloaded through a browser or Mail carry a quarantine attribute, and Gatekeeper blocks unnotarized binaries from quarantined paths. Releases are not notarized, so prefer `curl` or `gh`, which do not attach the quarantine attribute.

*(Optional, if `gh` is installed)* Verify the GitHub artifact attestation on `"$ARCHIVE"` (or the downloaded Windows `.exe`) **before** extracting or launching the binary. For releases through `v0.7.0`, omit the `--signer-*` and `--source-ref` flags:

```sh
gh attestation verify "$ARCHIVE" --repo curedbylethe/Engentic \
  --signer-workflow curedbylethe/release-infra/.github/workflows/reusable-publish-goreleaser.yml \
  --signer-digest 3706a3f4c7e9c432612aa397995cc427269566e7 \
  --source-ref "refs/tags/v$VERSION"
```

**Windows (direct download without `gh`):**

Pick `amd64` for x64 PCs or `arm64` for ARM64 PCs. The `& { ... }` block sets `$ErrorActionPreference = "Stop"` locally and stops before launching the executable if the download, manifest entry check, or SHA-256 comparison fails:

```powershell
& {
  $ErrorActionPreference = "Stop"
  $version = "1.0.1" # Replace with the latest release tag without the leading "v"
  $arch = "amd64"    # or "arm64"
  $file = "engentic_${version}_windows_${arch}.exe"
  $base = "https://github.com/curedbylethe/Engentic/releases/download/v${version}"

  Invoke-WebRequest -Uri "$base/$file" -OutFile $file
  Invoke-WebRequest -Uri "$base/SHA256SUMS" -OutFile "SHA256SUMS"

  $entries = @(Select-String -Path "SHA256SUMS" -Pattern "^[0-9a-fA-F]{64}  $([regex]::Escape($file))$")
  if ($entries.Count -ne 1) {
    throw "Expected one SHA256SUMS entry for $file, found $($entries.Count)"
  }
  $expected = ($entries[0].Line -split '\s+')[0].ToLower()
  $actual = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLower()
  if ($actual -ne $expected) {
    throw "SHA-256 mismatch for $file (expected '$expected', got '$actual')"
  }
  & ".\$file" --version
}
```

Only after the SHA-256 check succeeds, double-click `engentic_<version>_windows_<arch>.exe` to start interactive setup, or launch `& ".\engentic_<version>_windows_<arch>.exe"` from PowerShell. Review the setup summary and enter `y` to confirm. On Windows this copies the executable to `$HOME\.local\engentic\bin\engentic.exe` and adds that folder to your user PATH without administrator privileges. Open PowerShell from the Start menu and run `engentic --version` and `engentic doctor`. If a newly launched shell still inherits an older PATH, sign out and back in. If an older release only offers ZIPs, verify the ZIP the same way, extract it, and run `engentic.exe`. The matching `.zip` contains the same executable plus `LICENSE`, `NOTICE`, and dependency `LICENSES/`.

If `gh` is installed, run the `gh attestation verify` command above with `engentic_<version>_windows_<arch>.exe` in place of `"$ARCHIVE"` before launching it.

### 3. Select and configure your coding agent

Run `engentic` in a terminal (or double-click the Windows executable).

- Use **Up** and **Down** to move, **Space** to toggle checkboxes, **a** to select or clear every item in the current list, **Enter** to continue, and **q** to cancel. Smaller terminals or terminals without inline control use numbered prompts.
- Choose the coding agent you want to configure. At the optional-tool picker, press Enter with nothing selected to install core rules and skills only. For selected tools, setup uses Tokless to install and configure them for supported agents and asks before installing Tokless if needed.
- Setup lists any eligible colliding skills it will replace before asking for confirmation. If some selected agents lack Tokless support, setup asks whether to install optional tools for the supported subset and Engentic skills and rules for all selected agents.
- To preview without writing files or run non-interactively, use `engentic install --dry-run --only codex` and `engentic install --apply --only codex`. Valid `--only` IDs are `claude-code`, `codex`, `opencode`, `pi`, `antigravity`, `copilot` (alias `github-copilot`), and `cursor`.

Interactive setup leaves hook configuration untouched. If `engentic doctor` reports legacy hooks from an older install, see [migrating from the legacy safety hook](SECURITY-MODEL.md#migrating-from-the-legacy-safety-hook).

### 4. Run `engentic doctor`

```sh
engentic doctor
```

Use `--verbose` for complete check details or `--json` for scripts. Exit code `0` means `ok` (including warnings); `1` means a failed or incomplete check; `2` means invalid flags.

A passing `doctor` run proves that files, managed rule blocks, skill links, and release assets are wired on disk and checks for `PATH` shadowing and legacy safety hooks. It does **not** launch an agent session, verify model authentication, or prove live agent adherence.

### 5. Start a fresh agent session in a suitable repository and run a task

Choose an existing Git repository that meets these conditions:

- At least one commit on a branch and a clean working tree (`git status`).
- A `README.md` or rules file (`AGENTS.md`, `CLAUDE.md`, or `CONTRIBUTING.md`) at the repository root.
- A runnable test or verification command.

No `.agents/workflow.md` initialization is required for a first task. Start a **fresh** agent session after installing so the harness loads the newly installed rules and skills.

Run the concrete local task shown in the [README `Use` section](../README.md#use) — for example `/engentic-engineer` in Claude Code, `$engentic-engineer` in Codex, or asking OpenCode or Pi to use the `engentic-engineer` skill. Choose a small, non-security-sensitive task appropriate to your repository that qualifies for Engentic's fast lane (such as the list-pagination boundary fix in `README.md`, or an equivalent sorting or formatting edge case), include a focused regression test, and ask the agent to keep the change local without opening a PR. (For the separate onboarding benchmark fixture, see [`evals/README.md`](../evals/README.md#metrics).)

If you want to work from an existing forge issue and open a pull request, authenticate `gh` or `tea` first and pass the issue reference (for example `/engentic-engineer #42` or `$engentic-engineer #42`).

### 6. Inspect the result

From a terminal inside the repository, inspect the records Engentic created outside Git:

```sh
engentic status
engentic decide list
engentic record <task>
```

Replace `<task>` with the branch name, task slug, or issue reference shown by `engentic status`.

- `engentic status` shows the recorded task, branch match, local plan or `FASTLANE/` scope-note path, latest review counts (`blocking`, `criteria_not_met`), unconfirmed fixes, and files changed since review.
- `engentic decide list` shows the repository's append-only `DECISIONS.md` entries with rationale and rejected alternatives (trivial tasks append nothing).
- `engentic record <task>` writes a private offline preview `<task>.eng.html` beside the plan or scope note. Use `--check` to inspect privacy findings without writing HTML, and `--share` to generate a checked copy before sharing.

To see a completed, privacy-reviewed record without running a release task yourself, download [`issue-82.eng.html`](https://github.com/user-attachments/files/36882414/issue-82.eng.html) from [PR #258](https://github.com/curedbylethe/Engentic/pull/258) and open it offline in a browser, or inspect the repository-hosted Markdown plan example in [`docs/examples/concise-plan.md`](examples/concise-plan.md).

## What setup modifies, where data lives, and workflow boundaries

### Global directories modified by `engentic install`

| Location | Purpose | Override |
| :--- | :--- | :--- |
| `~/.agents/engentic/releases/<version>-<digest12>/` | Immutable materialized copy of embedded `skills/`, `contracts/`, `rules/`, `schemas/`, and `adapters/`. | `--home` |
| `~/.agents/engentic/current` | Link to the active release directory (POSIX symlink; NTFS junction on Windows). | `--home` |
| `~/.agents/engentic/{contracts,rules,schemas}` | Stable links pointing through `current`. | `--home` |
| `~/.agents/engentic-ownership.json` | Ownership manifest (schema version 2) tracking managed files, links, and optional Tokless expectations. | `--ownership-file` |
| `~/.agents/backups/<timestamp>/` | Owner-only (`0700`/`0600` on POSIX; profile ACLs on Windows) SHA-256 backups for rollback. | `--backup-root` |
| Global rule files (delimited block only) | `~/.claude/CLAUDE.md`, `$CODEX_HOME/AGENTS.md` (default `~/.codex/AGENTS.md`), `$XDG_CONFIG_HOME/opencode/AGENTS.md` (default `~/.config/opencode/AGENTS.md`), `~/.pi/agent/AGENTS.md`, `~/.gemini/AGENTS.md`. Not written for skills-only harnesses (Muse Copilot, Cursor). | `--home`, `--only`, `CODEX_HOME`, `XDG_CONFIG_HOME` |
| Skill link directories | 15 `engentic-<verb>` entries in `~/.claude/skills/`, `~/.agents/skills/` (shared by Codex and Pi), `$XDG_CONFIG_HOME/opencode/skills/` (default `~/.config/opencode/skills/`), `~/.gemini/config/skills/`, `~/.copilot/skills/`, `~/.cursor/skills/`. | `--home`, `--only`, `XDG_CONFIG_HOME` |

Scripted `engentic install` leaves shell startup files, PATH, and repository files untouched. The guided Windows setup confirmation includes the per-user PATH change described above.

### Existing Markdown files and folder limitations

- **Global rule files:** Install and uninstall update only the text between `<!-- engentic:managed-rules:start -->` and `<!-- engentic:managed-rules:end -->`, preserving user text and LF/CRLF line endings outside the block. Marker lines require LF, CRLF, or CR line endings (see [CLI reference](CLI.md#installation-store-and-developer-wrapper)). Symlinked or directory targets at a rule path are refused. Repository-local rules files and folders (such as `AGENTS.md`, `.cursor/rules/`, or `.claude/rules/`) are never edited by `engentic install`.
- **Skill folders:** Unrelated skills in a harness `skills/` directory are left untouched. Colliding `engentic-<verb>` directories or symlinks can be replaced with backup via interactive setup or `engentic install --migrate`. Regular flat files (such as a standalone Markdown file placed at a skill path) are refused and must be moved aside manually.
- **`engentic init` offline discovery:** Reads only allowlisted root Markdown files (`README.md`, `AGENTS.md`, `CONTRIBUTING.md`), manifests, and workflow YAML text lines — not Markdown files inside subfolders such as `docs/`. The `engentic-init` agent skill reads referenced docs as supplemental context outside fingerprinted discovery evidence.
- **`engentic record` file allowlist:** Includes only allowlisted task files in the plan folder. Extra Markdown files or tool logs sitting in that folder stay excluded. Pass `--summary FILE` to supply an author summary (up to 200 words) that replaces the opening summary, and pass `--research <slug>` to include a linked report from `<namespace>/RESEARCH/<slug>.md`.

### Where local plans, decisions, and records live

All workflow artifacts stay outside Git in the plan namespace `<plan-root>/<repo>-<root12>/`:

- Default `<plan-root>`: `~/.agents/plans/`.
- Override: set `ENGENTIC_PLAN_DIR` to store plans, `DECISIONS.md`, `FASTLANE/`, `RESEARCH/`, and generated `.eng.html` / `.record-decisions.json` files elsewhere. The legacy `$HOME/.opencode/plan/` directory is not consulted.
- Lookup uses the repository's Git root commit suffix (`<root12>`), so renaming or moving a checkout keeps its records linked. See [plan lookup and maintenance](CLI.md#plan-lookup-and-maintenance).

### Preview, inspect, undo, and uninstall

| Action | Command |
| :--- | :--- |
| Preview changes with unified diff | `engentic install --dry-run` (add `--full-diff` or `--only <harness>`) |
| Check static configuration health | `engentic doctor` (`--verbose`, `--json`) or `engentic audit` |
| Undo an apply (reverse-chronological order) | `engentic rollback <timestamp>` (timestamp appears in apply output and under `~/.agents/backups/`) |
| Remove managed rules, links, releases, and verified legacy hooks | `engentic uninstall` (add `--only <harness>` for selective removal) |
| Remove optional Tokless-installed tools | `tokless disable --uninstall` (managed outside Engentic rollback) |

On Windows, ownership records and backups use native absolute paths (case-folded with drive volumes); do not copy them between POSIX and Windows installs.

### Workflow vs. security boundary, issues, PRs, and merging

- **Workflow, not a sandbox:** Engentic provides workflow discipline, dry-run/backup/rollback for installs, read-only defaults for `init` and `release`, and offline redaction plus approval manifests for session digests. It does **not** provide OS sandboxing, tamper-proof command authorization, or bypass prevention. The built-in regex safety hook is retired. See [Execution safety contract](SECURITY-MODEL.md#execution-safety-contract).
- **When issues and pull requests are created:** Read-only skills (`engentic-research`, `engentic-debug`, `engentic-plan`, `engentic-review`, `engentic-release`, `engentic-audit`, `engentic-eval`) never push branches or open PRs. `engentic-issue` files forge issues when requested, and `engentic-engineer` files at most one duplicate-checked issue for unfiled planned work when the overlay permits. `engentic-patch`, `engentic-implement`, and `engentic-engineer` push branches and open PRs on authenticated forge remotes unless told to keep work local.
- **Human merge ownership:** No skill merges pull requests, approves reviews, deploys, force-pushes published commits, bumps `VERSION`, creates tags, or publishes releases. Merging stays with a human, and publishing stays in deterministic CI.

## Harness compatibility

| Harness / Integration | Implementation Status | Automated Verification (CI & Unit Tests) | Live Runtime Verification | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Claude Code** | Implemented (`~/.claude/CLAUDE.md`, `~/.claude/skills/`) | Verified (installer, rollback, static audit) | No automated live run (install/doctor verified; v0.4.0 isolated-HOME run blocked on macOS Keychain auth) | Doctor reports legacy Claude hooks for migration. |
| **Codex** | Implemented (`~/.codex/AGENTS.md`, `~/.agents/skills/`) | Verified (installer, rollback, static audit) | Historical isolated macOS runs through v0.5.2 (not run on v1.0.1 or Windows) | Doctor reports legacy Codex hooks for migration. |
| **OpenCode** | Implemented (`~/.config/opencode/AGENTS.md`, `~/.config/opencode/skills/`) | Verified (installer, rollback, JSONC audit) | Historical isolated macOS runs through v0.8.0 (not run on v1.0.1 or Windows) | Remove separately installed legacy plugins with the migration guide. |
| **`cmux` orchestration** | Implemented (opt-in detached worktree review dispatch via `engentic review dispatch`) | Verified (mocked `cmux` CLI + real temp git worktree tests) | No live `cmux` session run | Requires `cmux` CLI when invoked; not required for core workflows. |
| **Pi** | Implemented, core-only (`~/.pi/agent/AGENTS.md`, `~/.agents/skills/`; no safety hook and no Tokless mapping in wave 1) | Verified (installer dry-run/apply/rollback, shared-root selective uninstall, static audit) | Not verified in a live Pi session | Shares `~/.agents/skills/` with Codex; planning emits one link per skill and selective uninstall leaves shared skills while the other harness remains. |
| **Antigravity** | Implemented, core-only (`~/.gemini/AGENTS.md`, `~/.gemini/config/skills/`; no safety hook, and no Tokless mapping in wave 1) | Verified (installer dry-run/apply/rollback, static audit) | Not verified in a live Antigravity session | Antigravity documents tool-call hooks (`PreToolUse`/`PostToolUse` in `hooks.json`); Engentic does not install an Antigravity safety-hook adapter. |
| **Muse** | Implemented, core-only, skills-only (`~/.copilot/skills/`; no rules file, no safety hook, no Tokless mapping in wave 1) | Verified (installer dry-run/apply/rollback, static audit) | Not verified in a live Copilot session | No settled global rules file verified from official docs, so no rules target is written. `--only github-copilot` aliases to `copilot`. |
| **Cursor** | Implemented, core-only, skills-only (`~/.cursor/skills/`; no rules file, no safety hook, no Tokless mapping in wave 1) | Verified (installer dry-run/apply/rollback, static audit) | Not verified in a live Cursor session | No settled global rules file verified from official docs, so no rules target is written. |
| **T3 Code** | Not an install target | Not applicable | Not applicable | T3 Code is a control plane over provider harnesses, not a harness itself; installs into Pi, Antigravity, Claude Code, Codex, and OpenCode surface automatically. |
| **DeepSeek Harness** | Deferred | Not applicable | Not applicable | Deferred while developer-preview with announced compatibility-breaking changes. Its surfaces (`~/.dsh/AGENTS.md`, `~/.agents/skills`) fit core-only install when stable. |

See the [release verification record](RELEASE-VERIFICATION.md) for the exact scope of CI checks, native binary smoke tests, and historical live runs. On Windows, older Claude Code and Codex hook configurations can still call `engentic.exe hook one-way-door`; review them with `engentic doctor`. Installation, rollback, and uninstall work without Bash.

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

For small, single-PR changes, `/engentic-patch` runs a bounded fast lane and escalates to `/engentic-plan` if scope grows. The fast lane is for work whose files can all be named before editing; security-sensitive, public-contract, migration, and irreversible changes stop and ask first. It resolves the scope note from the issue reference or a kebab-case slug, creates a branch from a clean working tree before writing the note or editing source files, and resumes using the recorded `Branch:` header.

Use `/engentic-debug` for read-only-by-default root-cause investigation and sibling-copy sweeps before editing code. Use `/engentic-release` for read-only release readiness assessment (`GO` / `NO-GO`) while deterministic CI (`.github/workflows/release.yml`) owns actual publishing.

Run `/engentic-review` and `/engentic-remediate` on fast-lane changes using the scope note as the review target. `engentic-review` also supports standalone plan-free review of working-tree changes, pull requests, Git reference ranges, and targeted files or subsystems while keeping planned/fast-lane target resolution mandatory whenever an issue or orchestrator expects one. For inline working-tree findings, fix them directly and repeat the same review scope; use `/engentic-remediate` when a matching report or PR review comment exists and the checkout is clean on the required branch.

For either target, the review matrix names each claim's origin and the revision behind each check. A stale result needs a fresh check or proof that later changes leave it valid. The report also records up to eight investigated leads. When a second full review is selected, both reviewers receive the same requirements and revision in fresh read-only contexts, keeping findings hidden until both finish and reconciling them into one verified report.

Review effort follows potential harm, blast radius and verification gaps. Routine changes keep one review when review is due. An important known gap gets one bounded focused pass, and a disputed existing finding gets a counterexample check rather than another whole-change search. Critical exposure selects the independent full-review path when authorized, while a narrow destructive path needs concrete recovery evidence even if reviewers agree.

The [workflow contract](../contracts/WORKFLOW.md), [plan format](../contracts/PLAN-FORMAT.md), [concise plan example](examples/concise-plan.md), and [skills reference](SKILLS.md) define the lifecycle artifacts and canonical skills.

### Outcomes for `engentic-engineer`

`engentic-engineer` delegates to the canonical lifecycle skills and reports one outcome: `No change needed / Existing solution available`, `Implementation complete (local, no PR)`, `PR opened — independent review passed`, `PR opened — awaiting separate review`, or `Blocked / Escalated`. Reversible choices the task leaves open proceed and appear in the decision log and final report; new dependencies, external services, licensing or security obligations, and unauthorized one-way actions stop and ask.

### Practical composition smoke checklist

Run these by hand in one harness on a scratch repository. Each checks a routing or handoff rule without a multi-model benchmark.

- **Fast lane.** Ask for a bounded, non-security change in one or two files. The agent routes to `/engentic-patch`. With an isolated reviewer, the orchestrator takes over at the verified commit and opens the PR after review clears blocking findings.
- **No-code exit.** Ask for behavior the repository already provides. The agent reports `No change needed / Existing solution available` and edits nothing.
- **Continuous plan.** Ask for a change with real coupling. The agent plans, passes `check-plan`, implements without a second prompt, then either reviews in a clean context or opens the pull request for separate review.
- **Trade-off stop.** Ask for a capability whose obvious route adds a dependency. The agent presents options including a dependency-free one, recommends one, and waits for your approval before planning.
- **Scope-growth handoff.** Grow a fast-lane task past its assumed scope without crossing a hard stop. The agent records `Reason: scope-growth` and continues into planning with the branch. A hard-stop trigger, such as a secret or a public default change, stops that work.

### Research a feature

Use the installed `engentic-research` skill to understand an external implementation before deciding whether its mechanism fits your project. No issue, plan, workflow overlay, or target repository is required. Invoke it with `/engentic-research` (Claude Code), `$engentic-research` (Codex), or by asking in plain language (OpenCode and other harnesses).

Short Q&A stays in the conversation. Research ending in a recommendation or issue candidates for a target repository saves a report in the canonical plan namespace's `RESEARCH/<kebab-slug>.md`, starting with `Question:`, `Target:`, `Sources:`, `Status:`, and `Issues:` lines. See [artifact rules](../contracts/WORKFLOW.md#9-research-optional) and the [source research contract](../contracts/SOURCE-RESEARCH.md).

## Write project documentation

For a standalone writing task, ask the agent to write or update a README or technical document. In a skills-only setup, invoke `engentic-document` directly. Name the audience and say which sections the agent may reorganize.

During engineering work, Engentic checks which instructions readers need and what your project requires. A new install command changes the README. A file format change may need only a reference update and a release note. If existing guidance still works and no update is required, Engentic leaves it alone. The agent checks changed claims, examples, and links against the project.

## Policy recipes and repository overlay

Engentic does not ship an enforced execution-policy bundle installer. Instead, it separates enforcement (owned by your harness and forge) from optional repository policy files:

- **Native harness permissions and sandboxes:** copy and adapt vendor-checked recipes for all seven harnesses in [native permission and sandbox recipes](SECURITY-MODEL.md#native-permission-and-sandbox-recipes) and [server-side controls](SECURITY-MODEL.md#server-side-controls).
- **Repository workflow overlay (`.agents/workflow.md`, optional):** useful when a repository has a non-obvious or multi-step verification gate, Gitea or custom tracker labels, stricter escalation or review rules, prose checks, ProjectMem policy, or opt-in design rules. See the [overlay template](../contracts/OVERLAY-TEMPLATE.md).
- **Prose checks with Vale (optional):** when a compatible Vale binary (3.x, 3.30.0 or later) is installed, project documentation gets advisory feedback from Engentic's bundled baseline. Set `Prose feedback` under `Docs` in `.agents/workflow.md` to select a trusted project config or `none`; `engentic-init` exposes these choices during onboarding. For plans, opt in or request feedback. See [Vale configuration and commands](../contracts/PROSE-LINT.md).
- **ProjectMem policy (optional):** declare `ProjectMem: off` or `ProjectMem: local` under `Tools` in `.agents/workflow.md` only on explicit maintainer opt-in; absence creates no persistence expectation. See [ProjectMem persistence limits](PROJECTMEM-PERSISTENCE.md).
- **Design system (opt-in):** declare `Design: Aporia` in `.agents/workflow.md` only when a repository opts into upstream Aporia ([Aporia bridge](../contracts/APORIA-BRIDGE.md)).

### Initialize a repository with the CLI (optional)

`engentic init` is read-only by default and creates **no** files unless you explicitly run `--apply`. Run these commands in the target repository in the same shell:

```sh
proposal_dir="$(mktemp -d /tmp/engentic-init.XXXXXXXXXX)" &&
  engentic init --root . > "$proposal_dir/original.json" &&
  cat "$proposal_dir/original.json"
```

Review `facts`, `candidates`, `unknowns`, `conflicts`, and `overlay.text`. Candidates are not verified policy. If `status` is `no-overlay-needed`, no overlay was proposed; do not apply it directly.

To add confirmed policy, write UTF-8 overlay text to `"$proposal_dir/overlay.md"`, then prepare a new proposal from the original evidence:

```sh
engentic init --root . --prepare "$proposal_dir/original.json" \
  --overlay-file "$proposal_dir/overlay.md" > "$proposal_dir/prepared.json" &&
  cat "$proposal_dir/prepared.json"
```

Review the final `overlay.text`, `overlay.sha256`, and `proposal_digest`. Only after you approve those exact bytes and digests, apply the proposal (create-only; never overwrites an existing `.agents/workflow.md`):

```sh
engentic init --root . --apply "$proposal_dir/prepared.json"
```

To apply an unchanged discovery proposal, use `original.json` in place of `prepared.json`. Remove the temporary directory when done or abandoning the proposal:

```sh
rm -rf -- "${proposal_dir:?}"
unset proposal_dir
```

See [project discovery](CLI.md#project-discovery-and-overlay-initialization-init) for refusal reasons and JSON fields.

### Initialize with an agent (optional)

Invoke `/engentic-init` (Claude Code), `$engentic-init` (Codex), or ask the agent to use `engentic-init` (OpenCode and other harnesses). The skill stops if `.agents/workflow.md` already exists, labels supplemental context outside fingerprinted evidence, asks about consequential unresolved choices (including an unclear verification gate and optional `Docs` / `Tools` policies without installing tools or running `pjm init`), and waits for approval of the exact bytes and digests before calling the create-only writer.

## Add the optional toolchain

Run `engentic` again to add individual tools. Setup checks for a compatible Tokless (`v1.0.19` or newer) and asks before downloading it. On Windows ARM64, the Tokless bootstrap uses the release's x64 binary through Windows emulation.

For scripts, preview and apply the full toolchain for one supported harness (use OpenCode v2 for the optional toolchain; OpenCode v1 can still use the core install):

```sh
engentic install --with-tools --only codex
engentic install --with-tools --only codex --apply
engentic doctor --only codex
```

Tokless installs and configures RTK, ProjectMem, Context-Mode, CodeGraph, Caveman, and Ponytail before Engentic applies its core files. If either step fails, provider changes can remain. Use Tokless to remove provider-managed wiring. [Required flags, phase results, and doctor checks](CLI.md#optional-toolchain)

### Optional integrations

Installed global rules ([`rules/tools.md`](../rules/tools.md)) provide short selection cues and fallbacks for these tools so tasks can continue with ordinary commands when an integration is unavailable or redundant. Run `engentic doctor` to inspect static wiring and phase results; see [doctor checks](CLI.md#doctor-evidence).

| Tool / Integration | Purpose | Required? | Detection | Fallback When Unavailable |
| :--- | :--- | :--- | :--- | :--- |
| **Caveman** (`caveman`) | Terse responses with full-sentence clarity exceptions, installed as a Tokless instruction section. | No | `## Response Style (caveman)` section after a Tokless install. | Engentic's own response-style rules in `rules/style.md`. |
| **CodeGraph** (`codegraph_explore`, `codegraph`) | Call-graph queries and [offline repository maps](#export-a-repository-map) (`engentic repo-map` in the Go CLI). | No | Map export checks `.codegraph/codegraph.db`, `codegraph`, and `sqlite3` on `PATH`. | Standard file search and read tools. Map export reports missing prerequisites. |
| **Context Mode** (`ctx_*`) | Sandbox execution and indexing for large logs or multi-source analysis. | No | MCP tool presence in harness. | Standard host read/search commands. |
| **Project Memory** (`projectmem`) | Cross-session issue, attempt, fix, and decision log ([persistence limits](PROJECTMEM-PERSISTENCE.md)). | No | MCP tool presence in harness. | The repository decision log (`engentic decide`), plan directory artifacts (`HANDOFF.md`) and git history. |
| **Ponytail** (`ponytail-review`, `ponytail`) | On-demand simplicity/bloat review discipline, or a Tokless-managed Build Discipline instruction section when selected through `--with-tools`. | No | Skill/plugin presence in harness, or the `## Build Discipline (ponytail)` section after a Tokless install. | Built-in `engentic-review` and `rules/core.md` simplicity principles. |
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

An explicit output path requires `--force` to replace an existing file. The report has mode `0600`. The default theme is `auto`, which selects Lacuna when the mapped repository's `.agents/workflow.md` declares `Design: Aporia`. Use `--theme aporia` to select Lacuna explicitly or `--theme neutral` for the built-in neutral palette. Engentic reads Lacuna colors from `aporia/tokens.json` in the checkout specified by `APORIA_ROOT`, or from an `Aporia` checkout beside the mapped repository when the variable is unset. If the token file is absent, the export uses neutral styling. Engineering records use the same discovery and fallback.

## Troubleshooting and source builds

- **"No supported coding agents found on PATH":** install a supported agent (see [Prerequisites](#1-check-prerequisites)), add its directory to `PATH`, and run `engentic` again. For Cursor, setup checks for `cursor-agent` or `cursor`.
- **`engentic: command not found`:** add the binary directory (for example `$HOME/.local/bin` on POSIX or `%USERPROFILE%\.local\bin` on Windows) to `PATH` and open a new terminal.
- **macOS Gatekeeper blocks a downloaded binary:** download via `curl` or `gh` instead of a browser to avoid the quarantine attribute.
- **Existing skill collision:** run `engentic install --migrate --dry-run`, inspect the preview, then run `engentic install --migrate --apply --review-token <TOKEN>`. Move regular flat files at colliding skill paths aside manually.
- **Malformed managed rule markers:** ensure `<!-- engentic:managed-rules:start -->` and `<!-- engentic:managed-rules:end -->` each occupy their own line using LF, CRLF, or CR line endings, then retry.
- **Legacy safety-hook warning in `engentic doctor`:** configure native permissions and sandboxing first, then preview with `engentic hook remove` and apply with `engentic hook remove --apply`. See [migrating from the legacy safety hook](SECURITY-MODEL.md#migrating-from-the-legacy-safety-hook).

### Install from Go source

With Go 1.26 or newer installed, you can install the latest tagged release directly:

```sh
go install github.com/curedbylethe/Engentic/cmd/engentic@latest
```

Make sure `$(go env GOBIN)` (or `$(go env GOPATH)/bin` when `GOBIN` is empty) is on `PATH`.

From a local source checkout (contributors), `./install.sh` builds a temporary Go binary and forwards installer flags:

```sh
./install.sh --dry-run
./install.sh --apply
./install.sh --doctor
```

To install from a local checkout directly into your Go bin directory, run `go install ./cmd/engentic`.
