# Tooling Pointers

- **CodeGraph (`codegraph_explore`):** Use first when `.codegraph/` exists for callers, flows, and blast radius. If absent and repo has >5 tracked files, run `tokless index` once.
- **Context Mode (`ctx_*`):** Use `ctx_execute`, `ctx_batch`, `ctx_index`, `ctx_search` for large logs, multi-source analysis, or uncertain large outputs; use normal host tools for small edits and git writes.
- **Project Memory (`projectmem`):** Log issues (`log_issue`), attempts (`record_attempt`), verified fixes (`record_fix`), decisions (`add_decision` with `supersedes`), and gotchas (`add_note` prefixed `gotcha:`). Never log secrets, tokens, or raw transcripts.
- **Review & Reuse Discipline:** Load `ponytail-review` on demand for reviews; do not duplicate full Ponytail manuals in permanent global rules when the plugin/skill is installed.
