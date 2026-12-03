# Evaluation Environment Manifest (`v0.0.0-baseline`)

Captured read-only on `2026-12-03` prior to behavioral edits to `agent-kit` skills or contracts. This publication-safe manifest records the technically relevant reproducibility parameters (repository revision, harness rule footprint, and tool versions) while omitting maintainer-specific local paths, private project names, proxy/provider details, and unrelated plugin or MCP inventories.

## Repository Baseline

- Baseline tag / commit: `v0.0.0-baseline` (`7a8b90f` on `main`, sanitized history)
- Tracked baseline skills in `agent-kit/skills/` (7): `address-review`, `app-documentation`, `file-issue`, `implement-from-plan`, `plan-from-issue`, `quick-task`, `review-plan`

## Global Rule Footprint at Baseline

All three supported harnesses started from an identical global instruction file before modularization into `rules/{core,style,tools}.md`:

| Harness | Target Path (Template) | Bytes | Lines | SHA-256 (prefix) |
| :--- | :--- | ---: | ---: | :--- |
| Claude Code | `~/.claude/CLAUDE.md` | 14892 | 288 | `e2e557ad5457ec56` |
| Codex | `~/.codex/AGENTS.md` | 14892 | 288 | `e2e557ad5457ec56` |
| OpenCode | `~/.config/opencode/AGENTS.md` | 14892 | 288 | `e2e557ad5457ec56` |

## Legacy Plan Contracts (Unversioned Prior to `#1`)

| Contract | Bytes | Lines | SHA-256 (prefix) |
| :--- | ---: | ---: | :--- |
| `WORKFLOW.md` | 9161 | 171 | `b910499ad4e22e36` |
| `PLAN-FORMAT.md` | 4758 | 54 | `e389e84d8a7c1a89` |

## Harness Configuration Profile (Reproducibility Summary)

- **Target harnesses:** Claude Code, Codex, and OpenCode on macOS (POSIX filesystem with symlink support).
- **Hook and plugin variability:** Real-world harness installations frequently combine multiple MCP servers, plugins, and lifecycle hooks (`PreToolUse`, `SessionStart`, `UserPromptSubmit`). For live evaluation trials, pin the exact harness binary version, model ID, reasoning effort, and hook/plugin configuration across compared variants (`evals/README.md`).
- **Static audit categories verified against baseline configs:** Broken skill symlinks, stale temporary/download binary paths in MCP definitions, malformed nested `mcp.servers` blocks, and conflicting `plugins`/`plugin` schema keys (`scripts/audit-harness.py`).

## Reference Tool Versions

| Tool | Version | Role |
| :--- | :--- | :--- |
| `python3` | `Python 3.15.2` (CI verifies `3.11`, `3.12`) | Zero-dependency stdlib validators, installer, and eval runner |
| `git` | `git version 2.56.1` | Worktree isolation and fixture materialization |
| `gh` | `gh version 2.106.0` | GitHub forge CLI adapter |
| `codegraph` | `1.6.5` (optional) | Codebase index for `scripts/export-repo-map.py` |
| `wok` | `wok 0.1.1` (optional) | Host telemetry advisory via `scripts/audit-agent-env.py` |
| `cmux` | `cmux 0.65.2` (optional) | Cross-agent review dispatch via `adapters/cmux/dispatch-review.py` |
