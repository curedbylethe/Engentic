# v0.2.0 release verification

The deterministic gate passed on revision `c231af9755b0ab74cada536f6426b25ff3004903`
using macOS 27.0.1 (Darwin arm64) and Python 3.15.2. The install comparison
and live Codex run used earlier candidate revisions documented in their
respective records. The table below describes the run at that revision.
PR #17 also records later gate runs at `2316242` and `5ed7b2f`. Check the
PR's verification comments and CI checks for the exact revision under review.
[Plan review at `2316242`](https://github.com/curedbylethe/agent-kit/pull/17#pullrequestreview-6197785908) ·
[Gate at `5ed7b2f`](https://github.com/curedbylethe/agent-kit/pull/17#issuecomment-7426307210) ·
[PR checks](https://github.com/curedbylethe/agent-kit/pull/17/checks)

## Deterministic gate

This table is the `v0.2.0` record, kept as measured: it reports six fixtures and 195 tests because that was the tree at `c231af9`. Eight fixtures exist now; the current gate is under [Current verification](#current-verification).

The installer commands used the same fresh `TMP_HOME=$(mktemp -d)` in order.
See the [contribution guide](../CONTRIBUTING.md#verification-gate) for the full gate.

| Command | Exit | Decisive result | Coverage | Blind spot |
| :--- | ---: | :--- | :--- | :--- |
| `python3 -m unittest discover -s tests -v` | 0 | `Ran 195 tests`, `OK` | Workflow, installer, launcher, initializer, and adapter behavior covered by the unit suite | The suite leaves concurrent installer target changes untested. |
| `python3 scripts/validate-workflow.py check-skills skills/` | 0 | `check-skills: PASS` | Skill metadata and directory structure | A harness can still fail to discover or invoke a skill at runtime. |
| `python3 evals/runner.py --all --verify-fixtures` | 0 | `Verified 6 fixture(s) (manifests + executed checks): PASS` | Fixture manifests and deterministic checks in materialized projects | A live agent can still choose the wrong edit or verification command. |
| `./install.sh --dry-run --home "$TMP_HOME"` | 0 | JSON `"mode": "dry-run"` | Plan generation for an empty home | An existing user skill or rules file can create a collision absent from this run. |
| `./install.sh --apply --home "$TMP_HOME"` | 0 | JSON `"applied_files": 3` | Creation of managed rules, skill links, and shared assets | The run leaves the opt-in migration and user-bin paths unexercised. |
| `./install.sh --doctor --home "$TMP_HOME"` | 0 | JSON `"status": "ok"` | Managed rule blocks, skill links, and shared asset resolution | Doctor does not start harness sessions or check whether a harness can invoke a linked skill. |
| `./install.sh --uninstall --home "$TMP_HOME"` | 0 | JSON `"removed_files": 3` | Removal of managed state created in the fresh home | This smoke test has no pre-existing user configuration. Preservation is covered separately below. |

The full unit suite requires Git and Node.js. The repository-map tests invoke
Node.js and fail if it is missing. The gate runs `check-skills`. The validator
CLI commands `check-plan`, `lint-upstream`, `resolve-plan`, and
`validate-artifact` are outside the gate's explicit command list.

## Failure paths and preservation

- Installer tests assert migration option conflicts, missing or malformed
  ownership metadata, missing or symlinked rule files, malformed or missing
  managed blocks, broken managed links, incomplete skill directories, and
  unresolved shared assets. They check that duplicate skills and broken
  foreign links produce warnings. They verify uninstall preflight and rollback
  refusals for corrupt backups and changed or missing managed targets.
  [Installer tests](../tests/test_installer.py)
- Launcher tests cover a missing CLI script, an unreadable `VERSION`, and a
  stale launcher link after the checkout moves. Relinking restores access.
  [CLI tests](../tests/test_cli.py)
- Initializer tests cover invalid UTF-8 proposals, evidence that exceeds the
  size cap at apply time, and a proposal reused after the checkout moves with
  the same evidence and remote. Each refusal leaves the overlay absent.
  [Initializer tests](../tests/test_init_project.py)
- The isolated Codex install, upgrade, doctor, uninstall, and rollback test
  checks user rule paragraphs, an unrelated configuration file, a user skill,
  and a broken foreign symlink. It checks bytes or link text and modes at each
  step. The upgrade uses a simulated v0.1.0-style rules block with current
  ownership metadata. [Preservation tests](../tests/test_preservation.py)
- The in-place upgrade regression exercises two revisions in one checkout.
  It verifies that linked contents change at checkout time, and that restoring
  the old installation after apply requires both installer rollback and a switch
  to the original revision. [Installer tests](../tests/test_installer.py)
- An independent implementation review reproduced incorrect preview hashes
  for CRLF rules files and lost blank lines on uninstall. The fix hashes
  original bytes, preserves existing line endings on apply, and preserves
  user text and blank lines on both sides of a middle block on uninstall.
  Tests cover installer and sync previews, apply and idempotence, middle and
  trailing block removal, and exact-byte rollback.
  [CRLF regression tests](../tests/test_preservation.py)

The preservation checks exercise LF and CRLF fixtures. For a block at end of
file, uninstall reduces the trailing separator after user text to one final
line break. Rollback restores the backed-up bytes, including extra trailing
blank lines. For a whitespace-only remainder, uninstall deletes an
agent-kit-created file and preserves a pre-existing file's whitespace. The
gate leaves concurrent migration target swaps, symlink
insertion, and rule changes between planning and writes outside deterministic
coverage. The preservation test checks an unrelated Codex configuration file.
Specific MCP and plugin settings remain unverified. The launcher test exercises
the CLI's `VERSION` read error. Some evaluator and validator CLI error exits
remain unexercised.

## Onboarding comparison

The install-only comparison is **preliminary and inconclusive**. There are
three baseline and six candidate observations per harness. All candidate runs reported zero
manual configuration actions, clarification requests, and setup failures.
The comparison runner matched three groups and 12 metrics with
`"complete": true`. The baseline does not include the fixture tree control.

| Harness | v0.1.0 mean apply | v0.2.0 mean apply | Difference |
| :--- | ---: | ---: | ---: |
| Claude Code | 0.0952 s | 0.1135 s | +0.0183 s |
| Codex | 0.0828 s | 0.1180 s | +0.0352 s |
| OpenCode | 0.0791 s | 0.1245 s | +0.0454 s |

Host load can affect timing. The timed step ends after fresh-home apply and
excludes launcher linking, initialization, and task completion. The comparison
includes the saved apply observations from both candidate batches.
[Comparison method and individual observations](../evals/baselines/onboarding-v0.2.0.md)

## Live onboarding

One isolated Codex CLI 0.173.0 session used `gpt-6.2-sol` with low reasoning
effort at `91558611712e714c4abc85de1cf7a709e863f737`. Doctor returned
`"status": "ok"` and the installed launcher reported `0.2.0`. Codex found
`project-init`, waited for approval, and applied the exact approved overlay.
It fixed the F1 expiry boundary and ran
`python3 -m unittest discover -s tests`. The gate exited 0 and printed
`Ran 2 tests in 0.000s` and `OK`. The regression test failed all three
equality cases on the original fixture.

The preliminary run measured 0.143177 s for install and 148.810572 s to the
first verified task, including the overlay approval wait. Browser login
required one manual step. Login check and token import accounted for two
failed setup steps. No clarifications were required. Authentication and
fixture materialization preceded timing.

The repeat live invocation finished, but its controller could not verify the
existing-overlay stop path. A separate local initializer call returned
`"status": "no-overlay-needed"` with `"has_overlay": true`. The live
materializer included two ignored bytecode files. The five tracked fixture
entries matched the deterministic comparison tree. The materializer now
excludes generated Python cache artifacts. A regression test compares clean
and contaminated fixture trees. [Evaluator tests](../tests/test_evals.py)

| Harness | v0.2.0 live status |
| :--- | :--- |
| Codex | One isolated onboarding and first-task run. |
| Claude Code | Outside this release's Codex smoke test. |
| OpenCode | Outside this release's Codex smoke test. |
| cmux | Mocked CLI and worktree coverage. Live dispatch unexercised. |
| Antigravity | Implementation planned. |

One run on one model and OS leaves repeatability unverified. The fixture
exercises a local Python task, with the gate supplied from the fixture
manifest. A separate deterministic integration test uses a supported manifest,
finds the repository's verification documentation through initializer discovery,
and uses its gate to prepare, apply, and check an overlay. This exercises the
documented workflow with a scripted driver. Independent discovery by a live
agent, live forge workflows, and conflicting instructions remain unverified.
[Initializer tests](../tests/test_init_project.py)
[Live smoke commands, results, and limitations](../evals/baselines/onboarding-live-v0.2.0.md)

The protocol's matched native-agent versus v0.2.0 live comparison is outstanding.
The v0.1.0 first-task measurement requested in issue #1 is also outstanding.
The proposed deferral of both items to v0.3.0 requires maintainer approval.
[Onboarding protocol](../evals/baselines/onboarding-v0.2.0-protocol.md) ·
[Issue #1](https://github.com/curedbylethe/agent-kit/issues/1)

## Matched-control effectiveness comparison

Thirty-six live Codex CLI 0.174.0 sessions used `gpt-6.2-sol` at low reasoning
effort: a native agent, the pinned `v0.2.0` install, and the `v0.3.0`
candidate, three repeats on each of four fixtures. All three
conditions passed every scored fixture check. Gate, defect, and scope metrics were identical
between `v0.2.0` and the candidate; F1 blind-spot naming differed. The candidate cost 22% more tokens on F1
and 7% fewer on F3, where the installed workflow still spends 3.15 times the
native token budget for equal correctness. F4 `1.0.0` could not be scored because its
materialized repository had no review branch; all nine sessions escalated
without changing code. F4 `1.1.0` adds the branch: nine later sessions
completed a local review and remediation pass (review rounds not scored) and scored identically across conditions, with the
installed review skills rarely read. With three repeats per group, the comparison is
preliminary and does not verify the effectiveness claim.

Decision: keep the plan-root default, simplify the feature research chain as follow-up work (see the separate F7 comparison below),
and simplify the inherited instruction volume as separate work. No quality
regression was found; review convergence has only a preliminary, non-separating F4 `1.1.0` sample.
[Report and run records](../evals/baselines/effectiveness-v0.3.0.md)

The routing change is measured separately, before and after, under `workspace-write`:
[routing report](../evals/baselines/routing-v0.3.0.md). No safeguard regressed,
token cost did not fall consistently, and instruction volume grew, so the
simplification above remains open. The F10 sessions show escalation at the
initial size gate only; mid-task escalation is not live-verified.

A fresh [F3 instruction-volume comparison](../evals/baselines/instruction-volume-v0.3.0.md) used `workspace-write` for all four arms with three repeats each. The slim edit set used 7.9% fewer mean tokens, 1.5% more median tokens, and 28.9% more median process time than its unchanged parent. One slim run omitted both Wave 1 modules and the handoff. The branch restored the tested cuts. The sample is preliminary and does not establish an effectiveness gain.

The follow-up F3 2.0.0 comparison supplied a valid plan and functional Wave 1 checks. All six sessions passed the task and handoff review. The narrowed candidate missed the original token criterion. Median tokens rose 37.4% and median process time rose 9.6% versus main. At the stated Standard Codex rates, post-hoc estimated total and mean credits fell 14.1% and median credits rose 8.2%. The maintainer retained the 529-to-490-word startup simplification without an observed quality regression in this sample. See [F3 2.0.0 results](../evals/baselines/instruction-volume-v0.3.0.md#f3-200-results).

The verification-evidence change is measured separately, before and after, under
`workspace-write` on `F1` and `F8`: [verification report](../evals/baselines/verification-v0.3.0.md).
No safeguard regressed, routine-command boilerplate dropped from 6/6 to 0/6,
`F8` explicit `Skipped` labeling rose from 1/3 to 3/3 (plus pilot), and `F1`
low-risk cost and wall clock were lower, within run-to-run spread, with equal check counts and no artifacts; the
guidance refinements are retained as preliminary (`n = 3`).

The feature research chain is measured separately under `workspace-write` on
`F7-research-feature@1.0.0` across vanilla, pinned `v0.2.0` (which lacks the research chain),
and candidate `71677b9`: [research report](../evals/baselines/research-v0.3.0.md).
All three arms tied at `1.00` gate pass rate, `0.00` missed defects, `0.00` out-of-scope files,
and `0/3` setup runs, while the candidate read both research-chain files in `3/3` sessions
(`1,183` words) and spent `+40.2%` more tokens than `v0.2.0` (`+48.4%` over vanilla, non-overlapping ranges);
under the pre-registered rule the decision is **simplify** as preliminary (`n = 3`, follow-up issue).

A separate rationale-reuse comparison evaluates whether giving fresh agents a sanitized
[decision record](../evals/baselines/research-chain-decision.md) changes follow-up decisions
and avoids repeating tried work without inducing blind adherence when new evidence meets a
recorded reopen condition: [reuse report](../evals/baselines/reuse-v0.3.0.md). In `hold`
(`n = 3` per arm, preliminary), `with` agreed with the informed historical decision in `3/3` runs
versus `0/3` for `without` (`decision_correct`; an agent lacking the underlying findings may
reasonably recommend `remeasure`), cut annotated repeated tried work from `1.33` items/run to `0/3`,
and ran `20.3%` faster (non-overlapping ranges; all `with` runs still ran a read-only `git` check on
`a75f1b9e`). The record bundles results, decisions, and rationale, so this does not isolate rationale
from access to the findings. In `reopen`, `with` had `0/3` (+ `0/1` pilot) blind adherence and
reconsidered to `remeasure` in `3/3` runs in response to apparently credible seeded synthetic
evidence; the measured fixture is `1.0.0` (preserved at revision `15751f1`), and corrected `1.1.0`
adds a provenance header but was never measured. This separate test does not alter the F7 decision.

## Current verification

The gate passed on the final review-remediation revision (macOS 27.0.1, Python 3.15.2) with the Codex CLI 0.174.0 sandbox available. The `v0.2.0` table above is unchanged.

| Command | Exit | Decisive result | Coverage | Blind spot |
| :--- | ---: | :--- | :--- | :--- |
| `python3 -m unittest discover -s tests -v` | 0 | `Ran 343 tests`, `OK`, 0 skipped | Includes F7 research scorer/driver/baseline tests, decision-record structure and privacy checks, reuse history-bounds/isolation/scorer/baseline tests, verification-claim controls, routing driver/scorer, plan-artifact markers, scorer containment, symlink handling, fail-closed scoring, fixture-assertion gate, annotation validation, auth-file handling, and sandbox-check expectations without model calls | The real-sandbox tests are skipped where the `codex` CLI is absent or a loopback socket cannot be bound, so such an environment exercises only the fail-closed paths |
| `python3 scripts/validate-workflow.py check-skills skills/` | 0 | `check-skills: PASS` | Skill metadata and structure | A harness can still fail to invoke a skill at runtime |
| `python3 evals/runner.py --all --verify-fixtures` | 0 | `Verified 11 fixture(s) (manifests + executed checks): PASS` | Eleven fixture manifests and checks, including `F4@2.0.1`, `F7@1.0.0`, `F8@1.1.0`, `F9@1.0.0`, `F10@1.1.0`, and `F11@1.0.0` | Fixture checks verify fixture mechanics, not live agent behavior |
| `python3 evals/runner.py --aggregate evals/baselines/effectiveness-runs-v0.3.0.json` | 0 | 45 records aggregate; F4 `1.0.0` and `1.1.0` stay separate groups | Run-record validation and control grouping | Aggregation does not check that a record's metrics were observed |
| `python3 evals/runner.py --aggregate evals/baselines/routing-runs-v0.3.0.json` | 0 | 24 records in 8 groups, each n = 3 and preliminary | Routing run records; arms never pooled | Route and escalation annotations live in the scoring file and are not aggregated |
| `python3 evals/runner.py --aggregate evals/baselines/verification-runs-v0.3.0.json` | 0 | 12 records in 4 groups, each n = 3 and preliminary | Verification run records; arms never pooled | Claim-state annotations and cached-input tokens live in the scoring file |
| `python3 evals/runner.py --aggregate evals/baselines/research-runs-v0.3.0.json` | 0 | 9 records in 3 groups, each n = 3 and preliminary | Research-chain F7 run records; arms never pooled and never pooled with F1–F4 | Defect annotations, cached-input tokens, and lower-bound skill reads live in the scoring file |
| `python3 evals/runner.py --aggregate evals/baselines/reuse-runs-v0.3.0.json` | 0 | 12 records in 4 groups, each n = 3 and preliminary | Separate rationale-reuse run records (`reuse-hold`, `reuse-reopen`); never pooled across cases or with F7 | Decision, reconsideration, blind-adherence, and annotated/attempted repeat splits live in the scoring file |
| `./install.sh` `--dry-run`, `--apply`, `--doctor`, `--uninstall` with an isolated `HOME` | 0 each | doctor `"status": "ok"` | Installer lifecycle in an empty home | No pre-existing user configuration |

Re-scoring the nine saved F4 `1.1.0` session trees under the contained scorer, after it began requiring an integer result and running the original fixture tests, reproduced every recorded gate, missed-defect and scope value. Re-scoring the 25 saved routing session trees reproduced every recorded gate, missed-defect and scope value.

## Acceptance criteria

| Criterion | Evidence or status |
| :--- | :--- |
| Pass existing workflow validators, unit tests and deterministic eval fixtures. | The table records the gate at `c231af9`. Later runs are recorded against their revisions on PR #17. |
| Verify installer, launcher and initializer failure paths and preservation of user-owned configuration. | The failure-path and preservation section links the executable checks. |
| Complete at least one live end-to-end harness onboarding and first-task smoke test; document status of other supported harnesses. | The live onboarding section records the Codex gate result and all five harness statuses. |
| Compare candidate onboarding and representative task outcomes with the baseline. | **Partly met.** Preliminary install comparison and one F1 smoke outcome recorded. The native-agent comparison and the requested v0.1.0 first-task measurement are outstanding. |
| Record verification commands, decisive results and blind spots. | The deterministic gate, preservation, and onboarding sections link commands, results, and limits. |
| Complete independent review and remediation. | The formal plan review and remediation responses are recorded on PR #17. Check the reviewed revisions linked above. |
| Prepare release notes and obtain explicit maintainer approval before merge and tag. | [Release notes](../CHANGELOG.md) are included. Maintainer approval is pending. |
