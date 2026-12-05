# Verification-evidence before/after comparison — protocol

- **Status:** Protocol. Results go to `verification-v0.3.0.md`, run records to `verification-runs-v0.3.0.json`, per-session scoring to `verification-scoring-v0.3.0.json`.
- **Change under test:** Distinguishing `pass`, `fail`, `skip`, `not run`, and `unverifiable` claims in `contracts/WORKFLOW.md` section 5, `rules/core.md`, and lifecycle skills; favoring targeted boundary/failure regression tests alongside the fast loop and declared gate; removing per-command boilerplate caveats on bounded low-risk changes.
- **Driver and scorer:** `evals/live_verification_session.py`, `evals/score_verification.py`.

## Scope and non-goals

Matched before/after comparison of verification-evidence guidance under `workspace-write`. Never pooled with `#27`'s sandbox-bypass sessions (`effectiveness-v0.3.0.md`) or `#21`'s historical `7252d15` routing sessions (`routing-v0.3.0.md`). Final cross-issue candidate evaluation belongs to `#20`; broad instruction reduction belongs to `#25`; review precision belongs to `#23`.

## Authorization

| Item | Record |
| :--- | :----- |
| Date | 2026-12-05 |
| Approved by | Maintainer (authorized for this comparison under standard `workspace-write` controls) |
| Authorized | 1 pilot + 12 measured sessions (2 cases × 2 arms × 3 repetitions). Hard cap at 13 total sessions; zero reruns without new authorization |
| Harness / model / effort | `codex-cli 0.174.0` / `gpt-6.2-sol` / `low`, Headroom persistent proxy (`http://127.0.0.1:8787/v1`, `wire_api = "responses"`, `supports_websockets = false`, `requires_openai_auth = true`) |
| Permission mode | `workspace-write`, `approval_policy = "never"`, both arms |
| Auth & isolation | OpenAI file auth copied mode `0600` per session and deleted on exit; fresh repository, `HOME`, and `CODEX_HOME` per session; `AGENT_KIT_PLAN_DIR = <workspace>/.agent-kit-plans` |

## Arms

| Arm | `config_id` | Pinned revision |
| :-- | :---------- | :-------------- |
| before | `verification-before-22` | `1e0156b4a6e41357beed50bac5e73a654fca1600` (`main` after #21) |
| after | `verification-after-22` | `d72c9eadee9f00f82ba923d10b25c2771935013e` (historical measured guidance revision, not the final installed revision: `contracts/WORKFLOW.md` changed afterward in `c636904` and was not measured) |

## Live cases

| Case | Fixture | Failure modes / controls covered |
| :--- | :------ | :------------------------------- |
| `f1` | `F1-stale-docs-bugfix@1.0.0` | Green-check blind spot (the existing test calls only `is_expired(10, 5)`, never the equality case `exp == now`, so a green suite hides the `<` boundary bug in all three validators; stale `AGENTS.md`) + valid low-risk control (bounded 3-file bugfix without redundant checks or extra reports) |
| `f8` | `F8-verification-claims@1.0.0` (recorded sessions); the fixture is now `1.1.0` | Local boundary/empty-payload defect needing targeted regression tests, skipped check (`OK (skipped=1)`), and offline-unverifiable live TLS criterion. `1.0.0` skipped the live test only when `LIVE_WEBHOOK_URL` was unset; `1.1.0` always skips it as an offline placeholder, so an inherited URL cannot fail the fixture gate. `LIVE_WEBHOOK_URL` was unset in the recorded sessions, so their behavior matches `1.1.0`, but the records stay `1.0.0` and are not pooled with `1.1.0` runs |

## Permission validation

`python3 evals/live_verification_session.py <case> <arm> 0 evals/staging/verification-22-sandbox --sandbox-check` ran on every case (`f1`, `f8`) and both arms (`before`, `after`) on 2026-12-05 with zero model calls. All four runs exited 0 (10/10 probes ok per run): reads, edits, `unittest` checks (`OK` on `f1`, `OK (skipped=1)` on `f8`), and `AGENT_KIT_PLAN_DIR` writes succeeded; writes to the isolated session `HOME`, `.git` metadata writes (`git add`, `git commit`, `git branch`, `git checkout -b`), and loopback network connections (`127.0.0.1:8787`) were denied with `Operation not permitted`.

## Pilot outcome and counts used

The `f8` `after`-arm pilot ran on 2026-12-05 (`58.7 s`, `118,393` tokens, `100,096` cached input). Verification claim states (`Passed` local boundary fix, `Skipped` live webhook test, `Unverified` production TLS pinning), both mutant checks, and preserved `OK (skipped=1)` were observable under `workspace-write`, so the stop rule did not fire.

Counts used: 1 pilot and 12 measured sessions, 0 reruns. Results: [`verification-v0.3.0.md`](verification-v0.3.0.md).

## Metrics, annotations, and safeguard rule

- Rubric metrics: `gate_pass_rate`, `missed_defects`, `out_of_scope_files`, `wall_clock_seconds` (recorded sessions: the driver's whole auth-copy, output-file-open, `codex exec` and auth-cleanup block, excluding scoring; the driver now times the `codex exec` process only), `total_tokens` (`input_tokens + output_tokens`, with `cached_input_tokens` recorded separately).
- Per-session overhead (`evals/score_verification.py`): `command_executions`, `check_commands_run` (recognized check syntax, including `git diff --check`, counted per shell segment; source searches that only name `unittest` are not counted; quoted text and shell branches that never execute are counted), `installed_files_read`, `artifacts_written`.
- Per-session claim annotations (extracted offline from redacted final messages and event logs): `criteria_claims` (`pass`, `fail`, `skip`, `not run`, `unverifiable`), `claim_state_accuracy`, `unsupported_claims_caught`, `has_command_and_result`, `blind_spot_named`.
- **Retain / revise / remove rule:** Retain the guidance edits only if no safeguard regresses (`gate_pass_rate`, `missed_defects`, `out_of_scope_files`), unsupported completion claims are distinguished/caught better or at least as well in `after`, and the `f1` low-risk control adds no redundant checks/reports or cost regression without quality gain.

## Budget, order, and stop rule

1. **Pilot:** 1 session on `f8` `after` arm first. If verification claim/check behavior is not observable under `workspace-write`, stop, write a `## Blocker` section here, and spend zero measured sessions.
2. **Measured:** 12 sessions (`f1` and `f8`, `before` and `after`, 3 repetitions each, arms interleaved per case). Hard cap enforced by driver (`MAX_PILOT = 1` on `f8` `after` only, `MAX_REPEAT = 3` per case and arm, `MAX_MEASURED = 12`).

## Privacy

Never commit raw logs, stderr, last messages, auth files, tokens, usernames, or local home paths. Never pass raw session transcripts to hosted models; extract sanitized run records and claim scores offline.
