# agent-kit

**AI changes who writes the code, not what constitutes good software engineering.**

Agent-kit gives Claude Code, Codex, and OpenCode a shared, model-agnostic engineering workflow. Practices software engineers have refined over decades still help both people and agents scope changes, record decisions, verify behavior, and review work before merging. The workflow uses your repository’s conventions and verification commands.

## Install

Use Homebrew on macOS or Linux with Git.

```sh
brew install curedbylethe/tap/agent-kit
agent-kit install --apply
agent-kit doctor
```

On Windows, download the `agent-kit_<version>_windows_amd64.zip` (or `windows_arm64`) release archive, extract `agent-kit.exe`, and run `agent-kit.exe install --apply` followed by `agent-kit.exe doctor`. No administrator rights or bash are needed for installation. `agent-kit.exe init` supports project discovery and create-only overlay apply. Workflow plan paths and environment audits accept native Windows paths. On Windows, hook adapters invoke `agent-kit.exe hook one-way-door` directly; the shell wrapper itself remains POSIX-only. See [Getting started](docs/GETTING-STARTED.md#install-from-a-prebuilt-release).

The installer previews changes by default. Use `agent-kit install --dry-run` to inspect them before applying. Optional tools: `agent-kit install --with-tools --apply` delegates to Tokless and offers to install the latest verified Tokless binary when no compatible (v1.0.19+) installation is present.

## Use

Start a coding agent session in your repository and enter the task or issue.

```text
Engineer <your task or issue number>
```

The `engineer` skill checks for an existing solution, routes bounded work to `quick-task`, and coordinates planning, implementation, and optional independent review for larger changes. Merging stays with a human.

For individual stages, use `file-issue`, `research-feature`, `plan-from-issue`, `implement-from-plan`, `review-plan`, or `address-review`. Other skills include `project-init`, `state-audit`, `app-documentation`, `design-taste`, and `skill-eval`.

## Documentation

- [Getting started, workflow, and compatibility](docs/GETTING-STARTED.md)
- [CLI reference](docs/CLI.md) and [architecture](docs/ARCHITECTURE.md)
- [Security policy](SECURITY.md) and [security model](docs/SECURITY-MODEL.md)
- [Source research](contracts/SOURCE-RESEARCH.md), [evaluation guide](evals/README.md), and [release verification](docs/RELEASE-VERIFICATION.md)
- [Contributing](CONTRIBUTING.md), [Apache 2.0 license](LICENSE), and [third-party attribution](docs/LICENSES-AND-ATTRIBUTION.md)
