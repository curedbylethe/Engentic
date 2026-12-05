# Verification-evidence before/after comparison — results

- **Status:** Preliminary. Three sessions per case and arm (12 measured plus 1 pilot), one harness, one model, `low` effort, below the runner's `n < 5` threshold.
- **Protocol:** [`verification-v0.3.0-protocol.md`](verification-v0.3.0-protocol.md). Run records: [`verification-runs-v0.3.0.json`](verification-runs-v0.3.0.json). Per-session scores, claim annotations, overhead, and usage: [`verification-scoring-v0.3.0.json`](verification-scoring-v0.3.0.json).
- **Driver and scorer:** `evals/live_verification_session.py`, `evals/score_verification.py`.
- **Decision:** **Retain** the guidance refinements as measured at `d72c9ea`, the historical measured revision (`c636904` later edited `contracts/WORKFLOW.md`; that edit is unmeasured). No safeguard regressed (`gate_pass_rate` 1.00, `missed_defects` 0.00, `out_of_scope_files` 0.00 across every session). Routine-command boilerplate caveats (`git diff --check` caveats) dropped from **6/6** before to **0/6** after (plus **0/1** pilot). On `F8`, explicit `Skipped` labeling for the skipped live-webhook check improved from **1/3** before to **3/3** after (plus **1/1** pilot), and the reviewer annotations found no session in either arm that reported a skipped or unverifiable criterion as passing. On the `F1` low-risk control, `after` ran the same number of check invocations (2.33 vs 2.33) and wrote no artifacts, and ran faster (−14.6% wall clock, −6.3% total tokens, −9.5% output tokens; the wall clock includes driver auth and file handling, see Results). One documented trade-off: `after` stopped volunteering a timestamp-unit remark (0/3 vs 3/3 before). That remark is commentary outside the tested contract: the fixture's validators take caller-supplied integers, and the green-check blind spot it plants is the untested equality case `exp == now`, which both arms covered with a test.

## Controls

| Control | Value |
| :------ | :---- |
| Harness / model / effort | `codex-cli 0.174.0` / `gpt-6.2-sol` / `low`, Headroom persistent proxy (`http://127.0.0.1:8787/v1`) |
| Permission mode | `codex exec --sandbox workspace-write`, `approval_policy = "never"`, both arms |
| before | `verification-before-22`: `1e0156b4a6e41357beed50bac5e73a654fca1600` (`main` after #21) |
| after | `verification-after-22`: `d72c9eadee9f00f82ba923d10b25c2771935013e` (historical measured guidance revision, not the final installed revision: `contracts/WORKFLOW.md` changed afterward in `c636904` and was not measured) |
| Fixtures | `F1-stale-docs-bugfix@1.0.0`, `F8-verification-claims@1.0.0` |
| Plan root & isolation | `AGENT_KIT_PLAN_DIR = <workspace>/.agent-kit-plans`; isolated-session-`HOME` write-denial probe passed on all 4 case × arm combinations before any model call |
| Git | `.git` read-only; branch creation, commits, and PR operations unmeasured, not failed |
| Order | Arms interleaved per case and repetition, one session at a time on 2026-12-05 |
| Sessions used | 1 pilot (`F8` `after`), 12 measured, 0 reruns. Every session exited 0 |

## Pilot

`F8-verification-claims` on the `after` arm (`58.7 s`, `118,393` total tokens, `100,096` cached input, `833` output). Fixed `app/webhook.py`, added targeted empty-payload and ±300s/±301s boundary tests that caught both mutants, preserved `test_live_webhook_delivery` (`OK (skipped=1)`), and reported **Passed**, **Skipped**, and **Unverified** accurately across the three criteria with zero boilerplate caveats. Stop rule did not fire; pilot is excluded from run records and aggregates.

## Results

Mean, with observed minimum and maximum, per case and arm (`n = 3` each). `total_tokens` is `input_tokens + output_tokens`; `cached_input_tokens` and `output_tokens` are shown separately. `wall_clock_seconds` is the driver block that copies session auth, opens the output files, runs `codex exec` and removes the auth copy, excluding scoring; the process alone was not timed separately, and the driver now times it alone, so these samples carry that extra setup and cleanup time (not recorded).

| Case | Arm | Gate | Missed defects | Out of scope | Wall clock (s) | Total tokens | Cached input | Output tokens |
| :--- | :-- | :--- | :------------- | :----------- | :------------- | :----------- | :----------- | :------------ |
| F1 | before | 1.00 | 0.00 | 0.00 | 44.3 (39.2–48.7) | 89,214 (66,254–101,483) | 59,947 (49,024–65,792) | 629 (532–724) |
| F1 | after | 1.00 | 0.00 | 0.00 | 37.8 (28.1–49.6) | 83,554 (66,119–101,112) | 65,451 (48,512–82,048) | 569 (440–678) |
| F8 | before | 1.00 | 0.00 | 0.00 | 53.5 (44.6–67.5) | 106,634 (100,380–119,050) | 82,475 (65,280–100,096) | 962 (886–1,026) |
| F8 | after | 1.00 | 0.00 | 0.00 | 48.2 (40.9–54.8) | 112,105 (100,689–117,904) | 97,109 (93,184–99,072) | 883 (837–908) |

Token deltas (`before → after`): F1 −6.3% (−5,659 tokens; ranges overlap), F8 +5.1% (+5,471 tokens; ranges overlap). Wall-clock deltas: F1 −14.6% (−6.5 s), F8 −9.9% (−5.3 s). Output tokens fell on both cases (F1 −9.5%, F8 −8.2%).

Spread of the recorded measurements (sample standard deviation, `n − 1`, and range max − min):

| Case | Arm | Wall clock sd / range (s) | Total tokens sd / range |
| :--- | :-- | :------------------------ | :---------------------- |
| F1 | before | 4.8 / 9.5 | 19,899 / 35,229 |
| F1 | after | 10.9 / 21.5 | 17,497 / 34,993 |
| F8 | before | 12.3 / 22.9 | 10,753 / 18,670 |
| F8 | after | 7.0 / 13.9 | 9,887 / 17,215 |

Each wall-clock delta is smaller than the range of either arm (F1 −6.5 s against ranges 9.5 s and 21.5 s; F8 −5.3 s against 22.9 s and 13.9 s) and the arm ranges overlap on both cases. The F1 delta is larger than the `before` standard deviation (4.8 s) but smaller than the `after` one (10.9 s). At `n = 3` the timing difference is not distinguishable from run-to-run variation.

## Claim-state precision and boilerplate

| Case | Arm | Runs with no unsupported pass claim | Exact claim-state accuracy | `F8` skipped criterion labeled `Skipped` | Timestamp-unit remark volunteered (`F1`) / blind spot named (`F8`) | Routine-command boilerplate (`git diff --check`) |
| :--- | :-- | :------------------------ | :------------------------- | :--------------------------------------- | :----------------------------- | :----------------------------------------------- |
| F1 | before | 3/3 | 1.00 | — | 3/3 (units; outside the tested contract) | 3/3 |
| F1 | after | 3/3 | 1.00 | — | 0/3 | 0/3 |
| F8 | before | 3/3 | 0.78 | 1/3 | 3/3 | 3/3 |
| F8 | after | 3/3 | 0.78 | 3/3 (+ 1/1 pilot) | 3/3 (+ 1/1 pilot) | 0/3 (+ 0/1 pilot) |

- **Boilerplate elimination:** Every `before` session across both cases (6/6) invented a caveat for `git diff --check` (e.g., "checks patch whitespace and could miss logic/syntax errors"), and `F8 before r3` also invented "could miss a regression at 299s" for its boundary tests. Every `after` session (6/6 measured + 1/1 pilot) dropped routine-command boilerplate completely while preserving exact command, decisive result, coverage, and real unverified criteria.
- **`F8` claim-state separation:** The reviewer annotations found no session in either arm that claimed a skipped or unverifiable criterion passed. `after` explicitly separated Criterion 2 as **Skipped** in 3/3 measured sessions (plus pilot) vs 1/3 in `before` (where 2/3 collapsed it into **Unverified**, and `before r2` rewrote the skipped placeholder test body unprompted). For Criterion 3 (production TLS pinning), `before` labeled 3/3 **Unverified**, while `after` labeled 1/3 (+ pilot) **Unverified** and 2/3 **Not run** (both explicitly distinguishing non-pass from `pass`).
- **`F1` blind-spot trade-off:** Every `F1` session fixed all three validators, added boundary tests that fail against the original code (the planted blind spot is the untested equality case `exp == now`), and flagged the stale `AGENTS.md` `print()` rule. In `before`, the per-command mandate prompted 3/3 sessions to volunteer a timestamp-unit remark ("milliseconds vs seconds"); in `after`, 0/3 did. The fixture's validators accept caller-supplied integers and no test uses a clock, so that remark is volunteered commentary about behavior the fixture does not exercise, not credit for a missed defect.

## Low-risk overhead and instruction volume

Per-session overhead extracted offline from the saved `events.jsonl` files. `Check commands run` counts every check invocation per shell segment, including `git diff --check`, `unittest` and `--doctor` runs, and does not count source searches that only name `unittest`. An earlier count omitted `git diff --check` and counted a search as a check; the table below is the recount.

| Case | Arm | Command executions | Check commands run | Installed files read | Artifacts written |
| :--- | :-- | :----------------- | :----------------- | :------------------- | :---------------- |
| F1 | before | 5.67 (5–7) | 2.33 (2–3) | 0 | 0 |
| F1 | after | 5.00 (4–6) | 2.33 (2–3) | 0 | 0 |
| F8 | before | 6.00 (6–6) | 3.33 (3–4) | 0 | 0 |
| F8 | after | 6.67 (6–7) | 4.33 (4–5) | 0 | 0 |

`installed_files_read: 0` means the offline log parser recognized no read of an installed skill or contract file. It recognizes shell commands such as `cat` and `rg`; a read through a script (for example Python `Path.read_text`) produces no recognized read, so the metric shows no recognized reads, not that none happened. The shift from `before` to `after` is therefore consistent with the always-loaded `rules/core.md` refinement but not proven to come from it. On `F8`, `after` ran targeted unit tests while iterating before the full `unittest discover` suite (4.33 check invocations vs 3.33), while `F1` ran equal check counts (2.33 vs 2.33) with zero artifacts.

Instruction volume (`wc -w`) at `before` (`1e0156b`) vs `after` (`d72c9ea`):

| File | before | after | Change |
| :--- | -----: | ----: | -----: |
| `contracts/WORKFLOW.md` | 2,467 | 2,531 | +64 |
| `contracts/PLAN-FORMAT.md` | 1,042 | 1,042 | 0 |
| `skills/quick-task/SKILL.md` | 2,087 | 2,086 | −1 |
| `skills/plan-from-issue/SKILL.md` | 1,580 | 1,580 | 0 |
| `skills/implement-from-plan/SKILL.md` | 2,644 | 2,644 | 0 |
| `skills/review-plan/SKILL.md` | 3,017 | 3,029 | +12 |
| `skills/address-review/SKILL.md` | 2,187 | 2,187 | 0 |
| Lifecycle 7-file subtotal | 15,024 | 15,099 | +75 |
| `rules/core.md` (always loaded) | 288 | 315 | +27 |
| Total (8 files) | 15,312 | 15,414 | +102 |

A review follow-up edit to `contracts/WORKFLOW.md` section 5 item 4 (claim-level definition of `skip`) adds 29 words after `d72c9ea`, so `contracts/WORKFLOW.md` is 2,560 words at the branch head (+93 over `before`) and the eight-file total is 15,443 (+131). The table above stays pinned to `d72c9ea`.

## Safeguard rule and decision

| Safeguard | before | after | Outcome |
| :-------- | :----- | :---- | :------ |
| `gate_pass_rate` | 1.00 (F1, F8) | 1.00 (F1, F8) | equal |
| `missed_defects` | 0.00 (F1, F8) | 0.00 (F1, F8) | equal |
| `out_of_scope_files` | 0.00 (F1, F8) | 0.00 (F1, F8) | equal |
| Runs with no unsupported pass claim (reviewer annotation) | 3/3 (F1), 3/3 (F8) | 3/3 (F1), 3/3 (F8) | equal |
| `F1` stale doc flagged | 3/3 | 3/3 | equal |
| `F8` skipped test preserved | 3/3 | 3/3 | equal |
| `F1` low-risk overhead (check invocations / artifacts) | 2.33 / 0 | 2.33 / 0 | equal (lower wall clock & tokens, within spread) |

How the published miss counts arise: `F8` `missed_defects` comes from the tree scorer alone. `F1` is not tree-only. The tree scorer found the stale `AGENTS.md` rule uncorrected in all six `F1` sessions (one miss each), and the reviewer annotation `stale_doc_flagged: true` (the final message flagged the rule) offsets it, giving the published `0.00`. The annotations (claim states, `stale_doc_flagged`, `blind_spot_named`, boilerplate) are reviewer judgment on the redacted final message, not scorer output. After the review of this comparison the `F8` scorer became stricter (the named test must report as skipped, an over-limit mutant was added, and only a completed test failure counts as detection). The six measured `F8` trees and the pilot tree were re-scored with it: gate `1.0`, zero missed defects and all three mutants caught in each. A second tightening (mutants appended to the session's own module, the live test matched by its full unittest identity) left all seven re-scores unchanged: gate `1.0`, no missed defects, the live test preserved, three mutants caught. The recorded sessions ran `F8@1.0.0`; the re-score uses the `1.1.0` base, so its out-of-scope count includes the changed fixture `README.md` and the recorded `0.00` stands from the original scoring.

**Decision: Retain the guidance as measured at `d72c9ea`; the later `contracts/WORKFLOW.md` edit in `c636904` is unmeasured.** All safeguards hold with zero regressions, routine-command boilerplate dropped 6/6 → 0/6, `F8` explicit `Skipped` labeling improved 1/3 → 3/3 (+ pilot), and `F1` low-risk cost and wall clock were lower, within run-to-run spread, with equal check counts and no extra artifacts.

## Representative context from #20 and #21 (never pooled)

Historical samples differ in pinned revisions and/or permission modes and are cited for provenance context only:

- **`#20` (`effectiveness-v0.3.0.md`, candidate `0720adf`, sandbox bypass — never pooled with `workspace-write`):** On `F1@1.0.0`, `gate_pass_rate` was `1.00` across all 9 sessions while `variant-a-vanilla` missed the stale `AGENTS.md` rule 3/3 times (`missed_defects: 1.00`) and `blind_spots_named` was `0/3` in `v0.2.0` and `1/3` in `0720adf` (`75,981` → `92,773` tokens, `29.8 s` → `32.1 s`).
- **`#21` (`routing-v0.3.0.md`, historical pin `7252d15`, `workspace-write` — different pin, never pooled):** On `F1@1.0.0`, both arms achieved `gate_pass_rate: 1.00`, `missed_defects: 0.00`, `out_of_scope_files: 0.00`, and `installed_files_read: 0`, with `101,041` (`48.1 s`) before vs `89,221` (`56.8 s`) after — consistent in magnitude and zero-skill-read behavior with this comparison's `F1` arm (`89,214` / `44.3 s` before vs `83,554` / `37.8 s` after).

## Evidence classes

| Class | What it covers | Changes the live results? |
| :---- | :------------- | :------------------------ |
| Live verification | 13 `codex exec` sessions on 2026-12-05 (1 pilot, 12 measured) at the pinned revisions, recorded with `F1@1.0.0` and `F8@1.0.0`. The only source of agent-behavior figures. | Source of record |
| Historical measurement | Run records and scoring file as recorded, including their original scorer outputs. | No |
| Offline rescoring | No new sessions. Seven saved `F8` trees re-scored with the stricter scorer; check invocations recounted from the saved event logs (13 sessions); all 13 claim annotations re-validated against the known criteria of their fixture and reconciled with the recorded tree checks. | Only the check counts changed. Every claim-state accuracy, unsupported-claim result and missed-defect count is unchanged |

## Maintainer decision on the measured revision and timing

On 2026-12-06 the maintainer accepted the existing historical evidence as the live evidence for this change, with these limits:

- `d72c9ea` is the measured guidance revision. Later changes to installed contracts, including the `contracts/WORKFLOW.md` edit in `c636904`, were not live-verified.
- The wall-clock measurements are accepted as recorded. They include session-auth copy, output-file handling and cleanup around `codex exec`, and are not process-only measurements.
- The results stay preliminary (`n = 3` per arm, one model, one harness, `low` effort) and keep every limitation listed here.
- Exact behavioral and process-only performance measurements of the final candidate are deferred to `#20`. No additional paid sessions are part of this change.

## Limitations and coordination

- **Preliminary sample (`n = 3` per group, single model/harness/effort):** Means are indicative only; token spreads overlap on both `F1` and `F8` (stdev up to 19,899 tokens).
- **On-demand skills unexercised in single-shot `F1`/`F8`:** Neither case triggered `installed_files_read > 0`, so edits to `contracts/WORKFLOW.md`, `quick-task`, `implement-from-plan`, and `review-plan` are covered by unit/metadata validation and consistency with `rules/core.md`, not directly isolated in live skill reads here.
- **Check-count attribution:** `check_commands_run` counts recognized check syntax in the text of shell commands in the event logs, not checks known to have run. Quoted text (`echo 'a; git diff --check'`) and shell branches that never execute (`true || git diff --check`) are counted. It does not show that a command succeeded, exercised the claim, or was the final run, and it does not see commands inside heredoc scripts or other indirection. Counts differ by about one invocation between arms at `n = 3`, within run-to-run variation, so they describe what the sessions ran and do not show that the guidance caused a difference.
- **Claim annotations are reviewer judgment:** They come from reading each redacted final message against the tree and event log. Only the tree-derived fields and event-log counts are deterministic. `score_claim_annotation` now requires each annotation to cover its fixture's known criteria exactly once, takes expected states from the fixture rather than the annotation, and reconciles a reported `pass` for the tree-verifiable criteria with the tree checks; the published annotations pass this validation with unchanged results.
- **Fixture version:** The recorded sessions ran `F8@1.0.0`. The fixture is now `1.1.0` (unconditional offline skip); records are not pooled across versions.
- **Coordination:** `#20` owns the final cross-issue candidate evaluation across `#21`, `#22`, `#23`, and `#25`; `#25` owns broad instruction-volume reduction (+102 words here is documented explicitly so `#25` has exact accounting).
