# cmux Cross-Agent Adapter (Opt-In)

Thin adapter leveraging locally installed `cmux` (`cmux new-workspace`, `cmux agent message`) for optional independent-model `/review-plan` passes without adding third-party orchestrators like Herdr.

- Single-agent execution remains the default for single-writer waves and `quick-task`.
- State crosses panes strictly via git commit SHAs and conditional `HANDOFF.md` — never proprietary chat histories.
- Never runs unrestricted auto-merge fleets (`WORKFLOW.md` section 8 applies to every pane).

```sh
# Dry-run preview (default)
python3 adapters/cmux/dispatch-review.py --head-sha "$(git rev-parse HEAD)" --reviewer-cmd claude
```
