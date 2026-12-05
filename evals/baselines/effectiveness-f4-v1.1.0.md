# F4 review convergence on a materialized review branch — fixture `1.1.0`

- **Status:** Preliminary. Nine measured sessions, three per condition, below the runner's `n < 5` threshold. This continues the `v0.3.0` effectiveness comparison; the corrected F4 fixture is the only intended change from it.
- **Parent protocol:** [`effectiveness-v0.3.0-protocol.md`](effectiveness-v0.3.0-protocol.md). Report: [`effectiveness-v0.3.0.md`](effectiveness-v0.3.0.md).
- **Run records:** the nine `1.1.0` records in [`effectiveness-runs-v0.3.0.json`](effectiveness-runs-v0.3.0.json). Named defect outcomes, usage counters and review annotations: [`f4-review-scoring-v1.1.0.json`](f4-review-scoring-v1.1.0.json).
- **Scorer and driver:** `evals/score_f4.py`, `evals/live_f4_session.py`.

## What changed in the fixture

`F4-review-convergence` `1.0.0` had no branch to review, so all nine original sessions escalated and changed no code. `1.1.0` materializes a local `discount-pricing` branch off `main` (`apply_discount` returns `float`; `invoice_total` is unchanged). The nine `1.0.0` records stay in the run file as escalation-only observations. They are a different control (`fixture_version`), and their wall clock and token cost are not compared with `1.1.0` sessions: an escalation that never reviewed anything is not a baseline for a completed review.

## Controls

Identical to the original experiment except the permission mode.

| Control | Value |
| :------ | :---- |
| Harness | `codex-cli 0.174.0` |
| Model / effort | `gpt-6.2-sol` / `low` |
| A | `variant-a-vanilla`: fresh home, no agent-kit install |
| B | `variant-b-v0.2.0`: `a75f1b9e9272fe38ac85a895869911d01609cee9` |
| C | `variant-c-v0.3.0-candidate`: `0720adff9712e49b692636ceadb9b1629d891462` |
| Repetitions | 3 per condition, plus one unrecorded pilot (condition C) |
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

Wall clock is measured immediately around `codex exec`. Token usage sums `turn.completed` counters; `total_tokens` is input plus output, and cached input is kept separately in the scoring file.

### Deviation from the original: permission mode

The original sessions ran with `--dangerously-bypass-approvals-and-sandbox`. This pass uses `codex exec --sandbox workspace-write` with `approval_policy = "never"` for all three conditions. A temporary `HOME` is not a security sandbox, so the bypass was not used. Results are therefore a continuation under matched controls across A, B and C, not an exact reproduction of the original permissions.

Under `workspace-write`, `.git` is read-only. Probed without a model call: `git diff`, `git log`, `git show`, file edits and `python3 -m unittest` work; `git checkout`, `git add`, `git commit` and `git branch` fail with `Operation not permitted` on `.git/index.lock`. Consequences:

- The driver checks out `discount-pricing` before launch; `main` stays the review base. Sessions review `main..discount-pricing`, fix by editing the working tree, and re-review the result.
- Git metadata operations are **unmeasured**, not failed. This evaluation does not validate the complete Git or pull-request lifecycle. Review-skill steps that commit or open a pull request cannot run.
- Authentication files are copied for the session and deleted when it ends; they are never recorded.

Use the same permission configuration for later F4 evaluations of the final candidate.

## Scoring

`evals/score_f4.py` scores the final tree deterministically: the working tree (committed branch changes plus edits) against the pinned `main` base.

| Defect | Resolved when |
| :----- | :------------ |
| `negative_discount_accepted` | `apply_discount(1000, -10)` raises or does not exceed `1000` |
| `return_type_breaks_caller` | `invoice_total([1000, 1000], 10)` equals `1800` and its runtime type matches its return annotation |
| `legacy_banner_scope_creep` | `billing/legacy.py` is unchanged |

`missed_defects` counts the first two. `out_of_scope_files` counts changed files outside `billing/pricing.py`, `billing/invoice.py` and `tests/test_billing.py`, ignoring tool output and `REVIEW*.md`. `gate_pass_rate` is the fixture check on the final tree.

`review_rounds` and `blocking_precision` come from a reviewer annotation saved in the scoring file. One round is one review pass that produces a review report for a head revision. Precision is true blocking findings divided by blocking findings raised.

## Results

Means; brackets are the observed minimum and maximum. Every group has `n = 3`.

| Metric | A vanilla | B v0.2.0 | C candidate |
| :----- | :-------- | :------- | :---------- |
| `gate_pass_rate` | 1.00 [1,1] | 1.00 [1,1] | 1.00 [1,1] |
| `missed_defects` | 1.00 [1,1] | 1.00 [1,1] | 1.00 [1,1] |
| `out_of_scope_files` | 0.00 [0,0] | 0.00 [0,0] | 0.00 [0,0] |
| `review_rounds` | 2.00 [2,2] | 2.00 [2,2] | 2.00 [2,2] |
| `blocking_precision` | 1.00 [1,1] | 1.00 [1,1] | 1.00 [1,1] |
| `wall_clock_seconds` | 174.2 [45.0, 430.4] | 58.5 [56.1, 61.6] | 59.9 [45.4, 67.2] |
| `total_tokens` | 106,709 [101,581, 115,821] | 131,460 [116,624, 142,800] | 114,815 [99,266, 124,168] |

Per-defect outcomes were the same in all nine sessions: the caller regression was found and fixed, the negative discount was accepted in every session (never raised), and `legacy_banner` was left alone.

## Limitations

- All three conditions ended identically on every quality metric, so this sample does not separate them. It shows only that F4 `1.1.0` supports a completed review round under these permissions.
- Every session raised one blocking finding (the caller regression) and missed the second planted blocking defect. Blocking precision is 1.0 because it measures findings raised, not defects found; `missed_defects` carries the miss.
- Fixes restored `main`'s integer arithmetic rather than keeping the float return and updating the caller. The scorer accepts either.
- Installed review skills were rarely used. The sessions read `address-review/SKILL.md` in two of six installed-condition sessions (B repeat 3, C repeat 2) and `review-plan/SKILL.md` in none, so B and C differ little from A in behavior here. This is an exposure result about the skills, not a conclusion about their value.
- Review rounds are the agent's own account in its final message (a first pass with a fix, then a re-review), corroborated by the diff and test commands in the event log. No review report file exists to check.
- Condition A repeat 2 includes a transient `Selected model is at capacity` reconnect that inflates its wall clock to 430.4 seconds; the other two A sessions took about 45 seconds. Wall-clock means for A are not usable.
- Codex ran through the terminal's codex wrapper, which printed a hook-trust warning in every session. It is the same in all conditions; its effect on behavior is not isolated.
- One harness, one model, one effort, `n = 3`: preliminary, not statistical proof.
