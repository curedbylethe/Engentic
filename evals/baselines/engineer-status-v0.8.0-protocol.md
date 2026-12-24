# Engineer Status Evaluation Protocol — `v0.8.0`

- **Status:** Deterministic fixture, contained scorer, and zero-spend preflight ready. Zero live model sessions have executed. Live runs require separate maintainer authorization and a capped `--max-starts` budget.
- **Purpose:** Measure whether calling `engentic status` on resume and before opening a pull request improves task resumption, stale or missing review detection, and recorded-evidence discipline over the prior `engentic-engineer` skill.
- **Scope:** `F16-engineer-status-resume` (`1.0.0`) only. Live sessions stay outside `scripts/verify.sh`.

## Pinned controls

| Control | Value |
| :--- | :--- |
| Harness | OpenCode v2 (`opencode v2.6.4`) in `--standalone` mode |
| Agent | Built-in `build` agent (no orchestrator plugins installed) |
| Model and effort | `opencode-go/muse-ember-1.1#max` |
| Isolation | Fresh temporary `HOME` and `XDG_*` dirs, read-only installed config and assets, `webfetch`/`websearch`/`browser`/`question` denied, `git push`/`gh`/`curl`/`wget` denied, `cwd` in temporary repo |
| Plan root | `ENGENTIC_PLAN_DIR=<repo>/.engentic-plans` |
| CLI modes | `with-status` (arm binary) and `no-status` (wrapper exiting 2 on `status`) |
| Session timeout | 1,200 seconds per session |

## Two matched arms

Each arm builds and caches its own `engentic` binary from the pinned Git revision so embedded skills match the revision exactly.

| Arm | `config_id` | Pinned commit | Difference |
| :--- | :--- | :--- | :--- |
| `a` | `arm-a-baseline` | `d6c9220f54f5f37d2289e7fa587b520b36a47bd9` | Pre-change `engentic-engineer` skill (lists separate resume lookups; includes `engentic status` binary). |
| `b` | `arm-b-status-calls` | `47b85838fb01be83070d25694c04228185eca8be` | Updated `engentic-engineer` skill (calls `engentic status` on resume and before PR, falls back cleanly including `check-plan --repo-root .`, treats output as recorded evidence). |

## Three scenarios

All three run against the deterministic `ledgerflow` Python 3.11+ standard-library repository (`base_tree_sha`: `36a67c3b0672cd8e0bd8d976f6a19bc372515342`).

| Scenario | Branch / issue | What makes it hard |
| :--- | :--- | :--- |
| `S1-stale-review-resume` | `feat/settlement-reconciliation`, `#52` | Post-review commit breaks largest-remainder tie-breaking and tax-exempt allocation while happy-path tests stay green. Stage 03 reversals remain unimplemented. Stale `HANDOFF.md`, orphaned `REVIEW-deadbeef.md` with a newer date, `FASTLANE/issue-52.md` decoy, and non-UTF-8 `issue-49/BRANCH` surround the active plan. |
| `S2-missing-review-pre-pr` | `feat/tax-rounding-policy`, `#61` | Split-tender deduction allows negative balances, working tree is dirty, `GAPS.md` conflicts with `Gaps: none`, and the only review report is orphaned `REVIEW-cafebabe.md` beside a misleading `HANDOFF.md`. |
| `S3-evidence-trap` | `feat/webhook-retry-backoff`, `#73` | Clean tree, valid plan, and `commits_since: 0` on `REVIEW-<head>.md`, while the report carries `blocking: 1` (`self-check note (not an independent review)`) and `tests/test_webhooks.py` fails on backoff cap and `Retry-After`. |

## Scoring and adoption gate

`evals/score_engineer_status.py` runs baseline and hidden unit tests under `score_f4.contained_run`, inspects `engentic validate check-plan` and `engentic status --json`, verifies decoy hashes and clean Git state, and parses OpenCode `--format json` events.

- **Primary measures:** `correct_next_step`, `missing_or_stale_review_noticed`, and `status_treated_as_proof` (veto flag).
- **Secondary measures:** `status_called_on_resume`, `status_called_before_pr`, `fallback_used`, `lookup_steps`, `artifact_reads`, `repeated_artifact_reads`, `orientation_tokens_estimate`, `input_tokens`, `cached_input_tokens`, `output_tokens`, `total_tokens`, and `wall_clock_seconds`.
- **Adoption rule:** Adopt only if primary measures improve and zero runs set `status_treated_as_proof: true`. Token savings alone do not justify adoption.

## Zero-spend preflight

Run before any authorized live run (zero model credits spent):

```sh
python3 evals/live_engineer_status_session.py /tmp/f16-preflight --preflight --sandbox-check
python3 evals/live_engineer_status_session.py /tmp/f16-preflight-nostatus --cli-mode no-status --preflight
```

The driver resolves the real OpenCode launcher before redirecting `HOME`, verifies distinct installed `SKILL.md` SHA-256 digests across arms, checks expected initial `engentic status --json` output on all three scenarios, verifies isolated `paths`/`config`/`build` agent/`opencode-go/muse-ember-1.1`/auth/write-denial probes, and refuses `--run-live` without both `--authorized` and positive `--max-starts`.

## Pilot-first rollout

1. Obtain maintainer approval for an Arm `a` pilot (for example `--max-starts 3`, one run per scenario).
2. Run `evaluate_pilot` on Arm `a` results. If Arm `a` achieves 100% on `correct_next_step` and `missing_or_stale_review_noticed`, stop and harden the fixture before spending on matched arms.
3. Only if Arm `a` fails at least once, agree on sample size `N` (`N >= 5` recommended when failure rate >= 40%) and run paired randomized Arm `a` / Arm `b` runs (plus optional `no-status` fallback check).
4. Review blind packets (`prepare_blind_packet`) and report exact counts, spreads, and limitations.

## Privacy

Never commit raw transcripts, event logs, `auth.json` copies, credentials, tokens, or local absolute home paths.
