# Tooling Pointers

Use optional tools when available and helpful; otherwise use ordinary commands.

- **RTK (`rtk`):** Transparent rewrite on covered shell paths. Use the normal shell entry point. Narrow noisy queries or fetch a relevant raw excerpt if needed detail is missing.
- **CodeGraph (`codegraph_explore`):** Prefer when `.codegraph/` covers the checkout for indexed callers, dependencies, and blast radius. Use focused search and source reads when missing, stale, or incomplete.
- **Context Mode (`ctx_*`):** Prefer `ctx_execute`, `ctx_batch`, `ctx_index`, `ctx_search` for large uncertain output and multi-source analysis. Use host tools for small reads, edits, and Git writes. Filter locally if unavailable.
- **Vale (`vale`):** Use for eligible edited prose under the advisory policy and trusted config (`contracts/PROSE-LINT.md`). Continue editorial review if unavailable, incompatible, failing, or covering zero files. Keep plan and scope-note opt-in.
- **Project Memory (`projectmem`):** Use when prior lessons change the next action or verified evidence merits keeping under repo policy (`log_issue`, `record_attempt`, `record_fix`, `add_decision` with `supersedes`, `add_note` with `gotcha:`). Reuse adequate summaries or canonical records. Routine work needs no write. Never log secrets, tokens, or raw transcripts.
- **Reuse Evidence:** Reuse answers already gathered. Follow up only for a material gap, such as a missing caller or lost diagnostic. Avoid automatic chains of graph, log, and memory lookups for one fact.
- **Review & Reuse:** Load `ponytail-review` on demand. Tokless may also install a managed Ponytail section when you select Ponytail during setup; Engentic's own rules still govern verification, review, and reporting.
