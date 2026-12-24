# Security Policy

## Supported Versions

`engentic` is currently pre-1.0 (`v0.x`). Security fixes are applied to the `main` branch and included in the next `v0.x` release. Earlier pre-release commits are not backported.

| Version | Supported |
| :--- | :--- |
| `main` / latest `v0.4.x` | Yes |
| Earlier pre-release commits | No |

## Reporting a Vulnerability

Please report security vulnerabilities privately using **GitHub Private Vulnerability Reporting** on this repository (`Security` -> `Advisories` -> `Report a vulnerability`) once enabled for public visibility.

Do **not** open public GitHub issues, pull requests, or discussion threads containing exploit details, unpatched security bugs, or sensitive local data.

When reporting, include:
- The affected script, hook, adapter, or workflow contract.
- Minimal reproduction steps (using synthetic data, never real credentials or private transcripts).
- Expected vs. actual behavior and potential impact.

Please allow reasonable time for investigation and coordinated remediation before public disclosure.

## Security Model and Guarantees

### 1. Defense-in-Depth Guardrails Are Not a Security Boundary

Optional command-matching hooks (`hooks/one-way-door-guard.sh`, `adapters/opencode/one-way-door-guard.ts`) are ergonomic speedbumps to interrupt accidental destructive actions. They can be bypassed via wrapper scripts, git aliases, indirect shell execution, symlinks, or non-shell MCP tools.

Always rely on primary enforcement layers first:
- Native harness deny rules and approval policies.
- OS-level sandboxing and filesystem permissions.
- Remote Git branch protection and required CI checks.

See [`docs/SECURITY-MODEL.md`](docs/SECURITY-MODEL.md) for harness-specific limitations and bypass scenarios.

#### Execution Safety Contract

Engentic provides workflow discipline: dry-run, backup, and rollback for installs; read-only defaults for `init` and `release`; offline redaction and SHA-256-bound approval manifests for session extract. Engentic does not provide OS sandboxing, tamper-proof command authorization, or bypass prevention. Put real safety in native harness permissions and sandboxes, remote branch protection and required CI, CI-only deploy credentials, and any dedicated guard or sandbox tool that you install yourself. See the [execution safety contract](docs/SECURITY-MODEL.md#execution-safety-contract) and [migrating from the legacy safety hook](docs/SECURITY-MODEL.md#migrating-from-the-legacy-safety-hook).

### 2. Installer and Filesystem Safety

- **Dry-run by default:** `engentic install` (and the developer `./install.sh` wrapper) never modifies disk unless `--apply`, `uninstall`, or `rollback` is explicitly passed.
- **Backup confidentiality:** Backup directories (`~/.agents/backups/<timestamp>/`) are created with owner-only `0700` permissions, and backup files, manifests, and `engentic-ownership.json` are stored with owner-only `0600` permissions independent of the caller's `umask`. Original file permission bits are recorded separately and restored during `rollback`. On Windows, POSIX mode bits do not exist: backup directories and files inherit the user profile ACLs, only the read-only bit is honored, and rollback restores read-only state rather than exact mode bits.
- **Skill migration:** `--migrate --dry-run` previews collisions without modifying disk and returns a review token bound to the selected harnesses and collision state. `--migrate --apply --review-token TOKEN` explicitly authorizes replacement of those colliding engentic skills; changed state requires a new preview. Before replacement, the installer privately backs up directory contents and original symlink text without traversing links in the backup tree. Rollback restores original permissions, link text, and ownership. Unrelated skills and non-skill collisions are never replaced. Inspect any `retained_migration_directories` reported after apply before removing them.
- **Symlink and TOCTOU protection:** Live and dangling symlinked rule targets are refused during preflight; concurrent modifications between planning and writing abort cleanly; rollbacks enforce reverse-chronological order and SHA-256 verification.
- **Temporary-file and output safety:** `engentic repo-map` and `engentic session` create outputs with owner-only `0600` permissions, refuse symlink targets (reparse points on Windows), and clean up temporary state on failure.
- **Go repository-map export:** `engentic repo-map` opens the index through `sqlite3 -readonly` with SQLite startup files disabled. It writes reports at mode `0600`. Output publication refuses symlink targets and requires `--force` for replacement. Use an output directory you control.

### 3. Session-Data Privacy Boundary

Raw local agent session transcripts (`.jsonl`, `.sqlite`) may contain secrets, private paths, or proprietary code and leave the machine the moment a hosted model reads them:

- `engentic session extract` runs completely offline and emits bounded structural counts only by default (excerpts require explicit `--include-excerpts`).
- Managed private staging directories (`evals/staging/`) use `0700` permissions and staged digests/manifests use `0600` permissions.
- Automated redaction is defense in depth, **not** a guarantee against disclosure. Every staged digest requires manual review and SHA-256-bound approval in a separate `<digest>.approval.json` manifest before hosted-model access.
