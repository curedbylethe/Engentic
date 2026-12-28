# Engentic

**AI changes who writes the code, not what constitutes good software engineering.**

Engentic gives Claude Code, Codex, OpenCode, Pi, Antigravity, Muse Copilot, and Cursor a shared, model-agnostic engineering workflow. Practices software engineers have refined over decades still help both people and agents scope changes, record decisions, verify behavior, and review work before merging. The workflow uses your repository's conventions and verification commands.

Start with the [quickstart walkthrough](docs/GETTING-STARTED.md#quickstart-your-first-verified-task) to install Engentic, run one small task in a Git repository, and inspect the resulting record.

## Install

Local tasks require `git` and at least one supported coding agent on `PATH`. Remote issue and pull request workflows also require an authenticated `gh` (GitHub) or `tea` (Gitea) CLI.

On macOS or Linux, install with Homebrew:

```sh
brew install curedbylethe/tap/engentic
engentic
```

Without Homebrew (macOS, Linux, or Windows, no `gh` required), download the release asset for your OS and CPU from [GitHub Releases](https://github.com/curedbylethe/Engentic/releases), verify its SHA-256 checksum against `SHA256SUMS` before extracting or running it:

- **macOS and Linux:** `engentic_<version>_<os>_<arch>.tar.gz` (`darwin` or `linux`, `amd64` or `arm64`). Extract it, run `./engentic` in a terminal, and place the binary on `PATH` (for example `$HOME/.local/bin/engentic`).
- **Windows:** `engentic_<version>_windows_amd64.exe` (x64) or `engentic_<version>_windows_arm64.exe` (ARM64). Double-click the verified file to open setup. Confirm setup to install Engentic on your user PATH. Then open PowerShell from the Start menu and run `engentic doctor`. The matching `.zip` contains the same executable plus `LICENSE`, `NOTICE`, and dependency `LICENSES/`.

See [direct download, verification, and PATH setup](docs/GETTING-STARTED.md#install-from-a-prebuilt-release) for copyable commands without `gh`, the macOS quarantine note, and Go source installs.

Interactive setup (`engentic`) detects coding agents on `PATH` and offers optional tools with inline checkboxes (`a` selects or clears all). Press Enter with nothing selected to install core rules and skills only. Tokless installs and configures selected tools for supported agents. Setup asks before installing Tokless if a compatible version is needed. Before you confirm setup, it shows which agents receive optional tools and any skills it will replace. For scripts or review before writing:

- Preview changes: `engentic install --dry-run`
- Apply core rules and skills: `engentic install --apply`
- Undo an apply: `engentic rollback <timestamp>`
- Remove managed files: `engentic uninstall`

Managed rule markers use LF, CRLF, or CR line endings. See the [installer file format](docs/CLI.md#installation-store-and-developer-wrapper) if an older file reports malformed markers. For every path setup touches and how to undo changes, see [setup effects and workflow boundaries](docs/GETTING-STARTED.md#what-setup-modifies-where-data-lives-and-workflow-boundaries).

Run `engentic doctor` to inspect static configuration health on disk and locate legacy safety hooks from earlier installs (`--verbose` adds detail; `--json` outputs all checks). A passing `doctor` check confirms file and link wiring, not live agent adherence. Engentic is an engineering workflow, not a sandbox or permission-enforcement boundary; configure [native harness permissions and sandboxes](docs/SECURITY-MODEL.md#native-permission-and-sandbox-recipes) and follow the [legacy safety-hook migration guide](docs/SECURITY-MODEL.md#migrating-from-the-legacy-safety-hook) before removing old hooks.

## Use

Open a **fresh** coding agent session inside an existing Git repository that has a clean working tree, a `README.md` or rules file (`AGENTS.md`, `CLAUDE.md`, or `CONTRIBUTING.md`), and a runnable test command. No `.agents/workflow.md` initialization is required.

Run one small, non-security-sensitive task that qualifies for Engentic's fast lane (the pagination boundary fix below is an example; choose an equivalent pagination, sorting, or formatting boundary fix appropriate to your repository):

- **Claude Code** (full integration: global rules, skills, optional Tokless tools):

  ```text
  /engentic-engineer Clamp negative or zero page numbers to page 1 in list pagination, add a focused regression test for page 0 and page -1, and keep the change local without opening a PR.
  ```

- **Codex** (full integration: global rules, skills, optional Tokless tools):

  ```text
  $engentic-engineer Clamp negative or zero page numbers to page 1 in list pagination, add a focused regression test for page 0 and page -1, and keep the change local without opening a PR.
  ```

- **OpenCode** (full integration: global rules, skills, optional Tokless tools on v2):

  ```text
  Use the engentic-engineer skill to clamp negative or zero page numbers to page 1 in list pagination, add a focused regression test for page 0 and page -1, and keep the change local without opening a PR.
  ```

For other supported harnesses:

| Integration tier | Harnesses | How to invoke |
| :--- | :--- | :--- |
| **Core rules + skills** (no Tokless mapping) | Pi, Antigravity | Pi: ask to use `engentic-engineer`. Antigravity: `/engentic-engineer` or ask. |
| **Skills-only** (no global rules file, no Tokless mapping) | Muse Copilot, Cursor | `/engentic-engineer` (invoke skills explicitly because no global rules file is written). |

For a forge issue with `gh` or `tea` authenticated, pass the issue number instead (for example `/engentic-engineer #42` or `$engentic-engineer #42`). Issue and pull request creation follow the skill contract; merging always stays with a human.

### What happens and what you can inspect

Unlike an ordinary chat reply, `engentic-engineer` leaves a checkable engineering record outside Git (under `$ENGENTIC_PLAN_DIR`, or `~/.agents/plans/<repo>-<root12>/`):

1. It reads repository instructions, optional `.agents/workflow.md`, and current decisions (`engentic decide list`).
2. It exits with no edits if existing code already solves the task, routes bounded single-PR work to `engentic-patch` (creating a clean task branch and `FASTLANE/` scope note before editing), or routes coupled work through `engentic-plan` (`check-plan --repo-root .`) and `engentic-implement`.
3. It runs targeted tests and the repository verification gate, requests an independent `engentic-review` pass when fresh-context subagent isolation is available, logs non-trivial decisions and rejected options, and prints one structured outcome.

Inspect the result from a terminal in the repository:

- `engentic status` — active task, branch match, local plan or scope-note path, and latest review counts (`blocking`, `criteria_not_met`, and files changed since review).
- `engentic decide list` — append-only repository decision log (`DECISIONS.md`) with rationale and rejected alternatives.
- `engentic record <task>` — builds an offline HTML engineering record (`<task>.eng.html`) beside the plan or scope note (`--check` and `--share` run offline privacy checks before sharing; the Engentic header link opens this repository).

To see a real, privacy-reviewed record instead of fabricated output, download [`issue-82.eng.html`](https://github.com/user-attachments/files/36882414/issue-82.eng.html) from [PR #258](https://github.com/curedbylethe/Engentic/pull/258) and open it offline in a browser. It shows an author summary, review readiness, recorded decision and rejected option, independent review claims matrix and investigated leads, and stage plan. For a repository-hosted Markdown plan example, see [`docs/examples/concise-plan.md`](docs/examples/concise-plan.md).

For individual stages and standalone tasks, use `engentic-issue`, `engentic-research`, `engentic-debug`, `engentic-plan`, `engentic-implement`, `engentic-review`, `engentic-remediate`, `engentic-init`, `engentic-release`, [`engentic-document`](docs/GETTING-STARTED.md#write-project-documentation), `engentic-audit`, `engentic-curate`, or `engentic-eval`. See the [skills reference](docs/SKILLS.md).

New plans track [stage status tied to verification](contracts/PLAN-FORMAT.md#stage-statuses) during implementation and review fixes. The `engentic-review` skill supports standalone plan-free reviews; planned and fast-lane work writes [per-head reports](docs/SKILLS.md#context-dependent-review-engentic-review) with claim origins, check revisions, investigated leads, and a blocking finding count.

## Documentation

- [Getting started, workflow, and compatibility](docs/GETTING-STARTED.md) and [skills reference](docs/SKILLS.md)
- Repository map exports can read Lacuna colors from a local identity checkout. See the [repository map guide](docs/GETTING-STARTED.md#export-a-repository-map).
- [CLI reference](docs/CLI.md) (including [plan lookup and maintenance](docs/CLI.md#plan-lookup-and-maintenance), [checkout status](docs/CLI.md#checkout-status), and [engineering records](docs/CLI.md#engineering-record)) and [architecture](docs/ARCHITECTURE.md)
- [Security policy](SECURITY.md), [security model](docs/SECURITY-MODEL.md), and [migrating from the legacy safety hook](docs/SECURITY-MODEL.md#migrating-from-the-legacy-safety-hook)
- [Advisory prose checks with Vale](contracts/PROSE-LINT.md)
- [Maintainer release procedure](.agents/workflow.md#release-methodology)
- [Source research](contracts/SOURCE-RESEARCH.md), [evaluation guide](evals/README.md), and [release verification](docs/RELEASE-VERIFICATION.md)
- [Full verification](CONTRIBUTING.md#verification-gate), [local test caching](CONTRIBUTING.md#local-iteration), [Apache 2.0 license](LICENSE), and [third-party attribution](docs/LICENSES-AND-ATTRIBUTION.md)
