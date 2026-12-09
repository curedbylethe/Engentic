# agent-kit CLI

`agent-kit` is a bounded command-line entry point. It owns no installer logic:
every operational subcommand delegates to an existing script in `scripts/`.
The unreleased Go binary additionally runs `validate`, `audit`, `init`,
`hook`, `session`, and `review dispatch` directly without Python; those
sections call that out.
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
Neither the installer nor the launcher edits shell startup files or changes
`PATH`.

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

## Newer ownership manifest

The installer reports the manifest version and the version supported by the
current checkout when the manifest is newer. Use a checkout that supports the
manifest version before applying, uninstalling, or rolling back. Rollback
checks the ownership file and the saved ownership copy, including when
`--force` is set.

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
| `agent-kit validate verify-citations <report> [--checkout OWNER/REPO=PATH ...]` | none; implemented directly in the unreleased Go CLI (no Python baseline) |
| `agent-kit init [--root PATH] [--apply FILE \| --prepare FILE --overlay-file FILE] [--verbose]` | `scripts/init-project.py [--root PATH] [--apply FILE \| --prepare FILE --overlay-file FILE] [--verbose]` |
| `agent-kit review dispatch [...]` | none; implemented directly in the unreleased Go CLI (no Python baseline) |

`install` forwards its flags verbatim: `--apply`, `--only`, `--with-hooks`,
`--home`, `--backup-root`, `--ownership-file`, `--prune-managed-broken`,
`--full-diff`, `--link-bin`, `--migrate`, and `--review-token`. `rollback` forwards `--force`. The default
dry-run behavior belongs to `scripts/install.py`, not
to the CLI. Every delegated script parses and validates its own arguments; the
CLI adds no second interpretation of those flags.
The unreleased Go binary runs `install`, `uninstall`, `rollback`, `doctor`, and `--migrate` directly without requiring a source checkout or Python:
- `install --apply` writes an immutable release directory under `$HOME/.agents/agent-kit/releases/<version>-<digest12>/` (with `RELEASE.json`) through a temporary directory and a no-replace rename, and refuses an existing release whose digest differs.
- A `current` symlink selects the active release (`releases/<id>`). Owned `contracts`, `rules`, `schemas`, and `hooks` links plus harness skill links point through `current`, so upgrades only swap `current`. `--link-bin` is refused by the standalone binary, and the resolved executable path is never stored in configuration.
- Applying over a v0.3.1 or v0.3.2 Python install converts owned links to store targets, removes the owned `scripts` link, removes `$HOME/.local/bin/agent-kit` only when the manifest records it as owned and its current target matches the recorded target (leaving unowned or drifted launchers untouched and reported), and writes ownership manifest version 2. Every change rolls back with the returned timestamp.
- `doctor` reports a materialized release older than or different from the binary, a managed rule block that is stale (out of date with the binary) vs edited after apply (distinct warnings, both naming `agent-kit install --apply`), an up-to-date block as `PASS`, a stale skill set, `PATH` resolving `agent-kit` to a different executable, and agent-kit hook commands outside `$HOME/.agents/agent-kit/hooks/`.
- `uninstall` removes owned release directories and `current` along with the other owned entries (preserving unrelated files, with rollback support).
- Mutating commands refuse ownership manifests newer than schema version 2 while read-only inspection (`--dry-run` and `doctor`) still works.

`validate` forwards six operations verbatim: `lint-upstream`, `check-plan`,
`check-skills`, `validate-artifact`, `resolve-plan`, and `migrate-plans`.
The unreleased Go binary runs these commands directly. Plan resolution uses
the local Git executable for checkout identity. The Go binary also runs
`agent-kit validate verify-citations <report> --checkout OWNER/REPO=PATH`,
which has no Python baseline: it reports a missing file, an out-of-range line,
or a reversed range as a failure, an unavailable checkout or revision as
unchecked, and prints a per-report summary.

The unreleased Go binary also runs `agent-kit hook one-way-door [--decision ask|deny]`,
the PreToolUse guard that `hooks/one-way-door-guard.sh` calls. It reads the
tool payload on stdin and prints the same decision JSON as the Python guard.
An unsupported `--decision` value prints `deny`. The guard is defense in depth,
not a security boundary ([security model](SECURITY-MODEL.md)).

`resolve-plan` keys paths by the Git root commit and names issue plans `issue-<N>`. Use `--repo-root` to select a checkout, `--slug` for a plan without an issue, and `--new-identity` to start a new namespace after a history change. The CLI treats automatically detected local origins as repositories without a forge remote. Pass a valid forge URL with `--remote` to override origin. Pin a 40-character `Repo-ID` under `## Identity` in `.agents/workflow.md` for empty, shallow, or rewritten histories. Previous remote-keyed plans are discovered read-only.

`migrate-plans` previews moves as JSON. Pass `--apply` to move plans without replacing targets. Flat legacy plans and notes must identify the current repository in their `Repo:` header to be selected. Standalone review and gap files in the fast-lane directory stay in place. The command refuses selected items with mismatched or missing required headers, existing targets, or symlinks. Unsupported atomic rename operations fail closed. To reverse a completed move, move the plan back manually.

`check-plan` accepts an optional `--repo-root <checkout>`. With it, each stage
file's cited repository paths are resolved under that directory and an
unresolved path exits 1. Without it, only the structural checks run.

```sh
agent-kit validate check-plan <plan-dir> --repo-root .
```

## Read-only audits (`audit`)

The unreleased Go binary runs both audits directly.

- `agent-kit audit [--home PATH] [--json]` checks Claude Code, Codex, and OpenCode configuration. It defaults to your home directory. Exit status `1` indicates a failed check or an audit error.
- `agent-kit audit env [repos...] [--json]` reports Git worktrees, CodeGraph index and lock files, and optional Watch Out Kitty status and suggestions. It defaults to the current directory. If `wok` is absent or offline, the Git and CodeGraph checks still run.

The harness audit reports static findings. Measure runtime cache and tool discovery behavior separately.

## Project discovery and overlay initialization (`init`)

The unreleased Go binary runs discovery, prepare, and apply directly. Both runtimes
accept the same reviewed proposals and write the same overlay bytes.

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

- On POSIX, the Go initializer skips evidence under directory names containing a backslash. Python can reject discovery in those checkouts and refuse Go proposals with `evidence-stale` during cross-runtime apply.
- The overlay renderer emits only authoritative offline facts (`## Tracker` when the forge is known) and leaves candidate verification commands and prose convention matches in `candidates` for review. It targets the 8 sections defined in `contracts/OVERLAY-TEMPLATE.md` and never invents the `Performance` section listed in `contracts/WORKFLOW.md`.
- Canonical remote identity lowercases `owner` and `repo` segments (matching `scripts/validate-workflow.py`).
- A first-time Gitea checkout on a custom hostname with no existing `.agents/workflow.md` reports `identity.forge: "unknown"` (preserving sanitized `host`, `owner`, `repo`, and `canonical_id`); confirm the forge interactively or declare `Forge: Gitea` in the overlay.

## Offline session sanitizer (`session`)

The unreleased Go binary provides four offline commands.

```sh
agent-kit session extract input.jsonl -o evals/staging/digest.json
agent-kit session approve evals/staging/digest.json
agent-kit session check-approval evals/staging/digest.json
agent-kit session revoke evals/staging/digest.json
```

Extraction streams one LF-delimited JSON record at a time. It keeps literal Unicode line separators inside JSON strings. Output defaults to structural counts. Use `--include-excerpts` to opt in to redacted excerpts and `--max-snippets` to set the limit for each excerpt type (default 40). Structured error values are replaced with a redaction marker.

Run extraction from the intended workspace. The Go binary uses `evals/staging/` relative to the working directory. For in-staging extraction, Git must report both the digest and its approval sidecar as ignored. Extraction fails if either file is tracked or Git cannot verify the ignore rules. The Go binary enforces mode `0700` on managed staging directories and refuses symlinked staging directories. Use `--allow-outside-staging` to explicitly choose another directory. The flag does not bypass the check for in-staging paths. Digest and sidecar files use mode `0600`.

Manually review the digest before approval. Approval binds to the SHA-256 of the exact digest bytes. The Go and Python implementations accept each other's approval manifests. `check-approval` prints only status and metadata. Commands exit `0` on success, `1` on an operational error or failed approval check, and `2` for invalid arguments.

## Independent review dispatch (`review dispatch`)

The unreleased Go CLI dispatches read-only `/review-plan` passes to an
independent model pane. It is Go-only: there is no Python runtime path, only
the Go command. `adapters/cmux/dispatch-review.py` remains as the development
reference the Go implementation was ported from.

Flags: `--repo PATH` (default `.`), `--head-sha REF` (required unless cleaning
up), `--issue REF`, `--pr REF`, `--branch NAME` (auto-detected when the commit
is reachable from the current branch), `--handoff FILE`, `--reviewer-cmd CMD`
(default `claude`), `--worktree-root DIR`, `--target-surface NAME` (requires
`--surface-cwd DIR`), `--execute`, `--cleanup-worktree PATH`, `--cleanup-all`.
No positional arguments are accepted.

Dry run is the default: it resolves the full SHA and branch context and prints
`{"mode":"dry-run", ...plan}` without creating anything. `--execute` creates
the pinned review worktree, registers it, verifies it, and runs `cmux`,
printing `{"mode":"executed", ...result}`; if `cmux` fails, the freshly created
worktree is removed and the registry is left consistent. Cleanup prints the
cleanup document with no `mode` key.

Managed review worktrees are recorded in
`<git-common-dir>/agent-kit-review-worktrees.json`. Cleanup removes only
registered clean worktrees: unregistered, user-owned, and dirty worktrees are
refused or skipped, and a cleanup that skips dirty worktrees exits `1`.
A missing `--head-sha` without a cleanup flag is a usage error (exit `2`);
runtime failures print `ERROR: <message>` to stderr and exit `1`.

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

The released Python CLI fulfills the `agent-kit init` seam by delegating to `scripts/init-project.py`
through `scripts/cli.py`. External bootstrap wrappers may hand off to
`scripts/cli.py` instead of calling worker scripts directly. The handoff
contract is the command map above plus the exit-code table. The CLI assumes
only `python3` and a complete checkout. It needs no model credentials and no
optional MCP integrations, and it never edits global configuration on its own.
