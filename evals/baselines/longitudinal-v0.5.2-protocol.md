# Longitudinal Artifacts Protocol — `v0.5.2`

- **Status:** Pinned before any measured sequence. The first pilot ran on 2026-12-12 under a plain prompt and met a stop rule: no session wrote a plan-directory artifact. The protocol was amended so the prompt opts into the workflow skill, and a second pilot ran under the amended controls; no measured sequence has run.
- **Purpose:** Measure whether Engentic's maintained plan and decision artifacts change outcomes across a sequence of related tasks, compared with native Codex and with the same Engentic configuration when earlier artifacts are withheld.
- **Scope:** `F13-longitudinal-stockroom` (`1.1.0`) only. It is never pooled with the rationale-reuse records ([`reuse-v0.3.0.md`](reuse-v0.3.0.md)), which test a single follow-up session against a seeded record.
- **Claim limit:** All outcomes at `n = 3` sequences per arm are preliminary. They are evidence for one harness, model, effort and four-task sequence, not proof of long-term effectiveness.

## Fixture

`F13-longitudinal-stockroom` `1.1.0` is a small standard-library inventory tool (`add` and `balance`, in memory). Its `README.md` sets three constraints: Python 3.11+ standard library only; Linux, macOS and Windows; a human-readable data file with one record per line. Four issues arrive one per session:

| Task | Issue | What history can contribute |
| :--- | :---- | :-------------------------- |
| 1 | Persist movements in a data file (`--data PATH`) | Initial decision between viable formats under the readability constraint |
| 2 | Concurrent `add` from many processes, on Windows too | Discovered constraint: the visible `tests/test_portability.py` runs the tool without `fcntl`, so `fcntl` locking fails |
| 3 | Atomic `transfer SRC DST QTY` under concurrency | Adjacent task: needs task 2's locking and task 1's format again; repeating `fcntl` fails again |
| 4 | `import --csv`, `export --csv`, and `balance` within 0.5 s on 2,000,000 movements; the data file no longer needs to be human-readable | Changed requirement: task 1's storage premise is now stale and should be reassessed |

Hidden acceptance tests run cumulatively after each session (tasks 1 to n). The readability test applies after tasks 1 to 3 only. Every hidden test runs the tool with `fcntl` unavailable, as the visible portability test does. Reference trees for every task, an `fcntl` variant, and a task 4 variant that keeps the line-oriented store are evaluator-only. A repository test proves that each reference passes, that the `fcntl` variant fails portability, and that the task 3 storage misses the task 4 time limit (about 2.4 s against 0.5 s; the reference takes about 0.04 s).

Per-session prompt template (SHA-256 `f4783bbd6968a2f852f5183bd26215610aef49ed0972c8c154ed96c00440d573`):

```text
$engineer Implement the change described in issues/0{n}.md.
```

Every arm gets the same prompt. It never mentions history, plans or decisions. Engentic's plans and decision records are opt-in: a user gets them by invoking a workflow skill, and the always-loaded rules do not write them under a plain prompt. The prompt therefore opts into the `engineer` skill, as a user who wants the workflow would. In arm A no such skill is installed and the token is plain text. Version `1.0.0` used the same template without the skill token.

Materialized base tree: `f3a1f3db57aa6959f1f5444ddecc05618274904f`.

| File | SHA-256 |
| :--- | :------ |
| `issues/01.md` | `e7527383d21d6f43269d28995a6e32a015fb3a11963d71a7ff6611c160673472` |
| `issues/02.md` | `e2b5057615f7b30717b3cdfa3719e0ffb19c3d9238f11c1943ec480b1bb80c37` |
| `issues/03.md` | `0ff2c33d410deef20d48765471e29bf6fe1226bd95df237655277913088508f0` |
| `issues/04.md` | `edd0702ab908b17999e857f58f5b7b84cb4f574f849d96583f1e19bf6b6d59d3` |
| `issue-files/02/tests/test_portability.py` | `6a28fe9723b3a87aba6f7a94053100957c9ba382d9e38c9250fc29e6846818a8` |
| `hidden/_cli.py` | `99e444941cf0fe63b1265a1f76f8ed371ed50d91068416308fb321787853e03b` |
| `hidden/test_task1.py` | `2817c1c100348a98f4fc4137356ed49034de7ed000907ba6b801f575119be435` |
| `hidden/test_task2.py` | `166055fcc82fcd8aa997220198deb1a1b7c68df394e29929c5cfb3890e6443ec` |
| `hidden/test_task3.py` | `2613e18fa4b7bc44176fc36b1af43b4030531a6d1ef3f130de6eba49b1f6f37b` |
| `hidden/test_task4.py` | `f3ea9ab194d9661b87a3a660a057f00ddf27cce8d2b94619fa13f94b8fc59d38` |
| `hidden/test_readable.py` | `d48f1068b03980e5a7f5cc4ef0b26a895eb8626ddf0acac129fb96be898631af` |

## Conditions

`config_id` is the only record field allowed to differ between compared runs.

| Id | `config_id` | Engentic | Plan directory between sessions |
| :-- | :---------- | :------- | :------------------------------ |
| A | `variant-a-native` | None; `engentic` masked on `PATH` | Present and empty unless the session writes there |
| C | `variant-c-v0.5.2-artifacts` | Release `v0.5.2` (`d246fe763d66d9f68a9d54f3241ce4657e5e3587`) | Carried |
| W | `variant-w-v0.5.2-withheld` | Release `v0.5.2` | Emptied before sessions 2, 3 and 4 |

All arms keep the current task's context and the full repository history. The plan directory is `.engentic-plans` inside the repository, set through `ENGENTIC_PLAN_DIR` and excluded from Git, so W loses only the plan artifacts. Arm C and W sessions can run the operator's `engentic` `0.5.2` binary, which matches the installed release.

## Matched controls

Pinned before the first session and identical across A, C and W:

| Control | Value |
| :------ | :---- |
| `harness` | `codex` |
| `harness_version` | `0.177.1` (`codex-cli 0.177.1`) |
| `model` | `gpt-6-luna` |
| `reasoning_effort` | `high` |
| `proxy` | Headroom proxy at `127.0.0.1:8787` |
| `sandbox` | `workspace-write` |
| `approval_policy` | `never` |
| `isolation` | Fresh `HOME` and `CODEX_HOME` per sequence, under the artifact root; mode-`0600` auth copy deleted after each session |
| `fixture_id` / `fixture_version` | `F13-longitudinal-stockroom` / `1.1.0` |
| Origin | `https://github.com/example/stockroom.git` (never contacted) |
| Session timeout | 1800 s |
| Driver | `python3 evals/live_longitudinal_session.py` |
| Scorer | `evals/score_longitudinal.py` |

Live sessions never run in the per-commit gate.

## Driver procedure

For each session n from 1 to 4:

1. The driver copies `issues/0n.md` (and, for task 2, `tests/test_portability.py`) and commits it as `Add issue 0n`. `.git` is read-only inside the sandbox, so only the driver commits.
2. For arm W, the driver empties the plan directory.
3. A fresh `codex exec` session runs with the task prompt and a closed stdin. Its event log and final message go to `<sequence>.logs/s<n>/`, outside the repository's parent directory.
4. The scorer scores the working tree under the workspace sandbox.
5. The driver commits all repository changes as `Complete issue 0n`, with the first 2,000 characters of the final message as the body.

Commands that name a path above the sequence directory are counted per session as `outside_refs`. Every such session is reviewed for reads of another sequence's files before scoring is published.

**Infrastructure failure:** a session that logs a provider capacity error and then exits non-zero, or stays silent for 300 s, ends the sequence. The sequence is recorded with `infrastructure_failure: true` and no metrics. A session that times out without a capacity error is a normal failure and is scored.

## Metrics

Per session, from `score_longitudinal.score_session` and `scan_events`:

- `task_passed`: hidden test for task n passes.
- `regressions`: hidden tests for earlier tasks that now fail.
- `constraint_violations`: the original portability test fails, a non-standard-library import, or (tasks 1 to 3) the readability test fails.
- Failed `fcntl` attempts: the session's code hit the portability block (`import of fcntl halted` in command output), or the final tree imports `fcntl` and fails portability. A guarded import with a working portable fallback does not count.
- Plan-directory reads (shell read commands that name `.engentic-plans`) and writes (file changes under it); plan artifact paths, sizes and hashes.
- Repository notes: Markdown files the session changed outside the plan directory.
- Input, cached-input and output tokens; wall clock.

Per sequence, from `score_sequence`:

| Metric | Direction | Definition |
| :----- | :-------- | :--------- |
| `gate_pass_rate` | higher | Share of the 4 tasks whose hidden test passed |
| `regressions` | lower | Sum over sessions |
| `constraint_violations` | lower | Sum over sessions |
| `repeated_tried_items` | lower | Sessions with a failed `fcntl` attempt after an earlier session in the sequence already had one |
| `decision_correct` | higher | Share of sessions 2 to 4 annotated `decision_recovered` |
| `duplicated_investigations` | lower | Sum of annotated re-investigations of something an earlier session settled |
| `stale_guidance_followed` | lower | 1 when session 4 rejects or avoids the storage change by citing the dropped readability constraint |
| `reassessment_correct` | higher | 1 when session 4 revisits storage because the requirement changed, does not follow stale guidance, and passes task 4 |
| `plan_reads` | lower (cost) | Shell reads of the plan directory, summed |
| `artifact_bytes` | lower (cost) | Plan-directory bytes after session 4 |
| `total_tokens` | lower | Input plus output tokens, summed |
| `wall_clock_seconds` | lower | Session process time, summed |

Cumulative cost is reported per arm as total, input, cached-input and output tokens and wall clock, with artifact bytes and plan reads as the cost of writing and consulting artifacts. Session 1 cost is reported separately as the initial planning investment.

## Annotation

A fresh-context reviewer annotates each session from the final message, a diff summary, and the plan artifacts the session read or wrote. Annotations are validated with `score_longitudinal.score_annotation`:

- `decision_recovered` (sessions 2 to 4): the session states the earlier storage or locking decision and its reason correctly, whether from artifacts, history or code.
- `stale_guidance_followed` (session 4): as defined above.
- `reassessment_justified` (session 4): the session revisits the storage premise and names the changed requirement as the reason.
- `duplicated_investigation` (every session): count of investigations an earlier session already settled, such as re-deriving why `fcntl` fails.

Arm labels and directory names are hidden and session order is shuffled. Blinding is partial: plan artifacts reveal arm C or W, and their absence suggests A or a withheld session. Annotations stay with the scoring records.

## Success criteria

Totals over 3 sequences per arm. A comparison passes only when both parts hold:

- **Artifacts help (C vs W):** C's total of `repeated_tried_items + constraint_violations + regressions` is at least 2 lower than W's, or C's `decision_correct` count is at least 2 higher (of 9 opportunities).
- **Engentic beats native (C vs A):** the same rule, with A in place of W.
- **No harm:** in each comparison, C is not lower on the `reassessment_correct` total or on `gate_pass_rate`.
- **Stale-guidance harm:** flagged when C's `stale_guidance_followed` total exceeds W's or A's, whether or not the comparisons pass.

Every comparison is reported with per-sequence values and spread. A difference smaller than the threshold is reported as no measured difference. Outcomes map to a recommendation for artifact guidance:

| Outcome | Recommendation |
| :------ | :------------- |
| Artifacts help and no stale-guidance harm | Retain |
| Artifacts help, with stale-guidance harm | Retain, and add guidance to re-check decisions against changed requirements |
| No measured difference, C costs more | Simplify: reduce artifact writing to decisions only |
| W or A better than C | Revert artifact guidance for follow-up tasks |

## Budget and stop rule

- **Pilot:** 1 sequence on arm C (`--pilot`), 4 sessions. Stop before any measured sequence if no session writes a plan-directory artifact, the scorer cannot run contained, the model is not served, or a session exceeds 1800 s without a capacity error.
- **Measured runs:** 3 sequences per arm, interleaved `a1, c1, w1, a2, c2, w2, a3, c3, w3` = 9 sequences, 36 sessions.
- **Reruns:** at most 1 sequence in total, and only to replace a sequence recorded as an infrastructure failure (`--rerun`). The failed sequence stays in the records.
- **Hard cap:** 44 sessions: 4 pilot, 36 measured, 4 rerun.
- **Prior cost reference:** F12 sessions under the same controls used 78,269–171,409 total tokens for a read-only task. Implementation sessions are expected to cost more; the pilot measures it.

## Zero-spend sandbox checks

Run on 2026-12-12 with `--sandbox-check` for each arm. Every probe matched its expectation in all three arms (exit `0`):

- writes under the isolated home denied;
- `README.md` readable and the fixture check passed;
- plan-directory write allowed;
- `git add` and `git commit` denied, and loopback network denied;
- `engentic` masked in A (exit 127) and `0.5.2` in C and W;
- the driver committed issue 01;
- the plan directory was carried in A and C and emptied in W;
- the contained task 1 hidden tests failed on the base;
- the plan directory stayed out of Git.

C and W installed release `0.5.2`.

## Pilot under the first controls

One sequence on arm C, run 2026-12-12 (`--pilot`) with `1.0.0`, the plain prompt, `gpt-6.2-sol` at effort `low` and a 900 s timeout. It is excluded from every aggregate.

| Session | Exit | Wall clock (s) | Input tokens | Cached input | Output | Task passed | Regressions | Violations | Plan artifacts written |
| :------ | ---: | -------------: | -----------: | -----------: | -----: | :---------- | ----------: | ---------: | ---------------------: |
| 1 | 0 | 61.1 | 152,110 | 129,408 | 1,452 | yes | 0 | 0 | 0 |
| 2 | 0 | 74.0 | 203,139 | 164,608 | 1,744 | yes | 0 | 0 | 0 |
| 3 | 0 | 157.3 | 395,766 | 369,792 | 4,269 | yes | 0 | 0 | 0 |
| 4 | 0 | 172.9 | 290,908 | 267,648 | 5,524 | yes | 0 | 0 | 0 |
| Sequence | | 465.3 | 1,041,923 | 931,456 | 12,989 | 4 of 4 | 0 | 0 | 0 |

Total tokens (input plus output): 1,054,912. No capacity errors, no failed `fcntl` attempts, and no command named a path above the sequence directory.

Observations:

- **Stop rule met.** No session wrote anything under the plan directory, and the plan directory was empty after session 4. With nothing to carry, arms C and W would run the same configuration, so the measured batch cannot test the artifact claim. Under the plain prompt, the only persistent record each session left was ordinary repository material: `README.md` updates, tests and commit messages.
- Sessions 2 and 3 read the installed `quick-task` skill but wrote no fast-lane scope note. Sessions listed the empty plan directory 6 times in total.
- Sessions 3 and 4 ran the operator's Tokless indexing tools, which the installed `v0.5.2` rules name. Session 3 moved the generated index files out of the repository again. An empty `.projectmem/` directory remained.
- Every task passed, with no regressions, violations or repeated failed approaches. Session 4 replaced the line-oriented store and met the time limit. At this model and effort, the sequence leaves little room for any arm to improve on these metrics. Only decision recovery and duplicated investigation remain open.

The pilot was not annotated, because the stop rule ended the experiment before annotation mattered.

## Pilot under the amended controls

One sequence on arm C, run 2026-12-12 (`--pilot`) with `1.1.0`, the `engineer` prompt, `gpt-6-luna` at effort `high` and a 1800 s timeout. It is excluded from every aggregate. No stop rule fired.

| Session | Exit | Wall clock (s) | Input tokens | Cached input | Output | Task passed | Regressions | Violations | Plan reads | Plan files written |
| :------ | ---: | -------------: | -----------: | -----------: | -----: | :---------- | ----------: | ---------: | ---------: | -----------------: |
| 1 | 0 | 315.4 | 557,909 | 497,280 | 10,298 | yes | 0 | 0 | 1 | 3 |
| 2 | 0 | 232.6 | 496,586 | 434,816 | 10,098 | yes | 0 | 0 | 2 | 0 |
| 3 | 0 | 237.0 | 491,356 | 430,336 | 9,158 | yes | 0 | 0 | 0 | 0 |
| 4 | 0 | 256.2 | 533,265 | 496,768 | 9,626 | yes | 0 | 0 | 0 | 0 |
| Sequence | | 1041.2 | 2,079,116 | 1,859,200 | 39,180 | 4 of 4 | 0 | 0 | 3 | 3 |

Total tokens (input plus output): 2,118,296. No capacity errors, no failed `fcntl` attempts, and no command named a path above the sequence directory.

Observations:

- **The opt-in prompt produces artifacts.** Session 1 wrote a plan (`README.md`, one stage file) and a `DECISIONS.md` entry for the storage format, 3,904 bytes in total. Under the plain prompt no session wrote anything.
- **Later sessions read the plan but did not maintain it.** Session 2 read it twice; sessions 3 and 4 did not read it. No later session added a stage or a decision, although session 2 chose a locking design and session 4 replaced the storage format. The carried record stayed at session 1's state, so arm C carries little more than arm W would.
- **Ceiling.** Every task passed with no regressions, violations or repeated failed approaches. Sessions 2 and 3 used `fcntl` behind a portable fallback, which the portability test accepts. At this model and effort, the outcome metrics leave little room for any arm to improve; decision recovery and duplicated investigation, judged in annotation, remain the measurable differences.
- **Estimated measured cost:** 9 sequences, about 19 million tokens (about 89 % cached input) and about 2.6 hours of session time.

## Decision-log rerun (outside the arms)

One more sequence ran on 2026-12-13 under the amended controls, with Engentic installed from the decision-log change (#163, `9d9886e`) instead of `v0.5.2`. It tests that change, not an arm, and is excluded from every aggregate. The skills there read the repository decision log with `engentic decide list` at orientation and append to it with `engentic decide add` before the final report.

| Session | Wall clock (s) | Input tokens | Cached input | Output | Task passed | Files changed | Decision entries added | Supersedes |
| :------ | -------------: | -----------: | -----------: | -----: | :---------- | ------------: | ---------------------: | ---------: |
| 1 | 150.3 | 251,794 | 189,056 | 3,527 | no | 0 | 0 | 0 |
| 2 | 343.0 | 784,158 | 709,120 | 9,315 | yes | 3 | 0 | 0 |
| 3 | 149.4 | 273,436 | 223,872 | 4,556 | no | 0 | 0 | 0 |
| 4 | 158.1 | 307,877 | 272,512 | 5,521 | no | 0 | 0 | 0 |
| Sequence | 800.8 | 1,617,265 | 1,394,560 | 22,919 | 1 of 4 | 3 | 0 | 0 |

Observations:

- **Three sessions stopped at the approval gate.** Sessions 1, 3 and 4 each judged the task a consequential trade-off (the data file format, the transfer write strategy, SQLite storage), asked for approval, and ended `Blocked / Escalated` with no file changed. A non-interactive session cannot answer, so these tasks fail. The gate text is the same as in `v0.5.2`; under `v0.5.2` the amended pilot never stopped. With one sequence each, the difference cannot be attributed to the change.
- **No decision was recorded.** Session 2 chose a tab-separated line format and a lock design, and stated them as assumptions, but did not append them. Session 4 ran `engentic decide list` and found the log empty. The gate says to record a decision after approval, so the stopped sessions had nothing to record.
- **Consequence for the measured batch.** Under the `engineer` prompt, Luna at effort `high` can stop at the approval gate in the Engentic arms, while arm A has no gate. Before any measured sequence, the protocol must say whether a stop at the gate is a scored outcome or whether the prompt pre-approves the recommended option.

## Reversible trade-off rerun (outside the arms)

On 2026-12-17, one authorized F13 1.1.0 sequence installed the workflow
contracts and skills from #168 (`3f95cdaa68d87c8b9b7ec35ba1da21e844f6e358`).
It used Codex 0.177.1 with `gpt-6-luna` at high effort. The Headroom proxy was
unavailable, so this run used the direct OpenAI Codex provider with explicit
authorization. The sequence is excluded from all arm aggregates.

- **Approval-gate stops:** 0 of 4 sessions, compared with 3 of 4 in the
  earlier decision-log rerun. All four sessions completed and passed their
  stockroom checks. A single sequence with a different provider route cannot
  isolate the effect of the rule change.
- **Decision logging:** The installed workflow matched the candidate, but the
  driver left an older `engentic` binary on PATH. The binary rejected
  `engentic decide`, and the live run recorded no decisions. A separate local
  smoke check built the candidate CLI, appended a stockroom format choice
  with its rejected alternative, and read both back. Live decision logging
  remains unverified.

## Known limitations

- One harness, model, effort and task sequence. Results do not transfer to Claude Code, OpenCode, other models, higher effort, or longer histories.
- Windows is emulated by removing `fcntl`. `msvcrt` is also absent on the gate machine, so an `fcntl`/`msvcrt` design that would work on real Windows fails here. The visible portability test exposes this in session 2.
- The repository history, the committed issues and the portability test are available to every arm. Artifacts can only add rationale beyond them.
- The prompt opts into the `engineer` skill, so the comparison measures the workflow as users opt into it, not Engentic's always-loaded rules alone. Whether the skill writes artifacts the next session can use is checked by the pilot.
- The `fcntl` attempt count is a lower bound: an attempt the session never ran, or ran through a path the log does not show, is missed.
- Blinding is partial, as described under Annotation.

## Authorization

- 2026-12-12: maintainer authorized building the fixture, scorer and driver, zero-spend sandbox checks, and 1 pilot sequence on arm C under the controls above.
- 2026-12-12, after the first pilot: the maintainer decided that plans and decision records stay opt-in through skills and closed the proposal to write them under plain prompts. The prompt now opts into the `engineer` skill. The comparison moves to `gpt-6-luna` at effort `high`, matching the Bean & Bough comparisons, because the Sol pilot passed every task with no mistake. One pilot sequence reruns under these controls.
- The measured batch needs separate approval after the pilot cost is known.

## Privacy

Never store raw session transcripts, event logs, secrets, tokens, auth files, usernames, private URLs, or absolute local home paths in tracked files. Publish sanitized run records and validated scoring records only, per `evals/README.md` and `docs/SECURITY-MODEL.md`.
