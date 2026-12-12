# Engentic

**AI changes who writes the code, not what constitutes good software engineering.**

Engentic gives Claude Code, Codex, OpenCode, Pi, Antigravity, Muse Copilot, and Cursor a shared, model-agnostic engineering workflow. Practices software engineers have refined over decades still help both people and agents scope changes, record decisions, verify behavior, and review work before merging. The workflow uses your repository’s conventions and verification commands.

## Install

Use Homebrew on macOS or Linux with Git.

```sh
brew install curedbylethe/tap/engentic
engentic
```

On Windows, extract `engentic.exe` from the `windows_amd64` or `windows_arm64` release archive and double-click it. On macOS and Linux, run the extracted binary as `./engentic` in a terminal.

Choose coding agents and optional Tokless tools with inline checkboxes. Setup can install a safety hook that checks for risky commands. Review the selections and any skill replacements before confirming. Use `engentic install --dry-run` to preview changes or `engentic install --apply` for a scripted core install. [Getting started](docs/GETTING-STARTED.md#install-from-a-prebuilt-release)

## Use

Start a coding agent session in your repository and enter the task or issue.

```text
Engineer <your task or issue number>
```

The `engineer` skill checks for an existing solution, routes bounded work to `quick-task`, and coordinates planning, implementation, and optional independent review for larger changes. Merging stays with a human.

The always-loaded core rules also apply under plain prompts with no skill invocation. On a non-trivial task, the agent checks the repository namespace `DECISIONS.md` under the resolved plan root before deciding, records the choice with rejected alternatives and the driving constraint, and re-checks recorded decisions against current requirements instead of following them blindly. Trivial tasks write nothing.

For individual stages, use `file-issue`, `research-feature`, `plan-from-issue`, `implement-from-plan`, `review-plan`, or `address-review`. Other skills include `project-init`, `state-audit`, `app-documentation`, `design-taste`, and `skill-eval`.

## Documentation

- [Getting started, workflow, and compatibility](docs/GETTING-STARTED.md)
- [CLI reference](docs/CLI.md) and [architecture](docs/ARCHITECTURE.md)
- [Security policy](SECURITY.md) and [security model](docs/SECURITY-MODEL.md)
- [Source research](contracts/SOURCE-RESEARCH.md), [evaluation guide](evals/README.md), and [release verification](docs/RELEASE-VERIFICATION.md)
- [Full verification](CONTRIBUTING.md#verification-gate), [local test caching](CONTRIBUTING.md#local-iteration), [Apache 2.0 license](LICENSE), and [third-party attribution](docs/LICENSES-AND-ATTRIBUTION.md)
