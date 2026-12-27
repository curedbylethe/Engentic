# Engentic

**AI changes who writes the code, not what constitutes good software engineering.**

Engentic gives Claude Code, Codex, OpenCode, Pi, Antigravity, Muse Copilot, and Cursor a shared, model-agnostic engineering workflow. Practices software engineers have refined over decades still help both people and agents scope changes, record decisions, verify behavior, and review work before merging. The workflow uses your repository’s conventions and verification commands.

## Install

Use Homebrew on macOS or Linux with Git.

```sh
brew install curedbylethe/tap/engentic
engentic
```

On Windows, download and double-click the standalone `engentic_<version>_windows_amd64.exe` or `engentic_<version>_windows_arm64.exe` for your system. If the release only offers ZIPs, extract `engentic.exe` from the matching ZIP and double-click it. [GitHub Releases](https://github.com/curedbylethe/Engentic/releases)

On macOS and Linux, run the extracted binary as `./engentic` in a terminal.

Choose coding agents found on PATH and optional Tokless tools with inline checkboxes. Press `a` to select or clear all items in the current list. Before you confirm, setup shows which agents will receive optional tools and any skills it will replace. Use `engentic install --dry-run` to preview changes or `engentic install --apply` for a scripted core install. [Getting started](docs/GETTING-STARTED.md#install-from-a-prebuilt-release)

Managed rule markers use LF, CRLF or CR line endings. See the [installer file format](docs/CLI.md#installation-store-and-developer-wrapper) if an older file reports malformed markers.

Run `engentic doctor` in a terminal to check installation health and find legacy safety hooks from earlier installs. The legacy command now displays a retirement warning. Configure native harness permissions and sandboxing before following the [migration guide](docs/SECURITY-MODEL.md#migrating-from-the-legacy-safety-hook). Use `--verbose` for more detail or `--json` for all checks in scripts. [Doctor output and exit codes](docs/CLI.md#doctor-output)

## Use

Start a coding agent session in your repository and enter the task or issue.

```text
Engineer <your task or issue number>
```

The `engentic-engineer` skill checks for an existing solution, routes bounded work to `engentic-patch`, and coordinates planning and implementation for larger changes. When an isolated reviewer is available, both paths get independent review before the PR opens. Each task reads the repository's decision log first and appends the decisions it makes; `engentic decide list` shows the current ones. Reversible choices the task leaves open proceed and appear in the final report. Merging stays with a human.

See [plan lookup and recovery](docs/CLI.md#plan-lookup-and-maintenance) to find a task plan by branch or issue, or to recover after a repository rename.

For individual stages and standalone tasks, use `engentic-issue`, `engentic-research`, `engentic-debug`, `engentic-plan`, `engentic-implement`, `engentic-review`, `engentic-remediate`, `engentic-init`, `engentic-release`, [`engentic-document`](docs/GETTING-STARTED.md#write-project-documentation), `engentic-audit`, `engentic-curate`, or `engentic-eval`. See the [skills reference](docs/SKILLS.md).

Run `engentic status` in a Git worktree to see its recorded task and applicable review. [Checkout status reference](docs/CLI.md#checkout-status)

Run `engentic record <task>` to generate an offline HTML engineering record. The Engentic link in the header opens this repository. Use `--check` to review privacy findings and `--share` to generate a checked copy. [Engineering record reference](docs/CLI.md#engineering-record)

New plans track [stage status tied to verification](contracts/PLAN-FORMAT.md#stage-statuses) during implementation and review fixes.

The `engentic-review` skill supports standalone plan-free reviews. For planned and fast-lane work, [per-head reports](docs/SKILLS.md#context-dependent-review-engentic-review) record claim origins, check revisions, investigated leads, and a blocking finding count.

## Documentation

- [Getting started, workflow, and compatibility](docs/GETTING-STARTED.md) and [skills reference](docs/SKILLS.md)
- Repository map exports can read Lacuna colors from a local identity checkout. See the [repository map guide](docs/GETTING-STARTED.md).
- [CLI reference](docs/CLI.md) and [architecture](docs/ARCHITECTURE.md)
- [Security policy](SECURITY.md), [security model](docs/SECURITY-MODEL.md), and [migrating from the legacy safety hook](docs/SECURITY-MODEL.md#migrating-from-the-legacy-safety-hook)
- [Advisory prose checks with Vale](contracts/PROSE-LINT.md)
- [Maintainer release procedure](.agents/workflow.md#release-methodology)
- [Source research](contracts/SOURCE-RESEARCH.md), [evaluation guide](evals/README.md), and [release verification](docs/RELEASE-VERIFICATION.md)
- [Full verification](CONTRIBUTING.md#verification-gate), [local test caching](CONTRIBUTING.md#local-iteration), [Apache 2.0 license](LICENSE), and [third-party attribution](docs/LICENSES-AND-ATTRIBUTION.md)
