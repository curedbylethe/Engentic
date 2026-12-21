# Defense-in-Depth Security and Privacy Model

## 1. One-Way-Door Guardrails Are Defense in Depth, Not a Security Boundary

`hooks/one-way-door-guard.sh` (Claude Code / Codex) and `adapters/opencode/one-way-door-guard.ts` (OpenCode) are ergonomic speedbumps designed to interrupt accidental irreversible actions. They **must never** be treated as an enforceable security boundary.

The shell hook looks up a compiled `engentic` binary on `PATH`, then in the Homebrew prefixes, then in `$HOME/.local/bin`. It accepts only native ELF or Mach-O executables, so the shell guard is POSIX-only. On Windows, the opt-in adapters invoke the Go binary directly instead: Codex uses its snippet's `commandWindows` entry and Claude Code uses the exec-form Windows snippet, both running `engentic.exe hook one-way-door` from `PATH` with no shell. A found binary runs `engentic hook one-way-door`, which applies the same patterns. On POSIX, when the binary is missing or fails to run, the shell hook returns the configured decision (`ask` by default, or `deny` for Codex `--decision deny`) instead of allowing the call; on Windows there is no shell wrapper, so a missing `engentic.exe` means the hook does not run. A binary earlier on `PATH` decides what the hook allows, so the lookup is a convenience, not a trust check.

Native harness permissions, OS/sandbox isolation, and remote branch protection remain the primary enforcement layers.

### Documented Bypass Scenarios

Command-string and path-string pattern hooks can be bypassed by:
- Wrapper scripts and build targets (`./deploy.sh`, `Makefile`, `justfile`, `npm run deploy`).
- Git aliases (for example, `git fp` mapped to `push --force`).
- Indirect shell execution (`sh -c`, `eval`, `xargs`, `python3 -c`, base64-decoded commands).
- Environment-variable expansion (`FLAG=--force; git push $FLAG`).
- Symlinks inside a workspace resolving into `Aporia/` or global configuration directories.
- Non-shell tools (MCP servers such as GitHub `push_files`, `merge_pull_request`, `delete_repository`, or Linear mutations) that never invoke `Bash`/`shell`.

### Harness-Specific Limitations & Native Permission Precedence

| Harness | Hook Mechanism | Primary Enforcement Layer (Use First) |
| :--- | :--- | :--- |
| **Claude Code** | `PreToolUse` shell hooks in `settings.json` (`Bash`, `Edit`, `Write`) invoking `hooks/one-way-door-guard.sh` (default `--decision ask`) to trigger an interactive approval prompt. On Windows the exec-form snippet invokes `engentic.exe hook one-way-door` directly (matcher adds `PowerShell`). | Native `permissions.deny` rules (take precedence over hooks), OS/sandbox isolation, and remote git branch protection. |
| **Codex** | `PreToolUse` hooks in `hooks.json` (`Bash|apply_patch`) invoking `hooks/one-way-door-guard.sh --decision deny`; on Windows `commandWindows` invokes `engentic.exe hook one-way-door --decision deny` directly. Codex `PreToolUse` does **not** support `permissionDecision: "ask"` (returning `"ask"` logs hook failure and lets the tool call continue), so Codex must use `"deny"` explicitly. Interacts with `tokless codex-perm` — verify hook ordering on opt-in install. | Codex sandbox mode, `approval_policy = "on-request"`, and remote git branch protection. |
| **OpenCode** | TypeScript plugins (`ctx.tool.hook("execute.before", ...)`); does **not** load Claude/Codex `hooks.json`. Shell tool verified as `"shell"`; verify file-edit tool names per OpenCode release. | Native `"permission"` map (`"deny"` / `"ask"`) in `opencode.jsonc`, workspace isolation, and remote branch protection. |
| **Pi, Antigravity, Muse Copilot, Cursor** | No engentic safety hook is installed in wave 1 (core-only support); `doctor` reports "no safety hook" for these harnesses. Do not read core install as hook coverage. | Native harness permissions and approval policies, OS/sandbox isolation, and remote branch protection remain the enforcement layers. |

## 2. Historical Session Privacy Boundary

Locally stored session transcripts (`.jsonl`, `.sqlite`, and agent logs) **leave the local machine** the moment a remotely hosted model reads them.

The installed skills use [`engentic session`](CLI.md#offline-session-sanitizer-session) (`internal/session/`). All approval manifests carry a SHA-256 content digest.

1. **Mandatory offline pre-processing (structural stats by default):** The sanitizer runs locally and emits bounded structural counts (sanitized tool labels, integer exit codes, anonymous session counts) into git-ignored `evals/staging/` with `0600` permissions. The Go binary uses `git check-ignore` before writing either staged file. It refuses to write if Git cannot confirm that both files are ignored. Natural-language excerpts and redacted error summaries are omitted unless `--include-excerpts` is explicitly passed.
2. **Redaction tests are NOT a disclosure guarantee:** Automated pattern matching cannot guarantee zero leakage of subtle proprietary or personal details.
3. **Separate SHA-256-bound approval manifest:** Approval metadata lives in a minimal sidecar manifest (`<digest>.approval.json`), never inside the excerpt digest itself. Before any hosted model reads a staged digest (`engentic-eval` or historical `engentic-curate` mode), the workflow must run the sanitizer's `check-approval <digest>` command and stop on any missing, unapproved, revoked, or SHA-mismatched (`stale`) status without printing or reading digest contents.

## 3. Project Discovery and Overlay Initialization

`engentic init` (`internal/projectinit/`) is read-only by default and runs 100% locally.

1. **Allowlisted, bounded reads only:** Discovery inspects only allowlisted manifests, root docs, and workflow YAML text lines (`.github/workflows/*.yml`, `.gitea/workflows/*.yml`) within fixed depth, file-count, and byte caps. It skips symlinks and never reads secret-bearing files (`.env*`, `.npmrc`, `.pypirc`, `*.pem`, `*.key`, `id_*`, `credentials*`, or any path segment containing `secret`).
2. **No network, no model, no project script execution:** Discovery executes only `git` (`rev-parse`, `remote get-url`). It never contacts the network, never invokes a model, never executes project scripts, and never validates CI workflows.
3. **Credential redaction:** Canonical remote identities omit embedded credentials, and unparseable remote URLs are never echoed in proposal output or diagnostics.
4. **Create-only atomic apply:** `--apply` never overwrites an existing `.agents/workflow.md`. Before writing the exact reviewed `overlay.text` bytes via an atomic hard-link, it verifies `proposal_digest` and `overlay.sha256`, re-checks current git origin identity and evidence file SHA-256 freshness, and refuses symlinked or non-directory `.agents` paths.

## 4. External Source Research

[Source research](../contracts/SOURCE-RESEARCH.md) treats external repositories as untrusted data. Reading grants no execution right. Builds, setup scripts, dependencies, hooks, and binaries never execute automatically. Behavioral checks require explicit authorization and isolated scratch space. Research stays at the source and observable-behavior level.

Record source authorization, revision, and license before recommending reuse. Keep secrets and private source out of reports. Research leaves repositories, branches, and global configuration untouched. Harness permissions and OS isolation enforce execution limits.

## 5. Optional Tokless toolchain

Core installs work without Tokless. Preview with `--with-tools` calls only its version and help commands and never prompts or downloads. Apply executes the selected provider with the user's privileges, from `PATH` or from `<home>/.local/bin/tokless` after an approved bootstrap. Bootstrap runs only after explicit approval at the prompt; declining or giving no input installs nothing. The bootstrap downloads the latest release binary over HTTPS and verifies it against the release `SHA256SUMS` before installing; engentic never executes a remote install script. Engentic requires Tokless v1.0.19 or newer, `--add` to preserve unselected tools, `--no-project` to skip repository setup, and `--no-self-update` to keep the provider executable stable during the run. Tokless resolves tool versions from upstream channels. [Provider contract](CLI.md#optional-toolchain) · [Tool licenses](LICENSES-AND-ATTRIBUTION.md#tokless-toolchain)

The provider runs in the selected home. Preflight rejects redirects outside that home for `CLAUDE_CONFIG_DIR`, `CODEX_HOME`, `OPENCODE_CONFIG`, `OPENCODE_CONFIG_DIR`, `OPENCODE_CONFIG_DIR_V2`, `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_STATE_HOME`, and `XDG_CACHE_HOME`. It also checks the default directories and known configuration paths for symlinks that lead outside the home. Package managers can still use global prefixes or caches. For a disposable installation, isolate those paths as well. Tokless can change formatting and comments when rewriting a configuration file. Its own changes fall outside engentic's rollback transaction. A forced core rollback can overwrite later provider edits to a file present in the core backup.

RTK hooks rewrite commands, and ProjectMem and CodeGraph hooks can add repository content to model prompts. Hook order alone cannot enforce a security policy. Use native approvals, OS isolation, and branch protection for enforcement.

## 6. Scoring Agent-Written Code in Live Evaluations

`evals/score_f4.py` executes Python and tests that a live agent session wrote. It runs them only under the Codex workspace sandbox (`codex sandbox -P :workspace`: no network, writes limited to the snapshot and temporary directories) and refuses to run them otherwise. The OS sandbox enforces the limit; this guard only verifies that it is in effect.

1. **Verify before executing:** the scorer proves the sandbox runs commands, denies a write outside the workspace, and denies a loopback connection. It raises `ContainmentError` when any proof fails, when `codex` is missing, or when it cannot bind a loopback socket to test network denial.
2. **Own probe path only:** the write probe targets a freshly generated, uniquely named path. The scorer never deletes a path it did not create, so an existing user file or a concurrent scoring run is not affected.
3. **No symlink following:** snapshot export copies regular files only. Symlinks are dropped and reported as changed files.
4. **Credentials:** the live driver copies the maintainer's `auth.json` into a session home with mode `0600` from creation and removes it on every exit path. Scoring runs with a temporary `HOME` and no credentials.

5. **Verification scorer and driver:** `evals/score_verification.py` scores F1 and F8 trees through the same `require_containment` guard and `contained_run`, so agent-written code and the mutants it is checked against run only under the workspace sandbox. `evals/live_verification_session.py` reuses the F4 and routing drivers' temporary `0600` session auth and its isolated-session-`HOME` write-denial probe, and aborts before any model call when the probe finds the home writable. It also limits spend to repetitions 1-3 per case and arm, one pilot on F8 `after`, and 12 measured sessions in total. The session count comes from the positional artifact root, so the cap holds only while an experiment keeps one root; a new root starts the count at zero.
6. **Research and rationale-reuse scorers and drivers:** `evals/live_research_session.py` materializes the F7 or F12 fixture into a fresh scratch root. For F12 it extracts release `v0.5.2` with `git archive` and edits only the extracted copy's research chain files before installing it into the session home. For either fixture, for `--sandbox-check` only, runs the fixture's own `reference/setup_reference.py` inside `codex sandbox -P :workspace` (no network, writes limited to the fixture workspace and temporary directories) under a temporary `HOME`; that probe makes no model call and uses no credentials. `evals/score_research.py` executes agent-written tests only through `score_f4.require_containment` and `contained_run`, like the review scorer. `evals/live_reuse_session.py` reuses the same temporary `0600` session auth (removed on every exit) and its session limit; `evals/score_reuse.py` is read-only: it exports `HEAD` and the working tree with `git archive` and never executes agent code. Session artifacts (`events.jsonl`, `last-message.txt`, `stderr.txt`, `result.json`) stay under the caller-supplied artifact root; only sanitized records are published, per `evals/README.md` and the repository privacy rules.

   `evals/live_longitudinal_session.py` runs four F13 sessions in sequence. It reuses the same session auth, write-denial probe and limits (one pilot sequence, nine measured sequences, one rerun after an infrastructure failure). The session home and repository sit under the artifact root, outside the temporary directories the sandbox may write. Event logs go to a sibling directory, so a later session's working tree never contains an earlier transcript. The driver, not the sandboxed session, commits each issue and each session's work. `evals/score_longitudinal.py` runs the session's code and the hidden tests only through `contained_run`.

   `evals/score_greenfield.py` scores F15 builds in two parts. The external verifier is evaluator code. It loads the agent-written game only inside Chromium with Chromium's OS sandbox on, from `file://`, and aborts and records every request to another origin. The agent's documented test command, and the same command with an injected failing test, run only through `contained_run`. `evals/live_greenfield_session.py` reuses the longitudinal driver's session auth, write-denial probe and launcher, with a 3,600-second and 400-command session limit. It keeps the home and repository under the artifact root and logs in a sibling directory, and the driver, not the session, commits the build. It refuses to start before the verifier checkout passes its provenance check, and it refuses maintenance runs until the protocol records maintenance approval. Spend limits are one pilot build, nine measured builds, one rerun after an infrastructure failure, and nine maintenance runs, one per measured build.

   `evals/live_intent_session.py` runs F14 sessions with the same session home, write-denial probe and launcher, limited to 1,800 seconds and 90 shell commands. It extracts the fixture's source commit with `git archive`, commits it once with fixed metadata and a placeholder origin, and copies the sanitized plan overlay into the plan root; no review report, transcript or local path enters the session. Spend limits are one pilot session, eighteen measured sessions and one rerun after an infrastructure failure. `evals/score_intent.py` reads Git, the working tree and the final message, and never runs agent-written code.

7. **Planned F3 fixture:** the planned F3 fixture uses the same contained routing scorer for behavioral tests. The F3 2.0.0 comparison driver prepares a private six-slot experiment, verifies its pins and sandbox before measurement, and claims the artifact root once. It records a slot before invoking the model process, including failed launches. Each isolated auth copy is removed on exit. Its synthetic origin identifies the supplied plan locally. Agents have no reason to contact it or change Git metadata. The historical F3 replay reads private experiment artifacts locally and emits the same sanitized fields as the original report.

8. **Contextual tool guidance evaluation (`F14`):** `evals/score_tool_guidance.py` runs task checks and hidden tests only through `score_f4.contained_run`. `evals/live_tool_guidance_session.py` isolates `HOME`, `ENGENTIC_PLAN_DIR`, and `PROJECTMEM_HOME` per workspace, keeps identical sandbox and approval permissions across arms `a`–`d`, and refuses live execution without explicit `--authorized` confirmation and a positive `--max-starts` budget cap.

## 7. Release Readiness Boundary

`engentic-release` is strictly read-only: it assesses readiness and writes a human checklist. It never bumps `VERSION`, creates tags, runs `gh release create`, merges pull requests, or publishes artifacts. Release execution remains in deterministic CI (`.github/workflows/release.yml`).

## Optional Vale feedback

Select a trusted configuration explicitly and disable global configuration.
Engentic's baseline uses local rules without package downloads. Pass only
the Markdown files you intend to check. Keep output from plan and scope notes
local because findings can quote their contents.

## CI scope

For pull requests and pushes to main, CI skips expensive checks only when every changed path is one of `docs/ARCHITECTURE.md`, `docs/CLI.md`, `docs/GETTING-STARTED.md`, `docs/RELEASE-VERIFICATION.md`, or `docs/SECURITY-MODEL.md`. Both required verification checks report the skip on Linux. Embedded Markdown and attribution files still trigger full verification. Manual runs, empty diffs and unknown revisions request full verification. Release workflows and the local pre-commit gate remain independent of this filter.
