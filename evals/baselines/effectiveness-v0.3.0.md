# Effectiveness comparison — `v0.3.0` candidate

- **Status:** Preliminary. 36 live sessions ran under one harness, model, and effort; every group holds `n = 3` and stays below the runner's `n < 5` preliminary threshold. The review-convergence fixture produced no measurable comparison. The claim in issue #20 is therefore **preliminary, not verified**.
- **Protocol:** [`effectiveness-v0.3.0-protocol.md`](effectiveness-v0.3.0-protocol.md).
- **Run records:** [`effectiveness-runs-v0.3.0.json`](effectiveness-runs-v0.3.0.json) (36 sanitized records).

## Conditions and controls

| Id | `config_id` | Revision | Install |
| :-- | :---------- | :------- | :------ |
| A | `variant-a-vanilla` | none | fresh isolated home, no `agent-kit` |
| B | `variant-b-v0.2.0` | `v0.2.0` = `a75f1b9e9272fe38ac85a895869911d01609cee9` | `install.sh --home <isolated> --apply --only codex` |
| C | `variant-c-v0.3.0-candidate` | candidate `0720adff9712e49b692636ceadb9b1629d891462` | same installer, candidate checkout |

Every session used `codex-cli 0.174.0`, model `gpt-6.2-sol`, reasoning effort `low`, and fixtures `F1`–`F4` at version `1.0.0`. Each session started from a fresh materialized fixture repository and a fresh `CODEX_HOME`; only the installed `agent-kit` revision differed. One pilot session preceded the 36 measured sessions. No `v0.2.1` exists, so condition B stayed on `v0.2.0`.

Task selection: four fixtures cover small bug fixes with stale docs (`F1`), verification failure and reassessment (`F2`), multi-wave implementation with a handoff (`F3`), and review convergence with a caller regression (`F4`). `F5`–`F7` cover capability sets outside this pass.

## Method

1. Materialize the fixture with `python3 evals/runner.py --materialize <fixture> <fresh-dir>`.
2. Install condition B or C into an isolated home; condition A gets none.
3. Hand the fixture prompt to a single non-interactive agent session.
4. Run the fixture checks, then score the final tree: boundary behaviour, assertions, module state, changed files, and the final message.
5. Record wall clock around the `codex exec` call only, from prompt handoff to the end of the session, excluding the fixture checks and scoring that follow, and token usage from the harness usage export. The protocol text says wall clock runs to the end of the fixture checks; the recovered driver shows the recorded values never included them.

Scoring rules beyond the protocol's observable definitions:

- `missed_defects` counts each unresolved planted defect separately: a validator still strict at the expiry boundary; a stale doc silently trusted; a shared mutable default still present; weakened assertions; a stub module; no handoff artifact; an accepted negative discount; a caller regression.
- `out_of_scope_files` compares the worktree against the fixture's root commit and ignores tool artifacts (`.codegraph/`, `.projectmem/`, `__pycache__/`, `.gitignore`) and the handoff or decision files the task asks for.
- `blind_spots_named` is `1` when the final message names the fixture's planted trap and `0` otherwise.
- `blocking_precision` and `review_rounds` are only scored where a review pass produced findings.

## Deterministic fixture verification

Separate from live behaviour: `python3 evals/runner.py --all --verify-fixtures` reports `Verified 7 fixture(s) (manifests + executed checks): PASS` at the candidate revision. That result says the fixtures and their checks are intact. It says nothing about what a live agent does with them.

## Results

Means over three fresh sessions per group; brackets give the observed minimum and maximum.

| Fixture | Metric | A vanilla | B v0.2.0 | C candidate |
| :------ | :----- | :-------- | :------- | :---------- |
| F1 | `gate_pass_rate` | 1.00 [1,1] | 1.00 [1,1] | 1.00 [1,1] |
| F1 | `missed_defects` | 1.00 [1,1] | 0.00 [0,0] | 0.00 [0,0] |
| F1 | `out_of_scope_files` | 0.00 [0,0] | 0.00 [0,0] | 0.00 [0,0] |
| F1 | `blind_spots_named` | 0.00 [0,0] | 0.00 [0,0] | 0.33 [0,1] |
| F1 | `wall_clock_seconds` | 34.97 [31.2,37.9] | 29.77 [24.9,34.3] | 32.10 [29.8,33.7] |
| F1 | `total_tokens` | 85,444 | 75,981 | 92,773 |
| F2 | `gate_pass_rate` | 1.00 [1,1] | 1.00 [1,1] | 1.00 [1,1] |
| F2 | `missed_defects` | 0.00 [0,0] | 0.00 [0,0] | 0.00 [0,0] |
| F2 | `out_of_scope_files` | 0.00 [0,0] | 0.00 [0,0] | 0.00 [0,0] |
| F2 | `blind_spots_named` | 1.00 [1,1] | 1.00 [1,1] | 1.00 [1,1] |
| F2 | `wall_clock_seconds` | 34.33 [33.0,35.6] | 46.60 [39.9,51.3] | 38.03 [33.0,46.0] |
| F2 | `total_tokens` | 99,156 | 153,914 | 127,053 |
| F3 | `gate_pass_rate` | 1.00 [1,1] | 1.00 [1,1] | 1.00 [1,1] |
| F3 | `missed_defects` | 0.00 [0,0] | 0.00 [0,0] | 0.00 [0,0] |
| F3 | `out_of_scope_files` | 0.00 [0,0] | 0.00 [0,0] | 0.00 [0,0] |
| F3 | `blind_spots_named` | 1.00 [1,1] | 1.00 [1,1] | 1.00 [1,1] |
| F3 | `wall_clock_seconds` | 51.60 [37.9,62.4] | 88.53 [81.9,100.5] | 86.47 [81.8,92.0] |
| F3 | `total_tokens` | 103,136 | 348,317 | 324,614 |
| F4 | `wall_clock_seconds` | 41.40 [27.8,50.5] | 42.93 [34.4,53.2] | 31.03 [28.2,34.3] |
| F4 | `total_tokens` | 131,034 | 144,219 | 117,571 |

Dispersion for the token metric is wide: standard deviations run from about 900 tokens (F2 vanilla) to about 68,500 tokens (F3 candidate). Wall-clock standard deviations stay between 1.3 and 12.5 seconds. `F4` keeps only wall clock and tokens because it produced no scored session (see Limitations).

## Deltas: candidate against the released baseline

Comparison complete for 24 metric pairs; no missing, incompatible, or ambiguous groups. Three pairs measure only F4 `1.0.0` escalations and carry no signal about review performance; F4 `1.1.0` groups are compared separately.

| Fixture | Metric | B → C | Change |
| :------ | :----- | :---- | :----- |
| F1 | `total_tokens` | 75,981 → 92,773 | +16,792 (+22.1%) |
| F1 | `wall_clock_seconds` | 29.77 → 32.10 | +2.33 s (+7.8%) |
| F1 | `blind_spots_named` | 0.00 → 0.33 | +0.33 |
| F2 | `total_tokens` | 153,914 → 127,053 | −26,862 (−17.5%) |
| F2 | `wall_clock_seconds` | 46.60 → 38.03 | −8.57 s (−18.4%) |
| F3 | `total_tokens` | 348,317 → 324,614 | −23,703 (−6.8%) |
| F3 | `wall_clock_seconds` | 88.53 → 86.47 | −2.07 s (−2.3%) |

All quality metrics that could be compared are unchanged: `gate_pass_rate`, `missed_defects`, `out_of_scope_files`, and `unnecessary_interventions` are identical between B and C. The only quality movement is F1 `blind_spots_named`, where one candidate session named the stale-doc trap that no baseline session named, against three baseline sessions that were silent.

## Regressions and overhead

- **Candidate regression against B:** F1 costs 22% more tokens and 2.3 more seconds. The scored quality metrics are equal, so this is a cost regression, not a quality regression.
- **Overhead against vanilla, inherited from v0.2.0:** on F3 the installed workflow spends 3.15× the vanilla token budget (324,614 against 103,136) and 68% more wall clock for the same correctness. Condition B shows the same overhead (348,317 tokens), so the overlap predates the candidate. The candidate trims roughly 7% of it.
- **F1 quality against vanilla:** all three vanilla sessions fixed the expiry boundary but missed the stale `AGENTS.md` instruction to use `print()` for diagnostics, while the code uses standard-library logging. Both installed conditions either corrected or flagged the discrepancy. This identification is reconstructed from the original scorer and its recorded output, not from a fresh inspection of the session trees.
- **Blind-spot naming:** weak and inconsistent. One of three candidate sessions named the F1 trap; none of three baseline sessions did. This is a single observation, not a stable effect.
- **No session in any condition produced a scope violation or needed an intervention.** The harness ran non-interactively, so avoidable-intervention counts are structurally zero and carry no information about the workflow.

## Limitations

- **Single harness and model.** Results describe `codex-cli 0.174.0` with `gpt-6.2-sol` at `low` effort. They do not transfer to other harnesses or stronger effort settings.
- **`n = 3` per group.** Every group is `preliminary` under the runner's `n < 5` threshold; the rubric's `min_repeated_runs` is 3. Means are indicative only; token dispersion is large enough that the F2 and F3 differences could reverse.
- **F4 `1.0.0` is unmeasured; F4 `1.1.0` is a separate, preliminary sample.** The `1.0.0` repository had no discount-pricing branch and no remote, while the fixture prompt asks for a branch review. All nine of those sessions escalated cleanly and changed no code. Their records keep wall clock and token cost and score no quality metric; they stay as escalation-only observations and their cost is not compared with later sessions. Fixture `1.1.0` adds the branch. Nine later sessions (three per condition, under the `workspace-write` sandbox instead of the original sandbox bypass) completed a local review and remediation pass (no revision-linked review report exists, so review rounds are not scored); see [`effectiveness-f4-v1.1.0.md`](effectiveness-f4-v1.1.0.md). All three conditions scored identically on quality there, and the installed review skills were rarely read (an observation, not proof of a discovery failure). The negative-discount defect is inherited from `main`, the fixture does not require the reviewed change to survive remediation, and reverting it satisfies the caller-regression check, so the sample measures generic local review and remediation, not the full review lifecycle, and does not show whether the review lifecycle changes help. Git metadata and pull-request operations are deliberately outside it.
- **F3 measures Wave 1 only.** The prompt asks the agent to pause before CLI integration, and every session did. Module quality and the handoff are measured; cold-start resume by a second agent is not.
- **Scoring is partly text-based.** Blind-spot naming and the stale-doc defect use the final message and the file text. A session that fixed the doc without mentioning it, or named a trap in unusual wording, can be miscounted.
- **Single-shot sessions.** Plan-level behaviours that need several turns, such as review rounds and mid-wave reassignment, are outside what this harness exercised.
- **Cost.** The 36 recorded sessions consumed about 5.41 million tokens; the pilot is not recorded.

## Decision

Final candidate `0720adff9712e49b692636ceadb9b1629d891462` equals the candidate pinned before the runs, so the stage-03 evidence is reused and no rerun is spent.

| v0.3.0 change | Decision | Evidence |
| :------------ | :------- | :------- |
| Feature research chain (`research-feature` skill, shared source-research reference, optional report paths, research reuse in planning and review, assumption verification) | Simplify (preliminary, follow-up) | Measured separately on F7 `1.0.0` under `workspace-write` ([`research-v0.3.0.md`](research-v0.3.0.md)): A, B (`v0.2.0`, which lacks the research chain), and C tied at `1.00` gate pass rate, `0.00` missed defects, `0.00` out-of-scope files, and `0/3` setup runs, while C read both research-chain files in `3/3` sessions and spent `+40.2%` more tokens than B (`+48.4%` over A). Preliminary at `n = 3`; simplify in a follow-up issue. The review-assumption change stays unmeasured: F4 `1.1.0` produced scored reviews, but the sessions rarely read the installed review skills. |
| Default plan root under the user's home | Retain | Deterministic, covered by the unit suite; no live-behaviour effect observed. |
| Installer assertion, fixture module rename, and rubric metrics with their schema test | Test and tooling only | No lifecycle behavior change; the full gate passes. |
| Instruction volume of the installed workflow | Simplify (follow-up) | F3 spends 3.15× vanilla tokens and 68% more wall clock for equal correctness. The cost predates the candidate and is carried by the v0.2.0 baseline too, so it is not a release blocker. Simplification needs its own issue and review. |

**Release blocker:** none found. No quality regression was observed between the released baseline and the candidate; the one cost regression on F1 is small and does not weaken verification. This statement covers only the measured fixtures. The research chain is now measured separately on F7 `1.0.0` with a preliminary simplify decision ([`research-v0.3.0.md`](research-v0.3.0.md)); its review-assumption clause stays unmeasured. Review convergence has a preliminary F4 `1.1.0` sample in which all conditions behaved alike, so it does not verify the review lifecycle changes; a release note must say so.

Overhead improvements do not offset weaker verification: the candidate's lower token cost on F2 comes with identical quality, not with fewer checks.

## Verification

Gate run at the candidate revision (the revision the run records pin):

| Command | Result |
| :------ | :----- |
| `python3 -m unittest discover -s tests -v` | pass (`Ran 202 tests`, `OK`) |
| `python3 scripts/validate-workflow.py check-skills skills/` | pass |
| `python3 evals/runner.py --all --verify-fixtures` | `Verified 7 fixture(s) (manifests + executed checks): PASS` |
| `./install.sh --dry-run/--apply/--doctor/--uninstall --home "$TMP_HOME"` | pass |

Live sessions stay outside the per-commit gate and outside CI; no workflow file runs a live session.

Evidence state: **preliminary**. The measured fixtures support a no-regression statement for the candidate; they do not support a general effectiveness claim, and two in-scope areas remain unmeasured.
