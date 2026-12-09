# cmux Cross-Agent Adapter (Opt-In)

Thin adapter leveraging locally installed `cmux` (`cmux new-workspace`, `cmux agent message`) for optional independent-model `/review-plan` passes without adding third-party orchestrators.

- Single-agent execution remains the default for single-writer waves and `quick-task`.
- `--head-sha` is resolved and verified against git before dispatch; `--execute` creates a clean detached review worktree pinned to that exact full 40-char SHA under an ignored `.worktrees/` directory (or `--worktree-root` outside the checkout) and verifies `HEAD` and cleanliness immediately before launch.
- Pass `--issue`, `--pr`, and/or `--branch` (or let `--branch` auto-detect when `--head-sha` is reachable from the current branch) so `/review-plan` resolves the plan directory and open PR cleanly inside the detached worktree where `git branch --show-current` is empty.
- Dispatching to an existing `--target-surface` requires `--surface-cwd` and verifies matching repository identity, exact `HEAD`, and a clean worktree before messaging.
- Managed review worktrees are recorded in `<git-common-dir>/agent-kit-review-worktrees.json`; `--cleanup-worktree` / `--cleanup-all` remove only registered clean worktrees and never delete user-owned or dirty worktrees. If `cmux` launch fails, the freshly created review worktree is cleaned up automatically.
- Never reads proprietary chat histories and never authorizes auto-merge (`WORKFLOW.md` section 8 applies to every pane).

`agent-kit review dispatch` ships only in the unreleased Go CLI. The current
Python launcher rejects the `review` subcommand with exit 2. Build the Go
binary first as shown in the [CLI parity checks](../../CONTRIBUTING.md#cli-parity).

```sh
# Dry-run preview (resolves full SHA and branch context; creates nothing)
agent-kit review dispatch --head-sha "$(git rev-parse HEAD)" --issue "#14" --pr "#14" --reviewer-cmd claude

# Execute pinned review in a clean detached worktree
agent-kit review dispatch --head-sha "$(git rev-parse HEAD)" --issue "#14" --pr "#14" --reviewer-cmd claude --execute

# Send to an existing cmux reviewer surface after verifying its checkout identity and cleanliness
agent-kit review dispatch --head-sha "$(git rev-parse HEAD)" \
  --target-surface surface:2 --surface-cwd /path/to/clean-review-worktree --execute

# Clean up finished clean managed review worktrees
agent-kit review dispatch --cleanup-all
```

`adapters/cmux/dispatch-review.py` is the original development reference for
this command; run `agent-kit review dispatch` instead.
