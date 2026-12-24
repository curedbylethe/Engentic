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

## Execution Safety Contract

Engentic provides workflow discipline. It does not provide a security boundary.

**Engentic provides:**

- Dry-run, backup, and rollback for installs. Setup shows changes before it writes files.
- Read-only defaults for `init` and `release`. Each command writes only after an explicit apply step or not at all.
- Offline redaction and SHA-256-bound approval manifests for session extract. A reviewer approves a digest before a hosted model reads it.

**Engentic does not provide:**

- OS sandboxing for agent commands.
- Tamper-proof command authorization. Pattern hooks match command text, so wrappers and indirect execution bypass them. See [bypass scenarios](#documented-bypass-scenarios).
- Bypass prevention. A user or a compromised process can edit hook settings or choose another tool.

**Put real safety in these layers:**

- Native harness permissions and sandbox modes. Configure them before you rely on a hook.
- Remote branch protection, required reviews, and required CI checks.
- CI-only deploy credentials. Keep production deploy secrets out of the local agent environment.
- An optional dedicated guard or sandbox tool that you install and manage yourself. See [optional external tools](#optional-external-tools-not-bundled).

## Migrating from the legacy safety hook

The legacy hook interrupted accidental one-way-door actions. Removing it removes that interruption. It removes no native permission, sandbox, or branch-protection control, because the hook never provided those controls.

Set up the replacement first. Remove the hook last.

### What the legacy hook checked

| Category | Examples the hook interrupted | Replace it with |
| :--- | :--- | :--- |
| Git force push | `git push --force`, `git push -f`, and a `+` refspec such as `git push origin +main` | A native `ask` or `deny` rule for `git push`, plus remote branch protection that rejects force pushes |
| Hard reset | `git reset --hard` | A native `ask` rule for `git reset`. The action is local, so no server sees it |
| Force clean | `git clean -f` and `git clean --force` | A native `ask` or `deny` rule for `git clean` |
| Production deploy command | Any `deploy` or `promote` command, or a production flag or target, for Vercel, Netlify, Flyctl or Wrangler | A native `ask` rule for each deploy CLI, and CI-only deploy credentials. Keep production deploy secrets out of the local agent environment |
| Recursive forced delete of a broad path | `rm -rf` that targets `/`, `~`, `$HOME`, or a parent path such as `..` | A native rule for `rm`, plus sandbox write limits |
| Write to a protected configuration path | A file edit or shell write that targets `.claude`, `.codex`, `.config/opencode`, `.agents/skills`, or previously Aporia | File-edit rules for the protected paths, such as a Claude Code `Edit(~/.claude/**)` rule, or sandbox write limits that keep writes inside the workspace |

The hook also produced false positives on safe commands and false negatives on wrapped or indirect commands. Do not treat the table as a complete list of dangerous actions.

### Replace the protection, then remove the hook

1. Configure the native recipe for your harness in [native recipes](#native-permission-and-sandbox-recipes). Add the [server-side controls](#server-side-controls) for the same actions. Branch protection must reject the force push that you want to prevent, even when a local command runs. `git reset --hard` is local, so no server sees it. Hard resets, `git clean`, and local deletes need the native rule or the sandbox. Do the same for the deploy and protected-path rows in the table above.
2. Test the recipe with the harness's own check. For Codex, run `codex execpolicy check` on the exact command. For other harnesses, run a harmless command that matches the rule and confirm that the harness prompts or denies it.
3. Preview hook removal. `engentic hook remove` previews the change by default and writes nothing. Read the preview and confirm that it names only the legacy hook entries.
4. Apply hook removal with `engentic hook remove --apply` only after steps 1 and 2 pass. The command prints the backup ID. Use `engentic rollback <backup-id>` to restore the hook settings if a recipe fails in use.
5. Run `engentic hook remove` again. Confirm that the preview reports nothing left to remove. For native rules, rely on the step 2 test, because `engentic doctor` does not inspect native permissions or sandboxes. Do not read "no safety hook" from `doctor` as a failure when you removed the hook on purpose.

### Native permission and sandbox recipes

Each recipe links the current vendor page. Vendor pages change. Re-check the linked page before you copy a recipe into a shared configuration.

#### Claude Code

Vendor: [Claude Code permissions](https://code.claude.com/docs/en/permissions), [sandboxing](https://code.claude.com/docs/en/sandboxing), and [settings reference](https://code.claude.com/docs/en/settings-reference#sandbox-failifunavailable).

Add `ask` and `deny` rules to `settings.json`. Deny rules win first, then `ask`, then `allow`. An `allow` rule cannot carve an exception out of a `deny` rule.

```json
{
  "permissions": {
    "ask": ["Bash(git push *)", "Bash(git reset *)", "Bash(git clean *)", "Bash(rm *)", "Bash(vercel *)", "Bash(netlify *)", "Bash(flyctl *)", "Bash(wrangler *)", "Edit(~/.claude/**)"],
    "deny": ["Bash(git push --force *)"]
  }
}
```

A leading force flag is denied. A force flag later in the command, such as `git push origin main --force`, matches only the `ask` rule and prompts instead of being denied. The `Bash(<cli> *)` rules prompt before a deploy CLI runs. An `Edit` rule applies to the built-in tools that edit files, so `Edit(~/.claude/**)` prompts before a file edit inside `~/.claude`. Add the other protected paths from the table in the same form. An `Edit` path rule also covers Write and NotebookEdit.

Enable Bash sandboxing in `settings.json`, or run `/sandbox` and choose a mode:

```json
{
  "sandbox": {
    "enabled": true,
    "failIfUnavailable": true,
    "allowUnsandboxedCommands": false
  }
}
```

`failIfUnavailable` makes Claude Code refuse to start when the sandbox cannot start. `allowUnsandboxedCommands: false` forbids a retry outside the sandbox.

Does not cover: A pattern such as `Bash(git push *)` misses reordered flags and global options, such as `git -C . push`. Sandbox settings cover shell commands from Bash, PowerShell, and Monitor on macOS, Linux, and WSL2. They do not govern Read, Edit, or Write.

#### Codex

Vendor: [Codex rules](https://developers.openai.com/codex/rules) and [Codex configuration](https://developers.openai.com/codex/config-advanced). The vendor site currently redirects both links to its current documentation host.

Set the sandbox mode in `config.toml`:

```toml
sandbox_mode = "workspace-write"
approval_policy = "on-request"
```

Add prefix rules to `~/.codex/rules/default.rules`. Rules are experimental and may change. Restart Codex after you add or change a rule, because Codex reads rules at startup. The most restrictive decision wins: `forbidden` beats `prompt`, and `prompt` beats `allow`. A pattern element can be a list of alternatives.

```python
prefix_rule(pattern=["git", "push"], decision="prompt", justification="Review every push before it runs.")
prefix_rule(pattern=["git", "reset"], decision="prompt", justification="Review every reset before it runs.")
prefix_rule(pattern=["git", "clean"], decision="forbidden", justification="Clean deletes untracked work.")
prefix_rule(pattern=["rm", ["-rf", "-fr", "-r", "-f"]], decision="forbidden", justification="Forced deletes discard work.")
prefix_rule(pattern=["vercel"], decision="prompt", justification="Review every deploy before it runs.")
prefix_rule(pattern=["netlify"], decision="prompt", justification="Review every deploy before it runs.")
prefix_rule(pattern=["flyctl"], decision="prompt", justification="Review every deploy before it runs.")
prefix_rule(pattern=["wrangler"], decision="prompt", justification="Review every deploy before it runs.")
```

Check a rule with the installed CLI. The command prints the strictest matching decision as JSON:

```sh
codex execpolicy check --pretty --rules ~/.codex/rules/default.rules -- git push origin main
```

Does not cover: A prefix rule matches the start of the argument list only. It misses `git -C . push` and a deploy script that runs the command for you. For `bash -lc`, Codex can safely split a plain linear chain and checks each command. A script with redirects, substitutions, variables, wildcards, or control flow is checked as one call, so the inner `rm -rf` gets past a prefix rule. Spellings such as `rm -fr` and `git reset HEAD~1 --hard` prompt or are forbidden only because the rules above match the `rm` flag alternatives, `git reset`, and `git clean` stems. Use `workspace-write` for the filesystem limit and branch protection for the push. `workspace-write` keeps writes inside the workspace roots, so a write to a configuration path outside the workspace needs approval. Deploy commands get no cover from the sandbox, so keep the deploy `prompt` rules above.

#### OpenCode

Vendor: [OpenCode v2 permissions](https://opencode.ai/docs/permissions) and [OpenCode v1 permissions](https://opencode.ai/v1/docs/permissions).

OpenCode v2 uses a `permissions` array. Set `effect` to `allow`, `ask`, or `deny`. The last matching rule wins, so put broad rules first and specific rules last.

```json
{
  "$schema": "https://opencode.ai/config.json",
  "permissions": [
    { "action": "shell", "resource": "*", "effect": "ask" },
    { "action": "shell", "resource": "git status *", "effect": "allow" },
    { "action": "shell", "resource": "git push *", "effect": "ask" },
    { "action": "shell", "resource": "rm *", "effect": "deny" }
  ]
}
```

OpenCode v1 uses a `permission` map instead. Do not mix the two shapes in one file.

```json
{
  "permission": {
    "*": "ask",
    "bash": {
      "*": "ask",
      "git status *": "allow",
      "git push *": "ask",
      "rm *": "deny"
    }
  }
}
```

Does not cover: A shell rule matches the shell command text that OpenCode receives. It does not govern a wrapper script, an alias, or a non-shell tool. OpenCode documents no built-in OS sandbox in the linked pages, so add OS isolation yourself when you need it. Both examples deny every `rm` command, so `rm -fr` and `rm -r -f` are covered. A denylist alone cannot prove that a new spelling is safe, so keep the broad `ask` rule first in v2. The broad shell `ask` rule prompts for a deploy command that no later allow rule matches. For protected-path writes in v1, put path rules under the `edit` object in the `permission` map. Check the linked v2 page for the matching v2 action name before you copy a path rule into v2.

#### Cursor

Vendor: [Cursor permissions](https://cursor.com/docs/reference/permissions) and [Cursor sandbox](https://cursor.com/docs/reference/sandbox). The vendor site currently redirects both links to `docs.grok.com`, which hosts the current documentation.

Put the sandbox type in `.cursor/sandbox.json` in the workspace, or in `~/.cursor/sandbox.json`:

```json
{
  "type": "workspace_readwrite",
  "networkPolicy": {
    "default": "deny",
    "allow": ["registry.npmjs.org"]
  }
}
```

Put allowlists in `.cursor/permissions.json` in the workspace, or in `~/.cursor/permissions.json`. An allowlist entry runs without an approval prompt. Command denylists are deprecated in favor of allowlists, and the linked page documents no command denylist field. Use an allowlist with a reviewed approval step for everything else. The vendor page states that the `permissions.json` allowlist is Not a security boundary.

```json
{
  "terminalAllowlist": ["git status", "git diff"],
  "mcpAllowlist": []
}
```

Does not cover: The permissions file takes effect only when Run Mode is enabled. Unknown keys are ignored, so a misspelled allowlist key fails silently and a command that you meant to allowlist still prompts. There is no deny key to misspell, because Cursor deprecated command denylists. An allowlist entry matches the documented command form. It does not govern a wrapper script. The sandbox limits terminal writes to the workspace unless you add a readwrite path, so a terminal write to a configuration path outside the workspace stays outside the sandbox write area. Run Mode prompts for a deploy command that is not on `terminalAllowlist`.

#### Antigravity

Vendor: [Antigravity permissions](https://antigravity.google/docs/permissions), [sandbox](https://antigravity.google/docs/sandbox), and [hooks](https://antigravity.google/docs/hooks).

Set permissions and the terminal sandbox in `~/.gemini/antigravity-cli/settings.json` for the CLI. Deny wins over `ask`, and `ask` wins over `allow`. Unconfigured actions default to `ask` where the vendor documents that default.

```json
{
  "enableTerminalSandbox": true,
  "toolPermission": "proceed-in-sandbox",
  "permissions": {
    "allow": ["command(regex:npm run (build|lint|test))"],
    "ask": ["command(git push)", "command(git reset)", "command(git clean)", "command(rm)", "command(vercel)", "command(netlify)", "command(flyctl)", "command(wrangler)"],
    "deny": ["command(regex:curl .*)"]
  }
}
```

A broad `command(git)` allow would approve every git command that no ask or deny rule names.

Permission presets and CLI `toolPermission` values are separate settings. The vendor presets are Request Review (default), Auto, and Turbo. Request Review and Auto run the terminal sandbox when available. Turbo turns the sandbox off and allows commands without prompting, so the sandbox is off in Turbo. The CLI key `toolPermission` instead takes values such as `request-review`, `proceed-in-sandbox`, `strict`, and `always-proceed`. Check `/config` in your build for the preset that your version offers.

Antigravity documents a `hooks.json` surface for custom tool-call hooks. Engentic installs no Antigravity hook adapter. A [documented hook](https://antigravity.google/docs/hooks) is your own script, in `.agents/hooks.json` in the workspace or `~/.gemini/config/hooks.json` globally. User and workspace `PreToolUse` hooks fail open on execution errors: a hook that crashes, times out, or prints invalid JSON lets the tool call proceed. Wrap a safety-gate hook so that internal errors exit 0 and print a deny decision.

Does not cover: A `command(...)` rule matches the command form that Antigravity receives. It misses a wrapper script and a non-terminal tool. A custom hook runs with your privileges. It is a prompt or a block at tool-call time, not a sandbox. Unconfigured actions default to `ask` where the vendor documents that default, so a command that no rule names prompts in Request Review.

#### GitHub Copilot CLI

Vendor: [GitHub Copilot CLI tool permissions](https://docs.github.com/en/copilot/how-tos/copilot-cli/use-copilot-cli/allowing-tools) and the [tool permission patterns reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference).

Pass deny flags for the session. Deny wins, even over `--allow-all` and over a saved approval. The flags apply to that session only. They do not write a deny rule to `~/.copilot/permissions-config.json`. That file records saved prompt approvals for a repository. Do not add a broad `--allow-tool='shell(git:*)'` flag: it would run `git reset --hard` and `git clean -fd` without a prompt, because a deny for `git push` alone does not cover them. Without an allow flag, every command that no rule allows still prompts.

```sh
copilot --deny-tool='shell(git push)' --deny-tool='shell(git reset)' --deny-tool='shell(git clean)' --deny-tool='shell(rm)' --deny-tool='shell(vercel)' --deny-tool='shell(netlify)' --deny-tool='shell(flyctl)' --deny-tool='shell(wrangler)'
```

The vendor reference documents `shell(git push)` as a stem rule. Its own example pairs `shell(git:*)` with a deny for `shell(git push)` and describes the result as all git commands except `git push`, so the deny matches `git push` with arguments such as a remote and branch. The `:*` suffix matches the command stem followed by a space, which prevents a partial match such as `gitea`.

Copilot CLI also documents [local sandboxing](https://docs.github.com/en/copilot/how-tos/cloud-and-local-sandboxes/using-local-sandboxing). Read that page and turn on local sandboxing when your build offers it. A deny rule is a prompt control, not a sandbox.

Does not cover: A new session starts without the flags. Reapply them in each session, or use a wrapper that your team controls. A write deny needs a named path: `--deny-tool='write(PATH)'` matches an exact path or a trailing path segment, with no glob support, so it can protect a named file such as `write(settings.json)` but not a whole folder, and other writes stay unaffected. Use local sandboxing for write confinement in folders.

#### Pi

Vendor: [Pi extensions](https://pi.dev/docs/latest/extensions). The vendor site currently redirects the link to the current Pi documentation host.

Pi documents no built-in permission rule or sandbox in the linked page. Add an extension file under `~/.pi/agent/extensions/`, such as `~/.pi/agent/extensions/guard.ts`, that confirms a `bash` call that pushes, resets, cleans, or removes files before it runs. In print and JSON modes there is no UI, so `ctx.hasUI` is false and the extension blocks instead of prompting:

```typescript
import { isToolCallEventType } from "@earendil-works/pi-coding-agent";

const dangerous = /\bgit\b[^|;&\n]*\s(?:push|reset|clean)\b|\brm\s/;

export default function (pi) {
  pi.on("tool_call", async (event, ctx) => {
    if (isToolCallEventType("bash", event) && dangerous.test(event.input.command)) {
      if (!ctx.hasUI) return { block: true, reason: "Blocked: no UI to confirm a dangerous command" };
      const ok = await ctx.ui.confirm("Dangerous!", "Allow this command?");
      if (!ok) return { block: true, reason: "Blocked by user" };
    }
    return undefined;
  });
}
```

Does not cover: The extension sees the `bash` tool call. It does not govern another tool, a wrapper script that the model invokes by a safe name, or a command that a later handler mutates after this handler runs. Pi documents no re-validation after a handler mutates an input, so keep mutations out of the confirm path. Pi has no built-in rule for the other two legacy categories. Extend the same extension to confirm a `bash` call that runs a deploy CLI and an edit whose path falls under a protected configuration directory.

### Server-side controls

Local rules prompt a person. Server-side controls refuse the result.

- Protect `main` and release branches. Require a pull request, an approving review, and passing CI before merge. Reject force pushes and deletions on protected branches.
- Require review from a CODEOWNERS owner for paths that control deployment, permissions, or release credentials.
- Keep deploy credentials in CI only. Use short-lived OIDC credentials or environment secrets that a protected branch requires. Do not put a production deploy token in the local agent environment.
- Scope CI tokens to the jobs that need them. Give a pull-request job no deploy credential.
- Use a dedicated deploy account or a separate deployment pipeline when a local agent must never deploy directly.

### Optional external tools (not bundled)

Engentic does not bundle, install, or manage the tools in this section. Evaluate each tool at the pinned revision that you install, and read its license before you use or redistribute it.

- [kenryu42/cc-safety-net](https://github.com/kenryu42/cc-safety-net/tree/20ea4d5fd1746cdf9d7219cc7f6ead969005c53e) (MIT, verified at [20ea4d5fd1746cdf9d7219cc7f6ead969005c53e](https://github.com/kenryu42/cc-safety-net/commit/20ea4d5fd1746cdf9d7219cc7f6ead969005c53e)) is a pre-execution command guard for 16 harnesses. It requires Node.js 22 or higher and includes a semantic analyzer. Install and update it yourself.
- [anthropics/sandbox-runtime](https://github.com/anthropics/sandbox-runtime/tree/47408b1994099a3c42dbb849e95d225dbfabaf2b) (Apache-2.0, verified at [47408b1994099a3c42dbb849e95d225dbfabaf2b](https://github.com/anthropics/sandbox-runtime/commit/47408b1994099a3c42dbb849e95d225dbfabaf2b)) is an OS-level sandbox wrapper (`srt`) that runs a command under the operating system sandbox. Install and update it yourself.

#### Licensing caveat: destructive_command_guard

Do not bundle, integrate, benchmark, or evaluate with [Dicklesworthstone/destructive_command_guard](https://github.com/Dicklesworthstone/destructive_command_guard/tree/d1c5b176507ba83a830a5f70ded51e3ef51e054b) (`dcg`, verified at [d1c5b176507ba83a830a5f70ded51e3ef51e054b](https://github.com/Dicklesworthstone/destructive_command_guard/commit/d1c5b176507ba83a830a5f70ded51e3ef51e054b)) if you are OpenAI, Anthropic, an affiliate of either company, or anyone acting on behalf of OpenAI or Anthropic. The repository license is a custom MIT license with an OpenAI/Anthropic Restricted Parties Rider. The rider grants no rights to those restricted parties, forbids providing or giving those parties access to `dcg`, and states that a purported license to them is null and void without prior written permission. On that basis, Engentic excludes `dcg` from bundling, integration, benchmarking, and evaluation harness use. Verify the license text at the revision that you use before you make your own decision.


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
