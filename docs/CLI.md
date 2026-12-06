# agent-kit CLI

`agent-kit` is a bounded command-line entry point. It owns no installer logic:
every operational subcommand delegates to an existing script in `scripts/`.
The CLI itself depends only on Python 3.11+ and the checkout.

## Bootstrap and launcher

`install.sh` remains the bootstrap entry point and is unchanged. It executes
`scripts/install.py` directly.

Install and sync keep user text and line endings outside managed rules blocks.
The preview hashes the original file bytes, including CRLF. Uninstall removes
a middle block and its closing line break while preserving the original blank
lines around it. If the block ends the file, uninstall leaves one final line
break after preceding user text. When only whitespace remains, uninstall deletes
files created by agent-kit and preserves the whitespace in pre-existing files.
Rollback restores the backed-up bytes.

`bin/agent-kit` is a convenience launcher. It resolves its own directory,
derives the repository root, and executes `scripts/cli.py` with `python3`.
Running `python3 scripts/cli.py ...` directly has the same effect. Neither the
installer nor the launcher edits shell startup files or changes `PATH`.

## PATH setup

The CLI is not installed into a system directory. To run `agent-kit` by name,
add this line to your shell startup file yourself:

```sh
export PATH="$HOME/.local/bin:$PATH"
```

The installer never edits shell startup files. Without that line, run the
checkout entry points directly as `./bin/agent-kit` and `./install.sh`.

### Optional user-bin link

`install --apply --link-bin` (or `install.sh --apply --link-bin`) creates an owned
symlink at `$HOME/.local/bin/agent-kit` pointing to `<checkout>/bin/agent-kit`.
The link is off by default and recorded in the ownership manifest, so a default
`uninstall` removes it. The launcher resolves symlinks before deriving the
repository root, so the user-bin link works from any current directory.

### Partial success

`install --apply` exits zero even when it leaves launcher links alone. Check
two JSON fields:

- `preexisting_unmanaged_links`: an existing link already matched the desired
  target but agent-kit does not own it. It stays unowned, so `uninstall` leaves
  it in place.
- `drifted_managed_links`: an owned link's current target no longer matches the
  ownership record. It is reported and left unchanged.

Run `doctor` after `apply` when either list is non-empty, and resolve its
failure before relying on the link.

### Existing skill migration

Ordinary apply refuses colliding non-owned targets. Review skill collisions with
`agent-kit install --migrate --dry-run`, then authorize replacement with
`agent-kit install --migrate --apply --review-token TOKEN`, replacing `TOKEN`
with the preview's `review_token` value. Migration replaces colliding skill names
and also claims already-correct non-owned skill links. Add `--only HARNESS` to select harnesses.
Apply refuses a missing or stale token; repeat the preview after any change to
the selected harnesses or collision state.
The preview reports paths, types, actions, and apparent equivalence; matching
content alone does not authorize replacement. Migration refuses regular files
at skill paths and collisions outside the selected skill names. Move those paths
manually before ordinary apply.

Apply returns a backup timestamp and the migrated skill count in `migrated_skills`.
Run `agent-kit rollback <timestamp>` to restore the previous files, directories,
symlink text, and ownership. If apply reports
`retained_migration_directories`, inspect those staged originals before removing
them. After interruption, use the backup timestamp to roll back.

## Moved-checkout diagnostic and recovery

`doctor` compares the repo root recorded in the ownership manifest with the
active checkout. When they differ it fails with:

```
checkout moved: run ./install.sh --apply [--link-bin] [--only HARNESS]... [--ownership-file PATH] --home <home>
```

The full message includes the recorded and current repo roots. It repeats the
harness selection recorded in the ownership manifest and omits `--only` when
all default harnesses are installed. It includes `--ownership-file` when one
was passed to `doctor`, and `--link-bin` when the manifest records a user-bin
link. Brackets mark optional flags; `<home>` is the home directory passed to
`--home`. Paths are shell-quoted. `doctor` also fails on managed symlinks that
are broken or whose target drifted, for example after a checkout is moved or
deleted.

Recover by re-running apply from the active checkout with the same `--home`
plus the `--link-bin`, `--only`, and `--ownership-file` values shown in the
doctor message:

```sh
./install.sh --apply --home "$HOME"
```

Or remove the managed state entirely:

```sh
./install.sh --uninstall --home "$HOME"
```

## Version

`VERSION` at the repository root is the single source of truth. `--version`
prints that line unchanged.

## Command map

| CLI | Delegated script and arguments |
| :-- | :----------------------------- |
| `agent-kit --version` | none; prints `VERSION` |
| `agent-kit --help` | none; native argparse help |
| `agent-kit install [...]` | `scripts/install.py [...]` |
| `agent-kit uninstall [...]` | `scripts/install.py --uninstall [...]` |
| `agent-kit rollback <ts> [--force]` | `scripts/install.py --rollback <ts> [--force]` |
| `agent-kit doctor [--home H] [--only HARNESS] [--ownership-file PATH]` | `scripts/install.py --doctor [--home H] [--only HARNESS] [--ownership-file PATH]` |
| `agent-kit audit [--home H] [--json]` | `scripts/audit-harness.py [--home H] [--json]` |
| `agent-kit validate <sub> [...]` | `scripts/validate-workflow.py <sub> [...]` |
| `agent-kit init [--root PATH] [--apply FILE \| --prepare FILE --overlay-file FILE] [--verbose]` | `scripts/init-project.py [--root PATH] [--apply FILE \| --prepare FILE --overlay-file FILE] [--verbose]` |

`install` forwards its flags verbatim: `--apply`, `--only`, `--with-hooks`,
`--with-tools`, `--home`, `--backup-root`, `--ownership-file`, `--prune-managed-broken`,
`--full-diff`, `--link-bin`, `--migrate`, and `--review-token`. `rollback` forwards `--force`. The default
dry-run behavior belongs to `scripts/install.py`, not
to the CLI. Every delegated script parses and validates its own arguments; the
CLI adds no second interpretation of those flags.

`validate` forwards all five operations verbatim: `lint-upstream`, `check-plan`,
`check-skills`, `validate-artifact`, and `resolve-plan`.

## Optional toolchain (`--with-tools`)

`--with-tools` is the recommended, opinionated install. It adds RTK,
ProjectMem, Context-Mode, and CodeGraph through
[Tokless](https://github.com/HoangP8/tokless), which you install separately.
Tokless acquires, wires, updates, and removes those tools. agent-kit only
checks the provider, calls it once, records what it expected, and reads the
result back. Without `--with-tools`, `install` never calls Tokless.

```sh
agent-kit install --with-tools                      # preview; never calls the provider
agent-kit install --with-tools --apply
agent-kit install --with-tools --apply --only codex
agent-kit doctor
```

`--with-tools` works with plain preview and `--apply`. It cannot be combined
with `--migrate`, `--doctor`, `--uninstall`, or `--rollback`.

### Provider requirements

The provider must advertise `--add`, `--no-project`, and `--no-self-update` in
`tokless --help`. agent-kit reads only `tokless --version` and `tokless --help`
to check this. Tokless ignores unknown flags, so agent-kit never passes the
flags to find out. Tokless v1.0.18 does not have them, and the preview and
apply refuse it with exit code 1 before any write. Without these flags, Tokless
v1.0.18:

- unwires tools that are not selected, such as Headroom, Caveman, Ponytail, or
  Principles, and saves the narrower selection for later runs;
- initializes ProjectMem, installs its git hooks, and writes
  `.claude/settings.local.json` in the current directory;
- can update and re-execute itself before writing.

The preview does not run `tokless --dry-run`. In v1.0.18 that mode can write
Codex configuration and normalize instruction-file separators.

The required upstream change is small. It adds `--add` (skip unwiring and merge,
never narrow, the saved selection), `--no-project` (skip all per-repository
setup), and `--no-self-update`. It also makes dry-run skip separator
normalization and Codex Context-Mode wiring. Until a Tokless release has it,
run Tokless yourself outside a repository and then use
`agent-kit install --apply`. That path records no toolchain expectation, so
`doctor` does not check the tools.

Preflight also refuses when `XDG_CONFIG_HOME`, `XDG_DATA_HOME`,
`XDG_CACHE_HOME`, `CLAUDE_CONFIG_DIR`, `CODEX_HOME`, `OPENCODE_CONFIG`,
`OPENCODE_CONFIG_DIR`, or `OPENCODE_CONFIG_DIR_V2` points outside `--home`.
It also refuses when it cannot read the OpenCode major version and OpenCode is
selected. The provider runs with `HOME` set to `--home`. npm, Bun, and uv
global prefixes are not redirected.

### Order and failure

1. Preflight: plan the core install, refuse collisions and unwritable targets,
   and check the provider. Nothing is written.
2. Provider: run
   `tokless --tools rtk,projectmem,context-mode,codegraph --agents <ids> --add --no-project --no-self-update`
   with closed stdin and `--home` as the working directory. Provider output
   goes to stderr unchanged.
3. Core: the normal `install --apply`, planned against the files the provider
   just changed.
4. Verification: the `doctor` toolchain checks for the selected harnesses.

The two phases are not one transaction. If the provider fails, its changes may
be partial, the core phase does not start, and the command exits 1 with
`status: "incomplete"`. If the core phase fails after the provider succeeded,
the provider's changes stay, and the core phase uses its normal backup and
recovery. agent-kit never restores or removes Tokless-managed files.

Harness IDs map as `claude-code` to `claude` and `codex` to `codex`. `opencode`
maps to `opencode2` when `opencode --version` reports major version 2 or
later, and to `opencode` otherwise. `opencode2` is a provider ID, not a
directory: Tokless uses `~/.config/opencode2` or `~/.opencode2` only when one
exists. Otherwise it uses the shared OpenCode directory
(`$OPENCODE_CONFIG_DIR`, `$XDG_CONFIG_HOME/opencode`, or `~/.config/opencode`).
`OPENCODE_CONFIG_DIR_V2` overrides both.

### Recorded expectation

Each run merges a record into the ownership manifest under
`integrations.tokless`. The record holds the desired tools, the harness to
provider-ID map, the provider version, `provider_phase`
(`applied`/`failed`), `agent_kit_phase`
(`pending`/`applied`/`failed`/`not-started`), and `recorded_at`. It lists no
provider files as owned. Runs with different `--only` values add harnesses and
never drop earlier ones. `uninstall` removes the selected harnesses from the
record and leaves Tokless wiring in place; remove that with Tokless's own
`disable` command. `rollback` restores the manifest, including this record, to
its state before the rolled-back core apply.

### Doctor toolchain checks

When the manifest records an expectation, `doctor` adds a `toolchain` object.
It contains a static check for each recorded harness and tool, filtered by
`--only`. Without a record, `doctor` output is unchanged.

| Harness | RTK | CodeGraph | Context-Mode | ProjectMem |
| :-- | :-- | :-- | :-- | :-- |
| Claude Code | `rtk-hook` PreToolUse hook in `settings.json` | `mcpServers.codegraph` in `.claude.json` | `mcpServers.context-mode` | `mcpServers.projectmem` and `projectmem-hook` SessionStart hook |
| Codex | `rtk-hook` PreToolUse hook in `hooks.json` | `[mcp_servers.codegraph]` in `config.toml` | `[mcp_servers.context_mode]` | `[mcp_servers.projectmem]` and `projectmem-hook` SessionStart hook |
| OpenCode | `plugins/tokless-rtk-v2.ts` (v1: `plugins/rtk.ts`) | `mcp.servers.codegraph` (v1: `mcp.codegraph`) | `context-mode` entry in `plugins` or `plugin` | ProjectMem MCP entry and `plugins/projectmem-context*.ts` |

`PASS` means the static configuration is present. `FAIL` means expected wiring
is missing, or the last run's phases did not both reach `applied`. `UNVERIFIED`
means a configuration file could not be read or parsed; the overall status is
then `incomplete`, and the command exits 1. `runtime_probed` is always
`false`: doctor never starts an MCP server, runs a hook, calls `tokless doctor`,
or repairs anything. The paths follow `CLAUDE_CONFIG_DIR`, `CODEX_HOME`, and the
OpenCode variables above, mirroring Tokless v1.0.18.

## Project discovery and overlay initialization (`init`)

`agent-kit init` runs read-only by default. It inspects allowlisted manifests,
root documentation, and workflow YAML text lines, executes only `git`
(`rev-parse` and `remote get-url`), never accesses the network or a model, never
executes project scripts, and never reads secret-bearing files. Discovery does
not validate CI workflows. Diagnostics (`--verbose`) and errors go to stderr so
stdout stays pure JSON.

Run these examples from the target repository in the same shell. If temporary
directory creation or discovery fails, stop and clean up any directory created.

```sh
proposal_dir="$(mktemp -d /tmp/agent-kit-init.XXXXXXXXXX)" &&
  agent-kit init --root . > "$proposal_dir/original.json" &&
  cat "$proposal_dir/original.json"
```

Review the original proposal, including its text and digests, before applying
it to create `.agents/workflow.md`.

```sh
agent-kit init --root . --apply "$proposal_dir/original.json"
```

### Proposal JSON shape

| Key | Description |
| :-- | :---------- |
| `schema_version` | Integer proposal schema version (`1`). |
| `status` | `"proposed"` when an overlay was rendered, or `"no-overlay-needed"` when no sections had evidence. |
| `identity` | Canonical git origin and opaque checkout identity (`forge`, `host`, `owner`, `repo`, `canonical_id`, `checkout_id`). |
| `facts` | Observed repository facts (`root` always `"."`, `is_git`, `has_overlay`, `ecosystems`, `ci_files`, `docs`). |
| `candidates` | Unverified candidate commands and conventions (`verification`, `branch_prefixes`, `commit_style`) extracted with `confidence: "candidate"`. |
| `unknowns` | Gaps discovery cannot resolve offline (each `{id, detail}`, such as `labels`, `monorepo`, `unsupported-project`, or `scan-cap`). |
| `conflicts` | Contradictory signals requiring human review (each `{id, detail, evidence}`, such as `multiple-ecosystems`, `competing-verification-candidates`, or `forge-mismatch`). |
| `evidence` | Sorted list of allowlisted files read (`path`, `bytes`, `sha256`), re-verified for freshness on `--apply`. |
| `overlay` | `null` when `status` is `"no-overlay-needed"`, or `{text, sha256}` when `"proposed"`. `overlay.text` is the exact reviewed UTF-8 bytes written on `--apply`. |
| `proposal_digest` | Lowercase SHA-256 hex digest of the canonical proposal JSON (excluding `proposal_digest`), checked on `--apply`. |

### Prepare an edited overlay proposal

To include confirmed policy in the original proposal before applying it, write
the intended UTF-8 text to `"$proposal_dir/overlay.md"`, then prepare a new
proposal for review.

```sh
agent-kit init --root . --prepare "$proposal_dir/original.json" \
  --overlay-file "$proposal_dir/overlay.md" > "$proposal_dir/prepared.json"
```

Use a different output file: shell redirection truncates its destination before
the command runs. Preparation checks the original proposal and both digests,
preserves its evidence and checkout identity, validates the supplied text, and
emits a new proposal with updated digests. It also accepts a
`no-overlay-needed` proposal. Preparation does not refresh discovery or create
an overlay. Review the final `overlay.text`, `overlay.sha256`, and
`proposal_digest` before approving and applying it with
`agent-kit init --root . --apply "$proposal_dir/prepared.json"`. Apply still checks
evidence freshness, identity, and the destination. Preparation errors go to
stderr and exit with code 1.
Invalid flag combinations exit with code 2.

When finished or abandoning either proposal, remove the temporary directory if
creation succeeded.

```sh
rm -rf -- "${proposal_dir:?}"
unset proposal_dir
```

### Create-only apply and refusal reasons

`agent-kit init --apply FILE` is create-only and atomic: it never overwrites an
existing `.agents/workflow.md`, writes the exact reviewed `overlay.text` bytes,
and emits a JSON result (`mode`, `status`, `reason`, `path`, `overlay_sha256`)
on stdout. It refuses with exit code `1` and one of nine `reason` values:

| Refusal `reason` | Cause |
| :--------------- | :---- |
| `parse-error` | Proposal file cannot be read, is invalid UTF-8/JSON, or is not a JSON object. |
| `schema-mismatch` | Proposal fails schema or field validation. |
| `digest-mismatch` | `overlay.sha256` or `proposal_digest` does not match the proposal contents. |
| `evidence-stale` | An allowlisted evidence file was added, changed, disappeared, became a symlink, exceeded the size limit, or failed path safety checks. |
| `identity-mismatch` | Current git origin or local checkout identity (`host`, `owner`, `repo`, `canonical_id`, `checkout_id`) no longer matches the proposal. |
| `overlay-exists` | `.agents/workflow.md` already exists. |
| `unsafe-path` | `.agents` is a symlink, is not a directory, moved during publication, is not writable, or cannot be checked safely. |
| `destination-created` | `.agents/workflow.md` appeared concurrently before the atomic hard-link completed. |
| `no-overlay` | Proposal has `status: "no-overlay-needed"` or no `overlay` object to write. |

### Known limitations

- The overlay renderer emits only authoritative offline facts (`## Tracker` when the forge is known) and leaves candidate verification commands and prose convention matches in `candidates` for review. It targets the 8 sections defined in `contracts/OVERLAY-TEMPLATE.md` and never invents the `Performance` section listed in `contracts/WORKFLOW.md`.
- Canonical remote identity lowercases `owner` and `repo` segments (matching `scripts/validate-workflow.py`).
- A first-time Gitea checkout on a custom hostname with no existing `.agents/workflow.md` reports `identity.forge: "unknown"` (preserving sanitized `host`, `owner`, `repo`, and `canonical_id`); confirm the forge interactively or declare `Forge: Gitea` in the overlay.

## Output and exit codes

Standard input, output, and error are inherited. Delegated stdout and stderr
pass through unchanged, including JSON emitted by the underlying scripts. The
CLI prints nothing of its own on a successful delegation.

| Exit code | Meaning |
| :-------- | :------ |
| `0` | Success: native `--help`/`--version`, delegated success, or `init` proposal emitted / overlay created |
| `1` | CLI precondition failure (required files missing) or delegated error / `init --apply` refusal |
| `2` | Argparse usage error, such as an unknown subcommand or invalid flag |
| other nonzero | Returned unchanged from the delegated script |

## Initializer integration seam

`agent-kit init` fulfills this seam by delegating to `scripts/init-project.py`
through `scripts/cli.py`. External bootstrap wrappers may hand off to
`scripts/cli.py` instead of calling worker scripts directly. The handoff
contract is the command map above plus the exit-code table. The CLI assumes
only `python3` and a complete checkout. It needs no model credentials and no
optional MCP integrations, and it never edits global configuration on its own.
