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

## Moved-checkout diagnostic and recovery

`doctor` compares the repo root recorded in the ownership manifest with the
active checkout. When they differ it fails with:

```
checkout moved: run ./install.sh --apply [--link-bin] --home <home>
```

The full message includes the recorded and current repo roots, and includes
`--link-bin` when the manifest records a user-bin link. Brackets mark the
optional flag; `<home>` is the home directory passed to `--home`. `doctor` also
fails on managed symlinks that are broken or whose target drifted, for example
after a checkout is moved or deleted.

Recover by re-running apply from the active checkout with the same `--home`
(and `--link-bin` if you use the user-bin link):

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
| `agent-kit doctor [--home H]` | `scripts/install.py --doctor [--home H]` |
| `agent-kit audit [--home H] [--json]` | `scripts/audit-harness.py [--home H] [--json]` |
| `agent-kit validate <sub> [...]` | `scripts/validate-workflow.py <sub> [...]` |

`install` forwards its flags verbatim: `--apply`, `--only`, `--with-hooks`,
`--home`, `--backup-root`, `--ownership-file`, `--prune-managed-broken`,
`--full-diff`, and `--link-bin`. `rollback` forwards `--force`. The default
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
