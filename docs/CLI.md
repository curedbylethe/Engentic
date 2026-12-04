# agent-kit CLI

`agent-kit` is a bounded command-line entry point. It owns no installer logic:
every operational subcommand delegates to an existing script in `scripts/`.
The CLI itself depends only on Python 3.11+ and the checkout.

## Bootstrap and launcher

`install.sh` remains the bootstrap entry point and is unchanged. It executes
`scripts/install.py` directly.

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

`install` forwards its flags verbatim: `--apply`, `--only`, `--with-hooks`,
`--home`, `--backup-root`, `--ownership-file`, `--prune-managed-broken`,
`--full-diff`, `--link-bin`, `--migrate`, and `--review-token`. `rollback` forwards `--force`. The default
dry-run behavior belongs to `scripts/install.py`, not
to the CLI. Every delegated script parses and validates its own arguments; the
CLI adds no second interpretation of those flags.

`validate` forwards all five operations verbatim: `lint-upstream`, `check-plan`,
`check-skills`, `validate-artifact`, and `resolve-plan`.

## Output and exit codes

Standard input, output, and error are inherited. Delegated stdout and stderr
pass through unchanged, including JSON emitted by the underlying scripts. The
CLI prints nothing of its own on a successful delegation.

| Exit code | Meaning |
| :-------- | :------ |
| `0` | Success, including native `--help` and `--version` |
| `2` | Argparse usage error, such as an unknown subcommand |
| delegated nonzero | Returned unchanged from the delegated script |
| `1` | CLI precondition failure: repo root resolvable but required files missing |

## Initializer integration seam

A future initializer or bootstrap script may hand off to `scripts/cli.py`
instead of calling a worker script directly. The handoff contract is the
command map above plus the exit-code table. The CLI assumes only `python3` and
a complete checkout. It needs no model credentials and no optional MCP
integrations, and it never edits global configuration on its own.
