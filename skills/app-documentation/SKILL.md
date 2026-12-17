---
name: app-documentation
description: Write, update, or review project READMEs and technical documentation, including setup guides, operator runbooks, and reference. Verify claims against project behavior.
metadata:
  short-description: Write and verify project documentation
---

# Project documentation

Follow the request and repository instructions for audience, scope, and layout.
Read the relevant existing docs, source entry points, help, tests, and release
configuration before drafting. Identify what the reader came to do and where
the project already documents that task.

## README

Lead with what the project does and who it serves. Put prerequisites, the
simplest supported setup, and one working first-use example near the top.
Include a real screenshot or demo when it helps first use.

Keep the remaining README focused on links to the next tasks readers need.
Put full command and configuration reference, troubleshooting, architecture,
and contributor instructions in the project's existing documentation structure.
Choose the relevant destination before moving useful content. Preserve accurate
details there and link directly to their new location. For narrow edits, keep
unrelated sections intact and use the project's required layout.

## Technical docs

Write for the reader doing the work. For a procedure, give the prerequisites,
steps, expected result, and relevant recovery steps. For a reference, describe
supported inputs, defaults, outputs, and failure behavior where readers need them.
Keep each fact in its owning document and link to it from other pages.

## Verify the edits

- Trace changed claims to source, help, tests, release configuration, or observed
  behavior. Run copyable examples in a safe environment when practical and check
  their results. Omit unsupported claims or state what remains unverified.
- Follow changed links, including relative paths and heading anchors. Confirm
  that moved details remain findable and that the README answers first-use
  questions without requiring a source read.
- For reviews, report actionable inaccuracies, missing information, and
  navigation problems. Rewrite only when asked.

When `Docs` in `.agents/workflow.md` enables Vale or the user requests it,
follow `engentic/contracts/PROSE-LINT.md` for advisory feedback after these checks.
