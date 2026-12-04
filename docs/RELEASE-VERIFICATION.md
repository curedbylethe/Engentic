# v0.2.0 release verification

The deterministic gate passed on revision `c231af9755b0ab74cada536f6426b25ff3004903`
using macOS 27.0.1 (Darwin arm64) and Python 3.15.2. The install comparison
and live Codex run used earlier candidate revisions documented in their
respective records. The final pull request head still needs verification.

## Deterministic gate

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
blank lines. The gate leaves concurrent migration target swaps, symlink
insertion, and rule changes between planning and writes outside deterministic
coverage. The preservation test checks an unrelated Codex configuration file.
Specific MCP and plugin settings remain unverified. The launcher test exercises
the CLI's `VERSION` read error. Some evaluator and validator CLI error exits
remain unexercised.

## Onboarding comparison

The install-only comparison is **preliminary and inconclusive**. There are
three observations per harness and revision. All candidate runs reported zero
manual configuration actions, clarification requests, and setup failures.
The comparison runner matched three groups and 12 metrics with
`"complete": true`. The baseline does not include the fixture tree control.

| Harness | v0.1.0 mean apply | v0.2.0 mean apply | Difference |
| :--- | ---: | ---: | ---: |
| Claude Code | 0.0952 s | 0.0952 s | 0.0000 s |
| Codex | 0.0828 s | 0.1236 s | +0.0408 s |
| OpenCode | 0.0791 s | 0.1058 s | +0.0267 s |

Host load can affect timing. The timed step ends after fresh-home apply and
excludes launcher linking, initialization, and task completion.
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
entries matched the deterministic comparison tree.

| Harness | v0.2.0 live status |
| :--- | :--- |
| Codex | One isolated onboarding and first-task run. |
| Claude Code | Outside this release's Codex smoke test. |
| OpenCode | Outside this release's Codex smoke test. |
| cmux | Mocked CLI and worktree coverage. Live dispatch unexercised. |
| Antigravity | Implementation planned. |

One run on one model and OS leaves repeatability unverified. The fixture
exercises a local Python task, with the gate supplied from the fixture
manifest. Live forge workflows and conflicting instructions are outside its
coverage. The v0.1.0 baseline has no live first-task observation.
[Live smoke commands, results, and limitations](../evals/baselines/onboarding-live-v0.2.0.md)

## Acceptance criteria

| Criterion | Evidence or status |
| :--- | :--- |
| Pass existing workflow validators, unit tests and deterministic eval fixtures. | The deterministic gate passed at the recorded revision. The final pull request head will be checked separately. |
| Verify installer, launcher and initializer failure paths and preservation of user-owned configuration. | The failure-path and preservation section links the executable checks. |
| Complete at least one live end-to-end harness onboarding and first-task smoke test; document status of other supported harnesses. | The live onboarding section records the Codex gate result and all five harness statuses. |
| Compare candidate onboarding and representative task outcomes with the baseline. | The preliminary install comparison and one F1 task outcome are recorded. A matched live comparison is unavailable because v0.1.0 has no live observation. |
| Record verification commands, decisive results and blind spots. | The deterministic gate, preservation, and onboarding sections link commands, results, and limits. |
| Complete independent review and remediation. | Independent implementation review identified the CRLF defect, which the preservation tests now cover. Formal review of the pull request head is pending. |
| Prepare release notes and obtain explicit maintainer approval before merge and tag. | [Release notes](../CHANGELOG.md) are included. Maintainer approval is pending. |
