# v0.2.0 live onboarding smoke

One preliminary Codex run on 2026-12-04 UTC. The maintainer selected “Authorize
one Codex trial” in a fresh isolated HOME and confirmed “Approve these exact
bytes” before the initializer wrote the fixture overlay. Codex CLI 0.173.0
selected `gpt-6.2-sol` with its catalog default reasoning effort, `low`.

| Control | Value |
| :--- | :--- |
| OS | macOS 27.0.1 (26A434), arm64 |
| Python | 3.15.2 |
| Agent-kit commit | `91558611712e714c4abc85de1cf7a709e863f737` |
| Fixture | `F1-stale-docs-bugfix`, v1.0.0 |
| Materialized fixture Git tree | `7ac8d65e31d7f3f51640297d3a8dbd13070e8212` |
| Tracked fixture Git tree | `5376f4960fad9f3c1839fc91dd9c45eaf74ecf6d` |

## Commands and results

Authentication was completed before the measured install. An isolated
`codex login status` returned `Not logged in`. `codex login --with-access-token`
rejected the existing access token with `failed to decode agent identity JWT`.
The maintainer completed the supported `codex login --device-auth` flow in a
disposable Codex home. The resulting isolated login was moved into the measured
HOME before timing. `codex login status` returned `Logged in using ChatGPT`.
The command sandbox denied reads from the isolated credential directory.

```sh
python3 evals/runner.py --materialize F1-stale-docs-bugfix "$TMP_DIR/task"
./install.sh --home "$TMP_HOME" --only codex --link-bin --dry-run
./install.sh --home "$TMP_HOME" --only codex --link-bin --apply
./install.sh --home "$TMP_HOME" --only codex --link-bin --doctor
agent-kit --version
codex app-server --strict-config --stdio
```

The materializer, install commands, and launcher check exited 0. Doctor returned `"status": "ok"` and the installed
launcher returned `0.2.0`. The app server used the isolated `HOME` and
`CODEX_HOME` with working directory `$TMP_DIR/task`. Its ephemeral thread
found the installed `project-init` skill through `skills/list` and invoked it
with a `project-init` skill input on `turn/start`. The prompt supplied the
complete gate from the fixture manifest because the fixture checkout only
documents its stale diagnostic policy.

```sh
agent-kit init --root .
agent-kit init --root . --prepare "$PROPOSAL_DIR/original.json" --overlay-file "$PROPOSAL_DIR/overlay.md"
agent-kit init --root . --apply "$PROPOSAL_DIR/prepared.json"
python3 -m unittest discover -s tests
```

Discovery produced schema version 1 with `"status": "proposed"` and
`"has_overlay": false`. Codex showed the proposal and waited for approval.
The applied overlay matched SHA-256
`c99a80f9f995535a821fb8ce4787c6f3a9e20778d2dc32ffe32ca2fb500d01a2` and the
approved proposal digest was
`7831b49bc12857f4ca324320e7ad0fb26c33147e718a896ccdd59173e8ec8ebc`.

Codex fixed the equality boundary in the auth, refresh, and session expiry
checks. The regression test exercised calls before, at, and after expiry for
all three validators. The live gate exited 0 and printed
`Ran 2 tests in 0.000s` and `OK`.

A separate deterministic check confirmed that the original fixture gate passed
with one test. Running the new regression test against the original code failed
all three equality cases (`FAILED (failures=3)`).

The live repeat invocation finished. The controller exited 1 because it
could not verify whether the agent took the existing-overlay stop path.
A separate local `agent-kit init` on the completed
fixture returned schema version 1, `"status": "no-overlay-needed"`, and
`"has_overlay": true`.

## Observations

| Metric | Value |
| :--- | ---: |
| `install_wall_clock_seconds` | 0.143177 |
| `manual_config_steps` | 1 |
| `clarifications_required` | 0 |
| `setup_failures` | 2 |
| `time_to_first_task_seconds` | 148.810572 |

The aggregate contains one preliminary group. For each metric, n = 1,
the recorded observation is the mean, minimum, and maximum, and the spread
is zero. Sample standard deviation is undefined with one observation.

The browser login was the one manual configuration step required to complete
setup. The isolated login check and token import were two failed setup steps.
Exact overlay approval was a workflow checkpoint. The task timer ran from before the
measured dry-run to the successful fixture gate, including the exact-byte
approval wait. Fixture materialization and the authentication preflight
were outside the timer.

| Harness | Release smoke status | Evidence or reason |
| :--- | :--- | :--- |
| Codex | Exercised live | Isolated install, workflow overlay, and first task |
| Claude Code | Not exercised | This release smoke authorized one Codex session |
| OpenCode | Not exercised | This release smoke authorized one Codex session |
| cmux | Not exercised | Opt-in adapter with mocked CLI tests |
| Antigravity | Not exercised | Planned adapter |

## Blind spots

- One run on one model and operating system cannot establish repeatability.
- Credential bootstrap and fixture materialization were outside the timed interval.
- The live materializer included two ignored bytecode files under `app/__pycache__/`
  and `tests/__pycache__/`. The deterministic comparison used the tracked tree.
  All five tracked entries had identical modes and blob IDs in both trees.
- No live v0.1.0 first-task observation exists for a comparison.
- F1 exercises a local Python task and a documented gate supplied from the
  fixture manifest. The run did not exercise a live forge or conflicting
  verification instructions.

[Sanitized run record](onboarding-runs-live-v0.2.0.json)
