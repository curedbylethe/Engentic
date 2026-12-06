# Tooling Pointers

- Use CodeGraph (`codegraph_explore`) first for indexed code flows and callers. Use `tokless index` once for an unindexed repository with more than five tracked files when available.
- Use Context Mode for large analyses. Use host tools for edits and Git writes.
- Use Project Memory for issues, attempts, fixes, decisions, and gotchas. Keep secrets and raw transcripts out of memory.
- Load `ponytail-review` on demand for reviews.
