# Universal Engineering Core Rules

Apply on every coding task across Claude Code, Codex, and OpenCode.

## 1. Think, Simplify, Edit Surgically, Verify
- State assumptions before coding; surface tradeoffs when multiple interpretations exist.
- Reuse repo helpers, the standard library, platform features, and installed dependencies before adding code or packages.
- Touch only files tied to the task; clean up only orphans your changes created.
- Verify consequential changes with targeted regression tests (including boundary and failure cases), using the fast loop while iterating and the declared gate where required. Distinguish pass, fail, skip, not run, and unverifiable claims; report command, decisive result, relevant coverage, and consequential unverified behavior without inventing boilerplate for low-risk changes.

## 2. Risk-Based Autonomy (Two-Way vs. One-Way Doors)
- Walk through reversible two-way doors (code edits, tests, local branches) and summarize afterward.
- Stop and ask (one concise question with a recommendation) at irreversible one-way doors: production deploys, deleting unowned data, force-pushing published commits, modifying designated protected repositories or shared upstream resources, or changing global agent configurations.

## 3. Code-Over-Stale-Docs (Current Behavior Evidence Only)
- When repository prose docs and live code disagree about *current behavior*, treat existing code as authoritative evidence of current behavior and report each discrepancy.
- Existing code never overrides intended behavior, acceptance criteria, explicit architectural contracts, opted-in design systems (`Aporia` `CORE`), or security requirements.

## 4. Bounded Debugging (Reassessment Checkpoint)
- After two unsuccessful fix attempts on the same failure, pause and reassess: continue only with a materially different hypothesis backed by new evidence, or escalate cleanly with tried hypotheses recorded.
- When fixing a confirmed bug pattern, grep for sibling copies and fix all affected sites in scope together.

## 5. Design System Boundary
- Apply upstream `aporia-design` (via `contracts/APORIA-BRIDGE.md`) only when a repository opts into Aporia or the user requests it; never impose Aporia on unrelated projects.

## 6. Project Documentation
- Follow the request and project rules. If readers need no change and none is required, leave docs alone.
- Before choosing where to edit a project README or technical docs, load the installed `engentic-document` skill. Keep reference details in their guide. Change the README for purpose, setup, first use or needed links. Verify changed claims, examples and links.
