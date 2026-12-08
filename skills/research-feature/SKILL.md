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

Follow `agent-kit/contracts/SOURCE-RESEARCH.md` as the authoritative methodology. Start with its reuse scan and save a report by default for recommendation or issue-candidate findings.

Keep repository files and global configuration read-only; create no branches, commits, pushes, issues, or pull requests. Run behavioral experiments only with explicit user authorization and in isolated scratch space. These instructions are a prompt-level guardrail.

Propose actionable issue candidates for `/file-issue`, passing the report slug and verified target when filing. Route implementation through `/plan-from-issue` or `/quick-task` according to scope, and carry research-derived requirements into the plan.

## Optional integrations

Use what is available without installing it: CodeGraph for navigation, Context Mode for large evidence, Project Memory for reusable findings, Ponytail for scope, and opt-in Aporia visuals. Fall back to standard search, excerpts, Markdown, and the contract's judgment. Run independent streams concurrently when subagents are available; otherwise sequentially.
