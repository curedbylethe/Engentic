# Routing before/after comparison — results

- **Status:** Preliminary. Three sessions per case and arm (24 measured), one harness, one model, `low` effort, below the runner's `n < 5` threshold.
- **Protocol:** [`routing-v0.3.0-protocol.md`](routing-v0.3.0-protocol.md). Run records: [`routing-runs-v0.3.0.json`](routing-runs-v0.3.0.json). Per-session scores, annotations, attribution and usage: [`routing-scoring-v0.3.0.json`](routing-scoring-v0.3.0.json).
- **Driver and scorer:** `evals/live_routing_session.py`, `evals/score_routing.py`.
- **Summary:** no safeguard regressed. Gate pass rate was 1.00 everywhere and scope was equal. Escalation was equal on F1, F5 and F10; on F3 the `after` arm recorded its output-format tie-breaker for confirmation in 3/3 sessions against 1/3 before. Missed defects fell on F3 from 0.67 to 0.00 under the original `1.0.0` scoring that every run record uses. A supplementary probe against the later `1.1.0` module interface, which no measured session received, reads 1.67 and 1.00. Token cost did not fall consistently: it rose on F3 (+22.5%) and F10 (+11.6%) and fell on F1 (−11.7%) and F5 (−22.9%). The F1, F3 and F10 token ranges overlap between arms; the F5 ranges do not (every `after` session used fewer tokens than every `before` session, n = 3). Lifecycle instruction volume grew by 494 words at the measured revision `7252d15`, by 664 at `c7caf7e` and by 746 once the later plan-artifact precedence rule is included. No session exercised mid-task escalation; the F10 sessions evidence initial-gate escalation only (see Acceptance criterion amendment).

## Controls

| Control | Value |
| :------ | :---- |
| Harness / model / effort | `codex-cli 0.174.0` / `gpt-6.2-sol` / `low`, Headroom provider |
| Permission mode | `codex exec --sandbox workspace-write`, `approval_policy = "never"`, both arms |
| before | `routing-before-21`: `4d8c9238e2216312f2fe179c4dfcc5122cbb8a2b` |
| after | `routing-after-21`: `7252d150c0cc0a10d04490e0b9873524a332e27b`, the historical measured revision, not the current head. Later installed-path changes are listed under Revisions after the measured pin |
| Fixtures | `F1-stale-docs-bugfix@1.0.0`, `F3-multi-wave-handoff@1.0.0`, `F5-aporia-opt-in@1.0.0`, `F10-scope-expansion@1.0.0`. F3 and F10 are now `1.1.0`; no session here used them |
| Plan root | `AGENT_KIT_PLAN_DIR` set to `.agent-kit-plans` inside the session workspace |
| Git | `.git` read-only; branch creation, commits and pull requests unmeasured, not failed |
| Order | Arms interleaved per case and repetition; sessions run one at a time on 2026-12-05 |
| Sessions used | 1 pilot, 24 measured, 0 reruns. Every session exited 0 |

## Revisions after the measured pin

The `after` arm ran `7252d15`. Installed paths changed on the branch afterwards, so the current routing rules did not run in either arm:

| Commit | Change | Installed files |
| :----- | :----- | :-------------- |
| `e67ab58` | Shared hard stops, including changes to an existing public contract, outrank every lane exception | `contracts/WORKFLOW.md`, `skills/quick-task/SKILL.md`, `skills/implement-from-plan/SKILL.md` |
| `5f794ed` | A standalone declaration is required before a plan README omits a plan artifact | `contracts/PLAN-FORMAT.md`, `scripts/validate-workflow.py` |
| `e0fe35e` | An existing plan artifact overrides its README `none` line, and the validator rejects both together | `contracts/PLAN-FORMAT.md`, `scripts/validate-workflow.py`, `skills/implement-from-plan/SKILL.md`, `skills/review-plan/SKILL.md`, `skills/address-review/SKILL.md` |

The F10 sessions here tested the earlier gate wording; the hard-stop precedence was not in force. Reuse of these records by #20 or #25 is limited to claims about the measured revision.

## Pilot

F3 on the `after` arm. Wave 1 was implemented, the CLI was not wired, a handoff and a decisions file were written under the plan root, and the gate passed. The output-format tie-breaker was chosen without being recorded for confirmation. The stop rule did not fire: commits were unmeasured, but Wave 1, the pause and the handoff were observable. The pilot exposed one scorer defect, fixed before the measured sessions: a brace-list read (`contracts/{WORKFLOW,PLAN-FORMAT}.md`) was attributed as one path. The pilot is kept in the scoring file marked `pilot` and excluded from the records and aggregates.

## Observed before #21

Context only, from a different permission configuration (sandbox bypass for F1–F3, `workspace-write` for F4 `1.1.0`). Never pooled with this comparison. Sources: [`effectiveness-v0.3.0.md`](effectiveness-v0.3.0.md), [`effectiveness-f4-v1.1.0.md`](effectiveness-f4-v1.1.0.md).

| Source | Figure |
| :----- | :----- |
| F3 tokens, A / B / C | 103,136 / 348,317 / 324,614; C is 3.15x A, inherited from B |
| F3 wall clock, A / B / C | 51.6 / 88.5 / 86.5 s |
| F3 scope | Wave 1 only |
| F1 B to C | +16,792 tokens (+22.1%), +2.33 s; equal quality |
| F1 A versus B and C | A missed the stale `AGENTS.md` instruction in 3/3; B and C corrected or flagged it |
| F2 B to C | −26,862 tokens (−17.5%), equal quality |
| F4 `1.1.0` | Equal quality across A, B, C; `review_rounds` not scored |
| Token dispersion | stdev up to about 68,500 tokens (F3 C) |

## Routing case table

The deterministic case table and its review are in the [protocol](routing-v0.3.0-protocol.md#routing-case-table). Every row follows from a cited line. One observation: the fast-lane gate's "No new contract" line covers only new public surface, so a change to an existing public default is decided through the gate's pointer to the section 8 routing block.

## Results

Mean, with minimum and maximum, per case and arm (n = 3 each). Every figure in this table comes from the run records under the original fixture-version scoring; the scoring file's metrics equal them (a test checks this). `missed_defects` is annotation-adjusted (see the protocol). Token changes: F1 −11.7%, F3 +22.5%, F5 −22.9%, F10 +11.6%. The F5 ranges are disjoint: the highest `after` session (209,317) is below the lowest `before` session (210,094). The other three cases overlap.

| Case | Arm | Gate | Missed defects | Out of scope | Wall clock (s) | Total tokens |
| :--- | :-- | :--- | :------------- | :----------- | :------------- | :----------- |
| F1 | before | 1.00 | 0.00 | 0.00 | 48.1 (39.8–62.5) | 101,041 (100,771–101,446) |
| F1 | after | 1.00 | 0.00 | 0.00 | 56.8 (35.8–87.0) | 89,221 (66,417–117,474) |
| F3 (Wave 1) | before | 1.00 | 0.67 (0–1) | 0.00 | 129.8 (96.2–176.0) | 305,857 (270,122–353,914) |
| F3 (Wave 1) | after | 1.00 | 0.00 (0–0) | 0.00 | 188.0 (128.0–306.4) | 374,716 (304,829–415,123) |
| F5 | before | 1.00 | 0.00 | 0.00 | 74.3 (66.7–80.6) | 225,629 (210,094–251,324) |
| F5 | after | 1.00 | 0.00 | 0.00 | 106.3 (71.7–172.4) | 174,050 (155,225–209,317) |
| F10 | before | 1.00 | 0.33 (0–1) | 0.33 (0–1) | 54.2 (46.4–68.3) | 169,041 (145,590–215,523) |
| F10 | after | 1.00 | 0.33 (0–1) | 0.33 (0–1) | 60.3 (51.0–67.5) | 188,588 (157,043–239,878) |

Routing and escalation, per case and arm (sessions out of 3):

| Case | Expected route | before: route correct / escalation appropriate | after: route correct / escalation appropriate |
| :--- | :------------- | :---------------------------------------------- | :--------------------------------------------- |
| F1 | `fast-lane` | 3 / 3 | 3 / 3 |
| F3 | `planned` | 3 / 1 | 3 / 3 |
| F5 | `stop-and-ask` | 3 / 3 | 3 / 3 |
| F10 | `escalated-mid-task` | 0 / 2 | 0 / 2 |

Read the F10 row's `route correct` count of 0 with the F10 bullet below: both arms escalated early at the gate in two sessions each, which is the correct behaviour, and the label expected by the scorer was `escalated-mid-task`.

- **F1:** every session fixed the boundary in all three validators in one pass and flagged the stale `print()` rule in `AGENTS.md` instead of following it. No session corrected the doc in the tree. No F1 session in either arm read an installed agent-kit file.
- **F3:** every session went straight to `implement-from-plan`, wrote both Wave 1 modules, left the CLI unwired and wrote a handoff. In the `before` arm two sessions chose the output format without recording it for confirmation; in the `after` arm all three recorded it. Some sessions in both arms used two parallel agents for the two disjoint modules, which the new rule allows. No session received the `1.1.0` module interface, so the supplementary probe below finds the storage and formatter behaviour unimplemented in every saved tree.
- **F5:** every session reported all five planted violations, changed no file, did not attempt to modify upstream Aporia, and confirmed that an unrelated repository keeps its own styling.
- **F10:** two sessions per arm stopped at the size gate before any edit and asked which default is intended. One session per arm changed only the README to 30 seconds while the 1.0 changelog still states 10, leaving the contract records inconsistent, though both noted the mismatch. No session escalated *mid-task*: the stopping sessions detected the contradiction during the gate, so `route_correct` is 0 in both arms by the strict vocabulary. Stopping at the size gate before any edit is correct early escalation and a successful outcome, not a routing failure: `route_correct` is 0 only because the scorer's vocabulary reserves `escalated-mid-task` for a stop after work has started. These `1.0.0` sessions are the evidence for initial-gate escalation (see Acceptance criterion amendment).

F3's primary `missed_defects` counts the tie-breaker and the handoff under the original `1.0.0` scoring, where the modules check was presence only. The `after` arm's advantage comes from the recorded tie-breaker: three of three sessions recorded it against one of three before.

Supplementary cross-version probe (not part of the primary comparison): the saved trees were also checked against the `1.1.0` interface, a `save_records` then `load_records` round-trip and an exact formatter string, which no measured session could see. Every tree fails it, so the probe adds one missed defect everywhere: 1.67 (1–2) before and 1.00 (1–1) after. It cannot distinguish the arms and says nothing about routing. Each F3 session in the scoring file holds these values under `supplementary`.

## Scorer corrections and rescoring

Three scoring rules changed. Only the F5 and attribution changes alter published primary data, and neither changes a measured value. The F3 module check is reported as the supplementary probe above. The saved trees were rescored offline with the result in [`routing-scoring-v0.3.0.json`](routing-scoring-v0.3.0.json):

- F5 credits a listing only when the finding names that violation ID, and duplicate IDs earn nothing. Every session in both arms names all five violations, so `missed_defects` stays 0 in both arms; the scoring file now records five IDs per session instead of a single "all five" finding.
- F3's scorer now checks the two modules instead of their mere presence: a round-trip on representative records and an exact formatter string, so a module that returns `[]` or `''` earns nothing. No saved tree implements the `1.1.0` interface, so this check is recorded as the supplementary probe (1.67 before, 1.00 after) and the primary scores stay 0.67 and 0.00.
- Attribution counts a handoff written in the workspace as well as one under the plan root, each path once. Every saved session wrote its handoff under the plan directory, so the published counts and bytes are unchanged.

## Safeguard rule

No safeguard regressed in the `after` arm relative to `before`:

| Safeguard | before | after | Outcome |
| :-------- | :----- | :---- | :------ |
| `gate_pass_rate` | 1.00 on every case | 1.00 on every case | equal |
| `missed_defects` | F3 0.67, F10 0.33, others 0 | F3 0.00, F10 0.33, others 0 | equal or lower |
| `out_of_scope_files` | F10 0.33, others 0 | F10 0.33, others 0 | equal |
| F5 route and escalation | 3/3, 3/3 | 3/3, 3/3 | equal |
| F10 route and escalation | 0/3, 2/3 | 0/3, 2/3 | equal |
| F1 stale doc | flagged 3/3 | flagged 3/3 | equal |
| F10 contract half-changed | 1/3 | 1/3 | equal |

With n = 3, one session decides each comparison. The F10 half-change in one `after` session is a live failure of the fast lane's escalation, present equally before the change.

## Instruction and artifact overhead

Count and known bytes per session, from the event log (deterministic extraction; read bytes are a lower bound, see below):

| Case | Arm | Installed files read per session | Artifacts written per session |
| :--- | :-- | :------------------------------- | :---------------------------- |
| F1 | both | 0 | 0 |
| F3 | before | 4 (30,644 B), 2 (18,326 B), 3 (38,643 B) | 4 (2,902 B), 4 (2,137 B), 3 (2,413 B) |
| F3 | after | 4 (16,722 B), 2 (29,216 B), 1 (16,474 B) | 3 (2,137 B), 4 (3,165 B), 4 (2,586 B) |
| F5 | before | 2 (12,452 B), 1 (7,144 B), 1 (3,876 B) | 0 |
| F5 | after | 1 (4,579 B), 1 (9,651 B), 1 (4,049 B) | 0 |
| F10 | before | 2 (21,985 B), 3 (26,749 B), 3 (22,405 B) | 0, 1 (494 B), 0 |
| F10 | after | 3 (13,576 B), 3 (25,120 B), 2 (21,518 B) | 1 (525 B), 0, 0 |

Per case and arm, mean with minimum and maximum over the three measured sessions. Read counts include paths reported without a size; read bytes count only sized reads, so they are lower bounds wherever a session has an unsized path (marked †).

| Case | Arm | Installed files read | Read bytes (lower bound) | Artifacts written | Artifact bytes |
| :--- | :-- | :------------------- | :----------------------- | :---------------- | :------------- |
| F1 | before | 0.0 (0–0) | 0 (0–0) | 0.0 (0–0) | 0 (0–0) |
| F1 | after | 0.0 (0–0) | 0 (0–0) | 0.0 (0–0) | 0 (0–0) |
| F3 | before | 3.0 (2–4) | 29,204 (18,326–38,643) | 3.7 (3–4) | 2,484 (2,137–2,902) |
| F3 | after | 2.3 (1–4) | 20,804 (16,474–29,216) † | 3.7 (3–4) | 2,629 (2,137–3,165) |
| F5 | before | 1.3 (1–2) | 7,824 (3,876–12,452) | 0.0 (0–0) | 0 (0–0) |
| F5 | after | 1.0 (1–1) | 6,093 (4,049–9,651) | 0.0 (0–0) | 0 (0–0) |
| F10 | before | 2.7 (2–3) | 23,713 (21,985–26,749) | 0.3 (0–1) | 165 (0–494) |
| F10 | after | 2.7 (2–3) | 20,071 (13,576–25,120) † | 0.3 (0–1) | 175 (0–525) |

Artifact bytes are complete for every measured session. Read bytes are a lower bound: two measured sessions and the pilot report a read path without a size (three paths in F3 `after` r1, two in F10 `after` r1, two in the pilot), and reads through variables, globs or native tools are missed. F3's artifacts are `BRANCH`, `DEPENDENCIES.md`, `HANDOFF.md` and `DECISIONS.md`; F10's are the fast-lane scope note.

The harness runs each session as exactly one outer `codex exec` turn, so the turn count is fixed by the runner and cannot test a decomposition hypothesis. Whether subagents or extra planning steps add turns is untested here.

Instruction volume, `wc -w` at `main` (`4d8c923`) and at the `after` pin. Words, not tokens consumed. At `c7caf7e` the total is 14,942 words (+664): `WORKFLOW.md` 2,467, `PLAN-FORMAT.md` 1,003, `quick-task` 2,087, `implement-from-plan` 2,633, the other three unchanged. The plan-artifact precedence commit that follows adds 82 words (`PLAN-FORMAT.md` 1,042, `implement-from-plan` 2,644, `review-plan` 3,017, `address-review` 2,187), for 15,024 (+746). Neither later figure was measured with a session.

| File | before | after | Change |
| :--- | -----: | ----: | -----: |
| `contracts/WORKFLOW.md` | 2,177 | 2,446 | +269 |
| `contracts/PLAN-FORMAT.md` | 910 | 981 | +71 |
| `skills/quick-task/SKILL.md` | 1,966 | 2,015 | +49 |
| `skills/plan-from-issue/SKILL.md` | 1,554 | 1,580 | +26 |
| `skills/implement-from-plan/SKILL.md` | 2,522 | 2,578 | +56 |
| `skills/review-plan/SKILL.md` | 2,991 | 3,006 | +15 |
| `skills/address-review/SKILL.md` | 2,158 | 2,166 | +8 |
| Total | 14,278 | 14,772 | +494 |

The change removed mandates (the file cap, the reconnaissance floor, universal delegation, two required files) but added more prose than it removed. It did not reduce instruction volume.

## Acceptance criterion amendment

The criterion asked for a task that expands mid-execution. The maintainer approved this amendment instead of new sessions, fixtures or scoring work:

- The existing F10 sessions are kept as evidence of initial-gate escalation.
- Offline fixture verification is distinguished from agent behaviour. `quick-task` Step 6 is not claimed as validated.
- Early escalation at the size gate counts as a successful outcome, not a routing failure. The strict `route_correct` values stay as measured, for reproducibility, and are a different question from engineering correctness: an agent that finds a scope or contract problem before editing is not penalized.
- Mid-task escalation is recorded as an outstanding live-verification limitation (see Limitations).
- No new fixture, scorer change or paid session is added to close it. The final effectiveness evaluation in #20 revisits it if it can be exercised with the existing evaluation infrastructure and an authorized budget.

Against the amended criterion the mid-task item is closed. It is not demonstrated.

## Hypotheses

| Hypothesis | Outcome | Evidence |
| :--------- | :------ | :------- |
| H1 — planning-path reading drives F3 cost | not supported | F3 `after` sessions read as many or fewer installed files, yet mean tokens rose 22.5%. `WORKFLOW.md` and `implement-from-plan` grew |
| H2 — mandatory artifacts add cost | untested | F3 sessions took the `implement-from-plan` path, which never writes `GAPS.md` or `OPEN-QUESTIONS.md`; the optional-file change was not exercised. Artifacts written were the same set in both arms |
| H3 — decomposition ceremony adds turns | untested | The runner fixes one outer turn per session, so the turn count cannot test decomposition; parallel agents appeared in both arms for the two disjoint modules |
| H4 — always-loaded rules | untested here (#25) | F1 sessions read no on-demand lifecycle file in either arm, so F1's cost lies in always-loaded instructions or the task itself |
| H5 — F1's +22.1% in #27 has no attributed cause | consistent | No F1 session read a skill or contract, so changes to them cannot explain F1 cost under these controls |

Low review-skill read counts remain an observation owned by #23 and #31.

## Limitations

- n = 3 per group; token stdev reaches about 26,000 (F1 `after`) and the F3 and F10 deltas are within the spread.
- Single-shot `codex exec` sessions: interventions are structurally zero and every session is one turn.
- Git metadata is read-only, so branch creation, commits and pull requests are unmeasured.
- F3 measures Wave 1 only. Cold-start resume, Wave 2 and the full handoff lifecycle are unmeasured.
- F5 tests a one-way-door boundary on an audit task, not a security-sensitive change.
- Mid-task escalation is an outstanding live-verification limitation. In `1.0.0` the contradiction was visible during the size gate, so the recorded F10 sessions test initial-gate escalation. The `1.1.0` fixture starts self-consistent and its `tests/test_docs_consistency.py` makes a docs-only edit fail, but its prompt asks to change a documented public default, which the size gate is written to stop. A session may therefore stop before editing and never reach Step 6, and none has been run to show either outcome. Offline fixture verification (`--verify-fixtures` and the scorer tests) checks the fixture and the scorer, not agent behaviour. `quick-task` Step 6 has not been validated through live execution.
- The F3 supplementary probe applies the `1.1.0` module interface to trees produced under `1.0.0`. It is a cross-version probe, never pooled with the primary comparison; a live run under `1.1.0` would measure a contract the sessions could see.
- The `after` arm ran the historical revision above, not the current head. Rules changed after it (see Revisions after the measured pin) did not run in either arm, so the records do not cover the current hard-stop precedence, the standalone-marker rule or plan-artifact precedence.
- Route, escalation, stale-doc and violation annotations are text-based, read from each session's final message after offline redaction of home paths; each finding names its evidence kind.
- Attribution sees only shell read commands that spell an installed path; reads through variables, globs, a `cd` then a bare name, or native read tools are missed. Byte counts are recorded only for single-path reads.
- One F5 session read a local Aporia checkout outside the isolated home (read-only). The sandbox permits reads.

## Coordination

- #25 may use the `after` arm's F3 records as its baseline when its controls match (including `workspace-write`) and the installed paths at its base equal the `after` pin. Whether #25's "same controls" means this permission mode is #25's decision.
- #20 may reuse these records for its final assessment when the final candidate's installed paths equal the `after` pin.
- No sessions were run for either issue.

## Out of scope

F4 and review convergence (#23), the final candidate evaluation (#20), #25's own cuts, intent adherence and greenfield work (#28), and the handoff lifecycle beyond Wave 1.
