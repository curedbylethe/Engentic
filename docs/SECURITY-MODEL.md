# Defense-in-Depth Security and Privacy Model

## 1. One-Way-Door Guardrails Are Defense in Depth, Not a Security Boundary

`hooks/one-way-door-guard.sh` (Claude Code / Codex) and `adapters/opencode/one-way-door-guard.ts` (OpenCode) are ergonomic speedbumps designed to interrupt accidental irreversible actions. They **must never** be treated as an enforceable security boundary.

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
| **Claude Code** | `PreToolUse` shell hooks in `settings.json` (`Bash`, `Edit`, `Write`) invoking `hooks/one-way-door-guard.sh` (default `--decision ask`) to trigger an interactive approval prompt. | Native `permissions.deny` rules (take precedence over hooks), OS/sandbox isolation, and remote git branch protection. |
| **Codex** | `PreToolUse` hooks in `hooks.json` (`Bash|apply_patch`) invoking `hooks/one-way-door-guard.sh --decision deny`. Codex `PreToolUse` does **not** support `permissionDecision: "ask"` (returning `"ask"` logs hook failure and lets the tool call continue), so Codex must use `"deny"` explicitly. Interacts with `tokless codex-perm` — verify hook ordering on opt-in install. | Codex sandbox mode, `approval_policy = "on-request"`, and remote git branch protection. |
| **OpenCode** | TypeScript plugins (`ctx.tool.hook("execute.before", ...)`); does **not** load Claude/Codex `hooks.json`. Shell tool verified as `"shell"`; verify file-edit tool names per OpenCode release. | Native `"permission"` map (`"deny"` / `"ask"`) in `opencode.jsonc`, workspace isolation, and remote branch protection. |

## 2. Historical Session Privacy Boundary

Locally stored session transcripts (`.jsonl`, `.sqlite`, and agent logs) **leave the local machine** the moment a remotely hosted model reads them.

1. **Mandatory offline pre-processing:** `scripts/extract-session-signals.py` runs 100% locally and deterministically redacts credentials, tokens, home paths, private repo URLs, emails, IP addresses, and raw code dumps into git-ignored `evals/staging/`.
2. **Redaction tests are NOT a disclosure guarantee:** Automated pattern matching cannot guarantee zero leakage of subtle proprietary or personal details.
3. **Explicit user approval gate:** Every staged digest must be reviewed and explicitly approved by the user before any historical session-derived material enters a hosted model's context (`skill-eval` or optional `design-taste` historical mode).
