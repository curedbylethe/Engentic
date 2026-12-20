# cmux Cross-Agent Adapter (Opt-In)

Thin adapter leveraging locally installed `cmux` (`cmux new-workspace`, `cmux agent message`) for optional independent-model `/engentic-review` passes without adding third-party orchestrators.

- Single-agent execution remains the default for single-writer waves and `engentic-patch`.
- `--head-sha` is resolved and verified against git before dispatch; `--execute` creates a clean detached review worktree pinned to that exact full 40-char SHA under an ignored `.worktrees/` directory (or `--worktree-root` outside the checkout) and verifies `HEAD` and cleanliness immediately before launch.
- Pass `--issue`, `--pr`, and/or `--branch` (or let `--branch` auto-detect when `--head-sha` is reachable from the current branch) so `/engentic-review` resolves the plan directory and open PR cleanly inside the detached worktree where `git branch --show-current` is empty.
- Dispatching to an existing `--target-surface` requires `--surface-cwd` and verifies matching repository identity, exact `HEAD`, and a clean worktree before messaging.
- Managed review worktrees are recorded in `<git-common-dir>/engentic-review-worktrees.json`; `--cleanup-worktree` / `--cleanup-all` remove only registered clean worktrees and never delete user-owned or dirty worktrees. If `cmux` launch fails, the freshly created review worktree is cleaned up automatically.
- The reviewer is a separate session at its harness's default model and effort. Put the caller's settings in `--reviewer-cmd` (for example `--reviewer-cmd "claude --model opus --effort xhigh"` or `--reviewer-cmd "codex -m gpt-6.2-sol -c model_reasoning_effort=high"`) so the review runs at the caller's level. Pass the model too: effort alone starts the reviewer on the user's default model. Codex 0.177 has no dedicated effort flag: `-c` sets `model_reasoning_effort`, and `codex --help` marks `-c` deprecated; a `-p <profile>` whose profile sets `model` and `model_reasoning_effort` is the alternative. An existing `--target-surface` keeps its own settings.
- Never reads proprietary chat histories and never authorizes auto-merge (`WORKFLOW.md` section 8 applies to every pane).

```sh
# Dry-run preview (resolves full SHA and branch context; creates nothing)
engentic review dispatch --head-sha "$(git rev-parse HEAD)" --issue "#14" --pr "#14" --reviewer-cmd claude

# Execute pinned review in a clean detached worktree
engentic review dispatch --head-sha "$(git rev-parse HEAD)" --issue "#14" --pr "#14" --reviewer-cmd claude --execute

# Send to an existing cmux reviewer surface after verifying its checkout identity and cleanliness
engentic review dispatch --head-sha "$(git rev-parse HEAD)" \
  --target-surface surface:2 --surface-cwd /path/to/clean-review-worktree --execute

# Clean up finished clean managed review worktrees
engentic review dispatch --cleanup-all
```
