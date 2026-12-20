---
name: engentic-document
description: >
  Write, update, or review project READMEs and technical documentation,
  including setup guides, operator runbooks, and reference. Verify claims
  against project behavior and run advisory Vale checks when available. Use for
  /engentic-document or documentation authoring/review requests.
metadata:
  short-description: Write and verify project documentation
---

# Engentic Document

Write, update, or review project READMEs and technical documentation grounded in live repository behavior.

## Prerequisites

- A repository checkout and documentation request (file, audience, scope, or review target).
- Relevant source entry points, CLI help, tests, release configuration, and overlay `Docs` section (`Prose feedback`).

## Responsibilities

### README

Lead with what the project does and who it serves. Put prerequisites, the simplest supported setup, and one working first-use example near the top. Include a real screenshot or demo when it helps first use.

Keep the remaining README focused on links to the next tasks readers need. Put full command and configuration reference, troubleshooting, architecture, and contributor instructions in the project's existing documentation structure. If the project has no separate documentation and detailed reference would overload the README, create a focused file under `docs/` and link to it. Choose the relevant destination before moving useful content. Preserve accurate details there and link directly to their new location. For narrow edits, keep unrelated sections intact and use the project's required layout.

### Technical docs

Write for the reader doing the work. For a procedure, give the prerequisites, steps, expected result, and relevant recovery steps. For a reference, describe supported inputs, defaults, outputs, and failure behavior where readers need them. For an explanation, describe how the system fits together and why its design choices matter. Give each document one primary purpose. Keep each fact in its owning document and link to it from other pages.

### Writing and formatting

- Use active voice, present tense, and direct instructions. State conditions before actions. Use concrete terms and keep paragraphs short.
- Write descriptive sentence-case headings. Use verbs for tasks and noun phrases for concepts and reference. Number ordered steps and use bullets for unordered items. Use tables for flags, options, and defaults.
- Use copyable, language-tagged code blocks. Mark omissions with a comment in the example's language. Format UI labels in bold and commands, paths, and identifiers as code.
- Use descriptive link text, concise alt text that describes the image, and plain, inclusive terms. Use device-neutral verbs unless a specific gesture matters.
- Cut filler, hype, and time-relative claims. Add badges and standard sections only when they help the reader. Never present planned work as available or invent demos, screenshots, or command output.

### Verify the edits

- Trace changed claims to source, help, tests, release configuration, or observed behavior. Run copyable examples in a safe environment when practical and check their results. Omit unsupported claims or state what remains unverified.
- Follow changed links, including relative paths and heading anchors. Confirm that moved details remain findable and that the README answers first-use questions without requiring a source read.
- Test the README and edited technical docs against 3–5 realistic cold-reader questions. Check prerequisites, unfamiliar terms, ambiguous steps, and contradictions. Cut sentences that add no information. For major guides, use a fresh-context reader when available.
- For reviews, report actionable inaccuracies, missing information, and navigation problems. Rewrite only when asked.

Run advisory Vale on edited Markdown when available unless the overlay sets `Prose feedback: none` and the user has not requested Vale. Follow `engentic/contracts/PROSE-LINT.md` for config selection. Continue editorial verification if Vale is unavailable or fails.

## Outputs

- Edited documentation files (for authoring) or actionable inaccuracy/navigation review findings (for reviews), plus verification summary and advisory Vale results when run.

## Completion criteria

- Every changed claim traces to verified code, help, tests, or observed output.
- Changed relative links and anchors resolve.
- Cold-reader check passed and unsupported/unverified claims were omitted or explicitly noted.

## Do not

- Present planned features as available or invent demos, screenshots, or command output.
- Rewrite docs when only a review was requested.
- Treat missing, incompatible, or failing Vale checks as a blocker to editorial verification.
