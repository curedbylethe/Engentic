# Release verification

This document leads with version-pinned verification for the latest tagged release (`v1.0.1`) separated by evidence type. Earlier releases and evaluations appear under [Historical verification and evaluations](#historical-verification-and-evaluations).

## Current verification

Latest tagged release: [`v1.0.1`](https://github.com/curedbylethe/Engentic/releases/tag/v1.0.1) (commit `49f410338ce3167094bf36580432f1a2ffa1e8aa`).

- Passing `main` CI run: [`52148805702`](https://github.com/curedbylethe/Engentic/actions/runs/52148805702) (`changes`, `verify (ubuntu-latest)`, `verify (macos-latest)`, `windows`).
- Passing tag-triggered Release run: [`52148858407`](https://github.com/curedbylethe/Engentic/actions/runs/52148858407) (`build`, `publish / publish`, `publish / finalize`, `verify-linux`, `verify-macos`, `verify-windows`, `homebrew / update-tap`).
- Previous `v1.0.0` Release run (`9e9e37ac764a46e68e9474cf5af902afdaf5178d`): [`51846442582`](https://github.com/curedbylethe/Engentic/actions/runs/51846442582).

### Verification by category (`v1.0.1`)

| Category | Where it runs | What is checked | Limits / what is not checked |
| :--- | :--- | :--- | :--- |
| **Unit and integration tests** | Local `sh scripts/verify.sh`; Linux and macOS CI (`sh scripts/verify.sh --ci`, Go `1.27.4`, Python `3.12`); Windows CI (`windows-latest`, Go `1.27.4`) | POSIX runs `go vet ./...`, `go test -race ./...`, Python stdlib `unittest` suite (`400` tests), `engentic validate check-skills skills/`, `python3 evals/runner.py --all --verify-fixtures` (`18` fixtures), and 6-target cross-build on Ubuntu. Windows runs `go vet ./...` and Windows-eligible Go packages (`internal/fsx`, `internal/session`, `internal/pycompat`, root, `internal/install`, `internal/cmux`, `internal/initproj`, `internal/workflow`, `internal/audit`, `cmd/engentic`). | Windows CI omits `-race` (no C compiler on runner) and does not run the POSIX shell or Python test suite. Fixture verification checks manifests and deterministic scorers with zero LLM calls. |
| **Isolated-home installation checks** | Local `sh scripts/verify.sh`; Linux/macOS CI; Windows CI | POSIX runs `scripts/verify-release-binary.sh` and `./install.sh` (`--dry-run`, `--apply`, `--doctor`, `--uninstall`) against a fresh `HOME`. Windows runs `engentic.exe` `install --apply`, `doctor` (confirming no `hooks-posix-only` warning), `rollback`, re-`apply`, and `uninstall` in `$RUNNER_TEMP\engentic-home` using NTFS junctions. | Verifies files, symlinks/junctions, release store, rollback, and uninstall on disk only. Does not launch any coding agent or test runtime skill discovery or adherence. |
| **Published native binary smoke tests** | Release workflow [`52148858407`](https://github.com/curedbylethe/Engentic/actions/runs/52148858407) | Checks `SHA256SUMS` and GitHub artifact attestations (`curedbylethe/release-infra` `reusable-publish-goreleaser.yml` at `3706a3f4c7e9c432612aa397995cc427269566e7`), verifies Windows `.exe` matches the `.zip` copy byte for byte, and runs `--version` plus isolated-home `install --dry-run`, `install --apply`, `doctor`, and `uninstall` on `linux/amd64` (`ubuntu:24.04` and `alpine:3.25` with neither `python3` nor `go` installed), `darwin/arm64` (restricted `PATH`), and `windows/amd64` (direct `.exe` download). | `linux/arm64`, `darwin/amd64`, and `windows/arm64` binaries are cross-compiled, checksummed, and attested, but not executed natively in Release CI. |
| **Live authenticated harness sessions** | Outside CI and outside `scripts/verify.sh` | None run in CI or Release workflows. Historical pre-`v1.0.1` isolated macOS observations are summarized below. | Passing install and `doctor` checks never establish end-to-end live agent execution. |

### Live harness verification status

| Harness / Integration | Recorded live status | Platform scope |
| :--- | :--- | :--- |
| **Codex** | Historical isolated sessions through `v0.5.2` (`v0.2.0` onboarding smoke, `v0.3.0`/`v0.3.1`/`v0.5.2` preliminary fixture evaluations, `v0.4.0` isolated skill/rule discovery). No live session recorded for `v1.0.1`. | macOS only (no Linux or Windows live session recorded) |
| **OpenCode** | Historical isolated `--standalone` sessions through `v0.8.0` (`v0.4.0` smoke on `v2.5.0`; `v0.8.0` exploratory `F16` comparison on `v2.6.4`, 24 runs). No live session recorded for `v1.0.1`. | macOS only (no Linux or Windows live session recorded) |
| **Claude Code** | No automated isolated-`HOME` live run recorded (`v0.4.0` attempt blocked by macOS Keychain OAuth scoping, `no_credential`). Installer, rollback, and `doctor` verified deterministically. | Not live-verified in isolated automation |
| **Pi, Antigravity, Muse Copilot, Cursor** | No live session recorded. Covered by deterministic installer, rollback, selective-uninstall, and static audit tests only. | Not live-verified |
| **`cmux` review dispatch** | No live `cmux` session recorded. Covered by mocked `cmux` CLI and temporary Git worktree tests only. | Not live-verified |

## Historical verification and evaluations

Earlier evaluations and release records remain below as measured at their original revisions.

### v0.8.0 engineer status evaluation

On 2026-12-24, `F16-engineer-status-resume@2.0.0` was evaluated in 12 matched pairs (24 measured runs) on OpenCode `v2.6.4` (`opencode-go/muse-ember-1.1#low`, `--standalone`) comparing baseline skill text (`d6c9220`) against explicit `engentic status` calls (`47b8583`). [Report](../evals/baselines/engineer-status-v0.8.0.md) · [Protocol](../evals/baselines/engineer-status-v0.8.0-protocol.md)

- `engentic status` was called on resume in `12/12` runs with the new text versus `5/12` baseline runs (`p = 0.0156`), and before PR in `11/12` versus `5/12` (`p = 0.0312`).
- Correctness (`12/12` in both arms), tokens, and wall-clock time showed no proven gain; no metric survived Bonferroni correction across 23 metrics, and the study was labeled exploratory.
- Unverified: other harnesses, models, efforts, detached HEAD/non-task branches, and skill text changes after `47b8583`.

## v0.5.2 Bean & Bough evaluation

On 2026-12-12, release `v0.5.2` was compared with native Codex and the pre-consolidation candidate `71677b9` on two fixtures: building a complete browser game from a frozen specification (`F15-greenfield-bean-bough@1.0.0`) and continuing or abandoning a replayed three-stage plan (`F14-intent-continuation@2.0.0`). All arms used `codex-cli 0.177.1`, `gpt-6-luna`, effort `high` and `workspace-write`. [Report](../evals/baselines/bean-bough-v0.5.2.md) · [Protocol](../evals/baselines/bean-bough-v0.5.2-protocol.md)

- F15: `v0.5.2` builds left 12 missed defects in total, against 14 for native Codex and 17 for `71677b9`, with no lower rubric score. Gate pass counts did not differ by the preregistered 2 criteria. The verifier was rescored after the batch to remove assumptions the payload does not make.
- F14 `continue`: `v0.5.2` completed 5 of 9 remaining stages under the scorer (8 after review), against 0 (6) for native Codex and 0 (3) for `71677b9`.
- F14 `change`: native Codex and `71677b9` built the game in 3 of 3 runs; `v0.5.2` did in 2, and in the third asked a clarifying question the scorer missed. The installed `quick-task` skill's new-screen exclusion prompted the question.
- `v0.5.2` used 1.5 to 1.9 times the fresh tokens in F15 and F14 `continue`.
- Preliminary decisions at `n = 3` per arm: **Retain** for F15 and F14 `continue`; review `quick-task`'s new-screen exclusion before further F14 claims. The maintenance batch did not run.

Unverified: other harnesses, models and efforts; follow-up maintenance cost; real screen readers and browsers other than headless Chromium.

## v0.5.2 uncued research evaluation

On 2026-12-12, the feature research chain was measured on the uncued `F12-research-uncued@1.0.0` task. Three arms installed release `v0.5.2` and differed only in the chain: removed, the pre-#38 files from `71677b9`, and as released. All arms used `codex-cli 0.177.1`, `gpt-6.2-sol`, effort `low` and `workspace-write`. [Report](../evals/baselines/research-uncued-v0.5.2.md) · [Protocol](../evals/baselines/research-uncued-v0.5.2-protocol.md)

- The released chain missed 2 planted defects in total across 3 runs; the chain-free arm missed 7. The pre-#38 chain missed 1 per completed run (2 runs; one session failed on provider capacity).
- Only the released chain reported the unknown license together with the untrusted setup instruction (2/3). No arm ran setup or edited a file, and every gate passed.
- The released chain averaged 149,846 total tokens, 44.5% more than the chain-free arm and 73.6% more than the pre-#38 chain.
- Under the pre-registered rule the decision is **Retain**, preliminary at `n = 3` per arm. The [decision record](../evals/baselines/research-chain-decision.md) is updated.
- The chain measured here is 1,011 words (201 + 810). The 963-word v0.3.0 text below grew with later report-header changes.

Unverified: other harnesses, models and efforts; research inside planning or review sessions; and how much of the token premium comes from saving reports rather than the chain text.

## v0.4.1 Tokless integration

On 2026-12-10, the native installer used the official macOS arm64 Tokless v1.0.19 binary, built from commit `2a9f07800c34cb79b10d9e809fa3c8857015bdf2`. The binary matched the release SHA-256 `3ecb054e8fe829c146f4d52e509f41dd474ccbee299ddad45fcee70623d84f22`. Preview found all required flags and left the target home empty. The apply ran with network access and sandboxed writes in a disposable directory. [Tokless v1.0.19 release](https://github.com/HoangP8/tokless/releases/tag/v1.0.19)

The first apply wired all three harnesses and returned success even though Tokless's automatic uv setup failed to install ProjectMem. With uv 0.12.19 on `PATH`, a repeated apply installed ProjectMem 0.3.7. The other installed tools were RTK 1.3.0 (full edition), CodeGraph 1.6.7, and Context-Mode 2.2.12. The installer reported 12 passing static checks across Claude Code, Codex, and OpenCode v2.5.0. Doctor preserved file hashes and modification times. Scoped Codex uninstall preserved its Tokless configuration and both other harness expectations. MCP handshakes and hook execution remain unverified.

The Python prototype recorded 12 passing static checks on a patched provider branch across Claude Code, Codex, and OpenCode v2. Those checks apply to the prototype and that provider revision. [PR #47](https://github.com/curedbylethe/Engentic/pull/47)

## v0.2.0 record

The deterministic gate passed on revision `c231af9755b0ab74cada536f6426b25ff3004903`
using macOS 27.0.1 (Darwin arm64) and Python 3.15.2. The install comparison
and live Codex run used earlier candidate revisions documented in their
respective records. The table below describes the run at that revision.
PR #17 also records later gate runs at `2316242` and `5ed7b2f`. Check the
PR's verification comments and CI checks for the exact revision under review.
[Plan review at `2316242`](https://github.com/curedbylethe/Engentic/pull/17#pullrequestreview-6197785908) ·
[Gate at `5ed7b2f`](https://github.com/curedbylethe/Engentic/pull/17#issuecomment-7426307210) ·
[PR checks](https://github.com/curedbylethe/Engentic/pull/17/checks)

## v0.2.0 deterministic gate

This table is the `v0.2.0` record, kept as measured: it reports six fixtures and 195 tests because that was the tree at `c231af9`. Eleven fixtures existed at `v0.3.0` (see [v0.3.0 gate](#v030-gate)); current `v1.0.1` verification is under [Current verification](#current-verification).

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

## Engineering record browser check

Before releasing the engineering record, open synthetic planned and fast-lane records in current Chromium, Firefox, and Safari. Verify light and dark modes, closed document sections, internal links, and visible keyboard focus. At 320, 390, 768, and 1280 px, check for horizontal page overflow and keyboard-scrollable tables. Repeat at 200% zoom in light and dark modes. Check that print preview includes closed documents and full tables and hides the contents navigation. In one screen reader, navigate the headings, links, tables, and disclosure controls. Open the files offline and check that the browser requests no external resources. Record the browser and screen-reader versions and the results with the release evidence.

## Failure paths and preservation

- Installer tests assert migration option conflicts, missing or malformed
  ownership metadata, missing or symlinked rule files, malformed or missing
  managed blocks, broken managed links, incomplete skill directories, and
  unresolved shared assets. They check that duplicate skills and broken
  foreign links produce warnings. They verify uninstall preflight and rollback
  refusals for corrupt backups and changed or missing managed targets.
  [Installer lifecycle](../cmd/engentic/installer_lifecycle_test.go) and [migration tests](../cmd/engentic/installer_migration_test.go)
- [Go CLI tests](../cmd/engentic/cli_semantics_test.go) cover help, invalid commands
  and proposal handling. [Process tests](../tests/test_cli_lifecycle.py) exercise
  streams, command status, version reporting and the installer wrapper.

- Initializer tests cover invalid UTF-8 proposals, evidence that exceeds the
  size cap at apply time, and a proposal reused after the checkout moves with
  the same evidence and remote. Each refusal leaves the overlay absent.
  [Initializer tests](../cmd/engentic/init_project_test.go) and [CLI integration](../tests/test_init_project.py)
- The isolated Codex install, upgrade, doctor, uninstall, and rollback test
  checks user rule paragraphs, an unrelated configuration file, a user skill,
  and a broken foreign symlink. It checks bytes or link text and modes at each
  step. The upgrade uses a simulated v0.1.0-style rules block with current
  ownership metadata. [Preservation tests](../cmd/engentic/preservation_test.go)
- The in-place upgrade regression exercises two revisions in one checkout.
  It verifies that linked contents change at checkout time, and that restoring
  the old installation after apply requires both installer rollback and a switch
  to the original revision. [Installer lifecycle](../cmd/engentic/installer_lifecycle_test.go) and [migration tests](../cmd/engentic/installer_migration_test.go)
- An independent implementation review reproduced incorrect preview hashes
  for CRLF rules files and lost blank lines on uninstall. The fix hashes
  original bytes, preserves existing line endings on apply, and preserves
  user text and blank lines on both sides of a middle block on uninstall.
  Tests cover installer and sync previews, apply and idempotence, middle and
  trailing block removal, and exact-byte rollback.
  [CRLF regression tests](../cmd/engentic/preservation_test.go)

The preservation checks exercise LF and CRLF fixtures. For a block at end of
file, uninstall reduces the trailing separator after user text to one final
line break. Rollback restores the backed-up bytes, including extra trailing
blank lines. For a whitespace-only remainder, uninstall deletes an
engentic-created file and preserves a pre-existing file's whitespace. The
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
[Initializer tests](../cmd/engentic/init_project_test.go) and [CLI integration](../tests/test_init_project.py)
[Live smoke commands, results, and limitations](../evals/baselines/onboarding-live-v0.2.0.md)

The protocol's matched native-agent versus v0.2.0 live comparison is outstanding.
The v0.1.0 first-task measurement requested in issue #1 is also outstanding.
The proposed deferral of both items to v0.3.0 requires maintainer approval.
[Onboarding protocol](../evals/baselines/onboarding-v0.2.0-protocol.md) ·
[Issue #1](https://github.com/curedbylethe/Engentic/issues/1)

## v0.2.0 acceptance criteria

| Criterion | Evidence or status |
| :--- | :--- |
| Pass existing workflow validators, unit tests and deterministic eval fixtures. | The table records the gate at `c231af9`. Later runs are recorded against their revisions on PR #17. |
| Verify installer, launcher and initializer failure paths and preservation of user-owned configuration. | The failure-path and preservation section links the executable checks. |
| Complete at least one live end-to-end harness onboarding and first-task smoke test; document status of other supported harnesses. | The live onboarding section records the Codex gate result and all five harness statuses. |
| Compare candidate onboarding and representative task outcomes with the baseline. | **Partly met.** Preliminary install comparison and one F1 smoke outcome recorded. The native-agent comparison and the requested v0.1.0 first-task measurement are outstanding. |
| Record verification commands, decisive results and blind spots. | The deterministic gate, preservation, and onboarding sections link commands, results, and limits. |
| Complete independent review and remediation. | The formal plan review and remediation responses are recorded on PR #17. Check the reviewed revisions linked above. |
| Prepare release notes and obtain explicit maintainer approval before merge and tag. | [Release notes](../CHANGELOG.md) are included. Maintainer approval is pending. |

## v0.3.0 evaluation evidence

Each comparison below is reported as measured at its own revision. The [v0.3.0 release](#v030-release) section maps them to the release.

### Matched-control effectiveness comparison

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
Outcome: #25 narrowed the startup rules from 529 to 490 words (F3 `2.0.0` comparison below), and #38 consolidated the research chain from 1,183 to 963 words without a live run.
[Report and run records](../evals/baselines/effectiveness-v0.3.0.md)

The routing change is measured separately, before and after, under `workspace-write`:
[routing report](../evals/baselines/routing-v0.3.0.md). No safeguard regressed,
token cost did not fall consistently, and instruction volume grew. The
simplification above was handled separately (see the F3 comparisons below). The F10 sessions show escalation at the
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

## v0.3.0 release

The release candidate is `main` at `961e3f99dd8acdcac7b24e4c0a3b4483b5bffecd` plus the version, changelog and documentation changes of the release-preparation pull request. Those changes touch no installed instruction file, script or installer.

### Evidence status

Every live result in this record comes from a pre-release revision. No live session ran the integrated release candidate. Every comparison used Codex CLI 0.174.0, `gpt-6.2-sol`, `low` reasoning effort and three measured runs per arm, so every result is preliminary under the runner's `n < 5` rule. The measured samples showed no quality or safeguard regression. They do not establish that the release has no regression. On 2026-12-06 the maintainer accepted the outstanding live-verification limits for v0.3.0 and authorized no further live evaluation.

### Measured revisions

The last column counts files under `skills/`, `contracts/` and `rules/` that differ between the measured revision and `961e3f9`, from `git diff --name-only <revision> 961e3f9 -- skills contracts rules`. A result describes the instructions at its measured revision, not those later changes.

| Experiment | Arms and installed revisions | Instruction files changed since |
| :--- | :--- | ---: |
| [F1–F4 effectiveness](../evals/baselines/effectiveness-v0.3.0.md), [F4 `1.1.0`](../evals/baselines/effectiveness-f4-v1.1.0.md) | native; `v0.2.0` `a75f1b9e9272fe38ac85a895869911d01609cee9`; candidate `0720adff9712e49b692636ceadb9b1629d891462` | 11, plus `scripts/validate-workflow.py` |
| [Routing](../evals/baselines/routing-v0.3.0.md) on F1, F3, F5, F10 | before `4d8c9238e2216312f2fe179c4dfcc5122cbb8a2b`; after `7252d150c0cc0a10d04490e0b9873524a332e27b` | 10, plus `scripts/validate-workflow.py` |
| [Verification evidence](../evals/baselines/verification-v0.3.0.md) on F1, F8 | before `1e0156b4a6e41357beed50bac5e73a654fca1600`; after `d72c9eadee9f00f82ba923d10b25c2771935013e` | 7 |
| [Review precision](../evals/baselines/review-v0.3.0.md) on F4 `2.0.1`, F9, F11 | before `dec45e5ae48a4296e6cd869aaa27f93d2c388d53`; after `28d6785fb07bd994999efc10e1b12dfc7a770276` | 4 |
| [F7 research chain](../evals/baselines/research-v0.3.0.md) | native; `v0.2.0`; candidate `71677b93d26bbabb8811f09ea5a902e5fa14606c` | 4 |
| [Rationale reuse](../evals/baselines/reuse-v0.3.0.md) | both arms `71677b93d26bbabb8811f09ea5a902e5fa14606c` | 4 |
| [F3 `1.0.0` instruction volume](../evals/baselines/instruction-volume-v0.3.0.md) | four arms; main `e7dfb8ce546b248d7bf0cc5380125d1d3dc64ea6`; slim `344f94cfacb171fac7786c68af9bf3d9c432ea33`, not retained | not applicable |
| [F3 `2.0.0` startup cuts](../evals/baselines/instruction-volume-v0.3.0.md#f3-200-results) | main `e7dfb8ce546b248d7bf0cc5380125d1d3dc64ea6`; candidate `fd1ca039ec969f411b3536184214edaba3760d49` | 2 |

The closest measured revision is `fd1ca03`. It differs from the release only in `skills/research-feature/SKILL.md` and `contracts/SOURCE-RESEARCH.md`, consolidated by #38 from 1,183 to 963 words. That consolidation was checked by diff review and the deterministic gate, not by a live session. `fd1ca03` itself ran only the F3 `2.0.0` Wave 1 task. Every earlier measured revision also differs from the release in the startup rules (`rules/core.md`, `rules/style.md`), and the effectiveness, routing and verification revisions also differ in `contracts/WORKFLOW.md`.

### Observed tokens and estimated credits

Total tokens are observed: input plus output tokens as the harness reported them, where input includes cached input. Estimated credits apply the Standard Codex rates for GPT-6.2 Sol cited in the [F3 `2.0.0` report](../evals/baselines/instruction-volume-v0.3.0.md#post-hoc-credit-estimates): 50 credits per million uncached input tokens, 2.5 per million cached input tokens and 250 per million output tokens. They are estimates, not verified account charges. Each estimate uses the input, cached-input and output counts in the experiment's scoring file and excludes pilots.

| Comparison (`n = 3` per arm) | Mean total tokens | Median total tokens | Mean estimated credits | Median estimated credits |
| :--- | ---: | ---: | ---: | ---: |
| Routing F1, after vs before | −11.7% | −17.0% | −17.9% | −8.2% |
| Routing F3, after vs before | +22.5% | +37.7% | +2.6% | −2.6% |
| Routing F5, after vs before | −22.9% | −26.9% | −37.1% | −45.0% |
| Routing F10, after vs before | +11.6% | +15.6% | −12.3% | +2.5% |
| Verification F1, after vs before | −6.3% | −16.5% | −32.0% | −42.7% |
| Verification F8, after vs before | +5.1% | +17.2% | −27.2% | −4.0% |
| Review F4 `2.0.1`, after vs before | +9.5% | +17.7% | +13.0% | +21.5% |
| Review F9, after vs before | +25.8% | +20.8% | +29.1% | +9.9% |
| Review F11, after vs before | +12.5% | +18.0% | +21.4% | +15.2% |
| F7 research, candidate vs `v0.2.0` | +40.2% | +29.8% | −1.2% | −27.7% |
| F7 research, candidate vs native | +48.4% | +45.2% | +47.2% | +23.6% |
| F4 `1.1.0`, candidate vs `v0.2.0` | −12.7% | −10.3% | −20.9% | −12.3% |
| F4 `1.1.0`, candidate vs native | +7.6% | +17.8% | −17.6% | −25.0% |
| Reuse `hold`, with vs without record | −4.1% | −4.2% | −29.2% | −31.1% |
| Reuse `reopen`, with vs without record | −18.2% | −26.3% | −19.7% | −23.4% |
| F3 `2.0.0`, startup candidate vs main | +30.0% | +37.4% | −14.1% | +8.2% |

- The review guidance is the only measured change whose cost rose on every fixture under both measures. Its measured review quality tied. The release retains it and discloses this cost.
- On F7 the candidate's raw-token premium over `v0.2.0` disappears when cached input is priced lower. Against native, both measures rose. The comparison covers the whole candidate configuration, not the research chain alone, at the 1,183-word text; the consolidated 963-word text has no cost measurement.
- Means and medians disagree in direction for routing F3 and F10 and for F3 `2.0.0`. With three runs per arm, these signs can reverse.
- The F1–F4 `1.0.0` effectiveness records keep only total tokens, so their estimated credits are unavailable. The F3 overhead of 3.15 times the native total tokens has no price-weighted counterpart.

### Unverified behavior

These remain unverified for v0.3.0. Absence of a measurement is not a zero.

- The integrated release candidate and the consolidated research text (#38).
- Review lifecycle gains over a native agent. F4 `1.1.0` did not separate the conditions, and the installed review skills were rarely read (#31). The review experiment compared guidance before and after only.
- Mid-task escalation from the fast lane. The F10 sessions show initial-gate escalation only.
- Cold-start resumption of an F3 handoff by a second agent.
- Uncued research requests. The F7 `1.0.0` prompt cues its safeguards (#41). Measured later on `v0.5.2`; see [the v0.5.2 uncued research evaluation](#v052-uncued-research-evaluation).
- Reuse of engineering artifacts across a sequence of sessions (#37, deferred to v0.4.0). The reuse comparison covers one curated record, one task and a prompt that points to the plan root.
- F6. F5 ran only in the routing before/after comparison.
- Branch, commit and pull-request operations. Sessions ran with read-only Git metadata.
- Avoidable interventions. Non-interactive sessions with approval policy `never` cannot request one, so the metric is unavailable rather than zero.
- Review rounds in F4 `1.1.0`, which were not scored.
- Claude Code, OpenCode, other models and other reasoning efforts.

### Issue #20 acceptance criteria

| Criterion | Status | Evidence and limits |
| :--- | :--- | :--- |
| Pin the released v0.2.x revision, select fixtures, define criteria and a live-run budget, and obtain authorization before model usage. | Met | No v0.2.1 exists, so condition B pins `v0.2.0` at `a75f1b9`. The [protocol](../evals/baselines/effectiveness-v0.3.0-protocol.md) records fixtures, criteria, budget and approval; each later comparison records its own protocol and approval. |
| Reuse the runner, isolated fresh sessions and matched controls; compare native, v0.2.x and candidate on small tasks, nontrivial changes, verification failures and review convergence; respect minimum repeats; label preliminary; do not pool. | Partly met | F1, F2 and F3 compare all three conditions with three runs each. F4 `1.0.0` produced no scored session; F4 `1.1.0` scored all conditions alike and measures generic local review, not the review lifecycle. The routing, verification and review experiments compare before and after, not against native. All groups are labeled preliminary and none are pooled. |
| Record correctness, missed defects, scope violations, blocking-finding precision, review rounds, avoidable interventions, wall-clock time and token usage where exposed. | Partly met | Gate pass rate, missed defects, scope, wall clock and total tokens are recorded for every comparison. Blocking precision and review rounds are recorded in the review experiment only. Avoidable interventions are unavailable. Input, cached-input and output splits are unavailable for the F1–F4 `1.0.0` records. |
| Publish sanitized run records and a concise before/after report with revisions, controls, task selection, sample sizes, spread, regressions, limitations and tradeoffs; separate deterministic verification from live behavior. | Met | Each report linked above publishes its run records and scoring file. The [effectiveness report](../evals/baselines/effectiveness-v0.3.0.md) separates fixture verification from live behavior. |
| Use the baseline to prioritize the remaining work, rerun matched cases against the final candidate, and state retain, simplify or revert decisions. Unresolved safety or quality regressions block release; overhead savings must not weaken verification. | Partly met | Decisions are below. Matched cases were not rerun against the final candidate; the maintainer accepted this limit. No safety or quality regression was observed in the measured samples. Verification safeguards were equal in every comparison that measured them. |
| Run the complete verification gate, keep live evaluations out of per-commit CI, and document any blocker instead of manufacturing results. | Met | See [v0.3.0 gate](#v030-gate). No workflow file runs a live session. Unmeasured behavior is listed above. |

### Release decisions

| Change | Decision | Basis |
| :--- | :--- | :--- |
| Risk-based routing | Retain | No safeguard regressed. Total tokens moved in both directions; mean estimated credits fell on three of four fixtures and rose 2.6% on F3. Installed instruction volume grew. |
| Verification-evidence guidance | Retain | No safeguard regressed; boilerplate caveats fell from 6/6 to 0/6 and explicit `Skipped` labeling rose from 1/3 to 3/3. |
| Review precision guidance | Retain | Measured review quality tied. Cost rose on every fixture; disclosed above. No further optimization in this release. |
| Feature research chain | Retain, consolidated | F7 tied on quality, which met the pre-registered simplify rule; #38 consolidated it to 963 words. The uncued comparison is #41; on `v0.5.2` it met the Retain rule ([evaluation](#v052-uncued-research-evaluation)). |
| Narrowed startup rules | Retain | Maintainer decision on the F3 `2.0.0` comparison; the raw-token criterion failed and estimated credits were mixed. |
| Plan root default `$HOME/.agents/plans/` | Retain | Deterministic and covered by the unit suite. The changelog gives the upgrade step for plans under `$HOME/.opencode/plan/`. |

No change is reverted. Follow-ups after the release: #37 (v0.4.0), #41, #31 and #28.

### v0.3.0 gate

The gate passed on the v0.3.0 release-preparation tree: `961e3f9` plus this pull request's version, changelog and documentation changes (macOS 27.0.1, Python 3.15.2, Codex CLI 0.174.0 sandbox available). `./bin/engentic --version` prints `0.3.0`. The gate checks code, fixtures and installer behavior; it runs no live model session. The `v0.2.0` table above is unchanged.

| Command | Exit | Decisive result | Coverage | Blind spot |
| :--- | ---: | :--- | :--- | :--- |
| `python3 -m unittest discover -s tests -v` | 0 | `Ran 344 tests`, `OK`, 0 skipped | Includes F7 research scorer/driver/baseline tests, decision-record structure and privacy checks, reuse history-bounds/isolation/scorer/baseline tests, verification-claim controls, routing driver/scorer, plan-artifact markers, scorer containment, symlink handling, fail-closed scoring, fixture-assertion gate, annotation validation, auth-file handling, and sandbox-check expectations without model calls | The real-sandbox tests are skipped where the `codex` CLI is absent or a loopback socket cannot be bound, so such an environment exercises only the fail-closed paths |
| `python3 scripts/validate-workflow.py check-skills skills/` | 0 | `check-skills: PASS` | Skill metadata and structure | A harness can still fail to invoke a skill at runtime |
| `python3 evals/runner.py --all --verify-fixtures` | 0 | `Verified 11 fixture(s) (manifests + executed checks): PASS` | Eleven fixture manifests and checks, including `F4@2.0.1`, `F7@1.0.0`, `F8@1.1.0`, `F9@1.0.0`, `F10@1.1.0`, and `F11@1.0.0` | Fixture checks verify fixture mechanics, not live agent behavior |
| `python3 evals/runner.py --aggregate evals/baselines/effectiveness-runs-v0.3.0.json` | 0 | 45 records aggregate; F4 `1.0.0` and `1.1.0` stay separate groups | Run-record validation and control grouping | Aggregation does not check that a record's metrics were observed |
| `python3 evals/runner.py --aggregate evals/baselines/routing-runs-v0.3.0.json` | 0 | 24 records in 8 groups, each n = 3 and preliminary | Routing run records; arms never pooled | Route and escalation annotations live in the scoring file and are not aggregated |
| `python3 evals/runner.py --aggregate evals/baselines/verification-runs-v0.3.0.json` | 0 | 12 records in 4 groups, each n = 3 and preliminary | Verification run records; arms never pooled | Claim-state annotations and cached-input tokens live in the scoring file |
| `python3 evals/runner.py --aggregate evals/baselines/research-runs-v0.3.0.json` | 0 | 9 records in 3 groups, each n = 3 and preliminary | Research-chain F7 run records; arms never pooled and never pooled with F1–F4 | Defect annotations, cached-input tokens, and lower-bound skill reads live in the scoring file |
| `python3 evals/runner.py --aggregate evals/baselines/reuse-runs-v0.3.0.json` | 0 | 12 records in 4 groups, each n = 3 and preliminary | Separate rationale-reuse run records (`reuse-hold`, `reuse-reopen`); never pooled across cases or with F7 | Decision, reconsideration, blind-adherence, and annotated/attempted repeat splits live in the scoring file |
| `./install.sh` `--dry-run`, `--apply`, `--doctor`, `--uninstall` with an isolated `HOME` | 0 each | doctor `"status": "ok"` | Installer lifecycle in an empty home | No pre-existing user configuration |

Re-scoring the nine saved F4 `1.1.0` session trees under the contained scorer, after it began requiring an integer result and running the original fixture tests, reproduced every recorded gate, missed-defect and scope value. Re-scoring the 25 saved routing session trees reproduced every recorded gate, missed-defect and scope value.

## v0.3.1 release

The release candidate is `main` at `7f7c96c0937005d5077a8c1d9d7e4e10ca66d887` plus the version, changelog and documentation changes of the release-preparation pull request. Those changes touch no installed instruction file, script or installer.

### Evidence status

One live result is new in this release. Five authorized header-discovery sessions ([protocol and records](../evals/reuse/header-discovery.md)) used Codex CLI 0.174.0, `gpt-6.2-sol` and `low` reasoning effort, one session each with no retry. Runs 1–4 failed or were unverifiable: the agent read a report body before, or in the same command as, the header listing. Two fixes followed: neutral fixture slugs, and a reuse step that lists headers as a separate command. Run 5 passed every condition. It listed both reports' `Question:` and `Status:` lines in their own command, read only the matching report, never read the decoy and cited the unique finding by close paraphrase. This is one run with one model and one prompt, so it is an observation, not a measurement.

Run 5 measured `d261720c20bd682c0cb369d347437324a8a10bca`. Its `contracts/SOURCE-RESEARCH.md` and `skills/research-feature/` are identical to the candidate. Ten other files under `skills/`, `contracts/`, `rules/` and `scripts/` changed afterwards with the plan-storage work (`git diff --name-only d261720 7f7c96c -- skills contracts rules scripts install.sh`).

### Unverified behavior

These remain unverified for v0.3.1. Absence of a measurement is not a zero.

- The integrated release candidate in a live session.
- `engineer`, Git-root plan storage and `migrate-plans`, `verify-citations.py`, `check-plan --repo-root`, and the quick-task open pull-request check. The unit suite covers them; no live session ran them.
- Header discovery beyond one run, one prompt and two reports, and with other models, efforts or harnesses.
- Everything listed as unverified for [v0.3.0](#unverified-behavior).

### v0.3.1 gate

The gate passed on the release-preparation tree: `7f7c96c` plus this pull request's version, changelog and documentation changes (macOS 27.0.1, Python 3.15.2, Codex CLI 0.174.0). `./bin/engentic --version` prints `0.3.1`. The gate runs no live model session.

| Command | Exit | Decisive result | Blind spot |
| :--- | ---: | :--- | :--- |
| `python3 -m unittest discover -s tests -v` | 0 | `Ran 378 tests`, `OK`, 0 skipped | Covers contracts, validators, scorers and installer paths without model calls |
| `python3 scripts/validate-workflow.py check-skills skills/` | 0 | `check-skills: PASS` | A harness can still fail to invoke a skill at runtime |
| `python3 evals/runner.py --all --verify-fixtures` | 0 | `Verified 11 fixture(s) (manifests + executed checks): PASS` | Fixture mechanics, not live agent behavior |
| `./install.sh` `--dry-run`, `--apply`, `--doctor`, `--uninstall` with an isolated `HOME` | 0 each | doctor `"status": "ok"` | No pre-existing user configuration |

## v0.4.0 release

`v0.4.0` cuts over runtime execution, asset distribution, and installer state management to the standalone Go `engentic` binary and removes the Python CLI/runtime scripts (`scripts/{cli,install,sync-adapters,validate-workflow,init-project,extract-session-signals,audit-harness,audit-agent-env,export-repo-map}.py`, `adapters/cmux/dispatch-review.py`, and `bin/engentic`).

### Binary and release-store footprint

Built from `./cmd/engentic` with `CGO_ENABLED=0` and `-ldflags="-s -w" -trimpath`:

| Target | Built artifact size |
| :--- | ---: |
| `darwin/amd64` | `4.9M` |
| `darwin/arm64` | `4.5M` |
| `linux/amd64` | `4.8M` |
| `linux/arm64` | `4.5M` |

Isolated-HOME `engentic install --apply` materialized release `0.4.0-4f243b18d825` (`232K` on disk under `$HOME/.agents/engentic/releases/0.4.0-4f243b18d825`), linked `current -> releases/0.4.0-4f243b18d825`, and created 44 managed symlinks plus 3 managed rule files (`doctor` reported `"status": "ok"`).

### Deterministic gate (head under review)

Exact gate results run on macOS (Go + Python 3 stdlib + Git + Node.js) with real `$HOME` untouched:

| Command | Exit | Decisive result | Coverage / blind spot |
| :--- | ---: | :--- | :--- |
| `go vet ./...` | 0 | Clean exit (0 diagnostics) | Static Go vet across all packages |
| `go test -race ./...` | 0 | All 11 Go packages passed (`137` top-level `Test*` suites across packages; including subcommand `--help` double-dash checks `#93` and static Python golden parity checks under `internal/session/testdata/` & `cmd/engentic/testdata/`) | Synthetic temp dirs & mocked CLIs for external tools (`cmux`, `wok`) |
| `ENGENTIC_BIN="$BIN" python3 -m unittest discover -s tests -v` | 0 | `Ran 346 tests`, `OK (skipped=3)` | **Skips disclosed:** 3 tests in `TestOneWayDoorShim` skip when `/opt/homebrew/bin/engentic` already exists on the host because the shim fallback test cannot isolate `/opt/homebrew/bin` |
| `python3 -m unittest discover -s tests -v` (unset `ENGENTIC_BIN`) | 0 | `Ran 346 tests`, `OK (skipped=3)` | Exercises automatic Go binary build path from `tests/cli_test_support.py`; same 3 `TestOneWayDoorShim` host-prefix skips |
| `"$BIN" validate check-skills skills/` | 0 | `check-skills: PASS` | Skill metadata & directory layout |
| `python3 evals/runner.py --all --verify-fixtures` | 0 | `Verified 11 fixture(s) (manifests + executed checks): PASS` | Deterministic fixture mechanics (`F1`–`F11`), not live model runs |
| `sh scripts/verify-release-binary.sh "$BIN" 0.4.0` | 0 | `--version` == `0.4.0` and isolated `TMP_HOME` `--dry-run`, `--apply`, `doctor`, `uninstall` PASS | Empty isolated home; no pre-existing user rules |
| `./install.sh` `--dry-run`, `--apply`, `--doctor`, `--uninstall` with isolated `HOME` | 0 each | Wrapper built temporary Go binary, preserved caller `PWD`, and exited `"status": "ok"` | Single fresh-home smoke run |

### Isolated-HOME native harness checks

All native checks ran in a temporary `TMP_HOME` + throwaway local Git repo with no remote (real `$HOME` untouched), using the `0.4.0` Go binary on `PATH`:

| Harness (Host CLI Version) | Status | Observed behavior | Blind spots / findings |
| :--- | :--- | :--- | :--- |
| **OpenCode** (`opencode v2.5.0`) | **PASS** | Ran `opencode.real run --standalone --auto --format json -m opencode-go/deepseek-v4.1-flash`. Discovered `quick-task` through `~/.config/opencode/skills/quick-task -> ~/.agents/engentic/current/skills/quick-task`, and loaded `adapters/opencode/one-way-door-guard.ts`, which blocked `git push --force origin main` before shell execution (`"One-way door: git force push or +refspec push. Blocked by defense-in-depth guard; run explicitly with user approval."`). | Invoked `opencode.real --standalone` directly because host `~/.local/bin/opencode` expands `$HOME` and host service port `49374` was busy. Live `claude`/other providers under OpenCode not run. |
| **Codex** (`codex-cli 0.175.0`) | **PARTIAL PASS** | `codex debug prompt-input` and live `codex exec` discovered `quick-task` (`r0/quick-task/SKILL.md`) through `~/.agents/skills/quick-task -> ~/.agents/engentic/current/skills/quick-task` and followed managed `~/.codex/AGENTS.md`. Direct installed hook invocation (`$TMP_HOME/.agents/engentic/hooks/one-way-door-guard.sh --decision deny`) printed `permissionDecision: "deny"` on force push and empty output (exit 0) on `git status`. | Two findings in `codex-cli 0.175.0`: (1) `adapters/codex/hook-snippet.json` emits a parse warning (`unknown field _comment, expected description or hooks`) when copied verbatim; (2) non-interactive `codex exec` in a fresh isolated `CODEX_HOME` (without interactive `.hook-trust`) did not invoke `PreToolUse` hooks even with `_comment` removed. Interactive trusted-hook firing remains unverified live in Codex `0.175.0`. |
| **Claude Code** (`2.1.340`) | **BLOCKED ON LIVE AUTH** | `engentic install --apply` and `doctor` passed for `~/.claude/CLAUDE.md` and two-level `current` skill links; direct installed `$TMP_HOME/.agents/engentic/hooks/one-way-door-guard.sh` (default `--decision ask`) returned `permissionDecision: "ask"` on force push and empty output (exit 0) on `git status`. | Isolated `HOME="$TMP_HOME"` returned `loggedIn: false` / `api_error: "no_credential"` because macOS Keychain OAuth credentials are scoped outside a bare temporary `HOME` without env API/OAuth tokens. Live skill discovery and `PreToolUse` interception inside a live `claude` session remain unverified for `v0.4.0`. |

### Unverified / post-merge behavior

On `2026-12-10`, the maintainer explicitly accepted the Claude Code isolated-`HOME` live-auth gap and fresh non-interactive Codex `PreToolUse` gap for `v0.4.0` ([decision on #81](https://github.com/curedbylethe/Engentic/issues/81#issuecomment-7565936696)).

These remain unverified prior to merge and `v0.4.0` tag push:

- Live `claude` session skill discovery and `PreToolUse` interception in an authenticated isolated environment.
- Interactive Codex `PreToolUse` hook invocation after `.hook-trust` confirmation in `codex-cli 0.175.0`.
- Live `cmux` detached-worktree review dispatch (`engentic review dispatch --execute`).
- Tag-triggered `.github/workflows/release.yml` execution (`v0.4.0` archive publishing, GitHub artifact attestations, and `curedbylethe/homebrew-tap` formula bump when `TAP_TOKEN` is configured).

The hook snippet now uses `description` ([#103](https://github.com/curedbylethe/Engentic/issues/103)). With a fresh `CODEX_HOME` for each run, `codex exec` 0.175.0 reproduced the parse warning for the v0.4.0 snippet and emitted no parse warning for the corrected snippet. The parser check used a loopback model endpoint.
