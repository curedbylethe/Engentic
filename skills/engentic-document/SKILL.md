---
name: engentic-document
description: >
  Write, update, or review project READMEs and technical documentation,
  including setup guides, operator runbooks, and reference. Verify claims
  against project behavior and run advisory Vale checks when available. Use for
  /engentic-document, documentation requests, or deciding which docs an
  engineering change affects.
metadata:
  short-description: Write and verify project documentation
---

# Engentic Document

Write, update, or review project READMEs and technical documentation grounded in live repository behavior.

## Prerequisites

- A repository checkout and a documentation request or engineering change.
- Relevant source entry points, CLI help, tests, release configuration, and overlay `Docs` section (`Prose feedback`).

## Responsibilities

### Choose the scope

Follow the user's instructions and project conventions first. Read the surrounding page and its links. Find where readers already look for the affected task. If the answer is still correct and complete, leave it alone unless an update is required. If a project requires a guide edit even for an internal change, clarify a relevant example or check. If no useful edit fits, report the unmet requirement instead of adding filler.

- **New documentation.** Pick one audience and a concrete result. Show the shortest supported path to that result and how to recognize success. Use the existing guides for next steps.
- **Maintenance.** Correct the affected claim, step, example or link in place. Check other pages for contradictions. Keep the existing voice, structure, formatting, screenshots and working examples intact outside the change. A release note can announce a migration while the guide explains how to perform it.
- **Requested rewrite.** Restructure only within the requested boundary. Preserve useful detail and working paths to it. Check the result against the original, including captions, collapsible sections and rendered examples.

### README

Lead with what the project does and who it serves. Put prerequisites, the simplest supported setup, and one working first-use example near the top. Include a real screenshot or demo when it helps first use.

During maintenance, update the README if its description, prerequisites, setup or first example becomes inaccurate, or readers lack a way to reach the next task. A new install command belongs in the quickstart. A file format edge case belongs in the reference. If readers can already reach that reference, skip the extra link.

Use the project's existing home for full reference, troubleshooting, architecture and contributor instructions. For new docs or an authorized reorganization, if no separate documentation exists and detailed reference would overload the README, create a focused file under `docs/` and link to it. Keep a project's required single-page layout.

### Technical docs

Write for the reader doing the work. For a procedure, give the prerequisites, steps, expected result, and relevant recovery steps. For a reference, describe supported inputs, defaults, outputs, and failure behavior where readers need them. For an explanation, describe how the system fits together and why its design choices matter. Give each document one primary purpose. Keep details in the owning document and link from other pages where readers need them.

### Writing and formatting

- Use active voice, present tense, and direct instructions. State conditions before actions. Use concrete terms and keep paragraphs short.
- Write descriptive sentence-case headings. Use verbs for tasks and noun phrases for concepts and reference. Number ordered steps and use bullets for unordered items. Use tables for flags, options, and defaults.
- Use copyable, language-tagged code blocks. Mark omissions with a comment in the example's language. Format UI labels in bold and commands, paths, and identifiers as code.
- Use descriptive link text, concise alt text that describes the image, and plain, inclusive terms. Use device-neutral verbs unless a specific gesture matters.
- Cut filler, hype, and time-relative claims. Add badges and standard sections only when they help the reader. Never present planned work as available or invent demos, screenshots, or command output.

### Verify the edits

- Trace changed claims to source, help, tests, release configuration, or observed behavior. Run copyable examples in a safe environment when practical and check their results. Omit unsupported claims or state what remains unverified.
- Follow changed links, including relative paths and heading anchors. Confirm that moved details remain findable and that the README answers first-use questions without requiring a source read.
- Test the affected paths against 3–5 realistic cold-reader questions. Check prerequisites, unfamiliar terms, ambiguous steps, and contradictions. Compare the diff with the requested scope. For major guides, use a fresh-context reader when available.
- For reviews, report actionable inaccuracies, missing information, and navigation problems. Rewrite only when asked.

Run advisory Vale on edited Markdown when available unless the overlay sets `Prose feedback: none` and the user has not requested Vale. Follow `engentic/contracts/PROSE-LINT.md` for config selection. Continue editorial verification if Vale is unavailable or fails.

## Outputs

- Scoped edits, review findings or a reason no edit is needed. Summarize verification and any advisory Vale results.

## Completion criteria

- Every changed claim traces to verified code, help, tests, or observed output.
- Changed relative links and anchors resolve.
- Cold-reader check passed and unsupported/unverified claims were omitted or explicitly noted.

## Do not

- Present planned features as available or invent demos, screenshots, or command output.
- Rewrite docs when only a review was requested.
- Treat missing, incompatible, or failing Vale checks as a blocker to editorial verification.
