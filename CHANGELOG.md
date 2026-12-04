# Changelog

## [0.2.0]

### Added

- Run installer, uninstaller, rollback, doctor, audit, validation, and project initialization commands through `bin/agent-kit`. Use `--version` to print the version recorded by the checkout.
- Add an optional launcher link at `$HOME/.local/bin/agent-kit` with `install --apply --link-bin`. Doctor reports a moved checkout and prints a recovery command with the original installation options.
- Preview existing skill collisions and apply a migration with the preview's review token. The installer backs up replaced directories and links for rollback and can take ownership of already-correct skill links during reviewed migration.
- Inspect project evidence with `agent-kit init`. Prepare a reviewed overlay from that evidence and create `.agents/workflow.md` atomically. Use the `project-init` skill for guided onboarding and approval in Claude Code, Codex, or OpenCode.

### Changed

- Repository planning reads existing issue discussion before building the plan. Issue filing rewrites reports for readers who lack the reporter's context.

### Fixed

- Preserve user-owned launcher links. Doctor detects drift against the recorded target and retains the installation options needed for recovery.
- Preserve CRLF line endings in user rules and keep blank lines around middle managed blocks during install and uninstall.
- Preserve directory contents, permissions, and link text during migration and rollback. Refuse symlinked ownership paths and leave concurrently changed destinations in place during recovery.
- Keep unverified commands and conventions out of generated policy. Discovery respects manifest scope, package-manager evidence, scan limits, and documented repository policy.
- Refuse stale, malformed, or foreign-checkout proposals before overlay creation. Report failures as structured refusals and keep apply and cleanup within the checked destination.

### Docs

- Document launcher setup, moved-checkout recovery, skill migration, and guided or manual project initialization. The [CLI reference](docs/CLI.md) covers available flags and refusal reasons.
- Document one verification gate and its fail-fast behavior. Publish the release checks and their blind spots in the [verification record](docs/RELEASE-VERIFICATION.md).
- Record the v0.1.0 onboarding baseline and the preliminary v0.2.0 install comparison. Document measurement controls, the fixed first task, and the scope of future live evaluations.
- Record one [preliminary Codex smoke run](evals/baselines/onboarding-live-v0.2.0.md) that completed isolated installation, approved overlay creation, and the fixed first task.

### Tests

- Cover launcher delegation, exit codes, link ownership, uninstall, and moved-checkout recovery in isolated homes.
- Exercise migration backups, mode comparison, rollback and refusal paths. Assert that installer lifecycle operations and upgrades preserve user-owned configuration.
- Cover project discovery, proposal preparation and apply, refusal paths, worktree safety, and installation of the project initialization skill.

### Upgrading from v0.1.0

After the v0.2.0 tag is published, run these commands inside your existing
agent-kit checkout:

```sh
git fetch origin tag v0.2.0
git switch --detach v0.2.0
./install.sh --dry-run --home "$HOME"
```

Review the preview. If it reports no collisions, apply and check the installation:

```sh
./install.sh --apply --home "$HOME"
./bin/agent-kit doctor --home "$HOME"
./bin/agent-kit --version
```

For the optional persistent launcher, add `--link-bin` to both installer commands.
If needed, add `$HOME/.local/bin` to your shell's `PATH`.

For skill collisions eligible for migration, use the migration preview in place
of ordinary apply:

```sh
./bin/agent-kit install --migrate --dry-run --home "$HOME"
```

Review the planned replacements and copy the preview's `review_token`. Enter
that token when prompted:

```sh
printf '%s' 'Review token: '
read -r review_token
./bin/agent-kit install --migrate --apply --review-token "$review_token" --home "$HOME"
./bin/agent-kit doctor --home "$HOME"
```

Use the same `--only HARNESS` and `--link-bin` options during preview and apply
if you select a harness or request the launcher link. If the harness selection
or collision state changes, get a fresh preview and token. Save the backup
timestamp returned by apply for rollback.

### Release approval

- [ ] The full verification gate passes at the head under review.
- [ ] Independent review findings are resolved.
- [ ] The verification record reflects that head and records any blind spots.
- [ ] The maintainer explicitly approves merge and the v0.2.0 tag.
