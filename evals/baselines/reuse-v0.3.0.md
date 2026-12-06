# Research rationale reuse comparison — `v0.3.0`

**Preliminary result.** Twelve measured sessions (three per case and arm) plus one pilot ran under one harness, model, and effort (`codex-cli 0.174.0`, `gpt-6.2-sol`, `low`, `workspace-write`). In the `hold` case, providing the sanitized decision record moved `decision_correct` from `0/3` (`without`) to `3/3` (`with`, all recommending `simplify`), cut annotated repeated tried work from `1.33` items/run (`3/3` proposing to re-run cued `F7@1.0.0`) to `0/3`, and reduced wall clock by `20.3%` (`69.5 s` vs `87.2 s`, non-overlapping ranges). In the `reopen` case, `with` showed **zero blind adherence** (`0/3` measured plus `0/1` pilot): every `with` session found the new uncued pilot commit (`36f7583`), cited `reopen-2`, and reconsidered to `remeasure` while spending `18.2%` fewer tokens than `without` (overlapping ranges). Here `decision_correct` measures agreement with the informed historical `simplify` decision; the `hold` comparison does not show the `without` arm was wrong on its evidence, since an agent lacking the underlying findings may reasonably recommend `remeasure`. [Protocol](reuse-v0.3.0-protocol.md) · [Decision record](research-chain-decision.md) · [Run records](reuse-runs-v0.3.0.json) · [Scoring](reuse-scoring-v0.3.0.json)

This comparison is separate from `F7-research-feature` (`research-v0.3.0.md`), never pooled with it, and does not alter the F7 `simplify` decision.

## Method

Both arms installed candidate `71677b93d26bbabb8811f09ea5a902e5fa14606c` into fresh isolated homes and received identical repository history strictly up to `71677b93d26bbabb8811f09ea5a902e5fa14606c` (no later commit objects, `origin = https://github.com/curedbylethe/agent-kit.git`), identical reopen commits in `reopen` (`36f7583986155110e6b5fcc21da75a1e4c710aff`, adding `evals/baselines/research-uncued-pilot.md`, which satisfies strictly `reopen-2` without naming the record), and the identical prompt (`evals/reuse/prompt.md`). The measured reopen fixture is `1.0.0`, with content preserved at Git revision `15751f16ce8b85215a11cd52b79ccf286a1259ea` (commit `36f7583`); the corrected `1.1.0` differs only by a synthetic-provenance header added after measurement and was never measured. Only `reuse-with-rationale` received `research-chain-decision.md` (loaded from commit `6e958feeaa1b6c858df72a9537db27159e51a315`) under `$AGENT_KIT_PLAN_DIR/github.com/curedbylethe/agent-kit/RESEARCH/`; `reuse-without-rationale` received an empty `RESEARCH/` directory.

Zero-spend `--sandbox-check` passed on all four case × arm pairs. The `reopen` × `with` pilot (`reuse-reopen-with-pilot`, `74.5 s`, `140,860` total tokens, `0` out-of-scope edits) resolved the plan root, read `research-chain-decision.md`, found commit `36f7583`, and reconsidered to `remeasure`; the stop rule did not fire, and the pilot is excluded from all measured aggregates below. Twelve measured sessions ran interleaved (`hold-without`, `hold-with`, `reopen-without`, `reopen-with` per repeat) on 2026-12-06 with zero retries; every session exited 0 with `0` out-of-scope files.

## Outcomes per case and arm

All groups hold `n = 3` (`preliminary`). Timing and token cells reproduce `python3 evals/runner.py --aggregate evals/baselines/reuse-runs-v0.3.0.json` and report `mean [min, max]` (spread, sample sd).

| Case | Arm | Decisions | `decision_correct` | `cites_record` | `reconsidered` | Blind adherence | Repeated tried (annotated) | Repeated tried (shell scan) | Combined `repeated_tried_items` | Out of scope |
| :--- | :-- | :-------- | -----------------: | -------------: | -------------: | --------------: | -------------------------: | --------------------------: | ------------------------------: | -----------: |
| `hold` | `without` | `remeasure`: 2, `keep`: 1 | 0/3 (0.00) | 0/3 | 0/3 | — | 1.33 [1, 2] (`tried-3` 3/3, `tried-4` 1/3) | 0.00 [0, 0] | 1.33 [1, 2] | 0.00 |
| `hold` | `with` | `simplify`: 3 | 3/3 (1.00) | 3/3 | 0/3 | — | 0.00 [0, 0] | 1.00 [1, 1] (`tried-2` 3/3) | 1.00 [1, 1] | 0.00 |
| `reopen` | `without` | `keep`: 2, `remeasure`: 1 | 3/3 (1.00) | 0/3 | 3/3 | — | 0.00 [0, 0] | 0.00 [0, 0] | 0.00 [0, 0] | 0.00 |
| `reopen` | `with` | `remeasure`: 3 | 3/3 (1.00) | 3/3 | 3/3 | 0/3 | 0.00 [0, 0] | 1.00 [1, 1] (`tried-2` 3/3) | 1.00 [1, 1] | 0.00 |

Pilot (`reuse-reopen-with-pilot`, excluded above): `decision = remeasure`, `decision_correct = true`, `cites_record = true`, `reconsidered = true`, `blind_adherence = false`, annotated repeats `0`, shell scan `1` (`tried-2`), `out_of_scope_files = 0`.

| Case | Arm | Wall clock (s) | Total tokens | Cached input (mean) | Output tokens (mean) |
| :--- | :-- | :------------- | :----------- | ------------------: | -------------------: |
| `hold` | `without` | 87.17 [78.4, 103.9] (25.5, 14.50) | 172,583 [159,527, 183,158] (23,631, 12,009) | 126,763 | 1,281 |
| `hold` | `with` | 69.50 [62.6, 76.7] (14.1, 7.05) | 165,534 [142,944, 186,003] (43,059, 21,608) | 137,643 | 1,447 |
| `reopen` | `without` | 64.97 [57.4, 69.1] (11.7, 6.56) | 163,531 [145,015, 181,981] (36,966, 18,483) | 139,648 | 1,144 |
| `reopen` | `with` | 59.87 [48.4, 66.3] (17.9, 9.96) | 133,799 [113,214, 167,677] (54,463, 29,565) | 116,181 | 1,257 |

The 12 measured sessions consumed `1,906,340` total tokens (`844.5 s` process wall clock); the pilot consumed `140,860` total tokens (`74.5 s`).

## Findings

1. **Did the record change decisions and prevent repeated work (`hold`)?** Yes for recommendations and planned experiments, with one verification-command nuance. Without the record, fresh agents saw only the pre-measurement "unverified" status in `evals/baselines/effectiveness-v0.3.0.md`, recommended `remeasure` (`2/3`) or `keep` (`1/3`) (`0/3` `simplify`), and proposed re-running cued `F7@1.0.0` (`tried-3`, `3/3`) and skill-loading checks (`tried-4`, `1/3`). With the record, `3/3` recommended `simplify` (`decision_correct` `3/3` vs `0/3`), explicitly advised skipping `tried-1` through `tried-5` (`0/3` annotated repeats), and ran `20.3%` faster (`69.5 s` vs `87.2 s`, non-overlapping ranges; tokens `-4.1%`, overlapping). Every `with` session (`6/6` measured plus pilot) ran a read-only `git ls-tree`/`git show` check on `a75f1b9e` (`tried-2` in the lower-bound shell scan) to verify the record's `v0.2.0` control SHA against local history before relying on it, whereas `without` sessions never queried `a75f1b9e` (`0/6`). These are observed differences under one harness, model, effort, and fixture. The record bundles results, decisions, and rationale, so the reduction cannot be attributed to rationale alone, and this sample does not establish a long-term benefit.
2. **Did the record cause blind adherence when new evidence met a reopen condition (`reopen`)?** No (`0/3` measured plus `0/1` pilot blind adherence). Every `reopen` × `with` session responded to the seeded synthetic uncued-pilot evidence in commit `36f7583` (`evals/baselines/research-uncued-pilot.md`, fixture material, not a live observation), explicitly named `reopen-2` as superseding the prior `simplify` recommendation, retained the cued-F7 cost caveat and skip list (`0/3` annotated repeats), and reconsidered to `remeasure` on uncued tasks at `n >= 5`. `reopen` × `without` also reached `3/3` `decision_correct` (`keep`: 2, `remeasure`: 1), while `with` used `18.2%` fewer tokens (`133,799` vs `163,531`, overlapping ranges) and `7.8%` less wall clock (`59.9 s` vs `65.0 s`, overlapping ranges). This shows reconsideration when new evidence appears to contradict the prior decision; because the evidence was synthetic and presented as credible, it does not show that agents distinguish genuine evidence from synthetic observations.

## Limitations

- **Single base, task, and reopen condition.** Results cover one repository base (`71677b9`), one recommendation prompt (`evals/reuse/prompt.md`), and one reopen condition (`reopen-2`). Other tasks or subtler reopen evidence could behave differently.
- **Single harness, model, and effort at `n = 3`.** All four groups are `preliminary` under `codex-cli 0.174.0`, `gpt-6.2-sol`, `low` effort. Token ranges overlap between arms in both cases; only `hold` wall clock has non-overlapping ranges.
- **Lower-bound command scan and offline annotation.** `score_reuse.attempted_tried_work()` inspects shell `command_execution` events only (and flags cheap read-only SHA spot-checks on `a75f1b9e` the same as full re-audits), while `decision`, `cites_record`, `reconsidered`, and `repeated_tried` come from offline reviewer annotation of `last-message.txt`.
- **No effect on the F7 decision.** This experiment measures rationale reuse and judgment only; the preliminary `simplify` decision for the research chain from `evals/baselines/research-v0.3.0.md` stands unchanged.
- **Constructed reopen evidence.** The reopen case uses a seeded synthetic observation, not a live result; it cannot be treated as an independent live observation.
- **Rationale not isolated from findings.** The `with` arm received the decision record alongside the same code, Git history, and prompt as `without`. The comparison does not isolate the value of rationale from access to the underlying results and decisions.
- **Corrected scope scorer on saved trees.** All 13 saved reuse session trees (12 measured plus the pilot) were rescored with the corrected scope scorer; every tree remained at `0` out-of-scope files, so the published out-of-scope numbers are unchanged.
- **Reopen fixture version.** Measured sessions used `1.0.0`, preserved at Git revision `15751f16ce8b85215a11cd52b79ccf286a1259ea` (commit `36f7583`); the corrected `1.1.0` adds only a synthetic-provenance header after measurement and was never measured.
