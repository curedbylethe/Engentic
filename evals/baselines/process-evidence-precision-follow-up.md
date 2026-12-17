# Process evidence precision follow-up with a different judge

GPT-6 Luna judged all 240 comments from the original frozen precision sample. Its results are separate from the [original Qwen adjudication and recall results](process-evidence.md). The recall-based decision to drop evidence capture stands.

The follow-up reused the completed reviews, reference matches, task text, patch, base excerpts, opaque finding IDs, and exact adjudication prompt. It used 88 fresh Codex CLI 0.178.0 sessions with GPT-6 Luna, medium reasoning effort, and standard service tier. Fast and Ultrafast modes were disabled. The resolved local configuration confirmed those settings. Review condition, reference labels, and previous judgments were withheld. Luna's outputs were validated against the frozen IDs and saved separately. [Codex configuration reference](https://developers.openai.com/codex/config-reference)

## Precision

The original rule counts indeterminate judgments as invalid. The requirements pool samples comments from both independent reviews using the same requirements input. This measures per-comment precision for the original conditions. A merged two-review report would require its own sample.

| Condition | Valid | Indeterminate | Sample | Precision |
| --- | ---: | ---: | ---: | ---: |
| Diff and base excerpts | 47 | 0 | 60 | 78.3% |
| Requirements, two runs pooled | 47 | 5 | 60 | 78.3% |
| Requirements and messages | 51 | 1 | 60 | 85.0% |
| Requirements and claim ledger | 53 | 2 | 60 | 88.3% |

The original acceptable precision loss is five percentage points. A paired 95% interval passes when its lower bound is at least −5. It fails when its upper bound is below −5. An interval crossing −5 is inconclusive. The follow-up retained the original 10,000 paired task-cluster bootstrap draws and seed.

| Comparison | Precision difference | Paired 95% interval | Five-point threshold |
| --- | ---: | ---: | --- |
| Ledger minus requirements | +10.00 pp | [−1.14, +21.72] pp | Pass |
| Ledger minus messages | +3.33 pp | [−9.31, +16.16] pp | Inconclusive |
| Messages minus requirements | +6.67 pp | [−7.61, +21.41] pp | Inconclusive |
| Messages minus ledger | −3.33 pp | [−16.16, +9.31] pp | Inconclusive |

Counting indeterminate judgments as valid gives 78.3%, 86.7%, 86.7%, and 91.7%, respectively. The ledger clears the precision threshold against requirements alone. Its result against messages remains inconclusive. Neither process arm met the original recall requirement.

## Agreement with Qwen

On the requested 75 overlapping comments, the judges agreed on 63 of 75 exact three-way verdicts (84.0%). They agreed on 65 of 75 registered binary outcomes (86.7%) when invalid and indeterminate count together. Three-way Cohen's κ was 0.26. Rows are Qwen verdicts and columns are Luna verdicts.

| Qwen verdict | Luna valid | Luna invalid | Luna indeterminate |
| --- | ---: | ---: | ---: |
| Valid | 61 | 5 | 1 |
| Invalid | 4 | 2 | 1 |
| Indeterminate | 0 | 1 | 0 |

One Qwen task completed after the original 75-comment snapshot, supplying four additional valid-schema verdicts. Including those brings exact agreement to 64 of 79 (81.0%) and binary agreement to 66 of 79 (83.5%). The overlap followed Qwen completion before its usage limit and may differ from the full sample. Agreement compares two model judges. Human production-review agreement remains unmeasured.
