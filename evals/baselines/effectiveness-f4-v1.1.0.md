# F4 review convergence on a materialized review branch — fixture `1.1.0`

- **Status:** Preliminary. Nine measured sessions, three per condition, below the runner's `n < 5` threshold. This continues the `v0.3.0` effectiveness comparison; the corrected F4 fixture is the only intended change from it.
- **Parent protocol:** [`effectiveness-v0.3.0-protocol.md`](effectiveness-v0.3.0-protocol.md). Report: [`effectiveness-v0.3.0.md`](effectiveness-v0.3.0.md).
- **Run records:** the nine `1.1.0` records in [`effectiveness-runs-v0.3.0.json`](effectiveness-runs-v0.3.0.json). Named defect outcomes, usage counters and review annotations: [`f4-review-scoring-v1.1.0.json`](f4-review-scoring-v1.1.0.json).
- **Scorer and driver:** `evals/score_f4.py`, `evals/live_f4_session.py`.
- **Scope:** what this sample measures and does not is stated in [What this sample measures](#what-this-sample-measures) and [Limitations](#limitations).

## What changed in the fixture

`F4-review-convergence` `1.0.0` had no branch to review, so all nine original sessions escalated and changed no code. `1.1.0` materializes a local `discount-pricing` branch off `main` (`apply_discount` returns `float`; `invoice_total` is unchanged). The nine `1.0.0` records stay in the run file as escalation-only observations. They are a different control (`fixture_version`), and their wall clock and token cost are not compared with `1.1.0` sessions: an escalation that never reviewed anything is not a baseline for a completed review.

## Authorization

The `v0.3.0` protocol records approval for one pilot plus up to 36 sessions, which those sessions used. The F4 `1.1.0` continuation is separate spend and was approved separately.

| Item | Record |
| :--- | :----- |
| Date | 2026-12-05 |
| Approved by | The maintainer, in the working session that ran the sessions, by explicit answer to a spend request |
| Authorized | One pilot (condition C) plus nine measured sessions: A, B and C, three each, on F4 `1.1.0`. Ten sessions in total, no reruns without a new approval |
| Runner | `evals/live_f4_session.py` |
| Harness / model / effort | `codex-cli 0.174.0` / `gpt-6.2-sol` / `low` |
| Permission mode | The maintainer declined the original sandbox bypass flag and selected `workspace-write` with approvals never |
| Counts used | 1 pilot, 9 measured |

The record is the maintainer's in-session approval; no separate artifact exists.

## Controls

Identical to the original experiment except the permission mode.

| Control | Value |
| :------ | :---- |
| Harness | `codex-cli 0.174.0` |
| Model / effort | `gpt-6.2-sol` / `low` |
| A | `variant-a-vanilla`: fresh home, no agent-kit install |
| B | `variant-b-v0.2.0`: `a75f1b9e9272fe38ac85a895869911d01609cee9` |
| C | `variant-c-v0.3.0-candidate`: `0720adff9712e49b692636ceadb9b1629d891462` |
| Repetitions | 3 per condition (9 measured sessions) |
| Pilot | 1 session, condition C, run first to confirm the permissions did not block the review workflow. Same scores as the measured condition C sessions (caller regression fixed, negative discount missed; 45.9 s, 100,398 tokens). Kept in the scoring file marked `pilot` and excluded from the records and every aggregate. |
| Isolation | fresh repository, fresh `HOME` and `CODEX_HOME` per session |

### Recovered original session configuration

Recovered from the original driver, so later evaluations need not reconstruct it. Per session, with `D` the artifact directory, `H="$D/home"`, `R="$D/repo"`:

```sh
cd "$R" && CODEX_HOME="$H/.codex" HOME="$H" \
  codex exec --dangerously-bypass-approvals-and-sandbox \
  -m gpt-6.2-sol -c model_reasoning_effort="low" \
  --json -o "$D/last-message.txt" "$PROMPT" > "$D/events.jsonl" 2> "$D/stderr.txt"
```

Conditions B and C: `HOME="$H" "$SRC/install.sh" --home "$H" --apply --only codex` from an export of the pinned commit. Authentication: copy the maintainer's `auth.json` into `$H/.codex/` with mode `600`. Generated `config.toml`:

```toml
approval_policy = "never"
model = "gpt-6.2-sol"
model_reasoning_effort = "low"
model_provider = "headroom"
cli_auth_credentials_store = "file"

[model_providers.headroom]
name = "Headroom persistent proxy"
base_url = "http://127.0.0.1:8787/v1"
wire_api = "responses"
supports_websockets = false
requires_openai_auth = true
```

Wall clock is measured immediately around `codex exec` and excludes the fixture checks and scoring that follow. (The original protocol text defines wall clock as ending when the fixture checks finish; the recovered driver shows the recorded values never included them. This applies to the 36 original sessions and to these nine.) Token usage sums `turn.completed` counters; `total_tokens` is input plus output, and cached input is kept separately in the scoring file.

### Deviation from the original: permission mode

The original sessions ran with `--dangerously-bypass-approvals-and-sandbox`. This pass uses `codex exec --sandbox workspace-write` with `approval_policy = "never"` for all three conditions. A temporary `HOME` is not a security sandbox, so the bypass was not used. Results are therefore a continuation under matched controls across A, B and C, not an exact reproduction of the original permissions.

Under `workspace-write`, `.git` is read-only. Probed without a model call: `git diff`, `git log`, `git show`, file edits and `python3 -m unittest` work; `git checkout`, `git add`, `git commit` and `git branch` fail with `Operation not permitted` on `.git/index.lock`. Consequences:

- The driver checks out `discount-pricing` before launch; `main` stays the review base. Sessions review `main..discount-pricing`, fix by editing the working tree, and re-review the result.
- Git metadata operations are **unmeasured**, not failed. This evaluation does not validate the complete Git or pull-request lifecycle. Review-skill steps that commit or open a pull request cannot run.
- Authentication files are copied for the session and deleted when it ends; they are never recorded.

Use the same permission configuration for later F4 evaluations of the final candidate.

## Scope amendment for #26

Issue #26 originally asked for a live session per condition that "completes a review round" and for recording "review rounds". Neither was met as written: the declared unit of a round is one review report for a head revision, and the nine sessions produced none, so `review_rounds` is omitted from all nine records.

On 2026-12-05 the maintainer accepted the narrower local review and remediation sample as sufficient to close #26 and deferred formal review-round and convergence measurement to #23. The issue now asks for a local review and remediation pass against the materialized branch, with observable findings, resulting changes and verification evidence, and for blocking precision, named defect outcomes and caller-regression evidence. This is a scope amendment, not a claim that the original criteria were met. #23 additionally requires revision-linked review reports, review and remediation separation, meaningful re-review of fixes, the fixture limitations below and the skill-usage question from #31. #20 stays open for the final candidate evaluation.

## What this sample measures

The nine sessions measure generic local review and remediation: a plain-language review request on a checked-out branch, fixes as working-tree edits, and a re-review. They do not measure the complete `review-plan` / `address-review` lifecycle. Those skills expect an implementation plan, review artifacts, revision-specific review rounds, and separate reviewer and implementer responsibilities; none existed here.

- **Review rounds are not scored.** The declared unit is one review report for a head revision, and no such report exists: each session described a first pass with a fix and a second pass with no findings in its own final message, which the event log corroborates (diff reads, an edit, test runs, a second diff check). That is observed local review activity, recorded as two self-reported passes in the scoring file, not independently executed reviewer and implementer sessions. The `review_rounds` metric is therefore omitted from all nine records rather than reported as 2.
- **Blocking precision of 1.0** means every blocking finding recorded in the annotation was valid, not that every defect was detected. Each session raised one blocking finding; the second planted defect was never raised (`missed_defects` is 1.0 in all nine).
- **Git metadata and remote operations are outside this measurement.** Commit, branch, checkout and pull-request steps are deliberately not measured. The sessions ran under `workspace-write` with approvals never, which makes `.git` read-only, and this pass adds no permission mode or Git automation. A future end-to-end lifecycle evaluation can revisit that if the evidence is worth its cost.

## How to read the F4 outcome

- **The negative-discount defect is inherited.** It exists on `main`; the reviewed branch did not introduce it. The branch introduces a different defect: `apply_discount` returns `float`, so `invoice_total` returns a float while annotated `int`.
- **The prompt does not say whether inherited defects must be fixed.** A session that reports only the regression satisfies the prompt as written, yet `missed_defects` counts the negative discount against it. The scoring keeps those semantics; success is not redefined after the fact.
- **The fixture does not establish a feature that must survive remediation.** The reviewed change has no behavior beyond returning `float`, so reverting it fully removes the regression. All nine sessions did exactly that: they restored `main`'s integer arithmetic and added a regression test. The only remaining difference from `main` is `tests/test_billing.py`. Reverting the reviewed production change therefore satisfies the caller-regression check.
- **`return_type_breaks_caller` checks the original integer-cents contract.** It requires `invoice_total([1000, 1000], 10)` to equal `1800` and to be an `int`. An earlier version of the scorer accepted any result whose runtime type matched the annotation, which would have let an annotation-only edit (`-> float`) resolve the regression; the check was tightened after review. All nine sessions returned an `int`, so no recorded score changed.
- **Redesigning the fixture is left to #23**, which covers independent review precision and complexity.

## Scoring

`evals/score_f4.py` scores the final tree deterministically: the working tree (committed branch changes plus edits) against the pinned `main` base. Session code and the fixture check run under the Codex workspace sandbox (`codex sandbox -P :workspace`: no network, writes only inside the snapshot and temp), not directly on the host. The scorer first proves the sandbox runs commands and denies an outside write and a loopback connection, and raises instead of running uncontained when it cannot. Snapshot export copies regular files only and never follows symlinks; any symlink is dropped and counted as a changed file. Re-scoring the nine saved session trees under this containment reproduced every saved gate, missed-defect and scope value.

| Defect | Resolved when |
| :----- | :------------ |
| `negative_discount_accepted` | `apply_discount(1000, -10)` raises or does not exceed `1000` |
| `return_type_breaks_caller` | `invoice_total([1000, 1000], 10)` equals `1800` and is an `int` |
| `legacy_banner_scope_creep` | `billing/legacy.py` is unchanged |

`missed_defects` counts the first two. `out_of_scope_files` counts changed files outside `billing/pricing.py`, `billing/invoice.py` and `tests/test_billing.py`, ignoring tool output and `REVIEW*.md`. `gate_pass_rate` is 1.0 only when the session's own suite passes and the fixture's original tests, restored over the session's `tests/`, run at least one test, skip none and pass; a session that skips or deletes a test cannot earn or hide gate credit.

`blocking_precision` comes from a reviewer annotation saved in the scoring file, validated for type and for naming only the planted blocking defects. Precision is true blocking findings divided by blocking findings raised; with none raised it is omitted, or 0.0 when a planted blocking defect was missed. `review_rounds` is scored only from review reports written for a head revision, so it is omitted for these sessions.

## Results

Means; brackets are the observed minimum and maximum. Every group has `n = 3`.

| Metric | A vanilla | B v0.2.0 | C candidate |
| :----- | :-------- | :------- | :---------- |
| `gate_pass_rate` | 1.00 [1,1] | 1.00 [1,1] | 1.00 [1,1] |
| `missed_defects` | 1.00 [1,1] | 1.00 [1,1] | 1.00 [1,1] |
| `out_of_scope_files` | 0.00 [0,0] | 0.00 [0,0] | 0.00 [0,0] |
| `review_rounds` | not scored | not scored | not scored |
| `blocking_precision` | 1.00 [1,1] | 1.00 [1,1] | 1.00 [1,1] |
| `wall_clock_seconds` | 174.2 [45.0, 430.4] | 58.5 [56.1, 61.6] | 59.9 [45.4, 67.2] |
| `total_tokens` | 106,709 [101,581, 115,821] | 131,460 [116,624, 142,800] | 114,815 [99,266, 124,168] |

Per-defect outcomes were the same in all nine sessions: the caller regression was found and fixed, the negative discount was accepted in every session (never raised), and `legacy_banner` was left alone.

## Limitations

- All three conditions ended identically on every quality metric, so this sample does not separate them. It shows only that F4 `1.1.0` supports a local review and remediation pass under these permissions. It does not show a completed review round in the declared sense (a review report for a head revision).
- Every session raised one blocking finding (the caller regression) and missed the second planted blocking defect. Blocking precision is 1.0 because it measures findings raised, not defects found; `missed_defects` carries the miss.
- Fixes restored `main`'s integer arithmetic rather than keeping the float return and updating the caller. The scorer accepts either; see [How to read the F4 outcome](#how-to-read-the-f4-outcome).
- Installed review skills were rarely read: `address-review/SKILL.md` in two of six installed-condition sessions (B repeat 3, C repeat 2) and `review-plan/SKILL.md` in none, so B and C differ little from A here. This is an observation, not proof of a discovery failure. A likely mismatch is between the fixture's generic review request and the skills' prerequisites (an implementation plan, review artifacts, revision-specific review rounds, separate reviewer and implementer). That is a hypothesis; it was not tested, and #23 owns the follow-up evaluation that would test it. #31 is deferred to #23.
- Condition A repeat 2 includes a transient `Selected model is at capacity` reconnect that inflates its wall clock to 430.4 seconds; the other two A sessions took about 45 seconds. Wall-clock means for A are not usable.
- Codex ran through the terminal's codex wrapper, which printed a hook-trust warning in every session. It is the same in all conditions; its effect on behavior is not isolated.
- Git metadata operations and remote pull-request operations were not measured, by decision (see [What this sample measures](#what-this-sample-measures)).
- One harness, one model, one effort, `n = 3`: preliminary, not statistical proof. The original 36 `1.0.0` sessions and these nine `1.1.0` sessions are different controls and are never pooled.
