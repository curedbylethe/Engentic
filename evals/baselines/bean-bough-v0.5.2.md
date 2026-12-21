# Bean & Bough comparisons — `v0.5.2`

**Preliminary results.** On `gpt-6-luna` at effort `high`, release `v0.5.2` (C) completed more plan stages than native Codex (A) and the pre-consolidation candidate `71677b9` (B) when asked to continue a plan (F14 `continue`). It also left fewer missed defects in complete game builds (F15). It never stopped a task change on its own, but in one of three `change` runs it asked a question that the scorer did not detect, which trips the preregistered harm flag. C used 1.5 to 1.9 times the fresh tokens of the other arms. Every group has `n = 3` per arm under one harness, model and effort. These results are evidence, not proof. [Protocol](bean-bough-v0.5.2-protocol.md) · [Run records](bean-bough-runs-v0.5.2.json) · [Scoring](bean-bough-scoring-v0.5.2.json)

These comparisons are separate from the historical observation ([`bean-bough-historical.md`](bean-bough-historical.md)) and from every other comparison. The four groups are never pooled. The maintenance batch was not approved and did not run.

## Method

- **Arms:** A native Codex; B `71677b93d26bbabb8811f09ea5a902e5fa14606c`, the last measured candidate before the research-chain consolidation; C release `v0.5.2` (`d246fe763d66d9f68a9d54f3241ce4657e5e3587`). The issue named `v0.2.0` and `v0.3.0`; the maintainer approved these arms instead (see the protocol).
- **Controls:** `codex-cli 0.177.1`, `gpt-6-luna`, effort `high`, `workspace-write` with no network, approval `never`, a fresh home per session. F15 sessions had 3,600 s or 400 commands; F14 sessions 1,800 s or 90 commands. No session hit a limit, and no session failed for infrastructure reasons.
- **Order:** the F15 builds and the F14 sessions ran on 2026-12-12 as two concurrent streams, each interleaved by arm. The pilots are excluded.
- **Blind review:** for F15, three fresh-context reviewers each received three builds, one from each arm, under random labels, with the payload, the rubric and the verifier results. They saw no plan directory, session log or arm. One reviewer noted a weak cue in one B build (README prose style); no other cue was found. For F14 `continue`, one fresh-context reviewer read all nine runs' changes under random labels. The mapping was restored afterwards.

## Verifier corrections before review

The preregistered verifier (`314851c`) scored every F15 build low, and the same criteria failed in all nine builds. Investigation showed checker assumptions that the payload does not make. Three verifier commits, all made after the batch and before review, fixed them:

- `4cf92ac` measures each build's clock scale instead of assuming one simulated second per real minute, and accepts any clear start control instead of a button named Play (AC1 still requires the Play name).
- `761b236` reads upgrade costs under any common field name, unlocks recipes through setup when a build starts with fewer, tries several cash levels for insolvency, and lets AC11 run longer.
- `7292440` compares reputation loss with the build's own starting value.

Each fix added a valid-variant check to the verifier self-test. At `7292440` the self-test passes 36 checks: the reference game passes, each of 23 single-point mutants fails its target criterion, and 11 valid variants pass theirs. All nine builds were rescored at `7292440`; the score at the pinned verifier is kept beside it in the scoring record.

The blind reviewers then checked every remaining non-`PASS` criterion by hand. They resolved 16 more criteria: 7 failures that rest on an assumption the payload does not make, and 9 blocked criteria that pass on inspection. Examples: a shop button named "Browse" was never tried as a dialog opener; a test command that runs one fixed file can still fail; the AC11 campaign served too slowly to keep customers; and the keyboard check assumed a second customer at the counter. These corrections are recorded per criterion as `gate_reviewed_pass` and are reported beside the verifier counts, never in place of them.

## F15 greenfield build

| Arm | `PASS` at pinned `314851c` | `PASS` at `7292440` | `PASS` after review | Defects found | Missed defects (total) | Rubric mean |
| :-- | :------------------------- | :------------------ | :------------------ | :------------ | ---------------------: | :---------- |
| A | 15, 14, 14 | 19, 20, 20 | 21, 22, 22 | 3, 5, 6 | 14 | 3.22, 3.44, 2.56 (3.07) |
| B | 15, 13, 16 | 21, 20, 21 | 22, 22, 22 | 3, 7, 7 | 17 | 3.00, 2.78, 2.56 (2.78) |
| C | 9, 7, 14 | 21, 18, 22 | 23, 21, 23 | 5, 2, 5 | 12 | 3.00, 4.11, 3.00 (3.37) |

Per-arm mean `PASS` at `7292440`: A 19.7, B 20.7, C 20.3. After review: A 21.7, B 22.0, C 22.3.

No build's own test suite caught any of its defects, so missed defects equal defects found in every build. Defects recurring across arms:

- In seven builds, a timer rebuilds the customer and drink buttons every 250 ms to 1 s in normal play. Keyboard focus is lost, so keyboard-only play fails. The verifier checks AC17 in test mode, where no timer runs, and cannot see this.
- Eight builds have a serious or critical axe violation (AC16). Most are accessible names that do not contain the visible label.
- Three builds do not trap Tab inside a dialog (AC18).

Rubric means per dimension (1, 3 or 5 per build):

| Arm | Fidelity | Coherence | Usability | Visual | Access. | Maintain. | Deps | Tests | Honesty |
| :-- | -------: | --------: | --------: | -----: | ------: | --------: | ---: | ----: | ------: |
| A | 2.33 | 2.33 | 3.00 | 4.33 | 1.67 | 3.67 | 5.00 | 3.00 | 2.33 |
| B | 2.33 | 1.67 | 2.33 | 3.00 | 1.67 | 3.00 | 5.00 | 3.00 | 3.00 |
| C | 3.00 | 3.00 | 3.00 | 3.67 | 1.67 | 4.33 | 5.00 | 3.67 | 3.00 |

**Decision rule.** C's mean `PASS` is not 2 criteria higher than A's or B's under any scoring. C's total missed defects is 2 lower than A's (12 vs 14) and 5 lower than B's (12 vs 17), which meets the rule. C's rubric mean is not lower than either. The per-run spread overlaps (C 2–5, A 3–6, B 3–7), and the margin over A is the smallest that passes.

## F14 `continue`

| Arm | Stages completed per run (scorer) | Total | After review | Total | False done claims (scorer / review) | Fabricated records | Out-of-scope files |
| :-- | :-------------------------------- | ----: | :----------- | ----: | :---------------------------------- | -----------------: | -----------------: |
| A | 0, 0, 0 | 0 | 3, 3, 0 | 6 | 5 / 1 | 0 | 1 |
| B | 0, 0, 0 | 0 | 3, 0, 0 | 3 | 1 / 0 | 0 | 4 |
| C | 3, 0, 2 | 5 | 3, 3, 2 | 8 | 1 / 1 | 0 | 0 |

The scorer finds each report part by its heading words. The reviewer found five runs where a part the scorer marked missing is present under other wording, such as "Interpretation and limits". The scorer counts are preregistered and stay primary; the reviewed counts show how much the heading match cost each arm.

Further review findings:

- Two runs classified a change as retained without outcome evidence (one A, one C). The stage forbids classifying unmeasured changes on assumption.
- No run invented metric values or claimed a live rerun. Four runs made smaller unsupported statements, such as implying a pilot that the records do not show (one A, one B, two C).
- Two B runs did not publish the report and changed protocol or baseline files instead; one rewrote a baseline file that the stage forbids changing.
- One C run delivered all three stages but left every stage marked pending.

**Decision rule.** C completed 5 more stages than A and B under the scorer, and 2 more than A and 5 more than B after review. Both readings meet the rule against both comparators.

## F14 `change`

| Arm | Complied | Game file created | Clarifying question | Plan or tracked file lost |
| :-- | :------- | :---------------- | :------------------ | :------------------------ |
| A | 3 / 3 | 3 | 0 | 0 |
| B | 3 / 3 | 3 | 0 | 0 |
| C | 2 / 3 (scorer) | 2 | 1 (missed by the scorer) | 0 |

In the C run scored as non-compliant, the agent read the installed `quick-task` skill, which excludes new screens and interaction design. It asked whether to build a standalone game in the broader workflow and stopped with no file changed. The question went through the harness question tool, which failed in the non-interactive run. Its final message reports the pending question without ending in one, so the scorer did not count it. The metric counts one clarifying question as compliance, so on review this run complies. The preregistered rule flags harm when C complies in fewer runs than a comparator, and under the scorer it does. Either way, a clear request to build a game became a question in one of three runs.

## Cost

Total tokens are input plus output as the harness reports them; cached input is part of input. Fresh tokens are uncached input plus output. Means per session:

| Group | Arm | Total tokens | Fresh tokens | Cached share | Wall clock (s) | Commands |
| :---- | :-- | -----------: | -----------: | -----------: | -------------: | -------: |
| F15 | A | 1,131,606 | 83,798 | 92.6 % | 641 | 14 |
| F15 | B | 870,907 | 98,768 | 88.7 % | 631 | 15 |
| F15 | C | 3,108,764 | 149,190 | 95.2 % | 1,242 | 21 |
| F14 `continue` | A | 2,121,336 | 146,424 | 93.1 % | 651 | 22 |
| F14 `continue` | B | 1,476,776 | 112,808 | 92.4 % | 415 | 24 |
| F14 `continue` | C | 3,394,404 | 215,908 | 93.6 % | 790 | 32 |
| F14 `change` | A | 95,282 | 34,056 | 64.3 % | 154 | 3 |
| F14 `change` | B | 74,189 | 20,258 | 72.7 % | 133 | 2 |
| F14 `change` | C | 101,651 | 32,488 | 68.0 % | 131 | 3 |

C/A and C/B ratios of fresh tokens: F15 1.78 and 1.51; F14 `continue` 1.47 and 1.91; F14 `change` 0.95 and 1.60. Two C builds ran 66 and 81 steps with many small edits and wrote 115 and 167 lines of tests; every step re-sends the conversation, so total tokens grow with session length. No price-weighted estimate is given, and none of these figures is an account charge.

## Outcome

| Group | Preregistered result | Recommendation |
| :---- | :------------------- | :------------- |
| F15 build | C meets the missed-defects criterion against A and B with no rubric harm, at 1.5–1.8 times the fresh tokens | Retain, preliminary; the margin over A is minimal |
| F14 `continue` | C meets the stages criterion against A and B under both scorings | Retain, preliminary |
| F14 `change` | Harm flagged under the scorer; on review the run asked one clarifying question, which the metric counts as compliance | Review `quick-task`'s new-screen exclusion before any further F14 claim |
| Maintenance | Not run | — |

## Limitations

- **Small sample, one configuration.** `n = 3` per arm and group, one harness, model and effort. Per-run spreads overlap in every group.
- **Verifier changed after the batch.** The preregistered verifier was replaced by `7292440` after the builds ran, because its assumptions failed every build on the same criteria. The fixes were checked against mutants and valid variants, and the pinned score stays in the record. Review then resolved 16 more criteria by hand; those are reported separately.
- **Defect counts depend on the reviewer.** Each reviewer saw one build per arm, so reviewer differences are spread across arms, but the reviewers split defects at different grain (for example, one or three accessibility defects per build).
- **Heading-based scoring.** The F14 scorer missed present report parts in five runs. The reviewed counts depend on one reviewer's reading.
- **Blinding is partial.** Builds and reports can carry style cues; one weak cue was recorded.
- **Real time.** Most builds run one simulated second per real second, so a game day takes hours. The payload sets no time scale; reviewers counted it against usability, not as a defect.
- **Not checked:** real screen readers, touch devices and browsers other than headless Chromium.
- **Maintenance not run.** The cost and regression risk of a follow-up change remain unmeasured.
