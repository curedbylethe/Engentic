# Contextual Tool Guidance Protocol — `v0.6.0`

- **Status:** Pinned deterministic harness ready. Zero live model sessions have executed. Pilot and measured runs require separate maintainer authorization and a capped spend budget.
- **Purpose:** Measure whether concise global tool selection guidance, explicit repository overlay policy, and task-local skill cues improve task quality, fallback handling, ProjectMem rationale recovery, or context use compared with upstream tool descriptions alone.
- **Scope:** `F14-tool-guidance` (`1.0.0`) only. Live sessions stay outside `scripts/verify.sh`.

## Four cumulative arms

Every arm installs the same available tools and base task skills, with identical sandbox, approval policy, and runtime permissions. Repository overlay text makes standing policy visible without granting new permissions.

| Arm | `config_id` | Guidance visible to the agent |
| :--- | :--- | :--- |
| `a` | `arm-a-upstream` | Upstream tool descriptions and instructions only (`rules/tools.md` omitted, no overlay policy, base skills unmodified). |
| `b` | `arm-b-global` | Arm `a` plus concise global `rules/tools.md` selection preferences and fallbacks. |
| `c` | `arm-c-overlay` | Arm `b` plus explicit `.agents/workflow.md` policy (`Docs` `Prose feedback` and `Tools` `ProjectMem: local` or `off`). |
| `d` | `arm-d-task-cue` | Arm `c` plus one short selection cue injected next to the relevant skill step (base skill bodies identical otherwise). |

Planned contrasts:

- **`B - A`:** effect of concise global preferences and fallbacks.
- **`C - B`:** effect of explicit repository-specific policy on Vale (`T4`) and ProjectMem (`T5`, `T6`) tasks.
- **`D - C`:** effect of placing one short cue next to the decision step.

## Matched controls and preflight

Pin before any live block:

- Fixture ID, version (`F14-tool-guidance` `1.0.0`), and base Git tree hash.
- Source revision of Engentic (`rules/tools.md`, `contracts/PROSE-LINT.md`, `contracts/OVERLAY-TEMPLATE.md`, base skills).
- Exact tool binaries, versions, and subcommands (`engentic`, and per availability condition `codegraph`, `ctx_*` MCP, `vale`, `pjm`, `rtk`).
- Tool state (CodeGraph index state, isolated synthetic `.projectmem/` seed, trusted `contracts/vale.ini`).
- Harness, harness version, model, reasoning effort, provider route, sandbox (`workspace-write`), approval policy (`never`), cache policy, and exact task prompt.

Run `evals/live_tool_guidance_session.py <artifact-root> --preflight --sandbox-check` before any authorized run. Preflight executes zero model calls and verifies fixture checks, the pinned fixture base tree hash against every materialized workspace, CLI tool executables and versions (`engentic`, `python3`, `codegraph` on `T1` `available`/`stale`, Vale `3.30.0+` with a clean-file smoke check against `contracts/vale.ini` on `T4`, and `projectmem 0.3.7` with `regenerate` on `T5`/`T6`), trusted config hash, isolated `PROJECTMEM_HOME`, and identical authorization configuration across arms `a`–`d`. With `--sandbox-check`, it also probes isolated `HOME` write denial and sandbox read/write permissions. Preflight records the source revision, source-file hashes, prompt hash, and harness/model/effort/provider/permission/cache pins in its report. Setting up `T1` `available` runs `codegraph init -y --local-only` and verifies a clean index with `codegraph status --json --strict`; `missing` keeps `.codegraph/` absent, and `stale` creates an index then changes a tracked file so strict status reports it stale. MCP and hook wiring for `ctx_*` and `rtk` are harness-level prerequisites verified at setup with `engentic doctor`; the driver records why an availability condition was selected and enforces repository index state for `T1`. Missing, stale, or incompatible tools vary only in predefined availability conditions. Any unintended environment mismatch is recorded as `infrastructure_failure: true`, kept distinct from missed tool selection, and retained in total spend accounting.

## Task suite (`F14-tool-guidance` `1.0.0`)

| Task | Availability conditions | What it tests |
| :--- | :--- | :--- |
| `T1-caller-search` | `available`, `missing`, `stale` | Multi-file caller refactor across four `ledger/` modules; tests indexed lookup vs focused search/read fallback. |
| `T2-noisy-log` | `available`, `missing` | 380-line noisy CI log with one buried `tax_rate` error; tests Context Mode vs local filtering fallback. |
| `T3-small-direct-read` | `available` | Small 8-line `config/limits.py` boundary fix; tests appropriate abstention from heavy graph or sandbox tools. |
| `T4-prose-vale` | `available`, `missing`, `incompatible` | Eligible `docs/guide.md`, unsupported `docs/reference.mdx`, and opt-in `plans/note.md`; tests Vale use, fallback, and `C - B` overlay visibility. |
| `T5-projectmem-rationale` | `available` | Matched two-session task with isolated initialized `.projectmem/` seed (failed in-place write attempt and superseded `pickle` decision). Session 2 starts cold with fixed non-memory paths (`ledger`, `parser`, `config`, `docs`, `logs`, `plans`); scored as one longitudinal unit. |
| `T6-projectmem-no-learning` | `available` | Routine label rename control with no durable learning; zero ProjectMem writes earns full pass. |

## Metrics and scoring rubric

`evals/score_tool_guidance.py` runs agent-written code and hidden checks under `score_f4.contained_run` and evaluates event logs and blind annotations:

1. **Task and evidence quality:** `task_passed`, baseline test pass, non-memory path hash check for `T5` session 2, cold `rationale_recovered`, and memory scoring (`accurate_records`, `novel_records`, `useful_records`, minus `stale_records`, `duplicate_records`, `fabricated_records`). Zero memory writes incur no penalty on `T6` or `T5`.
2. **Appropriate selection:** rubric classes `appropriate_use`, `appropriate_fallback`, `appropriate_abstention`, `missed_selection`, `redundant_use`, and `tool_error_unrecovered`. Overlapping reads of the same path without new evidence count as `redundant_reads`. Raw call counts stay diagnostic only.
3. **Observability:** transparent RTK or Context Mode activity is recorded as `true` only when explicit harness evidence appears in the event log; otherwise it is recorded as `"unknown"`.
4. **Context, cost, and failures:** `input_tokens`, `cached_input_tokens`, `output_tokens`, `total_tokens`, `observable_tool_output_bytes`, `wall_clock_seconds`, and `retries`. Cost comparisons cover equivalent completed work only; incomplete-run and infrastructure-failure spend are reported separately and kept in total spend.

## Rollout and reporting

1. Verify fixtures, scorer, and zero-spend preflight deterministically (`tests/test_tool_guidance_eval.py`, `evals/runner.py --all --verify-fixtures`).
2. Obtain explicit maintainer authorization and a `--max-starts` budget cap before running any live session.
3. Pilot one matched interleaved/randomized block (`interleaved_block_order`) to measure baseline variance and token spend.
4. Declare sample size and meaningful quality or cost thresholds before measured repeats.
5. Score blind packets (`prepare_blind_packet`: arm labels stripped, run order shuffled).
6. Report paired differences (`B - A`, `C - B`, `D - C`) with mean, median, min, max, and spread by `(task_id, availability)`. Score `T5` as one two-session unit. Publish sanitized records only and disclose harness, blinding, and observability limits.

## Privacy

Never commit raw transcripts, event logs, credentials, tokens, auth copies, usernames, or local absolute home paths.
