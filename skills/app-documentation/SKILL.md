---
name: app-documentation
description: Write, rewrite, or review end-user README files for software applications, especially CLI, TUI, and desktop apps. Verify instructions against the project; use separate developer docs for internals.
metadata:
  short-description: Write user-focused application READMEs
---

# Application README

Write the README as a short user manual. Help a first-time reader understand what the app does, install it, and use its main features. Keep developer and implementation documentation elsewhere unless the user asks for it.

## Before drafting

Inspect the repository and establish what users can do from the current source and verified behavior. Check relevant entry points, CLI help, tests, configuration, release workflows, supported platforms, and existing screenshots or demos. Treat source and verified behavior as authoritative; existing README claims may be stale. Follow relevant repository instructions.

Record any details that cannot be verified. Omit them or mark a clear placeholder; never guess commands, options, defaults, platforms, distribution methods, or features. Do not describe planned work as available. Do not claim a command works unless verified or directly supported by the project configuration.

## Write for users

Lead with a plain description of the app and its main use. Put the simplest supported installation path and a minimal working start near the top. Use copyable code blocks for commands and examples; use tables for flags, shortcuts, and settings. Keep paragraphs short and headings descriptive.

Use this default order when it fits; omit irrelevant sections and adjust to the app:

1. Name and one-paragraph description.
2. Screenshot or demo, if a real project asset exists and helps explain the interface.
3. Up to five important user-facing features.
4. Installation by supported platform or method, recommended path first.
5. Quick start with the smallest useful example.
6. Usage reference for commands, keys, flags, and operations.
7. Configuration with practical examples, options, and defaults.
8. Common user problems and fixes, with links to detailed help where useful.

Keep the README reasonably short. Move extensive reference material to `docs/` and link it. Do not add badges, marketing copy, filler, repeated explanations, or automatic Contributing, Development, Testing, Architecture, or source-build sections. Include contributor material only when requested or necessary for the intended audience. A developer-documentation request calls for technical depth in an appropriate separate document.

## Rewrite or review

When app behavior or distribution changes, update affected README instructions and examples with that change.

Preserve useful, accurate information. Remove stale, duplicated, implementation-focused, or irrelevant material. Reorganize sections when that makes installation and first use easier; avoid rewriting unrelated content without need. Check that commands and configuration match source, tests, or help output, and check links and referenced paths. Confirm screenshots exist and depict the real app; never fabricate or imply an unverified demo.

For reviews, report actionable inaccuracies, missing first-use information, and organization problems. Distinguish verified facts from uncertainty. Do not rewrite unless asked.

## Finish

When `Docs` in `.agents/workflow.md` enables Vale or the user requests it, follow
`engentic/contracts/PROSE-LINT.md` for advisory feedback on the files you edited.

Read the README as a first-time user. Confirm it answers what the app does, how to install it, and how to start using it without source-code knowledge. Ensure every example is supported, sections match the actual app, and links point to existing documentation. State any important unverified detail briefly instead of filling the gap with a guess.
