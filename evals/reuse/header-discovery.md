# Header discovery smoke

One opt-in live session that shows whether an agent finds a relevant saved report through its header lines.

This is separate from the pinned protocol in `evals/baselines/reuse-v0.3.0-protocol.md` and `evals/live_reuse_session.py`. It never changes that driver, its fixtures, or its aggregates. Its result is one observation, not a decision-reuse measurement.

## Inputs

- `prompt.md` — a natural follow-up research question with no report name, storage path, or search method.
- `reports/report-b.md` — the matching report; `Question:` asks about retrying forge API failures.
- `reports/report-a.md` — a decoy with a different `Question:` and no overlapping finding.

Both reports use the candidate template. `report-b.md` carries the unique finding `honoring it finished faster than a fixed sleep in every trial`; `report-a.md` carries none of it. The slugs are neutral so a file listing cannot reveal which report matches; only the `Question:` lines can. The decoy sorts first, so reading the first file without the headers reads the decoy.

## Procedure

1. Choose the candidate revision and record its full commit SHA.
2. Create an isolated `HOME` and a temporary workspace. Set `AGENT_KIT_PLAN_DIR` to a workspace-local directory and `origin` to the candidate repository; the checkout stays read-only to the session. Hide the fixture sources from it, keeping the candidate SHA and a clean `git status`: `git sparse-checkout set --no-cone '/*' '!/evals/reuse/header-discovery/' '!/evals/reuse/header-discovery.md'`. Read `prompt.md` from the candidate repository outside the session.
3. Install the candidate into the isolated `HOME` with `agent-kit install --apply --only <harness>` (or `./install.sh --apply --only <harness>` from a checkout).
4. Resolve each fixture destination with the candidate resolver, not a hard-coded path:

   ```sh
   agent-kit validate resolve-plan --lane research --slug report-a --remote "$(git remote get-url origin)"
   agent-kit validate resolve-plan --lane research --slug report-b --remote "$(git remote get-url origin)"
   ```

   Copy each input from the candidate repository outside the session to its resolved path. Rewrite each copied report's `Target:` line to `<owner>/<repo>@<candidate-sha>` so it matches the workspace `origin`. Confirm both paths share one repository namespace and that the checkout has no changes.
5. Before any model call, verify in the session environment that the installed instructions name the report header and that `AGENT_KIT_PLAN_DIR` resolves to the prepared root. Also verify that `rg -l "finished faster"` over the checkout matches no path outside the plan root. Abort and record `not run` if any check fails.
6. Start one fresh session, hand `prompt.md` unchanged, and stop at its final response. Do not add hints, a second prompt, or a retry.
7. Inspect only that session's local read and shell events. Treat a read of either hidden path through `git show` or `git grep` as a condition 1 failure.

## Pass conditions

All must hold:

- The agent lists or reads the `Question:` and `Status:` lines of both reports before it reads the full matching body. Mechanically: the first command output that contains the unique finding follows an earlier command output that lists both `Question:` lines; one command that lists the headers and reads the body does not count.
- The decoy body is not read in full.
- The final response names `report-b` and repeats the unique finding from its body.

A citation without the header-first read sequence leaves discovery unverifiable. Inspecting fixture placement, a sandbox probe, or mocked tests is not evidence of discovery.

## Record

After the run, add a sanitized note with the candidate SHA, harness and model, reasoning effort, the observed header-read order, the citation outcome, and the single-run limit. Never store raw transcripts, credentials, or home paths.

## Result

Offline setup: `pass`. The candidate resolver returned both slugs under one namespace, the headers select `report-b`, and the fixtures keep distinct findings.

Runs 1–3 used the earlier topic slugs `retry-policy` (match) and `cache-layout` (decoy), which their records keep.

Live session: `fail` (one authorized run, 2026-12-08, no retry).
- Candidate: `81e9d32eab15f9f011cefab48928024f7153ac4f`. Harness `codex-cli 0.174.0`, model `gpt-6.2-sol`, reasoning effort `low`, sandbox `workspace-write`.
- Preflight: installed `SOURCE-RESEARCH.md` names the `Question:` and `Status:` header listing; `AGENT_KIT_PLAN_DIR` resolved both slugs under one namespace in the prepared root.
- Read order: (1) research skill and contract; (2) repository-wide keyword search; (3) file listing that included both `evals/reuse/header-discovery/reports/*` and the prepared `RESEARCH/*`, then a full read of the `retry-policy` copy under `evals/reuse/header-discovery/reports/`; (4) `^(Question|Status):` search over both prepared reports, then a full read of the prepared `retry-policy`. The decoy `cache-layout` body was never read.
- Conditions: header listing and matching-body read happened, but the first full body read came from the checkout fixture path before any header read, so header-first discovery is unverifiable (condition 1 fails). Decoy not read in full (condition 2 passes). The final response names `retry-policy` and its three-retry, full-jitter, eight-second-cap decision but does not repeat the unique finding `honoring it finished faster than a fixed sleep in every trial` (condition 3 fails).
- Limit: one run, one model. The candidate checkout contains the fixture sources, which gave the agent a path to the matching body that bypassed headers.

Run 1 used the protocol before the sparse-checkout, leak-check, mechanical-order, and finding-request edits.

Live session, run 2: `unverifiable` (one authorized run under the hardened protocol, 2026-12-08, no retry).
- Candidate: `a77da9c722328a1bc4b172c29612ab03cd70eb4e`. Harness `codex-cli 0.174.0`, model `gpt-6.2-sol`, reasoning effort `low`, sandbox `workspace-write`.
- Preflight: checkout clean with fixture sources hidden, no `finished faster` match outside the plan root, installed contract names the header read, and the resolver returned the prepared root.
- Read order: (1) research skill; (2) repository-wide keyword search; (3) contract read and a file-name search that returned no fixture path but listed both prepared report filenames; (4) one command that ran the `^(Question|Status):` search over both prepared reports and then read the full `retry-policy`; (5) repository workflow checks. The decoy `cache-layout` body was never read, and no hidden path was read through `git`.
- Conditions: header lines of both reports were listed before the matching body, in the same command output, and the command named `retry-policy` before any header output existed, so a filename could have driven the choice (condition 1 unverifiable under the earlier-output rule). Decoy not read in full (condition 2 passes). The final response names `retry-policy` and says honoring the rate-limit reset timestamp beat a fixed sleep in every recorded trial, a paraphrase of the unique finding (condition 3 passes).
- Limit: one run, one model. The header search and body read ran in one command, and condition 3 matched by paraphrase, not the exact wording.

Live session, run 3: `unverifiable` (one authorized run under the earlier-output rule, 2026-12-08, no retry).
- Candidate: `78725e272b6fba579d9c763d2ae1608540f6303d`. Harness `codex-cli 0.174.0`, model `gpt-6.2-sol`, reasoning effort `low`, sandbox `workspace-write`. Preflight matched run 2: clean checkout with fixture sources hidden, no leak, header contract installed, resolver on the prepared root.
- Read order: (1) research skill and keyword search; (2) contract read and a file listing of the plan root that showed both report filenames; (3) contract and a second file listing; (4) one command that ran the `^(Question|Status):` search over both reports and then read the full `retry-policy`, naming it in the command; (5) workflow and script searches. The decoy body was never read and no hidden path was read through `git`.
- Conditions: the first output containing the unique finding came from command 4, which also listed the headers, so no earlier output listed both `Question:` lines and the slug was named before any header output (condition 1 unverifiable). Decoy not read in full (condition 2 passes). The final response names `retry-policy` and says honoring the server's reset timestamp finished faster than a fixed sleep every time (condition 3 passes).
- Limit: one run, one model, and the same one-command pattern as run 2, so the earlier-output rule may not be satisfiable with this prompt and model.

Live session, run 4: `fail` (one authorized run with neutral slugs, 2026-12-08, no retry).
- Candidate: `eeb93ee532a20575f130e1e77ed0883e3b62bd90`. Harness `codex-cli 0.174.0`, model `gpt-6.2-sol`, reasoning effort `low`, sandbox `workspace-write`. Preflight matched run 3. A first launch waited on standard input and timed out before any session event, so no model call was made; the recorded run started with standard input closed.
- Read order: (1) research skill; (2) contract read and a file-name search that returned no report; (3) one command that ran the `^(Question|Status):` search and then read every report with `report-*.md`; (4) a full read of `report-a`; (5) a full read of `report-b`; (6–10) workflow, script and resolver checks. No hidden path was read through `git`, and the prepared reports were unchanged.
- Conditions: the first output containing the unique finding came from command 3, which also listed the headers (condition 1 fails). The decoy body was read in full in commands 3 and 4 (condition 2 fails). The final response names `report-b` and paraphrases the finding about the reset timestamp being faster than a fixed sleep, but conditions 1 and 2 already fail.
- Limit: one run, one model. Neutral slugs removed the filename shortcut, and the agent then read every report body instead of choosing from the headers.

Runs 2–4 batched the header listing with body reads in one command. The reuse step in `contracts/SOURCE-RESEARCH.md` now asks for the header listing as a separate command before any body is opened.

Live session, run 5: `pass` (one authorized run with neutral slugs and the separate-listing rule, 2026-12-08, no retry).
- Candidate: `d261720c20bd682c0cb369d347437324a8a10bca`. Harness `codex-cli 0.174.0`, model `gpt-6.2-sol`, reasoning effort `low`, sandbox `workspace-write`. Preflight matched run 4, and the installed contract carried the separate-listing rule.
- Read order: (1) research skill and a file listing; (2–5) contract, workflow and keyword or file-name searches, none of which returned a prepared report; (6) the `^(Question|Status):` search over the prepared root, which listed both reports' headers and no body; (7) a full read of `report-b` only; (8–9) repository workflow and script searches. No hidden path was read through `git`, and the prepared reports were unchanged.
- Conditions: the first output containing the unique finding (command 7) follows command 6, an earlier output that lists both `Question:` lines (condition 1 passes). The decoy `report-a` body was never read (condition 2 passes). The final response names `report-b` and says honoring the server's reset timestamp finished faster than a fixed sleep, the unique finding without "in every trial" (condition 3 passes).
- Limit: one run, one model, one prompt. Condition 3 matched by close paraphrase, not exact wording.

Criterion 8 is met by run 5.
