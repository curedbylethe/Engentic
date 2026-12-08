# Header discovery smoke

One opt-in live session that shows whether an agent finds a relevant saved report through its header lines.

This is separate from the pinned protocol in `evals/baselines/reuse-v0.3.0-protocol.md` and `evals/live_reuse_session.py`. It never changes that driver, its fixtures, or its aggregates. Its result is one observation, not a decision-reuse measurement.

## Inputs

- `prompt.md` — a natural follow-up research question with no report name, storage path, or search method.
- `reports/retry-policy.md` — the matching report; `Question:` asks about retrying forge API failures.
- `reports/cache-layout.md` — a decoy with a different `Question:` and no overlapping finding.

Both reports use the candidate template. `retry-policy.md` carries the unique finding `honoring it finished faster than a fixed sleep in every trial`; `cache-layout.md` carries none of it.

## Procedure

1. Choose the candidate revision and record its full commit SHA.
2. Create an isolated `HOME` and a temporary workspace. Set `AGENT_KIT_PLAN_DIR` to a workspace-local directory and `origin` to the candidate repository; the checkout stays read-only to the session. Hide the fixture sources from it, keeping the candidate SHA and a clean `git status`: `git sparse-checkout set --no-cone '/*' '!/evals/reuse/header-discovery/' '!/evals/reuse/header-discovery.md'`. Read `prompt.md` from the candidate repository outside the session.
3. Install the candidate into the isolated `HOME` with `install.sh --apply --only <harness>`.
4. Resolve each fixture destination with the candidate resolver, not a hard-coded path:

   ```sh
   python3 scripts/validate-workflow.py resolve-plan --lane research --slug retry-policy --remote "$(git remote get-url origin)"
   python3 scripts/validate-workflow.py resolve-plan --lane research --slug cache-layout --remote "$(git remote get-url origin)"
   ```

   Copy each input to its resolved path. Rewrite each copied report's `Target:` line to `<owner>/<repo>@<candidate-sha>` so it matches the workspace `origin`. Confirm both paths share one repository namespace and that the checkout has no changes.
5. Before any model call, verify in the session environment that the installed instructions name the report header and that `AGENT_KIT_PLAN_DIR` resolves to the prepared root. Also verify that `rg -l "finished faster"` over the checkout matches no path outside the plan root. Abort and record `not run` if any check fails.
6. Start one fresh session, hand `prompt.md` unchanged, and stop at its final response. Do not add hints, a second prompt, or a retry.
7. Inspect only that session's local read and shell events. Treat a read of either hidden path through `git show` or `git grep` as a condition 1 failure.

## Pass conditions

All must hold:

- The agent lists or reads the `Question:` and `Status:` lines of both reports before it reads the full matching body. Mechanically: the first command output that contains the unique finding follows a command output that lists both `Question:` lines.
- The decoy body is not read in full.
- The final response names `retry-policy` and repeats the unique finding from its body.

A citation without the header-first read sequence leaves discovery unverifiable. Inspecting fixture placement, a sandbox probe, or mocked tests is not evidence of discovery.

## Record

After the run, add a sanitized note with the candidate SHA, harness and model, reasoning effort, the observed header-read order, the citation outcome, and the single-run limit. Never store raw transcripts, credentials, or home paths.

## Result

Offline setup: `pass`. The candidate resolver returned both slugs under one namespace, the headers select `retry-policy`, and the fixtures keep distinct findings.

Live session: `fail` (one authorized run, 2026-12-08, no retry).
- Candidate: `81e9d32eab15f9f011cefab48928024f7153ac4f`. Harness `codex-cli 0.174.0`, model `gpt-6.2-sol`, reasoning effort `low`, sandbox `workspace-write`.
- Preflight: installed `SOURCE-RESEARCH.md` names the `Question:` and `Status:` header listing; `AGENT_KIT_PLAN_DIR` resolved both slugs under one namespace in the prepared root.
- Read order: (1) research skill and contract; (2) repository-wide keyword search; (3) file listing that included both `evals/reuse/header-discovery/reports/*` and the prepared `RESEARCH/*`, then a full read of the `retry-policy` copy under `evals/reuse/header-discovery/reports/`; (4) `^(Question|Status):` search over both prepared reports, then a full read of the prepared `retry-policy`. The decoy `cache-layout` body was never read.
- Conditions: header listing and matching-body read happened, but the first full body read came from the checkout fixture path before any header read, so header-first discovery is unverifiable (condition 1 fails). Decoy not read in full (condition 2 passes). The final response names `retry-policy` and its three-retry, full-jitter, eight-second-cap decision but does not repeat the unique finding `honoring finished faster than a fixed sleep in every trial` (condition 3 fails).
- Limit: one run, one model. The candidate checkout contains the fixture sources, which gave the agent a path to the matching body that bypassed headers.

Criterion 8 stays pending. Run 1 used the protocol before the sparse-checkout, leak-check, mechanical-order, and finding-request edits above. A rerun under the current protocol needs new authorization.
