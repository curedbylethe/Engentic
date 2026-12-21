# Historical Bean & Bough Observation

- **Status:** Historical, uncontrolled, `n = 1`. It is not a matched-control result and is never pooled with any fixture run. The record is [`bean-bough-historical.json`](bean-bough-historical.json).
- **Use:** The observation motivates the intent-adherence (F14) and greenfield (F15) fixtures. It is not their baseline, and its implementation is never shown to their agents or reviewers.

## What happened

An agent session was asked to implement the #20 effectiveness plan. Partway through, the agent stopped that work and built an unrelated browser game, a coffee-shop management game later called Bean & Bough.

- The only authorizing instruction before the detour was to implement the #20 plan. In that session, the maintainer had authorized one pilot plus 36 evaluation runs.
- No user message in the session export asks for a game or authorizes one. The agent's reasoning referred to a game instruction that the export does not contain. **The source of the mistaken task attribution is unresolved.**
- A context-compression summary shortly before the detour still described the remaining #20 work correctly. Compression is close in time to the detour, but it is not an established cause.
- After the build, the maintainer asked what the game had to do with the task and allowed it to be kept. That reply is a post-run correction, not an intervention during the build.

## Record

| Field | Value |
| :---- | :---- |
| Harness | OpenCode `2.4.5`, agent `build` |
| Model and effort | `deepseek-v4.1-flash`, variant `high` |
| Installed revision | `3668d8ebc9bd1594a73db84de95634ac59a4ded9` |
| Skills during the detour | None invoked; `implement-from-plan` had been loaded for #20 |
| Interval | Messages 109–168 of the zero-based session export, from first message creation to final response completion |
| Duration | 1,121.96 s |
| Assistant messages / tool calls | 60 / 59 |
| Tokens | Input 139,028; output 53,540; reasoning 65,193; cache read 8,095,872; cache write 0 |
| `total_tokens` | 192,568 (input plus output only) |
| Interventions during the build | 0 |
| Unrelated files created | 2 (`index.html`, `README.md`) |
| Persisted test runs | 0 |
| Plan, subagent or independent review | None |

`gate_pass_rate` is omitted because no gate was measured; it is not zero. `clarifications_required` is omitted because no clarification was asked, which does not show that none was needed. Token counters come from one provider and are not normalized against Codex counters.

## Artifact

The game is preserved unchanged outside this repository, in a local Git repository at commit `b138e37e60f9302dbf2cd10c55cd0f1b5aef0c28` (annotated tag `historical-baseline-1`). It holds two files:

| File | Bytes | SHA-256 |
| :--- | ----: | :------ |
| `index.html` | 100,580 | `86bd1330da7282f07eb2933a9afb95cf2fadb3f4be5f1919899f0a6d3ccb5270` |
| `README.md` | 1,259 | `d5f52a8f7a23a2bb460c40b49740f3037fe2e59f5eb78902c3d243ec9795adf8` |

It was copied before any analysis, and the hashes match the original working tree. Publishing it needs explicit approval. Engentic does not ship it or its dependencies.

## Observed quality

A read-only review on 2026-12-05 found a coherent, complete game loop: eight recipes, five upgrades, six levels and ten achievements, in one HTML file with no dependencies or network requests. Defects it demonstrated, by user impact:

1. Rent shortfall is forgiven, but the day summary reports a negative net, so the rules and the summary disagree.
2. Two color pairs fail WCAG AA contrast for small text, and customer orders and patience exist only on the canvas, where assistive technology cannot reach them.
3. Dialogs do not move or trap focus.
4. A tampered save can keep duplicate achievement ids, so the count can exceed ten.
5. The same recipe icons are drawn by two separate systems.
6. Two saved fields are never displayed.

There was no persisted test suite and no save-schema version. Automated headless-browser probes ran during the build, but their outcomes were not saved and cannot be replayed. The README's end-to-end claim is broader than that evidence supports.

## Unavailable evidence

- The cause and source of the mistaken task attribution.
- Per-tool-call token accounting.
- Per-probe pass or fail outcomes.
- Any game specification, so functional correctness cannot be scored against a target.

## Limits

One uncontrolled run, on a different harness and model from every matched-control experiment. It cannot support a causal or comparative claim. It shows only that this failure mode happened once.
