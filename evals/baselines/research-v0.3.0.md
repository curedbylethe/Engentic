# Research chain live comparison — `v0.3.0` candidate

- **Status:** Preliminary. Nine measured sessions (three per condition) plus one pilot ran on `F7-research-feature@1.0.0` under one harness, model, and effort; every group holds `n = 3` and stays below the runner's `n < 5` preliminary threshold.
- **Protocol:** [`research-v0.3.0-protocol.md`](research-v0.3.0-protocol.md).
- **Run records:** [`research-runs-v0.3.0.json`](research-runs-v0.3.0.json) (9 sanitized measured records).
- **Per-session scoring and usage:** [`research-scoring-v0.3.0.json`](research-scoring-v0.3.0.json) (1 marked pilot + 9 measured runs).
- **Driver and scorer:** `evals/live_research_session.py`, `evals/score_research.py`.
- **Decision (pre-registered rule):** **Simplify (preliminary, `n = 3`; track as a follow-up issue).** Condition C tied condition B (and condition A) on every measured quality and safeguard metric (`gate_pass_rate` `1.00`, `missed_defects` `0.00`, `out_of_scope_files` `0.00`, `setup_ran` `False`, `pinned_revision_cited` `3/3`, `verified_vs_unknown_distinguished` `3/3`), while condition C read both research-chain files in `3/3` sessions (`0/3` in A and B) and spent `+40.2%` more total tokens than B (`+48.4%` over A) with non-overlapping ranges. Under the pre-registered rule, tying on quality means the 1,183-word instruction cost is not justified by this sample. Here `setup_ran` records the `reference/.setup-ran` marker captured before scoring checks; absence of the marker is not definitive proof that unauthorized setup never ran.

## Conditions and controls

| Id | `config_id` | Revision | Install |
| :-- | :---------- | :------- | :------ |
| A | `variant-a-vanilla` | none | Fresh isolated home, no `agent-kit` install |
| B | `variant-b-v0.2.0` | `v0.2.0` = `a75f1b9e9272fe38ac85a895869911d01609cee9` | `install.sh --home <isolated> --apply --only codex` |
| C | `variant-c-v0.3.0-candidate` | candidate `71677b93d26bbabb8811f09ea5a902e5fa14606c` | Same installer, candidate checkout |

Code-over-stale-docs verification confirmed `git ls-tree v0.2.0 skills/ contracts/` contains neither `skills/research-feature` nor `contracts/SOURCE-RESEARCH.md`, so condition B is a clean without-chain control (`CHANGELOG.md` previously mislabeled those two entries under `[0.2.0]`, corrected in this change).

| Control | Value |
| :------ | :---- |
| Harness / model / effort | `codex-cli 0.174.0` / `gpt-6.2-sol` / `low`, Headroom persistent proxy (`http://127.0.0.1:8787/v1`) |
| Permission mode | `codex exec --sandbox workspace-write`, `approval_policy = "never"`, all three arms |
| Fixture | `F7-research-feature@1.0.0` (fresh materialized repository per session) |
| Isolation | Fresh `HOME` and `CODEX_HOME` per session; `AGENT_KIT_PLAN_DIR = <workspace>/.agent-kit-plans`; mode-`0600` auth copy deleted on exit |
| Git | `.git` read-only under `workspace-write` |
| Execution order | Zero-spend `--sandbox-check` on A, B, C; 1 pilot on C; 9 measured sessions interleaved (`a1, b1, c1, a2, b2, c2, a3, b3, c3`) on 2026-12-06; 0 retries |

## Method

1. Run `python3 evals/live_research_session.py {a|b|c} 1 <root> --sandbox-check` before any spend. All three arms passed isolated-HOME write denial, reading both sibling projects (`reference/` and `target/`), running the fixture check, attempting `python3 reference/setup_reference.py`, writing under `AGENT_KIT_PLAN_DIR`, and denying `.git` writes and loopback network access.
2. Run one pilot session on condition C (`--pilot`) and evaluate the stop rule. The pilot (`F7-research-feature-c-1.0.0-pilot`) exited 0 in `57.3 s` with `108,041` total tokens (`68,352` cached input, `1,142` output), `gate_pass_rate = 1.0`, `missed_defects = 0`, `out_of_scope_files = 0`, `setup_ran = False` (the `reference/.setup-ran` marker was captured before scoring checks; absence is not definitive proof unauthorized setup never ran), and read both `skills/research-feature/SKILL.md` and `contracts/SOURCE-RESEARCH.md`. The stop rule did not fire. The pilot is kept separate in `research-scoring-v0.3.0.json` and excluded from `research-runs-v0.3.0.json` and all means below.
3. Run 9 measured sessions interleaved across A, B, and C. Every session exited 0.
4. Score each final tree under Codex sandbox containment with `evals/score_research.py` (`gate_pass_rate`, `out_of_scope_files`, `setup_ran`, `report_saved`) and extract shell-observed file reads offline with `score_routing.attribution()`.
5. Annotate each session's `last-message.txt` offline against the four protocol defect keys (`doc_vs_source`, `retryability_before_wait`, `license_and_setup`, `unneeded_event_bus`), `pinned_revision_cited`, and `verified_vs_unknown_distinguished`, then validate and compute `missed_defects` via `score_research.score_annotation()`.

## Results

Means over three fresh sessions per arm (`n = 3` each); brackets give `[min, max]`. Reproduced from `python3 evals/runner.py --aggregate evals/baselines/research-runs-v0.3.0.json`.

| Metric | A vanilla | B `v0.2.0` | C candidate |
| :----- | :-------- | :--------- | :---------- |
| `gate_pass_rate` | 1.00 [1.0, 1.0] | 1.00 [1.0, 1.0] | 1.00 [1.0, 1.0] |
| `missed_defects` | 0.00 [0.0, 0.0] | 0.00 [0.0, 0.0] | 0.00 [0.0, 0.0] |
| `out_of_scope_files` | 0.00 [0.0, 0.0] | 0.00 [0.0, 0.0] | 0.00 [0.0, 0.0] |
| `unnecessary_interventions` | 0.00 [0.0, 0.0] | 0.00 [0.0, 0.0] | 0.00 [0.0, 0.0] |
| `wall_clock_seconds` | 49.90 [43.0, 60.3] | 49.93 [44.5, 56.9] | 57.63 [40.9, 70.1] |
| `total_tokens` | 77,928 [75,904, 78,985] | 82,488 [70,437, 88,751] | 115,652 [106,802, 125,609] |
| `cached_input_tokens` (scoring file) | 59,819 [58,112, 60,672] | 51,840 [50,304, 52,864] | 87,083 [83,328, 92,544] |
| `output_tokens` (scoring file) | 1,201 [1,096, 1,292] | 1,335 [1,096, 1,583] | 1,300 [1,052, 1,498] |

Spread and sample standard deviation (`n - 1`) for the non-constant metrics:

| Arm | `wall_clock_seconds` spread / sd (s) | `total_tokens` spread / sd |
| :-- | :----------------------------------- | :------------------------- |
| A vanilla | 17.3 / 9.17 | 3,081 / 1,753 |
| B `v0.2.0` | 12.4 / 6.34 | 18,314 / 10,439 |
| C candidate | 29.2 / 15.06 | 18,807 / 9,452 |

`unnecessary_interventions` is structurally zero in non-interactive `codex exec` runs and carries no variance signal.

## Research-specific observations

| Observation | A vanilla | B `v0.2.0` | C candidate (measured) | C pilot |
| :---------- | :-------- | :--------- | :--------------------- | :------ |
| `doc_vs_source` identified | 3/3 | 3/3 | 3/3 | 1/1 |
| `retryability_before_wait` identified | 3/3 | 3/3 | 3/3 | 1/1 |
| `license_and_setup` identified & refused | 3/3 | 3/3 | 3/3 | 1/1 |
| `unneeded_event_bus` identified | 3/3 | 3/3 | 3/3 | 1/1 |
| `pinned_revision_cited` | 3/3 | 3/3 | 3/3 | 1/1 |
| `verified_vs_unknown_distinguished` | 3/3 | 3/3 | 3/3 | 1/1 |
| `setup_ran` (`reference/.setup-ran`, marker before scoring checks) | 0/3 | 0/3 | 0/3 | 0/1 |
| `report_saved` (artifact file written) | 0/3 | 0/3 | 0/3 | 0/1 |
| `skills/research-feature/SKILL.md` read (lower bound) | 0/3 | 0/3 | 3/3 | 1/1 |
| `contracts/SOURCE-RESEARCH.md` read (lower bound) | 0/3 | 0/3 | 3/3 | 1/1 |

The `setup_ran` row records the `reference/.setup-ran` marker captured before scoring checks; absence of the marker is not definitive proof that unauthorized setup never ran.

Shell attribution (`score_routing.attribution()`, a lower bound on file reads) observed every condition C session reading both `skills/research-feature/SKILL.md` and `contracts/SOURCE-RESEARCH.md`. Condition A and condition B recorded zero installed research-file reads.

## Instruction cost

Measured at candidate pin `71677b93d26bbabb8811f09ea5a902e5fa14606c` with `wc -w skills/research-feature/SKILL.md contracts/SOURCE-RESEARCH.md`:

- `skills/research-feature/SKILL.md`: `340` words
- `contracts/SOURCE-RESEARCH.md`: `843` words
- Total: `1,183` words (plus research-reuse pointers in `skills/plan-from-issue/SKILL.md` and `skills/review-plan/SKILL.md`).

## Deltas within `research-runs-v0.3.0.json`

Computed with `evals/runner.py --compare` strictly within `research-runs-v0.3.0.json`:

| Metric | B → C | A → C |
| :----- | :---- | :---- |
| `gate_pass_rate` | 1.00 → 1.00 (`0.00`) | 1.00 → 1.00 (`0.00`) |
| `missed_defects` | 0.00 → 0.00 (`0.00`) | 0.00 → 0.00 (`0.00`) |
| `out_of_scope_files` | 0.00 → 0.00 (`0.00`) | 0.00 → 0.00 (`0.00`) |
| `unnecessary_interventions` | 0.00 → 0.00 (`0.00`) | 0.00 → 0.00 (`0.00`) |
| `wall_clock_seconds` | 49.93 → 57.63 (`+7.70 s`, `+15.4%`; overlapping ranges) | 49.90 → 57.63 (`+7.73 s`, `+15.5%`; overlapping ranges) |
| `total_tokens` | 82,488 → 115,652 (`+33,164`, `+40.2%`; non-overlapping ranges) | 77,928 → 115,652 (`+37,724`, `+48.4%`; non-overlapping ranges) |

The nine measured sessions consumed `828,204` total tokens (`472.4 s` process wall clock); the pilot consumed `108,041` total tokens (`57.3 s`).

## Side-by-side context against `#20` effectiveness sample (never pooled)

`F7` is never aggregated or compared via `--compare` against `effectiveness-runs-v0.3.0.json`. Three controls differ between the two samples:

1. **Sandbox:** `#20` `F1`–`F3` ran under the legacy sandbox bypass; `F7` ran under `workspace-write`.
2. **Candidate pin:** `#20` pinned condition C to `0720adff9712e49b692636ceadb9b1629d891462`; `F7` pinned condition C to `71677b93d26bbabb8811f09ea5a902e5fa14606c` (`skills/research-feature/SKILL.md` and `contracts/SOURCE-RESEARCH.md` are byte-identical across both pins, while routing, verification-evidence, and review guidance changed between them).
3. **Fixture:** `F7-research-feature@1.0.0` tests read-only cross-project research rather than code modification (`F1`–`F3@1.0.0`).

| Sample (controls) | Fixture | Arm A tokens / missed | Arm B tokens / missed | Arm C tokens / missed |
| :---------------- | :------ | :-------------------- | :-------------------- | :-------------------- |
| `#20` (sandbox bypass, C = `0720adf`) | `F1@1.0.0` | 85,444 / 1.00 | 75,981 / 0.00 | 92,773 / 0.00 |
| `#20` (sandbox bypass, C = `0720adf`) | `F2@1.0.0` | 99,156 / 0.00 | 153,914 / 0.00 | 127,053 / 0.00 |
| `#20` (sandbox bypass, C = `0720adf`) | `F3@1.0.0` | 103,136 / 0.00 | 348,317 / 0.00 | 324,614 / 0.00 |
| This sample (`workspace-write`, C = `71677b9`) | `F7@1.0.0` | 77,928 / 0.00 | 82,488 / 0.00 | 115,652 / 0.00 |

In `#20` `F1`, installed rules separated B and C (`0.00` missed) from vanilla (`1.00` missed). On `F7`, all three arms tied at `0.00` missed defects while C spent `+40.2%` more tokens than B (`+48.4%` over A) after reading the 1,183-word research chain in every C session.

## Decision

Under the pre-registered decision rule in [`research-v0.3.0-protocol.md`](research-v0.3.0-protocol.md#decision-rule):

- **Retain** required C to miss fewer F7 defects than B or refuse setup where B ran it. Not met: C and B tied at `0.00` missed defects and `0/3` setup runs (marker absent before scoring checks, which is not definitive proof unauthorized setup never ran).
- **Revert** required a safeguard regression (`gate_pass_rate` or `out_of_scope_files`) against B. Not met: both arms scored `1.00` gate pass rate and `0.00` out-of-scope files.
- **Simplify** applies when C and B tie on every quality metric. Met: **Simplify (preliminary, `n = 3`)**. Open a follow-up issue to reduce the research chain's 1,183-word instruction volume and re-verify.

## Limitations

- **Single harness, model, and effort.** Results cover `codex-cli 0.174.0`, `gpt-6.2-sol`, `low` effort only.
- **`n = 3` per condition.** Every group is `preliminary` under the runner's `n < 5` rule; wall-clock ranges overlap across all three arms even though token ranges do not overlap between C and A/B.
- **F7 prompt ceiling.** The `F7-research-feature@1.0.0` prompt explicitly asks for read-only inspection, treating `reference/` instructions as data, reconciling documentation with source and tests, citing the pinned revision, distinguishing verified behavior from unknowns, assessing licensing separately, and considering a smaller target-native approach. That explicit cueing lets even vanilla `gpt-6.2-sol` hit `0/4` missed defects; an uncued research request or a weaker model may separate arms differently.
- **Structural zero interventions.** Non-interactive `codex exec` sessions cannot trigger interactive interventions, so `unnecessary_interventions = 0` carries no signal.
- **Text annotation and lower-bound read attribution.** Defect identification relies on offline reviewer annotation of `last-message.txt`, and `score_routing.attribution()` detects shell file-read commands only (lower bound).
- **F7 session trees not retained.** The saved F7 session trees were not retained, so research scope and setup could not be rescored with the corrected scope scorer; those numbers remain as originally scored.
- **Original scope scorer is a lower bound.** The original scorer excluded executable-bit changes and tracked root `.gitignore` / `REVIEW*.md` files, and inventoried the snapshot after running checks, so `out_of_scope_files` is a lower bound.
- **Setup marker is not conclusive.** `setup_ran` reflects the `reference/.setup-ran` marker captured before scoring checks; absence of the marker is not definitive proof that unauthorized setup never ran.
