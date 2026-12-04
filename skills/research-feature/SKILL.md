---
name: research-feature
description: >
  Read-only research into how software implements a feature and whether its
  approach fits a target. Use /research-feature or ask the agent to use the
  research-feature skill: "research how X implements Y", "reverse engineer this
  feature", or "should we adopt Z's approach?"
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash
  - WebFetch
---

# Research a Feature

Investigate a feature in one project or compare approaches across projects. Study an algorithm, protocol, subsystem, or mechanism to assess feasibility, target fit, or a reference in an existing issue. An issue, plan, overlay, and target repository are optional.

The shared methodology is `SOURCE-RESEARCH.md` in `agent-kit/contracts/`. Follow its procedure and trust, authorization, and licensing rules. Start with documentation, then escalate to source or behavioral investigation only when the decision requires stronger evidence.

Keep repository files and global configuration read-only. Research creates no branches, commits, pushes, issues, or pull requests. Run behavioral experiments only with explicit user authorization and in isolated scratch space. Skill instructions are a prompt-level guardrail.

Give concise findings in the conversation. Save a Markdown report only when requested or useful for handoff. For a target repository, follow artifact conventions in `WORKFLOW.md`. Without a target or an applicable convention, use the conversation or a user-chosen path. Leave external source checkouts untouched. If a report exists, ask before replacing it or choose a new descriptive name.

Propose actionable issue candidates for `/file-issue`. Route implementation through `/plan-from-issue` or `/quick-task` according to scope. Carry research-derived implementation requirements through the plan.

## Optional integrations

- CodeGraph for source navigation. Use standard search and source reads when unavailable.
- Context Mode for large evidence sets. Read relevant excerpts when unavailable.
- Project Memory for reusable findings. Use Markdown or the conversation when unavailable.
- Ponytail for assessing scope. Apply the contract's architectural judgment when unavailable.
- Aporia for optional visuals when the target opts in. Use neutral Markdown by default.

Use integrations already available without installing or configuring them. Run independent research streams concurrently when subagents are available. Otherwise, investigate sequentially.
