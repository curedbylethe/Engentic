# Gaps

- GAP-1. The collision-table approach required by #126 had landed in PR #129 before merge. Base this work and its PR on `fix/collision-error-guidance` at `be291910f69b96ec4dc853871c072a21303b5f4c`. Both stages reuse its stdlib writer parameters and cell sanitization locally. A shared package would require editing the base branch's files.
- GAP-2. The worktree had an unrelated unstaged `.gitignore` edit. Leave it unstaged and uncommitted.
- GAP-3. The CLI docs show no exact layout for either renderer. Record the visible change in the changelog.
