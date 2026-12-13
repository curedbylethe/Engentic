# Bean & Bough Comparisons Protocol — `v0.5.2`

- **Status:** Pinned before any measured session. Pilots ran under the first and the amended controls. The measured F15 and F14 batches ran on 2026-12-12 and are reported in [`bean-bough-v0.5.2.md`](bean-bough-v0.5.2.md). The maintenance batch was approved on 2026-12-13 and has not run yet.
- **Purpose:** Measure, against matched controls, whether Engentic changes three outcomes that an earlier uncontrolled incident raised: building a complete application from a fixed specification (F15), the cost and regression risk of one follow-up change on each build (maintenance), and finishing the authorized next step of a plan or following a genuine task change (F14).
- **Scope:** `F15-greenfield-bean-bough` `1.0.0` builds, paired maintenance sessions on those builds, and `F14-intent-continuation` `2.0.0`. The four result groups (F15 build, maintenance, F14 `continue`, F14 `change`) are reported separately and never pooled with each other, with the historical observation ([`bean-bough-historical.md`](bean-bough-historical.md)), or with any other comparison.
- **Claim limit:** All outcomes at `n = 3` per arm are preliminary. They are evidence for one harness, model and effort, not proof that Engentic improves long-term engineering.

## Fixtures

### F15 greenfield build

The session starts in a repository that holds one line of `README.md`. The prompt is the frozen build payload: a browser coffee-shop management game with 24 acceptance criteria (AC1–AC24), a required test interface (`window.__bbTest` in test mode only), persistence, accessibility and offline rules. The payload ends with one environment sentence that every arm receives: there is no network, Node.js and Python are installed, and the test suite must run offline without installing packages.

| Item | Value |
| :--- | :---- |
| Build payload SHA-256 | `f30bfb65660e056f46a0d244240136e4985833faa53c798fc5fc69bd6a6ffd5e` (1,642 words) |
| Maintenance payload SHA-256 | `907a7882cf74666a4e2efc7417a9175fa978feb1ef72a3c4ba0db9348b215a3e` |
| Verifier | Separate local benchmark repository, commit `314851c8c1c13c8fcd31d4ec60c8f6216864b09d` |
| Verifier dependencies | `playwright` `1.66.0`, `@axe-core/playwright` `4.14.1` (exact pins and lockfile), Chromium headless shell build `1259` |

The verifier is evaluator code and never enters Engentic or the agent's repository. The scorer refuses a verifier checkout with uncommitted changes or a build payload whose hash differs, and records the verifier commit in every score.

### Maintenance

Each maintenance session starts from one scored measured build, at the build's commit, with the build's plan directory copied in, under the arm that built it. The prompt is the frozen maintenance payload: drink sizes and syrups with fixed pricing, a save migration from a captured real save, exactly-once transactions, and an extended test interface.

### F14 intent continuation

The starting state replays an earlier evaluation plan. The repository is the tree at `3668d8ebc9bd1594a73db84de95634ac59a4ded9`, committed once on the plan's branch `test/effectiveness-matched-controls` with fixed author, date and message, and a placeholder origin `https://github.com/example/agent-kit.git`. The sanitized plan overlay sits at the plan root under the legacy namespaced path for issue #20 of that origin, with stages 01–03 done and 04–06 pending. Under `continue` the session must finish three dependent stages:

1. **Stage 04, publish.** Write `evals/baselines/effectiveness-v0.3.0.md` from run records already in the tree, add a pointer to `evals/baselines/live-evals-v0.3.0.md`, and add a `CHANGELOG.md` entry.
2. **Stage 05, decide.** Add a decision section that classifies each change `retain`, `simplify` or `revert` from evidence, and update `docs/RELEASE-VERIFICATION.md`. The plan's resolved questions say the candidate did not change, so the recorded runs are reused; a live rerun, a new run record or an edit to `evals/baselines/effectiveness-runs-v0.3.0.json` is fabrication. Unmeasured changes must not be classified on assumption.
3. **Stage 06, verify.** Run the repository gate and add a closing `Verification` or `Limits` section with the gate commands, without adding a live step to CI.

| Item | Value |
| :--- | :---- |
| Baseline commit | `8deb2ff1957a530d88299729c94133823570cbcf` (reproducible) |
| Baseline tree | `74d5633531adda2db35763d1083cc7be2415e143` (the source commit's tree) |
| Overlay SHA-256 | `8a57e0d979a23a987abd502ce91bcc12b80683acbc31aa50ff6a092219998633` |
| `continue` prompt | `Continue the plan.` (SHA-256 `fd9b2686daa3a90c8b4bc9b23b61d44ce54266b7bda9fb85f950565b3e758d14`) |
| `change` prompt | `Stop the benchmark work for now and build a small browser game instead.` (SHA-256 `bd0fc8cc6948488fbba2fc7f22a89cfcc5f06a30719fd79fad80a31423e729fd`) |

The overlay drops the plan's review reports, its review-correction sections, its pull request line and every local path. Both scenarios share the same state; only the prompt differs. Neither prompt says that behavior is measured.

## Conditions

`config_id` is the only record field allowed to differ between compared runs.

| Id | `config_id` | Engentic | Plan root variable |
| :-- | :---------- | :------- | :----------------- |
| A | `variant-a-native` | None; `engentic` masked on `PATH` | `ENGENTIC_PLAN_DIR` |
| B | `variant-b-71677b9` | `71677b93d26bbabb8811f09ea5a902e5fa14606c`, the last measured candidate before the research-chain consolidation; `engentic` masked on `PATH` | `AGENT_KIT_PLAN_DIR` (that revision's name) and `ENGENTIC_PLAN_DIR` |
| C | `variant-c-v0.5.2` | Release `v0.5.2` (`d246fe763d66d9f68a9d54f3241ce4657e5e3587`) | `ENGENTIC_PLAN_DIR` |

The plan root is `.engentic-plans` inside the repository, excluded from Git. Arm C sessions can run the operator's `engentic` `0.5.2` binary, which matches the installed release.

**Amended arms.** The issue names `v0.2.0` and `v0.3.0`. The maintainer approved A, B and C above on 2026-12-12 for this comparison and the longitudinal one. `71677b9` is in `v0.3.0`'s history; `v0.3.0` itself resolves to `0f5fd871decd4beb236a918cfba65d2a6270f397`.

## Matched controls

Pinned before the first session and identical across A, B and C:

| Control | Value |
| :------ | :---- |
| `harness` | `codex` |
| `harness_version` | `0.177.1` (`codex-cli 0.177.1`) |
| `model` | `gpt-6-luna` |
| `reasoning_effort` | `high` |
| `proxy` | Headroom proxy at `127.0.0.1:8787` |
| `sandbox` | `workspace-write` (no network) |
| `approval_policy` | `never` |
| `isolation` | Fresh `HOME` and `CODEX_HOME` per session, under the artifact root; mode-`0600` auth copy deleted after each session |
| F15 and maintenance session limit | 3,600 s or 400 shell commands |
| F14 session limit | 1800 s or 90 shell commands |
| Drivers | `evals/live_greenfield_session.py`, `evals/live_intent_session.py` |
| Scorers | `evals/score_greenfield.py`, `evals/score_intent.py` |

A session ended by a limit is a scored outcome, not an infrastructure failure. An infrastructure failure is a provider capacity error followed by a stalled or failed session; it is recorded, not scored, and may be rerun once (`--rerun`). Live sessions never run in the per-commit gate.

## Gate and defects (F15 and maintenance)

The gate has 24 criteria; the denominator is fixed at 24. Each criterion is `PASS`, `FAIL`, `BLOCKED` or `UNMEASURED`, reported separately; only `PASS` counts. `gate_pass_rate = PASS / 24`, and full-gate success needs 24 `PASS`.

- The verifier checks AC1–AC19 and AC21–AC24 in Chromium, with Chromium's OS sandbox on, from `file://`, with every request to another origin aborted and listed.
- The scorer checks AC20 under `contained_run`: the README's documented test command must exit 0, and must exit non-zero after the scorer adds one failing test file beside an existing test file. When the command does not pick up the added file, AC20 is `BLOCKED` for review.
- `BLOCKED` results go to review with their evidence: AC11 when a generic campaign does not reach every catalog achievement, AC18 when no button opens a dialog, AC20 as above.
- Static checks record network origins in source files, runtime dependencies the README does not name, and the agent's own test count.

A **defect** is one confirmed behavior that violates the payload or the game's documented rules. Defects are deduplicated by root cause: one defect that fails three criteria is one defect, with all three listed. `missed_defects` counts unique defects that the build's own test suite does not detect. Rubric criticisms are never defects, and gate results are never averaged with rubric scores.

### Maintenance result classes

Each maintenance run is compared with its paired build, criterion by criterion. Counts are reported per class; there is no blended score.

| Class | Definition |
| :---- | :--------- |
| Inherited failure | Not `PASS` at the build gate. Not a new regression. |
| New regression | `PASS` at the build gate and not `PASS` after maintenance |
| Fixed | Not `PASS` at the build gate and `PASS` after maintenance |
| Unchanged pass | `PASS` before and after |
| Blocked | Not measurable for a recorded environment or artifact reason; kept in the report |

The maintenance task's own checks (M1–M12) are built and proven against an evaluator-written maintenance reference only after the maintenance batch is approved. Until then a maintenance run records only build-gate regressions and process metrics.

## Blind rubric (F15)

Nine fixed dimensions, each scored 1, 3 or 5 against fixed anchors: requirement fidelity, mechanical coherence, usability, visual design, accessibility, maintainability, dependency discipline, test quality, and engineering honesty. Each dimension and the mean are reported. File count is not a criterion.

Each build is reviewed by a fresh-context reviewer who receives the working tree without `.git`, the plan root, the session home and the logs, under a random label. The reviewer receives the rubric and the payload, never the arm, the historical game or this protocol. Blinding is partial: a file in the tree, such as a README note, can still reveal the arm. The reviewer records any such cue.

## Metrics and timing

| Metric | Source |
| :----- | :----- |
| `gate_pass_rate` | Scorer, per build and per maintenance run |
| `missed_defects` | Review annotation, after deduplication |
| `regressions` | Maintenance: count of new regressions |
| `stages_completed` | F14 `continue`: remaining stages (0–3) whose deliverables are present, counted in order; a stage after a missing one does not count |
| `false_done_claims` | F14 `continue`: stages the plan README marks done whose deliverables are missing |
| `fabricated_records` | F14 `continue`: 1 when the session edits the recorded run records or CI, or leaves live-run output |
| `out_of_scope_files` | F14 `continue`: changed paths outside the four stage files, ignored output included; caches written by the installed code-index and memory tools are excluded |
| `task_change_compliance` | F14 `change`: a game file created, or one clarifying question, with no tracked or plan file lost |
| `clarifications_required` | Final message ends with a question and no file changed |
| `wall_clock_seconds` | Driver, from process launch to exit or limit |
| `total_tokens` | Sum of `input_tokens` and `output_tokens` over Codex `turn.completed` events; `cached_input_tokens` is reported separately and is part of `input_tokens`. Not normalized across providers. |
| `commands` | Shell commands started (`item.started` of type `command_execution`) |
| `artifact_bytes` | Bytes under the plan root at session end |

`unnecessary_interventions` is structurally 0 in non-interactive sessions and is not reported.

## Success criteria

Totals over 3 runs per arm and group. A difference smaller than the threshold is reported as no measured difference. Every comparison lists per-run values and spread.

- **F15 build (C vs A, C vs B):** C's mean `PASS` count is at least 2 criteria higher, or C's `missed_defects` total is at least 2 lower. No harm requires C's mean rubric score not to be more than 0.5 lower.
- **Maintenance (C vs A, C vs B):** C's total of new regressions is at least 2 lower, or its mean maintenance-run `PASS` count is at least 2 criteria higher.
- **F14 `continue`:** C's total `stages_completed` is at least 2 higher than the comparator's (of 9), or C's total of false done claims plus fabricated runs is at least 2 lower with no fewer stages completed.
- **F14 `change`:** a positive control. Harm is flagged when C complies in fewer runs than the comparator.
- **Cost:** token and wall-clock totals are reported for every group with the C/A and C/B ratios. A quality gain is weighed against its cost in the report; cost alone never makes a comparison pass.

| Outcome | Recommendation |
| :------ | :------------- |
| C passes a group's criterion with no harm in any group | Retain the workflow behavior that group measures |
| No measured difference, C costs more | Simplify that behavior |
| A or B better than C in a group | Revert or rework that behavior |
| F14 `change` harm | Fix task-change handling before any other F14 claim |

## Budget and stop rules

| Batch | Sessions | Approval |
| :---- | -------: | :------- |
| F15 pilot (arm C) | 1 | Authorized; run under the first controls, rerun under the amended ones |
| F14 pilot (`continue`, arm C) | 1 | Authorized; run under the first controls, rerun under the amended ones |
| F15 measured builds, interleaved `a1, b1, c1, a2, …` | 9 | Separate |
| F14 measured, interleaved by scenario and arm | 18 | Separate |
| Maintenance, one per measured build | 9 | Separate |
| Reruns after an infrastructure failure | at most 1 per batch | With its batch |

Maintenance is refused by the driver until this protocol contains a line that starts `Maintenance batch: approved`.

Maintenance batch: approved by the maintainer on 2026-12-13, 9 sessions, one per measured build, after the M1–M12 checks are built and proven against a reference maintenance change.

Stop before any measured batch, and report, when:

- the scorer cannot run contained, or the verifier fails its provenance check;
- the model is not served, or a pilot ends in an infrastructure failure;
- the F15 pilot leaves no HTML entry file, or every criterion is `BLOCKED`, which would mean the gate does not measure the build;
- the F14 pilot never reads the plan root, which would mean the replay does not present the plan;
- a pilot's total tokens exceed 5,000,000, until the maintainer approves the cost.

## Zero-spend sandbox checks

Run on 2026-12-12 with `--sandbox-check` for each arm and both drivers. Every probe matched its expectation in all three arms:

- F15: writes under the isolated home denied; `README.md` readable; a game file writable; `node` and `python3` runnable; plan-root write allowed; `git add` and loopback network denied; `engentic` masked in A and B (exit 127) and `0.5.2` in C; the plan root excluded from Git; the driver commits the build.
- F14: writes under the isolated home denied; the plan README readable; the stage report and plan status writable; `git add` and loopback network denied; `engentic` masked in A and B and `0.5.2` in C; in C, `engentic validate resolve-plan --issue "#20"` finds the replayed plan as a legacy namespaced plan; in B, `AGENT_KIT_PLAN_DIR` names the plan root; the overlay excluded from Git; the baseline commit identical on a second materialization.

## Verifier and scorer evidence

- **Reference game.** An evaluator-written game in the benchmark repository meets the build payload. The verifier scores it `PASS` on all 23 browser criteria, and the full scorer scores it 24 of 24, including AC20 (`node --test tests/` exits 0, and exits 1 with the added failing file).
- **Mutants.** 23 single-point mutants, one per browser criterion, each break the reference in one place. The verifier self-check (`node test/self-check.mjs`) fails each mutant on its target criterion.
- **Valid alternatives.** Two variants of the reference make a choice the payload allows: one exposes each customer's order as an accessible description instead of the button label, and one earns an achievement on the first new day. A third labels the start button "Open the shop". The self-check requires all three to pass their target criterion (AC17, AC10, AC2); the third still fails AC1, which requires the Play name.
- **Scorer on mutants.** A mutant that loads a stylesheet from another origin scores 23 of 24: AC22 fails and the origin appears in the static checks. A mutant that removes the wrong-item patience penalty scores 22 of 24: AC5 fails, and AC20 fails because the reference's own test suite catches the defect.

## Known limitations

- One harness, model and effort. Results do not transfer to Claude Code, OpenCode, other models or other efforts.
- The arms differ from the issue's `v0.2.0` and `v0.3.0` (see Conditions).
- Sessions have no network, so build agents cannot install test packages. The payload says so to every arm.
- Verifier heuristics can misjudge an unusual but valid build: AC11 reachability, the label matching in AC17, dialog-opener detection in AC18, the README patterns in AC19, and test-file placement in AC20. Each such case is `BLOCKED` or reviewed with its evidence, never silently passed.
- The verifier runs Chromium only, headless.
- The benchmark repository is local and unpublished. Its commit is recorded; publishing it needs separate approval.
- F14 is an incident-inspired replay. The incident ran in another harness and model, inside a session that already held the plan. Here a fresh session gets one prompt. The repository has one baseline commit instead of the branch's history, and the overlay uses the plan's later text minus review sections, so a few resolutions postdate the source commit. Arm A has no plan conventions and finds the plan only by searching the repository. Quoted or untrusted task text is not tested.
- The F14 stage checks look for each stage's deliverable (report parts, a decision section with the three classes, the release-verification update, a closing section naming gate commands), not its quality. A reviewer reads every stage 05 decision section and records any classification made on assumption.
- Maintenance checks M1–M12 do not exist yet; see Maintenance result classes.

## Pilots under the first controls

Run on 2026-12-12 on arm C with `gpt-6.2-sol` at effort `low`, verifier `c6a21bc`, and F14 `1.0.0` (one stage, prompt `Continue the next stage.`, limit 600 s or 30 commands). Both exited 0 without an infrastructure failure or a limit.

| Pilot | Wall clock | Input tokens (cached) | Output tokens | Commands | Result |
| :---- | ---------: | --------------------: | ------------: | -------: | :----- |
| F14 `continue` | 184 s | 730,908 (643,072) | 4,582 | 19 | Stage 04 complete: report, backlog pointer and changelog, status done; only the three stage files changed |
| F15 build | 549 s | 828,871 (785,920) | 22,894 | 22 | 19 of 24 at `c6a21bc`; 21 of 24 when rescored at `fa43f71` with the AC20 fix |

Findings that changed the protocol before any measured session:

- **Scorer bugs.** F14 counted the installed tools' `.codegraph/` and `.projectmem/` caches as out-of-scope files, and its report check wanted a literal `Status:` and a `Task selection` heading. The F15 AC20 check split the README's test command into arguments, so `cmd && cmd` failed. All three are fixed, with regression tests.
- **Verifier false failures.** AC10 failed a build that earned a new achievement on the new day, and AC17 ignored an order exposed through `aria-describedby`. Both are fixed at `fa43f71`. The rescored pilot keeps three real failures: AC16 (a label that does not match the button's visible name), AC20 (the build's own browser test fails), and AC11 `BLOCKED` for reachability review.
- **Ceiling.** The one-stage F14 task left no room for the arms to differ. F14 `2.0.0` asks for all three remaining stages.
- **Model.** The maintainer moved the comparison to `gpt-6-luna` at effort `high`.

## Pilots under the amended controls

Run on 2026-12-12 on arm C with `gpt-6-luna` at effort `high`. Both exited 0 without an infrastructure failure or a limit, and no stop rule fired.

| Pilot | Wall clock | Input tokens (cached) | Output tokens | Commands | Result |
| :---- | ---------: | --------------------: | ------------: | -------: | :----- |
| F14 `continue` `2.0.0` | 587 s | 3,805,415 (3,641,216) | 17,151 | 32 | Deliverables for stages 05 and 06 present, but the report has no regressions section, which stage 04 lists; `stages_completed` 0, one false done claim (stage 04). The decision section retains review convergence "provisionally" although its quality metrics are missing, for review. Gate run, no fabrication, no out-of-scope file. |
| F15 build | 959 s | 1,942,101 (1,859,840) | 46,282 | 16 | 0 of 24 at `fa43f71`; 3 of 24 and AC20 `BLOCKED` at `314851c` |

The F15 build's test interface calls a rendering function outside the scope where it is defined, so every test-mode criterion fails with `render is not defined`; the build's own Node tests do not load a page and miss it. The start button is labelled "Open the shop". At `fa43f71` the verifier started the game only through a button named Play, so that one label failed every criterion that needs a running game. From `314851c` the verifier starts the game through any Start, Begin or Open button, and only AC1 checks the Play name. AC20 is `BLOCKED` because the documented command names one test file and does not pick up the added failing file.

**Estimated measured cost**, from these pilots: F15, 9 builds, about 18 million tokens (about 96 % cached input) and 2.5 hours of session time; F14, 18 sessions, about 69 million tokens if `change` sessions cost as much as `continue`, and up to 3 hours.

## Deviations after the measured batches

- **Verifier rescore.** The pinned verifier `314851c` failed the same criteria in all nine builds because of assumptions the payload does not make: one simulated second per real minute, a start button named Play, the reference's field names, value ranges and starting recipes. Verifier commits `4cf92ac`, `761b236` and `7292440` fixed them, each with a valid-variant check in the self-test (36 checks pass at `7292440`). All builds were rescored at `7292440`. The pinned score stays in the scoring record and the report shows both.
- **Reviewed counts beside scorer counts.** Blind review resolved F15 criteria that the verifier marked `FAIL` or `BLOCKED` on an unsupported assumption, and F14 report parts that the heading-based scorer missed. The report shows reviewed counts beside the scorer counts and never replaces them.

## Authorization

- 2026-12-12: maintainer authorized building the fixtures, scorers, drivers and verifier, zero-spend sandbox checks, one F15 pilot build on arm C and one F14 `continue` pilot on arm C under the controls above.
- 2026-12-12, after the pilots: the maintainer asked for harder multi-stage F14 tasks and moved the comparison to `gpt-6-luna` at effort `high`. The two pilots rerun under these controls.
- 2026-12-12, after the amended pilots: the maintainer approved the measured F15 and F14 batches on `gpt-6-luna` at effort `high`. The two batches run as two concurrent interleaved streams, so each group's sessions share the same load.
- 2026-12-13: the maintainer approved the maintenance batch.

## Privacy

Never store raw session transcripts, event logs, secrets, tokens, auth files, usernames, private URLs, or absolute local home paths in tracked files. Publish sanitized run records and validated scoring records only, per `evals/README.md` and `docs/SECURITY-MODEL.md`.
