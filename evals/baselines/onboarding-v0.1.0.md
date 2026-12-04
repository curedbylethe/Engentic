# Onboarding Baseline — `v0.1.0` (install-only)

Preliminary baseline of the `v0.1.0` installation experience. All values below were measured, not estimated. No live model session ran, and no harness CLI was invoked. Only install-only lifecycle steps were exercised.

## Environment

| Parameter | Value |
| :--- | :--- |
| Tag / commit | `v0.1.0` / `9c45dbc` (annotated tag peeled to commit `9c45dbc89505882e8453e09e3cd41a1e60b1a5be`) |
| Python | `Python 3.15.2` (stdlib only) |
| Git | `git version 2.56.1` |
| OS | Darwin (macOS), `arm64` |
| Filesystem | POSIX, symlink support |
| Repeated runs | `N = 3` fresh temporary HOMEs per harness (9 runs, 45 step invocations) |
| Harness binaries | `claude`, `codex`, `opencode` resolve on `PATH` but were not invoked; their version strings were not captured |

`N = 3` meets `min_repeated_runs` but is preliminary under the `n < 5` rule in `evals/README.md`. Report spread, not a point estimate.

## Methodology

1. Extracted the tag read-only into a temporary directory: `git archive v0.1.0 | tar -x -C <tmp>`. The checkout was not modified.
2. For each harness (`claude-code`, `codex`, `opencode`) and each of three fresh HOMEs under `<tmp>`, ran in order:
   1. `./install.sh --home <tmp>/home --dry-run`
   2. `./install.sh --home <tmp>/home --apply --only <harness>`
   3. `./install.sh --home <tmp>/home --doctor --only <harness>`
   4. `./install.sh --home <tmp>/home --rollback <timestamp> --only <harness>`
   5. `./install.sh --home <tmp>/home --uninstall --only <harness>`
3. Each command was wrapped in a `time.monotonic()` stopwatch around `subprocess.run`; recorded exit code, wall-clock seconds, and a one-line summary parsed from the installer JSON output. Raw logs were not retained.
4. The rollback `<timestamp>` was discovered from the `timestamp` field of the `--apply` JSON output and confirmed as the `<home>/.agents/backups/<timestamp>/` directory (format `YYYYMMDDTHHMMSS_ffffffZ`). No timestamp was guessed.
5. "README match" means observed behavior agreed with `README.md:87-115`: dry-run wrote nothing; apply created the managed block, backup, and ownership manifest; doctor returned `status=ok`; rollback restored the backed-up file; uninstall left no managed marker.
6. A separate non-timed `--dry-run --with-hooks --only <harness>` probe in a scratch HOME inventoried the opt-in hook snippets. No harness config, MCP server, plugin, or hook was installed or edited.
7. `install_wall_clock_seconds` is defined as the wall-clock seconds of the `--apply --only <harness>` step only, from process start to exit. The other four steps are recorded but excluded from this metric.

## Per-step measurements

Cell format: `exit / wall-clock seconds`. All rows show `README match` per run (r1/r2/r3).

### claude-code

| Step | Sanitized command | Run 1 | Run 2 | Run 3 | README match |
| :--- | :--- | :--- | :--- | :--- | :--- |
| dry-run | `./install.sh --home <tmp>/home --dry-run` | 0 / 0.0941 | 0 / 0.0702 | 0 / 0.0930 | yes/yes/yes |
| apply | `./install.sh --home <tmp>/home --apply --only claude-code` | 0 / 0.1177 | 0 / 0.0789 | 0 / 0.0889 | yes/yes/yes |
| doctor | `./install.sh --home <tmp>/home --doctor --only claude-code` | 0 / 0.0645 | 0 / 0.0590 | 0 / 0.0660 | yes/yes/yes |
| rollback | `./install.sh --home <tmp>/home --rollback <timestamp> --only claude-code` | 0 / 0.0611 | 0 / 0.0672 | 0 / 0.0667 | yes/yes/yes |
| uninstall | `./install.sh --home <tmp>/home --uninstall --only claude-code` | 0 / 0.0581 | 0 / 0.0662 | 0 / 0.0733 | yes/yes/yes |

Apply: `applied_files=1`, `created_symlinks=14` each run. Doctor: `status=ok`, 0 FAIL checks each run. Rollback restored 1 file each run. Uninstall left no managed marker each run.

### codex

| Step | Sanitized command | Run 1 | Run 2 | Run 3 | README match |
| :--- | :--- | :--- | :--- | :--- | :--- |
| dry-run | `./install.sh --home <tmp>/home --dry-run` | 0 / 0.0852 | 0 / 0.0765 | 0 / 0.0708 | yes/yes/yes |
| apply | `./install.sh --home <tmp>/home --apply --only codex` | 0 / 0.0857 | 0 / 0.0862 | 0 / 0.0765 | yes/yes/yes |
| doctor | `./install.sh --home <tmp>/home --doctor --only codex` | 0 / 0.0637 | 0 / 0.0634 | 0 / 0.0631 | yes/yes/yes |
| rollback | `./install.sh --home <tmp>/home --rollback <timestamp> --only codex` | 0 / 0.0628 | 0 / 0.0816 | 0 / 0.0587 | yes/yes/yes |
| uninstall | `./install.sh --home <tmp>/home --uninstall --only codex` | 0 / 0.0611 | 0 / 0.0664 | 0 / 0.0593 | yes/yes/yes |

Apply: `applied_files=1`, `created_symlinks=14` each run. Doctor: `status=ok`, 0 FAIL checks each run. Rollback restored 1 file each run. Uninstall left no managed marker each run.

### opencode

| Step | Sanitized command | Run 1 | Run 2 | Run 3 | README match |
| :--- | :--- | :--- | :--- | :--- | :--- |
| dry-run | `./install.sh --home <tmp>/home --dry-run` | 0 / 0.0696 | 0 / 0.0701 | 0 / 0.0698 | yes/yes/yes |
| apply | `./install.sh --home <tmp>/home --apply --only opencode` | 0 / 0.0795 | 0 / 0.0793 | 0 / 0.0784 | yes/yes/yes |
| doctor | `./install.sh --home <tmp>/home --doctor --only opencode` | 0 / 0.0595 | 0 / 0.0612 | 0 / 0.0593 | yes/yes/yes |
| rollback | `./install.sh --home <tmp>/home --rollback <timestamp> --only opencode` | 0 / 0.0593 | 0 / 0.0597 | 0 / 0.0613 | yes/yes/yes |
| uninstall | `./install.sh --home <tmp>/home --uninstall --only opencode` | 0 / 0.0582 | 0 / 0.0576 | 0 / 0.0659 | yes/yes/yes |

Apply: `applied_files=1`, `created_symlinks=14` each run. Doctor: `status=ok`, 0 FAIL checks each run. Rollback restored 1 file each run. Uninstall left no managed marker each run.

### `install_wall_clock_seconds` spread

| Harness | Min (s) | Mean (s) | Max (s) | Spread (s) | Setup failures (total) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| claude-code | 0.0789 | 0.0952 | 0.1177 | 0.0388 | 0 |
| codex | 0.0765 | 0.0828 | 0.0862 | 0.0097 | 0 |
| opencode | 0.0784 | 0.0791 | 0.0795 | 0.0011 | 0 |

## Manual configuration steps (installer does not perform)

Required manual configuration observed: `0` per run. Optional integrations: `3` per run. The installer reported, but did not perform, the three optional actions; the `PATH` prerequisite was already satisfied in the measured environment.

Prerequisite checks (already satisfied, not counted as manual actions):

1. Harness CLI on `PATH`. Already true for all three harnesses; no action was taken, so it does not add to `manual_config_steps`. The installer only symlinks skills and shared assets under `<home>/.agents/agent-kit/`; it does not change `PATH`.

Optional integrations, counted separately and excluded from `manual_config_steps`:

1. Merge the opt-in hook snippet into the harness config. `--with-hooks` reported one snippet per harness with the note: "Review and merge into your harness config explicitly; installer does not rewrite MCP or plugin settings." No config file was edited.
2. Configure MCP servers manually. The installer does not rewrite MCP settings.
3. Configure plugins manually. The installer does not rewrite plugin settings.

## Clarifications required from the README

Clarification questions asked during the measured runs: `0`. Documentation gaps: `3`. These gaps were resolved from the apply JSON and CLI help, not by asking a person, so they do not count as `clarifications_required`.

1. Where to get the `<timestamp>` for `--rollback`? The README shows the placeholder but not how to discover the value; it was resolved from the apply JSON `timestamp` field and the `<home>/.agents/backups/` directory name.
2. Does `--with-hooks` write harness config? The installation section does not mention this flag; CLI help and the reported note show it only reports a snippet that must be merged manually.
3. Which flags keep writes inside a temporary HOME? `--home` (plus `--backup-root` / `--ownership-file`) is absent from the installation section but was needed to avoid touching real global config.

## Setup failures

Definition: a non-zero exit, a missing undocumented prerequisite, or an unwritable harness file; each failure records its command, exit code, and a one-line error.

Total: `0`. All 45 step invocations exited `0`. No missing prerequisite and no unwritable harness file was observed. Per harness total: claude-code `0`, codex `0`, opencode `0`. No failure command or error line to record.

## Time to first task — status and limitations

Status: **pending authorization**. `time_to_first_task_seconds` is omitted from the JSON run records; no value was fabricated.

When authorized, measure it with the fixed first task and timer start defined in `evals/README.md`, one run per harness. This requires explicit approval for live model usage; it was not performed.

## Limitations

- No live model session ran. No harness CLI was invoked; binaries were only checked for presence on `PATH`. `model` and `reasoning_effort` are `none`, and `harness_version` is `n/a` because no version string was captured.
- Only the `--apply` step is timed into `install_wall_clock_seconds`; the other four steps are recorded separately.
- Each run used an empty HOME. Existing user content, collisions, and foreign installs were not measured.
- The sample size is preliminary (`evals/README.md`); spread is reported instead of a point estimate.
- No MCP server, plugin, hook, or harness config was installed or edited. `manual_config_steps` counts actions actually required in the measured environment (0); optional integrations and documentation gaps are recorded separately, and no user-study result is claimed.
- Paths are sanitized to `<tmp>`; storage and privacy rules are in `evals/README.md`.
