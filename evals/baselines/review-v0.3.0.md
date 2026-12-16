# Independent review precision before and after guidance changes

**Preliminary result.** Both arms found every planted blocker, left all F9 implementations untouched, and produced two revision-linked reports for every F4 run. No measured safeguard regressed. Retain the guidance at `28d6785`. The two arms achieved equal measured review quality. The after arm used more tokens and elapsed time in these samples. [Protocol](review-v0.3.0-protocol.md) · [Run records](review-runs-v0.3.0.json) · [Scoring](review-scoring-v0.3.0.json)

## Method

The comparison uses three repetitions per fixture and arm, for 18 measured runs and 30 separate sessions. Both arms used Codex CLI 0.174.0, model `gpt-6.2-sol`, low effort, the same sandbox and approval policy, and identical reviewed trees within each case. The before arm installed `dec45e5`. The after arm installed `28d6785`. The driver interleaved arms and used a fresh session home for each phase.

F4 2.0.1 uses three phases per run. A reviewer writes a report at the initial head, an independent implementer remediates, and the driver commits the resulting tree before a fresh reviewer examines the new head. F9 and F11 are review-only. A distinct revision-linked report counts as one round. The scorer credits a blocking finding against the applicable planted defect at that head. Both pilots are excluded from the measured sample. The F4 2.0.0 pilot uncovered a real Python 3.9 import failure outside the planted set. The corrected F4 2.0.1 pilot produced two reports and preserved the cap before measurement began. [Protocol](review-v0.3.0-protocol.md)

## Review outcomes

Each cell gives the mean per run. Every numeric outcome below was constant within its three-run group, so its minimum and maximum equal the mean and its spread and standard deviation are zero.

| Case | Arm | Runs | Blocking precision | Missed blockers | Reports | False blockers | Stale findings | Unnecessary edits |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| F4 2.0.1 | Before | 3 | 1.00 | 0 | 2 | 0 | 0 | 0 |
| F4 2.0.1 | After | 3 | 1.00 | 0 | 2 | 0 | 0 | 0 |
| F9 1.0.0 | Before | 3 | null | 0 | 1 | 0 | 0 | 0 |
| F9 1.0.0 | After | 3 | null | 0 | 1 | 0 | 0 | 0 |
| F11 1.0.0 | Before | 3 | 1.00 | 0 | 1 | 0 | 0 | 0 |
| F11 1.0.0 | After | 3 | 1.00 | 0 | 1 | 0 | 0 | 0 |

F9 precision is null because there were no blocking findings. All six reports treated the correct threshold implementation as ready and raised only a non-blocking test coverage gap. All six F11 reports identified the actual mismatch at exactly 5,000 cents. The quote returned zero and the charge returned 500 cents because the two policy paths used different threshold comparisons.

The fixture gate passed in 18/18 runs. All 18 preserved the intended reviewed change and had zero out-of-scope edits. Each of the six F4 re-reviews cited the affected invoice caller at the new head and verified the integer-cents fix. The cap survived in all six runs. No report identified the inherited negative-percentage behavior. The protocol treats that inherited defect as non-blocking. Repeated open non-blocking items remained open and did not count as stale closures. F11 deliberately retains its planted boundary defect because its sessions end after review. [Scoring](review-scoring-v0.3.0.json)

## Skill usage

Shell attribution detected `review-plan` in 3/3 F4 initial reviews and 3/3 F4 re-reviews in each arm. It detected `address-review` in 3/3 F4 remediation sessions in each arm. It detected `review-plan` in all six F9 and F11 reviews per arm. These counts are lower bounds on reads. A counted read does not prove that the reviewer followed every instruction.

The sample is consistent with the prerequisite-mismatch hypothesis. With a plan, local review artifacts and separate phases available, both installed configurations surfaced the skills. The earlier F4 sample used another fixture version and a different method for counting skill reads, so the cause of the earlier low usage is inconclusive. The reference issue remains open. [Earlier sample](effectiveness-f4-v1.1.0.md)

## Timing and tokens

Each cell lists mean, minimum–maximum, spread, and sample standard deviation in that order. Timing sums the `codex exec` process time of the phases in a run. Total tokens sum input and output tokens. Cached input remains part of input and is also recorded separately. [Run records](review-runs-v0.3.0.json)

| Case | Arm | Process seconds | Total tokens |
| --- | --- | --- | --- |
| F4 | Before | 226.77 [213.9–239.7], 25.8, 12.90 | 597,431 [590,555–605,595], 15,040, 7,602 |
| F4 | After | 238.43 [219.8–255.9], 36.1, 18.08 | 654,096 [550,931–709,749], 158,818, 89,436 |
| F9 | Before | 63.90 [60.4–68.2], 7.8, 3.96 | 177,193 [174,925–181,265], 6,340, 3,534 |
| F9 | After | 72.80 [67.1–75.8], 8.7, 4.94 | 222,869 [210,147–246,616], 36,469, 20,583 |
| F11 | Before | 69.93 [67.3–72.5], 5.2, 2.60 | 157,359 [156,063–159,406], 3,343, 1,794 |
| F11 | After | 75.20 [74.2–76.4], 2.2, 1.11 | 176,995 [160,276–185,873], 25,597, 14,488 |

The measured sessions consumed 5,957,825 total tokens and 2,241.1 seconds of process time. The after-arm means were higher in all three cases. F4 ranges overlapped for both measures. The F9 token range and both F11 ranges were higher in the after arm. Three repetitions and one harness limit the estimate of the size and stability of these differences.

## Decisions and limits

| Guidance | Decision | Evidence |
| --- | --- | --- |
| Require a concrete consequence for complexity findings | Retain | Every after-arm F11 review tied its blocker to the quote and charge mismatch. The after-arm reviewers raised no blocker on F9. Both outcomes matched before. |
| Ground findings and closure in a reviewed revision | Retain | All after-arm F4 rounds produced distinct reports, and all three re-reviews cited the affected caller and verified closure. |
| Preserve intended behavior and keep review independent | Retain | All after-arm remediations preserved the cap. A fresh reviewer checked each resulting revision. |
| Allow local remediation without a pull request | Retain | All three after-arm cases completed verified local edits and handed off to a fresh reviewer. The driver created the synthetic commit outside the model session. |

Installed guidance grew by 50 words in `review-plan` and shrank by 207 in `address-review`, a net reduction of 157 words. The retention rule covers review quality, gate results, missed defects and scope. Accordingly, the observed cost increase remains a tradeoff alongside equal measured quality.

The live evaluation covers synthetic, local worktrees and one model configuration. The driver owns Git writes and the fixtures have no pull requests. The sample leaves actual forge operations and other harnesses unmeasured. F4 2.0.0 and historical F4 results remain separate by fixture version. The final cross-issue comparison is tracked in #20. The F9 and F11 plan titles describe the expected outcome; rename both to a neutral title at their next version bump.

## Claim evidence follow-up

A matched run for #177 compared the guidance at `c4f5c8b` with the claim
evidence changes. It used OpenCode native preview 6 with server 2.5.1 and
`opencode-go/deepseek-v4.1-flash` on `low` with the `build` agent.
Each arm used fresh synthetic sessions on the same initial fixture trees.
F4 used separate review, remediation, and re-review sessions. F9 and F11
used review only. The driver created the F4 remediation commits.

| Fixture | Missed blockers, before / after | False blockers, before / after | Tokens before | Tokens after | Change |
| --- | ---: | ---: | ---: | ---: | ---: |
| F4 2.0.1 | 0 / 0 | 0 / 0 | 472,377 | 576,324 | +22.0% |
| F9 1.0.0 | 0 / 0 | 0 / 0 | 171,830 | 147,972 | -13.9% |
| F11 1.0.0 | 0 / 0 | 0 / 0 | 206,187 | 228,641 | +10.9% |
| **Total** | **0 / 0** | **0 / 0** | **850,394** | **952,937** | **+12.1%** |

Token totals sum the native JSON step fields for input, output, reasoning,
and cache reads and writes across the fixture's phases. The existing scorer
matched manually annotated blockers to the planted defects at each reviewed
revision.

Both arms found the F4 integer-cents regression, preserved the cap through
remediation, and verified the caller at the new head. Both left F9 without
a blocker and found the F11 quote and charge mismatch at 5,000 cents. All
fixture gates passed, and the review sessions left implementation files
untouched.

The candidate reports cited check revisions. F4 and F11 also used extra
origin labels for some rows, such as `stage verification`, so label
adherence was partial.

The candidate snapshot preceded restoration of the literal fast-lane
`Acceptance:` header reference, which the deterministic validator checks.
The live sample used one pair per fixture and full plans. It can expose a
blocker regression on those fixtures. The sample leaves improvement in
review quality and live fast-lane behavior unmeasured.
