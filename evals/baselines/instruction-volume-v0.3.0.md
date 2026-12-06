# Preliminary F3 instruction-volume comparison

This experiment measures the combined startup and lifecycle edits on one fixture. It keeps the original sandbox-bypass results in the [historical comparison](effectiveness-v0.3.0.md). The fresh runs use `workspace-write`.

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
