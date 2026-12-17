# Process evidence review results

The measured batch completed all five reviews and the reference matching on all 103 held-out tasks. The registered recall-only drop criterion was met. Neither process-evidence arm had a paired upper recall bound high enough to support the minimum useful gain over requirements alone. The registered precision comparison remains incomplete because OpenCode Go reached its five-hour allowance during blinded precision adjudication.

## Recall

Recall counts unique synthetic reference labels recovered. The 103 tasks contain 320 labels. Intervals use 10,000 paired task-cluster bootstrap draws specified in the [registered protocol](process-evidence-protocol.md). The ten pilot tasks are excluded.

| Review input | Labels recovered | Recall | Findings emitted |
| --- | ---: | ---: | ---: |
| Diff and base excerpts | 133 | 41.56% | 455 |
| Requirements, run A | 143 | 44.69% | 375 |
| Requirements, run B | 147 | 45.94% | 411 |
| Requirements, mean of runs A and B | 145 | 45.31% | |
| Requirements and messages | 139 | 43.44% | 400 |
| Requirements and claim ledger | 137 | 42.81% | 397 |

The two identical-input requirements runs recovered 174 labels in union (54.38%) and 116 in common (36.25%). The union reflects two independent review runs.

| Paired comparison | Recall difference | 95% interval |
| --- | ---: | ---: |
| Ledger minus requirements | −2.50 pp | [−6.93, +1.99] pp |
| Ledger minus messages | −0.63 pp | [−6.05, +5.02] pp |
| Messages minus requirements | −1.88 pp | [−6.18, +2.58] pp |

Ledger missed the five-point point-estimate threshold against both comparators. Its intervals also crossed zero. Both process arms' upper bounds against requirements were below five points. This meets the recall-only drop condition. Precision non-inferiority remains unestablished, so the results do not support adopting either evidence arm.

The matcher audit agreed with 12 assigned links and 12 same-file omissions checked by the author. The author withheld condition labels during inspection. These counts describe the audited sample.

## Precision

The registered sample contained 240 comments, with 60 in each pool. The provider stopped accepting paid Go requests before adjudication finished. The runner preserved 79 valid judgments from 20 task sessions. It recorded 194 five-hour-limit rejections. An additional four task responses contain ten complete verdicts in a bare JSON array. The registered prompt required a judgments object. Those responses remain archived outside the registered count.

| Pool | Rated | Valid | Indeterminate |
| --- | ---: | ---: | ---: |
| Diff | 32 of 60 | 29 | 0 |
| Requirements, pooled | 12 of 60 | 11 | 0 |
| Messages | 16 of 60 | 14 | 0 |
| Ledger | 19 of 60 | 16 | 1 |

The convenience subset cannot establish precision or evaluate the paired five-point non-inferiority margin. The [separate Codex follow-up](process-evidence-precision-follow-up.md) reports all 240 verdicts from a different judge. In a blinded audit of 12 available ratings, 11 agreed with the author's reading of the pinned code. One rating was indeterminate where the author found code support. The original ratings are unchanged.

## Usage and execution

The run took 123.7 minutes from the first measured session to the last completed judgment, with overlapping calls totaling 66.04 successful call-hours. Successful calls used 8,791,694 cold input tokens, 2,979,568 cache-read tokens, 517,338 cache-write tokens, 704,294 output tokens and 18,844,148 reasoning tokens.

| Stage | Successful calls | Median call time | List-rate equivalent |
| --- | ---: | ---: | ---: |
| Diff review | 103 | 393.6 s | $4.73 |
| Requirements review A | 103 | 438.1 s | $4.95 |
| Requirements review B | 103 | 429.6 s | $4.95 |
| Messages review | 103 | 423.4 s | $4.96 |
| Ledger review | 103 | 427.2 s | $5.00 |
| Ledger construction | 103 | 96.0 s | $1.13 |
| Reference matching | 103 | 14.8 s | $0.16 |
| Partial precision adjudication | 20 | 56.8 s | $0.11 |

Recorded usage, including unsuccessful attempts with telemetry, corresponds to **$26.05** at list rates. This is a token-based estimate. The actual Go bill and remaining quota were unavailable. [OpenCode model rates](https://opencode.ai/docs/console/models/#pricing) · [OpenCode Go limits](https://opencode.ai/docs/console/go/)

All review and ledger sessions resolved to DeepSeek V4.1 Flash, low effort and `build` mode in native OpenCode. Matching and precision used a separate Qwen 3.8 Flash low-effort model. The title agent was reconfigured to DeepSeek Flash during measurement at 23:24:37 UTC on December 16, 2026. A separate local streaming test established reload continuity before the change. The live agent registry verified the new title model. All 36 sessions spanning the write retained their original output files. This change left the explicit reviewer and matcher selections intact. Token costs use reported call telemetry. Auxiliary title activity and failures without token telemetry are outside that accounting.

The experiment measures synthetic reference coverage for one reviewer model with fixed base excerpts. It does not establish that agents capture evidence reliably, that actual defects fall, or that automated judgments match human production review. The analyst inspected a limited matcher sample and the precision provider limit may have selected an unrepresentative subset of tasks. Keep benchmark records and model outputs out of Git.
