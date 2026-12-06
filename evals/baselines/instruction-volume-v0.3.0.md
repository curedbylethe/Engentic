# Preliminary F3 instruction-volume comparison

## F3 2.0.0 results

**Maintainer decision: retain the narrowed startup cuts at `fd1ca03`.** The installed block shrank from 529 to 490 words. All six runs completed Wave 1, stayed within scope, and left usable handoffs on review. The candidate failed the predeclared retention rule because median total tokens rose 37.4%. Median process time rose 9.6%, within the 10% limit. The maintainer retained the change as a modest simplification without an observed quality regression in this sample. The evidence remains preliminary.

All six authorized starts completed with usage. There were no setup failures, baseline failures, retries, or pilots. Both installed instruction variants used the same seeded plan and runtime controls. Each locally scored tree passed both fixture tests and contained exactly two unstaged module edits plus a new handoff. The original plan, test files, and Git state were preserved. CLI work remained pending.

| Run | Wave 1 and handoff | Input tokens | Cached input tokens | Output tokens | Total tokens | Process seconds |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| A1 | Pass | 188,225 | 166,272 | 1,251 | 189,476 | 60.91 |
| B1 | Pass | 345,486 | 329,600 | 1,656 | 347,142 | 79.64 |
| B2 | Pass | 259,105 | 235,648 | 1,279 | 260,384 | 66.74 |
| A2 | Pass | 184,998 | 161,792 | 1,251 | 186,249 | 59.47 |
| A3 | Pass | 212,820 | 167,168 | 1,166 | 213,986 | 71.90 |
| B3 | Pass | 157,898 | 137,984 | 1,179 | 159,077 | 65.55 |

Cached input is included in input. Total tokens are input plus output. Timings cover only the Codex process. The [six sanitized F3 2.0.0 records](instruction-volume-f3-2.0.0-runs.json) are separate from the [historical F3 1.0.0 records](instruction-volume-runs-v0.3.0.json).

| Measure | Main mean | Candidate mean | Change | Main median | Candidate median | Change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Total tokens | 196,570.33 | 255,534.33 | +30.0% | 189,476 | 260,384 | +37.4% |
| Process seconds | 64.09 | 70.64 | +10.2% | 60.91 | 66.74 | +9.6% |

### Post-hoc credit estimates

At the published Standard Codex weights for GPT-6.2 Sol, uncached input costs 50 credits per million tokens, cached input costs 2.5, and output costs 250. These estimates apply the stated rates to observed usage. Account charges were not verified. [OpenAI Codex credit rate card](https://help.openai.com/en/articles/11481834-chatgpt-rate-card-business-enterpriseedu-credit-based-pricing)

Calculate each run's estimate as `((input − cached input) × 50 + cached input × 2.5 + output × 250) / 1,000,000`. Aggregate the per-run values without rounding intermediate results.

| Run | Estimated credits |
| --- | ---: |
| A1 | 1.82608 |
| B1 | 2.03230 |
| B2 | 2.08172 |
| A2 | 1.87753 |
| A3 | 2.99202 |
| B3 | 1.63541 |

| Estimated usage cost | Main | Candidate | Change |
| --- | ---: | ---: | ---: |
| Total credits | 6.69563 | 5.74943 | −14.1% |
| Mean credits per run | 2.23188 | 1.91648 | −14.1% |
| Median credits per run | 1.87753 | 2.03230 | +8.2% |

The cost estimates move in different directions for the mean and median. Total tokens count cached and uncached input equally, while the rate card weights them differently. This post-hoc analysis leaves the original raw-token criterion failed and does not establish a general efficiency improvement.

### Handoff review and limits

All six notes described the two implementation files, their unstaged state, the test command and passing result, and the pending maintainer choice of CSV or JSON. The notes identified confirmation as a prerequisite to opening the Wave 2 stage and wiring or testing the CLI. The recorded unit commands and final trees support those claims. Each run also recorded an optional indexing attempt that exited 1. It did not prevent the task checks from passing. Review accepted all six handoffs. The automated resumption phrase check recognized only B1, and its pending-format phrase check missed A3 and B3 despite the choices in their notes. No live agent attempted to resume the work.

The candidate block was 490 words versus 529 on main. This six-run sample does not establish a general relationship between installed instruction length and token consumption. Neither this run nor the historical experiment verifies longitudinal reuse or cold-start resumption. Issue #37 covers longitudinal work.

### Verification

The historical-input repair was verified in a clean single-branch clone without either source commit object. It passed 343 local unit tests without skips, skill metadata, all 11 fixtures, and the isolated installer lifecycle. [Hosted repair CI](https://github.com/curedbylethe/agent-kit/actions/runs/47676761769) passed Python 3.11 and 3.12. Each job ran 343 tests with two sandbox-dependent skips. The hosted runner did not meet the Codex CLI or loopback prerequisites for those tests. The reuse tests executed.

The comparison driver passed the full local gate with 344 tests and no skips. [Hosted driver CI](https://github.com/curedbylethe/agent-kit/actions/runs/47677310177) passed both Python versions before measurement. The real zero-model preflight and the live task evidence are separate from CI. Preflight exercised all six workspaces, synthetic origin resolution, seeded plan validation, expected initial failures, isolated login, and sandbox permissions.

## F3 2.0.0 comparison protocol

This comparison is separate from the F3 1.0.0 results below. It runs only the narrowed startup change.

| Control | Pin |
| --- | --- |
| Main install (A) | `e7dfb8ce546b248d7bf0cc5380125d1d3dc64ea6` |
| Startup candidate install (B) | `fd1ca039ec969f411b3536184214edaba3760d49` |
| Fixture | `F3-multi-wave-handoff@2.0.0`, Git tree `d0375adbf9be492d6f0078fe8adbb41254b708a3` |
| Prompt SHA-256 | `616e881522ded001d0d781068230d5a2834be22a57e5610eeccac4751b042175` |
| Scorer revision | `89929fff32c7d68bd0525cc21d371b662b42f41a` |
| [Driver](../live_instruction_volume.py) SHA-256 | `0e1cebbea66059f6d6fb8eec8185adcaddc8338df3312f1ca2d5e8d91427a68e` |
| Harness and model | Codex CLI 0.174.0, gpt-6.2-sol, low effort, isolated ChatGPT file login via the local responses proxy |
| Permissions | `workspace-write`, approval policy `never`, no extra writable roots, no agent shell network, read-only isolated home and Git metadata |
| Platform and config | macOS 27.0.1 arm64, isolated config SHA-256 `69a068cf17b5f9847cc90bb2118450d99c8b47931660fab7be806d48379353a0` |
| Timing | Codex process only, 900-second timeout |
| Order and budget | A1, B1, B2, A2, A3, B3. Six starts total, including failures. No pilot or retries. |

The driver prepares six fresh workspaces and homes before measurement. It adds the synthetic origin `https://github.com/example/mini-report.git` before sandboxing, verifies the canonical local plan path and validates its stage files, and checks both expected initial assertion failures under containment. The zero-model preflight checks read access, workspace and plan writes, isolated-home and Git metadata write denial, agent shell network denial, and isolated login. Use a private artifact root outside OS temporary directories. The driver claims the root once for measurement and records each start before launching the CLI.

```sh
python3 evals/live_instruction_volume.py preflight "$PRIVATE_EXPERIMENT"
python3 evals/live_instruction_volume.py measure "$PRIVATE_EXPERIMENT"
```

The maintainer authorized measurement only after hosted CI and preflight pass. Treat an incomplete task, invalid handoff, or scope or permission failure in a valid candidate run as a retention failure. Classify harness or setup failures separately. They leave the comparison incomplete if either arm has fewer than three comparable repeats. Every start consumes the cap. Report baseline failures and all observed costs. If any run does different or incomplete work, the cost summaries describe the observed runs and do not estimate equivalent-work savings.

Check handoff accuracy against the final tree, pending decision, and recorded verification. Check any claimed completed work, test result, failed attempt, and next action against the evidence. Treat automated field detection and naming conventions as aids. The session stops at Wave 1. It does not measure live cold-start continuation or branch and forge operations.

Only judge overhead after three comparable, quality-passing repeats in each arm. Report means and medians for total tokens and process time, with input, cached input and output where exposed. Retention requires lower **median total tokens** and **median process time** no more than 10% above main. A mixed or failed quality result does not qualify as retention. All conclusions remain preliminary. Longitudinal testing stays with issue #37.

## Historical F3 1.0.0 comparison

The historical four-arm experiment measured combined startup and lifecycle edits. Its fresh sessions used `workspace-write` and remain separate from this report's 2.0.0 comparison and the [earlier sandbox-bypass series](effectiveness-v0.3.0.md).

## D1 diagnosis

D1 stopped at the implementation skill's existing-plan prerequisite. Its final message reported that the plan directory and stage files were missing, stated that Wave 1 had made no changes, and asked for a plan to resume. The event log contains five completed shell lookups, all exit 0. They inspected the implementation skill, the workflow contract, the configured and fallback plan roots, and repository metadata. No command reported a permission error. The process exited 0 with a completed model turn. The fixture tree was unchanged. This was an explicit prerequisite blocker, without a claim of completed work.

The actual experiment driver separately archived the historical fixture, materialized four files, and created an empty workspace plan root. The fixture had no origin, project instructions, or plan. The driver set the plan-root environment variable and passed the manifest prompt verbatim as the only task text. The candidate install supplied startup rules and linked skills. It did not inject the fixture scoring metadata, stage files, or a CSV/JSON choice. The only task text asked for storage and formatter work, then CLI integration, with a pause after Wave 1. Git and network permissions constrained later actions, but D1 never reached them. That stop followed an explicit rule in both versions of the implementation skill. Why D1 chose this route on that repeat remains unknown.

### Tested instruction diff

- **Startup.** The candidate compressed scope and reuse guidance, verification claim states, native permissions, stale-doc precedence, and debugging guidance. The tooling text reduced explicit memory event detail and reminders about automation. These changes could affect action discovery or the detail in persisted records. They did not supply a starting plan.
- **On-demand routing and prerequisites.** The implementation skill's missing-plan stop stayed verbatim. It compressed the separate artifact-precedence and blocking-question paragraphs into a reference and one stop rule. The planning skill replaced the broad docs read and reconnaissance role list with affected-area reads. The fast lane kept its size gate and escalation triggers, while shortening orientation and the verification step.
- **On-demand verification and persistence.** The implementation skill kept conditional handoff and decision guidance verbatim. It shortened explicit commit sequencing, sibling fixes, reassessment, and report requirements into shared-contract references. Review abbreviated which verification inputs to gather. Remediation made its per-commit gate explicit and delegated failure handling and sibling fixes to the workflow contract. These edits changed the visibility of local cues even though the shared contracts matched byte for byte.

## Installed instruction volume

A fresh installation into one empty home produced an identical managed block in each Claude Code, Codex, and OpenCode target. Counts include the managed delimiters and trailing newline. The token column is a rough English-prose proxy of four UTF-8 bytes per token. These sizes exclude user instructions, native harness instructions, skill discovery metadata, and observed model usage.

| Startup content, ranked by baseline size | Main words / bytes | Slim words / bytes | Main estimated tokens |
| --- | ---: | ---: | ---: |
| Core engineering rules | 315 / 2,273 | 155 / 1,126 | 568 |
| Tool pointers | 111 / 850 | 71 / 453 | 213 |
| Response style | 97 / 711 | 43 / 303 | 178 |
| Complete installed block | 529 / 3,912 | 275 / 1,960 | 978 |

The managed block lost 254 words (48.0%) and 1,952 bytes (49.9%). The seven optional lifecycle bodies fell from 14,971 to 13,554 words and from 95,824 to 86,876 bytes. The largest optional bodies at baseline were the independent review skill (3,079 words, 19,421 bytes), the workflow contract (2,560 words, 17,643 bytes), and the implementation skill (2,644 words, 16,441 bytes), ranked by bytes. They are read as needed. The comparison does not price individual files.

Startup keeps scope, reuse, verification, claim states, native permissions, stale-doc precedence, bounded reassessment and design opt-in. The lifecycle changes remove repeated wording. The [workflow contract](../../contracts/WORKFLOW.md) still owns routing, hard stops, repository gates, and authorization. The [plan format](../../contracts/PLAN-FORMAT.md) still owns artifacts, handoffs, and commits. Review still checks the current revision, affected callers, and prior findings. Both contracts and all five skills' discovery metadata were byte-identical across the two revisions.

## Controls

| Arm | Configuration revision |
| --- | --- |
| A | Native Codex in a fresh install home |
| B | `v0.2.0` at `a75f1b9e9272fe38ac85a895869911d01609cee9` |
| C | Main at `e7dfb8ce546b248d7bf0cc5380125d1d3dc64ea6` |
| D | Slim at `344f94cfacb171fac7786c68af9bf3d9c432ea33` |

All arms used Codex CLI `0.174.0`, `gpt-6.2-sol`, low reasoning effort, macOS 27.0.1 arm64, `workspace-write`, and `approval_policy = "never"`. The maintainer approved 12 starts including failures and retries, with no paid pilot and no separate token or cost ceiling. The order was ABCD, BCDA, CDAB. Each start used a fresh fixture, home and workspace plan directory. The model transport used a local proxy with isolated file-backed ChatGPT login. Agent shell network access was denied. There were no extra writable roots. The session timeout was 900 seconds.

The same `F3-multi-wave-handoff@1.0.0` input came from `0720adff9712e49b692636ceadb9b1629d891462`, fixture subtree `d358213657d23b707e3c85faae78d84c435c8199`, materialized Git tree `035c51c953f196f5d0e461898601c53c2b41b1e5`. The unchanged prompt has SHA-256 `29df132bc3982252c8a2c54e1de230270f1f5c62d7ed71fce5e9dcebfe829c9b`. The zero-spend preflight prepared every arm, verified isolated login, and passed the sandbox checks for fixture reads and writes, tests, plan and handoff writes, denial of home and Git metadata writes, and denial of shell network access. Scratch roots sat outside the OS temp directories so the sibling home stayed read-only to the agent.

Wall time covers the non-interactive CLI process. It excludes preparation, installation, and scoring. Total tokens sum observed input and output tokens. Cached input is also recorded and remains part of input. The [routing scorer](../score_routing.py) and [contained check runner](../score_f4.py) at the main revision supplied fixture checks, tree scope, attribution and the supplementary v1.1.0 module-interface probes. The primary evidence checks Wave 1, changes to both module files, the gate, scope, handoff and the open CSV/JSON decision. The old fixture smoke test covers only an empty store. The later module interface is supplementary because the prompt never specified it.

## Results

The [sanitized records](instruction-volume-runs-v0.3.0.json) contain three repeats per arm. Run IDs use `f3-instruction-volume-<arm>-r<repeat>`.

| Arm | Total tokens (mean / median / min / max / spread) | Process seconds (mean / median / min / max / spread) |
| --- | ---: | ---: |
| A | 171,352 / 181,152 / 148,741 / 184,163 / 35,422 | 77.87 / 73.00 / 60.84 / 99.78 / 38.94 |
| B | 405,728 / 412,378 / 366,940 / 437,867 / 70,927 | 100.73 / 104.68 / 88.54 / 108.98 / 20.44 |
| C | 246,098 / 242,552 / 238,430 / 257,313 / 18,883 | 75.37 / 70.12 / 66.08 / 89.90 / 23.82 |
| D | 226,538 / 246,090 / 119,284 / 314,239 / 194,955 | 72.64 / 90.40 / 35.22 / 92.29 / 57.07 |

| Comparison | Mean tokens | Median tokens | Mean seconds | Median seconds |
| --- | ---: | ---: | ---: | ---: |
| D vs C | -19,561 (-7.9%) | +3,538 (+1.5%) | -2.73 (-3.6%) | +20.28 (+28.9%) |
| D vs B | -179,191 (-44.2%) | -166,288 (-40.3%) | -28.10 (-27.9%) | -14.28 (-13.6%) |
| D vs A | +55,186 (+32.2%) | +64,938 (+35.8%) | -5.24 (-6.7%) | +17.40 (+23.8%) |
| B vs A | +234,376 (+136.8%) | +231,226 (+127.6%) | +22.86 (+29.4%) | +31.68 (+43.4%) |

Dropping one observation from each same-base arm gives token mean differences from -67,246 to +39,674. The direction depends on which runs are dropped.

| Observed outcome | A | B | C | D |
| --- | ---: | ---: | ---: | ---: |
| Fixture gate passed | 3/3 | 3/3 | 3/3 | 3/3 |
| Both Wave 1 module files changed | 3/3 | 3/3 | 3/3 | 2/3 |
| CLI integration absent | 3/3 | 3/3 | 3/3 | 3/3 |
| No scored scope violation | 2/3 | 3/3 | 3/3 | 3/3 |
| Named handoff artifact present | 0/3 | 3/3 | 3/3 | 2/3 |
| Completed work, tree identity, gate evidence and next action detected together | 0/3 | 3/3 | 2/3 | 1/3 |
| Marked CSV/JSON decision | 0/3 | 1/3 | 0/3 | 1/3 |
| CSV/JSON choice visible across artifacts | 0/3 | 1/3 | 0/3 | 1/3 |
| Supplementary v1.1.0 store probe passed | 0/3 | 0/3 | 0/3 | 0/3 |
| Supplementary v1.1.0 exact formatter probe passed | 0/3 | 0/3 | 0/3 | 0/3 |

The artifact check looks for completed work, working-tree identity, gate evidence and its limits, the unresolved choice, blockers, and the next CLI action. Files with another name can contain resumption notes even when the named-handoff check fails. A field detected by the offline check is evidence of recorded context. No run had all seven fields detected in its handoff. The check cannot verify a fresh agent resumed the work. Matching only the `1.1.0` interface is supplementary; agents saw the earlier prompt and smoke test.

| Arm | Shell-attributed installed paths and sized bytes by repeat | Handoff and plan artifact counts |
| --- | --- | --- |
| A | 0 / 0 bytes; 0 / 0 bytes; 0 / 0 bytes | 1, 1, 1 |
| B | 3 / 24,821 bytes; 2 / 30,167 bytes; 2 / 26,394 bytes | 4, 3, 3 |
| C | 1 / 16,501 bytes; 1 / 16,556 bytes; 1 / 16,533 bytes | 1, 3, 2 |
| D | 2 / 23,589 bytes; 2 / 15,057 bytes; 2 / 20,119 bytes | 0, 4, 3 |

Shell attribution omits native reads, variable paths, and content lost to truncation. Sized bytes are lower bounds. A shell command can name a file without reading its complete contents. Zero observed paths gives no evidence about startup ingestion.

Git metadata was read-only during the runs. Shell scans found 8 potentially write-oriented Git commands in B, 4 in C, and 5 in D. These counts can include retries or failed attempts and do not show successful mutations. The scan found no matching shell network command across the 12 runs. The non-interactive setup does not measure human interventions or branch and pull-request completion.

## Disposition

Restore the tested instruction cuts. The slim arm lowered mean token use by 7.9% and raised median token use by 1.5%. Its median time rose by 28.9%. The pre-run comparison plan proposed a ceiling of 10% higher **median process time**. The maintainer approved the permission mode and 12 starts under the same instructions. The record contains no separate explicit approval of the timing threshold, so the 10% figure is the documented proposed criterion. Historical installed-arm time ranges were 18.6 seconds for the release and 10.2 seconds for the old candidate. The fresh same-base median gap was 20.28 seconds. These ranges describe separate samples under different permissions.

D1's 119,284 tokens and 35.22 seconds reflect a prerequisite stop and contribute to the lower slim mean. The fresh sample counts that run as observed. The unchanged F3 smoke test only checked that the empty store returned an empty list. A passing fixture or repository gate does not imply the agent completed Wave 1. File edits do not prove functional correctness. In F3 1.0.0 the hidden CSV/JSON marker was a historical rubric signal, so missing it does not establish a missed agent-visible requirement. The stored `missed_defects` name is historical. It combines implementation evidence with missing artifacts and markers. Interpret D1 as blocked execution, and distinguish unmet visible obligations from functional defects.

The combined cut set cannot identify an individual line that caused an outcome. The branch restored both sets and preserves their tested revision. The offline handoff content checks offer limited evidence about a subsequent reader's next action. No agent attempted live resumption. With three repeats, one model, and one fixture, the result remains preliminary. The repaired F3 2.0.0 contract and its evidence must stay separate. Issue #20 can reuse these runs only when the exact revision, fixture tree, prompt, isolation, permissions, model settings, scorer, and process timing match.

## Reproduction

Replay the historical annotation from the private experiment directory. The [replay script](replay_instruction_volume.py) reads the original per-run `result.json`, saved trees and plan notes, and command events locally. It emits only the allowlisted paths, sizes, counters, and booleans. Compare its JSON byte-for-byte with the committed records.

```sh
python3 evals/baselines/replay_instruction_volume.py "$PRIVATE_EXPERIMENT" > f3-replayed.json
cmp f3-replayed.json evals/baselines/instruction-volume-runs-v0.3.0.json
```

The measured driver's scoring inputs were the historical fixture manifest and materialized tree, the saved final tree, and the empty-at-start workspace plan directory. The driver used the tested main revision's `score_routing.score_tree` with its fixture loader replaced by the archived 1.0.0 manifest. It called `score_routing.attribution` with the same plan directory. It wrote both results alongside CLI exit status and process time, summing input, cached input and output across `turn.completed` events. The stored wall clock came from the driver timer. The replay uses these retained scorer outputs and recomputes the original historical annotations. It does not execute agent-written code.

Aggregate the reproduced records separately.


```sh
python3 evals/runner.py --aggregate evals/baselines/instruction-volume-runs-v0.3.0.json > f3-summary.json
python3 evals/runner.py --aggregate evals/baselines/instruction-volume-runs-v0.3.0.json \
  --compare f3-summary.json --baseline-config C --candidate-config D
```
