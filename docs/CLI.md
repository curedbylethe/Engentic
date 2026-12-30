# Engentic CLI

`engentic` is a standalone compiled Go binary with embedded runtime assets (`skills/`, `contracts/`, `rules/`, `schemas/`, `adapters/`). It requires no source checkout or Python runtime for end-user installation or day-to-day operation. Subcommand `--help` renders standard double-dash GNU flags (e.g. `--dry-run`, `--apply`, `--home`).

## Installation store and developer wrapper

Run `engentic` in a terminal to start setup. On Windows, you can also
double-click `engentic.exe`. Setup uses inline checkboxes for coding agents
found on PATH and for optional tools on supported terminals. Press `a` to
select or clear all items in the current checklist. Completed checklists clear from
the screen. Set `NO_COLOR` to disable color. Setup installs rules, skills, and selected optional tools after confirmation. It leaves existing hook configurations untouched.
A bare launch with redirected input or
output prints usage. Use `engentic install` for the JSON preview and
`engentic install --apply` to apply the core install.

`install.sh` is a minimal developer wrapper in a source checkout: when invoked (`./install.sh [args...]`), it builds a temporary Go binary using `go build` from `./cmd/engentic` and forwards installer flags (`--dry-run`, `--apply`, `--doctor`, `--uninstall`, `--rollback`).

The installer delimits its rules with `<!-- engentic:managed-rules:start -->`
and `<!-- engentic:managed-rules:end -->`. It records ownership in
`~/.agents/engentic-ownership.json` and stores private SHA-256 backups under
`~/.agents/backups/`. See the [security policy](../SECURITY.md#2-installer-and-filesystem-safety)
for permissions and preservation guarantees. Roll back newer backups first,
in reverse chronological order. The ownership file and backups are per-OS:
their keys are absolute OS paths (case-folded with drive volumes on Windows),
so do not copy them between POSIX and Windows installs.

Install and sync keep user text and line endings outside managed rules blocks.
The preview hashes the original file bytes, including CRLF. Uninstall removes
a middle block and its closing line break while preserving the original blank
lines around it. If the block ends the file, uninstall leaves one final line
break after preceding user text. When only whitespace remains, uninstall deletes
files created by engentic and preserves the whitespace in pre-existing files.
Rollback restores the backed-up bytes.

Each managed marker needs its own line. Engentic recognizes LF, CRLF and CR as
line endings. A marker sharing a line with a vertical tab, form feed, U+001C
through U+001E, U+0085, U+2028 or U+2029 is malformed. If an older file used one
of these characters as a marker line break, put each marker on its own line
using the file's normal line ending before retrying the command.

The scripted `engentic install` and `./install.sh` commands leave shell startup files and PATH untouched.

`CODEX_HOME` overrides the Codex rules directory (default `~/.codex`). `XDG_CONFIG_HOME` overrides the OpenCode config directory (default `~/.config`), including its rules file and skill links. Codex and Pi skill links remain under `~/.agents/skills`. Relative env values resolve under `--home`. Preview, apply, doctor, and uninstall use the same resolved paths.

## PATH setup

Guided Windows setup copies the running executable to
`$HOME\.local\engentic\bin\engentic.exe` and adds that directory to the
current user's PATH after you confirm the setup summary. Start PowerShell
from the Start menu so it picks up the new PATH.
If setup finds a different file at that location, move it aside before
rerunning setup with the verified download.

To remove the CLI installation, remove the directory from your user Path in
Windows Environment Variables, then delete the installed `engentic.exe`.
Harness uninstall and rollback manage the rules and skills separately.

Install `engentic` via Homebrew (`brew install curedbylethe/tap/engentic`), a prebuilt release binary on `PATH` (for example `$HOME/.local/bin` or `/opt/homebrew/bin`), or `go install ./cmd/engentic` from a checkout. To run a user-installed binary under `$HOME/.local/bin` by name, ensure it is on `PATH`:

```sh
export PATH="$HOME/.local/bin:$PATH"
```

Note: `--link-bin` is no longer supported (and is refused by the standalone binary) because v0.4.0 embeds all runtime assets directly rather than symlinking a source checkout. During an upgrade from `v0.3.x`, `engentic install --apply` removes an owned `$HOME/.local/bin/engentic` checkout symlink only when the manifest owns it and its target still matches the recorded checkout path.

### Partial success

`install --apply` exits zero while reporting any unowned or drifted links in JSON:

- `preexisting_unmanaged_links`: an existing link already matched the desired
  target but engentic does not own it. It stays unowned, so `uninstall` leaves
  it in place.
- `drifted_managed_links`: an owned link's current target no longer matches the
  ownership record. It is reported and left unchanged.

Run `engentic doctor` after `apply` when either list is non-empty, and resolve its
failure before relying on the installation.

### Existing skill migration

Interactive setup lists eligible skill replacements and applies them with a
rollback backup when you confirm. Setup identifies any paths that need to
be moved aside before migration can proceed.

Ordinary apply refuses colliding non-owned targets. Review skill collisions with
`engentic install --migrate --dry-run`, then authorize replacement with
`engentic install --migrate --apply --review-token TOKEN`, replacing `TOKEN`
with the preview's `review_token` value. Migration replaces colliding skill names
and also claims already-correct non-owned skill links. Add `--only HARNESS` to select harnesses.
Apply refuses a missing or stale token; repeat the preview after any change to
the selected harnesses or collision state.
The preview reports paths, types, actions, and apparent equivalence; matching
content alone does not authorize replacement. Migration refuses regular files
at skill paths and collisions outside the selected skill names. Move those paths
manually before ordinary apply.

Apply returns a backup timestamp and the migrated skill count in `migrated_skills`.
Run `engentic rollback <timestamp>` to restore the previous files, directories,
symlink text, and ownership. If apply reports
`retained_migration_directories`, inspect those staged originals before removing
them. After interruption, use the backup timestamp to roll back.

## Newer ownership manifest

The installer reports the manifest version and the version supported by the
current checkout when the manifest is newer. Use a checkout that supports the
manifest version before applying, uninstalling, or rolling back. Rollback
checks the ownership file and the saved ownership copy, including when
`--force` is set.

## Older-checkout recovery and store checks

`engentic doctor` validates the materialized release directory under
`~/.agents/engentic/releases/<version>-<digest12>/`, the `current` link (a symlink on POSIX, an NTFS junction on Windows),
managed rule blocks, managed skill links, `PATH` shadowing, and engentic hook
paths. When a stale v0.3.x checkout installation or drifted state is detected,
run apply with your selected flags:

```sh
engentic install --apply --home "$HOME"
```

Or remove the managed state entirely:

```sh
engentic uninstall --home "$HOME"
```

## Version

`VERSION` at the repository root is embedded into the binary at build time. `--version`
prints that version string unchanged.

## Command map

| CLI | Purpose |
| :-- | :------ |
| `engentic --version` | Prints the embedded `VERSION` string |
| `engentic --help` | Prints top-level command overview and exit |
| `engentic install [...]` | Dry-run-by-default harness rule/skill/store installer (or `--apply`, `--migrate`) |
| `engentic uninstall [...]` | Removes managed rule blocks, skill links, and owned release stores |
| `engentic rollback <ts> [--force]` | Restores a private SHA-256 backup by timestamp |
| `engentic doctor [--json \| --text] [--verbose] [--home H] [--only HARNESS] [--ownership-file PATH]` | Verifies materialized release, managed blocks, links, `PATH`, and hooks. See [doctor output](#doctor-output). |
| `engentic audit [--home H] [--json]` | Audits Claude Code, Codex, OpenCode, Pi, Antigravity, Muse Copilot, and Cursor static configuration |
| `engentic audit env [repos...] [--json]` | Audits git worktrees, CodeGraph indexes, locks, and optional `wok` status |
| `engentic repo-map [REPO] [-o PATH] [--theme auto\|aporia\|neutral] [--force]` | Exports a self-contained HTML repository map from `.codegraph/codegraph.db` |
| `engentic validate <sub> [...]` | Runs `lint-upstream`, `check-plan`, `check-skills`, `validate-artifact`, `resolve-plan`, `migrate-plans`, or `verify-citations` |
| `engentic status [...]` | Reports the checkout, its recorded task, and the latest applicable review |
| `engentic record <task> [--summary FILE] [--check\|--share]` | Generates a local HTML engineering record or checks it for private data |
| `engentic decide <add\|list\|check> [...]` | Appends to, prints the current entries of, or checks the repository's append-only decision log |
| `engentic init [--root PATH] [--apply FILE \| --prepare FILE --overlay-file FILE] [--verbose]` | Read-only project discovery, proposal preparation, and atomic `.agents/workflow.md` apply |
| `engentic session <extract\|approve\|check-approval\|revoke> [...]` | Offline session sanitizer and SHA-256-bound approval manifests |
| `engentic hook one-way-door [--decision ask\|deny]` | Compatibility command that warns when a legacy hook calls it |
| `engentic hook remove [--dry-run \| --apply] [--home PATH] [--only HARNESS]... [--backup-root PATH] [--ownership-file PATH] [--json \| --text]` | Removes verified legacy one-way-door safety-hook entries; dry-run by default. See [legacy safety-hook removal](#legacy-safety-hook-removal-engentic-hook-remove). |
| `engentic review dispatch [...]` | Opt-in detached worktree review dispatch for `cmux` |

`install` supports `--dry-run` (default), `--apply`, `--only`, `--with-hooks`,
`--with-tools`, `--home`, `--backup-root`, `--ownership-file`, `--prune-managed-broken`,
`--full-diff`, `--migrate`, and `--review-token`. `rollback` supports `--force`:
- `--with-hooks` is accepted for CLI compatibility. It prints a retirement warning to stderr and returns an empty `opt_in_hooks` array. Use native permissions and sandboxing for new installations.
- `install --apply` writes an immutable release directory under `$HOME/.agents/engentic/releases/<version>-<digest12>/` (with `RELEASE.json`) through a temporary directory and a no-replace rename, and refuses an existing release whose digest differs.
- A `current` symlink selects the active release (`releases/<id>`). Owned `contracts`, `rules`, and `schemas` links plus harness skill links point through `current`. When an old owned `hooks` link points through `current`, an upgrade retargets it to the previous release before switching `current`. Rollback restores the original links. `--link-bin` is refused by the binary, and the resolved executable path is never stored in configuration. On Windows, `current` and the other owned directory links are NTFS junctions, which require no administrator rights.
- Applying over a v0.3.x Python install converts owned links to store targets, removes the owned `scripts` link, removes `$HOME/.local/bin/engentic` only when the manifest records it as owned and its current target matches the recorded target (leaving unowned or drifted launchers untouched and reported), and writes ownership manifest version 2. Every change rolls back with the returned timestamp.
- `doctor` reports a materialized release older than or different from the binary, a managed rule block that is stale (out of date with the binary) vs edited after apply (distinct warnings, both naming `engentic install --apply`), an up-to-date block as `PASS`, a stale skill set, `PATH` resolving `engentic` to a different executable, and engentic hook commands outside `$HOME/.agents/engentic/hooks/`. On Windows, `doctor` also warns (`hooks-posix-only`) only when an installed Claude or Codex config still invokes the POSIX `one-way-door-guard.sh` shell hook; native Windows invocations still receive the legacy migration warning.
- `uninstall` removes owned release directories and `current` along with the other owned entries (preserving unrelated files, with rollback support). When it removes the shared legacy wrapper, it warns to review any surviving user or project hook references and reports the wrapper path in `legacy_hook_wrapper_removed`.
- Mutating commands refuse ownership manifests newer than schema version 2 while read-only inspection (`--dry-run` and `doctor`) still works.

### Doctor output

`engentic doctor` prints a formatted report when stdout is a terminal. When
stdout is piped or redirected, it prints the existing JSON report. Use
`--json` to force JSON or `--text` to force text. The flags are mutually
exclusive. Use `--verbose` for detailed checks, full release
identifiers, and complete skill lists. Both `--text` and `--verbose` work
with redirected output. `--verbose` cannot be combined with `--json`. The
legacy `engentic install --doctor` form always prints JSON.

The report starts with the health verdict and counts. It lists failures,
warnings, and unverified checks in separate sections. Identical stale-skill
findings share one entry with the affected harnesses and skill counts.
The summary counts each underlying displayed check. A static configuration
pass confirms the evidence on disk. Runtime availability remains unverified.

The Safety hooks diagnostics count warnings for legacy Engentic hooks. Each
warning lists the harness and exact configuration or plugin location, with
guidance to configure native permissions and sandboxing. Verified entries
offer `engentic hook remove --apply`, with `--home` for a custom home.
The command targets the affected harness when you limit the doctor scope or
another harness has a configuration path that cleanup refuses. Modified or
ambiguous entries need manual review. See [the migration guide](SECURITY-MODEL.md#migrating-from-the-legacy-safety-hook).

JSON reports include `harness`, `location`, `action`, and `guide` on
`legacy-safety-hook` findings, with `command` on verified entries.
`legacy-safety-hook-inspection` indicates a file that could not be verified.
JSON retains the existing core-only `safety-hook` informational checks.

Color is available on capable terminals. Set `NO_COLOR=1` to disable ANSI
styling. Basic terminals use ASCII markers, and redirected text stays plain.
Paths, recovery commands, and guide URLs stay on one logical line. In a terminal, long
messages wrap with hanging indentation at Unicode grapheme boundaries.

Both formats write reports to stdout and command errors to stderr. Doctor
returns `0` for an `ok` report, including warnings. It returns `1` for a
failed or incomplete report or an execution error, and `2` for a usage error.

`validate` supports seven operations: `lint-upstream`, `check-plan`,
`check-skills`, `validate-artifact`, `resolve-plan`, `migrate-plans`, and
`verify-citations`. Plan resolution uses the local Git executable for checkout
identity. Opt in to checking paths cited in stage files with
`engentic validate check-plan <plan-dir> --repo-root .`. An unresolved path
exits nonzero. See the [plan format](../contracts/PLAN-FORMAT.md#repository-path-check).

`engentic decide` keeps the repository decision log, `DECISIONS.md` in the
plan namespace (`<plan-root>/<name>-<root12>/`). `decide add --title T
--decision D [--rejected R] [--evidence E] [--supersedes D-<n>]` appends the
next entry and never rewrites earlier ones; `--supersedes` must name a current
entry. `decide list` prints the current entries (`--all` adds superseded ones),
and `decide check [file]` exits nonzero for a malformed log: ids out of order,
a supersede link to a missing or later entry, or an entry superseded twice.
`check-plan` runs the same check on the log beside a canonical plan.

A new entry does not inherit the task of the entry it replaces.

Use `decide add --task <issue-or-slug>` to name a task. Repeat `--task` to
store several tasks on one `Task:` line. The command accepts the issue forms
and slugs used by `status`, removes duplicates, and accepts a slug before its
plan exists. A bare issue uses the checkout's forge repository when available.
For example, `'#12'` and its issue URL store the same `owner/repo#12` reference.
Without a forge origin, a bare issue stays bare. A URL on a different host
keeps its host qualifier. The port does not affect whether the host matches
the checkout's forge. Invalid task values exit with status 2.

If you omit `--task`, `decide add` looks for the worktree's branch in plans
and fast-lane notes. An issue-free plan uses its directory name. An issue-free
note uses its file name without `.md`. A plan and note can agree on one task.
If the lookup is inconclusive, the command saves the decision and prints one
line on stderr explaining why it could not record a task. Use `--task none`
alone to mark a decision as deliberately unassociated and skip inference.

Use `decide list --task <issue-or-slug>` to filter entries. Use `--task none` for
deliberately unassociated entries. If a number can also name an inferred slug,
use `#` before the number to filter only by issue. An absent `Task:` line
means "not recorded" and never means "no task". Each filtered list reports
the count of current entries without a recorded task on stderr.

`engentic validate verify-citations <report> --checkout OWNER/REPO=PATH`
exits nonzero for a missing file, an out-of-range line, or a reversed range. It
reports an unavailable checkout or revision as unchecked and prints a per-report
summary.
It checks `owner/repo@<sha>:<path>#L<a>-L<b>` citations with local `git show`
and never fetches, builds, or runs checkout code. The standalone contributor
helper is `scripts/verify-citations.py`.

`engentic hook one-way-door [--decision ask|deny]` remains available for calls
from existing POSIX wrappers and Windows configurations. It exits 0 and emits
a structured retirement warning. Native harness permissions still govern the
tool call. A previously copied OpenCode plugin can continue to run until you
remove it.

The installer keeps the previously installed shared POSIX wrapper reachable
through its existing path during upgrades. Run `engentic doctor` for the affected
settings and follow the migration guide to remove verified legacy callers.
Fresh installations contain no wrapper.

### Legacy safety-hook removal (`engentic hook remove`)

Installations from older releases may still contain the built-in one-way-door
safety hook in harness configuration: Claude Code `settings.json` and Codex
`hooks.json` entries (POSIX shell and Windows `engentic.exe` forms) and the
OpenCode plugin under `plugins/engentic-one-way-door-guard.ts`. The command

`engentic hook remove [--dry-run | --apply] [--home PATH] [--only HARNESS]... [--backup-root PATH] [--ownership-file PATH] [--json | --text]`

removes them safely. It is a dry run by default and writes nothing; pass
`--apply` to change files. `--dry-run` and `--apply` are mutually exclusive, as
are `--json` and `--text` (text is the default). `--only` may repeat to limit
the cleanup to selected harnesses. `--ownership-file` is accepted for symmetry
with the installer; hook removal never reads or writes the ownership manifest
and leaves the installed core untouched.

Removal is conservative. Only entries that exactly match a shipped Engentic
template (matcher, command, arguments, and timeout) are removed. Unrelated
keys, hooks, groups, numbers, and strings are preserved verbatim, including
other hooks in a shared group. Entries that merely resemble the legacy hook
(changed matcher, timeout, or arguments, absolute paths, or pre-rename
`agent-kit` forms), malformed JSON, and OpenCode plugin files whose checksum
matches no shipped version are kept and reported with the exact path and the
manual recovery step. Verified OpenCode plugins are recognized by checksum
against every shipped release version plus the copy embedded in the running
binary. Configuration paths honor `CLAUDE_CONFIG_DIR`, `CODEX_HOME`,
`OPENCODE_CONFIG_DIR`, `OPENCODE_CONFIG_DIR_V2`, and `XDG_CONFIG_HOME` only
when they resolve inside the home directory; a target outside the home, a
symlinked target file, or a symlinked ancestor refuses the whole run before
any mutation. Emptied `PreToolUse` and `hooks` containers are deleted.

With `--apply`, each changed file is first copied to a private backup under
`$HOME/.agents/backups/<timestamp>/` (backup-root override honored) and file
modes are preserved. A failure partway automatically rolls the earlier files
back and the error names the backup, with no temporary files left behind; a
completed run is also restored by `engentic rollback <timestamp>`. During
`engentic uninstall`, a symlinked or outside-home hook target becomes a
reported skip instead of failing the uninstall.
Exit codes: `0` on success, including a second run that changes nothing and a
run that only reports skipped entries; `1` on a path-safety refusal or apply
failure; `2` on flag misuse. `engentic uninstall` performs the same verified
cleanup for the selected harnesses before it deletes shared assets, records it
in the same backup manifest for rollback, and warns about any entries it kept.

### Plan lookup and maintenance

`resolve-plan` keys paths by the Git root commit and names issue plans `issue-<N>`. Use `--repo-root` to select a checkout, `--slug` for a plan without an issue, and `--new-identity` to start a new namespace after a history change. The CLI treats automatically detected local origins as repositories without a forge remote. Pass a valid forge URL with `--remote` to override origin. Pin a 40-character `Repo-ID` under `## Identity` in `.agents/workflow.md` for empty, shallow, or rewritten histories. Previous remote-keyed plans are discovered read-only. On Windows, returned plan paths use native separators and retain drive or UNC roots.

When you look up a plan with `resolve-plan --branch`, the command warns on stderr
about inaccessible plan directories and unreadable, malformed, or empty
`BRANCH` files. Write only a valid Git branch name on one line in `BRANCH`.
Save the file as UTF-8 without a byte order mark. Surrounding whitespace,
CRLF, and a missing final newline are accepted. A unique valid match returns
JSON on stdout. If no valid plan matches, or more than one matches, the command
exits 1.

After a forge rename, lookup can refuse a plan or fast-lane note because its
recorded repository differs from origin. If the refusal suggests `--remote`,
retry with the previous forge URL. Use the same branch name or a bare issue
number for the same lookup.

Find a fast-lane note with `engentic validate resolve-plan --issue '#7' --lane fastlane` or `engentic validate resolve-plan --branch fix/example --lane fastlane`. Branch lookup uses the note's `Branch:` header and requires a unique match. Add `--no-legacy` to restrict fast-lane lookup to the current namespace.
Fast-lane branch lookup warns on stderr and skips unreadable notes.
When a plan lookup or migration reads a `README.md` that exists, it must be a regular file.

`migrate-plans` previews moves as JSON. Pass `--apply` to move plans without replacing targets. Flat legacy plans and notes must identify the current repository in their `Repo:` header to be selected. Standalone review and gap files in the fast-lane directory stay in place. The command refuses selected items with mismatched or missing required headers, existing targets, or symlinks (junctions and other reparse points on Windows). Unsupported atomic rename operations fail closed. To reverse a completed move, move the plan back manually.

`check-plan` reports invalid `BRANCH` files. Plans can omit `BRANCH` before
branch creation. With `--repo-root <checkout>`, the command also checks
stage citations under that directory and exits 1 if a path is unresolved.

For canonical plans, `check-plan` looks for each `Research: <slug>` link in
the repository namespace's `RESEARCH/` directory. Missing reports and invalid
slugs produce warnings on stderr. A plan with only warnings still prints
`check-plan: PASS` and exits 0. Links to saved superseded reports are valid.

```sh
engentic validate check-plan <plan-dir> --repo-root .
```

## Checkout status

```sh
engentic status [--issue REF | --slug NAME | --branch NAME] [--repo-root PATH] [--json | --text]
```

By default, status looks up the current branch in the plan root. A plan
takes precedence over a fast-lane note. Use `--issue`, `--slug`, or
`--branch` to select a task explicitly. A detached checkout can use any of
these selectors. Use `--repo-root` to inspect another checkout.

Status uses one Git snapshot for HEAD and compares reviews with that commit.
It makes no network requests and takes no optional Git locks.
Git may refresh the shared-index timestamp when reading a split index.
To avoid running checkout commands, status disables filesystem monitors and Git
filters. Fresh worktrees that rely on clean and smudge filters, such as Git
LFS worktrees, often report dirty until Git refreshes the index with the
configured filters.
A submodule contributes its recorded commit change to the parent status.
Inspect the submodule itself for its uncommitted changes.

The review
count includes reports with missing or unusable commit metadata. Of the
reports whose reviewed commits match HEAD or its ancestors, status selects
the one with the fewest commits since review. For equal counts, the latest
recorded date wins, then the first filename in sort order. An `Addressed`
section records remediation on the selected report.

Status shows the blocking count and the count of criteria the review did not
mark as met at the reviewed commit. Missing or invalid counts appear as
"not recorded". It reads both counts from front matter.

Status counts author-recorded fixes that have no confirmation from a later
review. It also counts findings recorded as deferred, disagreed, or not
reproducible. It reads `Status:` lines outside fenced code, including indented,
bulleted, and bold labels. The value starts with `fixed`, `already fixed`, or
`verified in working tree` for a fix. It starts with `deferred`, `disagreed`, or
`not reproducible` for the other outcomes. Matching ignores case and skips
unrecognized values.

Status compares the reviewed commit with HEAD and includes submodule commit
changes. A rename counts as two paths. Text lists the total and up to five
paths. JSON lists every path. An exact HEAD review has zero commits since
review and an empty changed-file list. If Git cannot list the changed files,
status warns and keeps the rest of the report. In this case, `changed_files`
is null and text shows "not available". Use the paths to judge what needs
another look. A later commit leaves the review valid for its reviewed commit,
and status makes no statement about approval or readiness. Verification results
have no structured record for status to read, so the report omits them.

Text is the default when stdout is a terminal. When redirected, status
prints JSON. Use `--text` or `--json` to set the format explicitly.

| JSON field | Meaning |
| :-- | :-- |
| `schema_version` | `1` for this format. Adding keys keeps the version. Removing or renaming keys or changing their type or meaning increases it. |
| `checkout` | `branch` (null when detached), full `head` SHA, and `dirty` |
| `task` | `lane` (`plan` or `fastlane`), `issue`, `path`, recorded `branch`, `branch_matches`, recorded `pr`, and `plan_errors` |
| `review` | `reports` count, `latest` report filename, reviewed `head` SHA, `commits_since`, `remediation_recorded`, counts `blocking` and `criteria_not_met`, outcome counts `recorded_fixes` and `recorded_not_fixed`, and the `changed_files` array |
| `candidates` | Candidate paths when multiple tasks match a branch, empty otherwise |
| `unreadable` | Diagnostics for files or directories skipped during inspection |

Status includes malformed and empty `BRANCH` files in `unreadable`. When a
selector finds the plan with the invalid file, status also reports the problem
in `plan_errors` and sets `branch` and `branch_matches` to null.

Every report includes these keys. A null value means the field has no
recorded value. For example, `task` and `review` are null when no task is
recorded. With no applicable review, only `reports` has a value inside
`review`. Free-text tasks have a null `issue`. Status reads the leading pull request
reference from a `PR:` header. It accepts `#42`, `owner/repo#42`, or a
pull request URL and drops a final period from numbered references. A legacy
Linear task needs a matching `Repo-ID:` or `Repo:` header. For a fast-lane note,
`plan_errors` is null. For a plan, it lists
structural diagnostics and is empty when there are none.

Status exits 0 when inspection succeeds, including when the current branch
has no recorded task. It exits 1 for an ambiguous lookup, a missing explicit
target, or an inspection error. If a directory scan fails and neither lane
finds a task, status treats the lookup as an inspection error. A directory
path that points to a file or a missing link target counts as a failed scan. Ambiguous
branch lookups include the paths in
JSON mode. It exits 2 for invalid command usage. Diagnostics go to stderr.

## Engineering record

Run `engentic record <task>` from the task repository. Use an issue reference, task slug, or recorded branch. The command writes `<task>.eng.html` beside the plan or fast-lane scope note, outside Git. Change the source files and rerun the command to update the record.

Select **Engentic** in the record header to open the [Engentic repository](https://github.com/curedbylethe/Engentic).

The record includes the plan or scope note, applicable reviews, current decisions linked to the task, and any research reports you select. Pass `--research <slug>` once per report. The task must name each report on a `Research:` line. The default opening summary uses the task title and first paragraph. Pass `--summary FILE` for an author summary of up to 200 words. An optional opening `# ` heading supplies the page title and falls outside the word limit. The record separates the summary from review readiness. Without an author summary, the record uses the scope or goal when it is recorded in the document metadata. The readiness section warns when no review is recorded and groups review concerns. If a stage heading repeats its filename, the label can use a short goal or first paragraph. Stage details show the recorded state. Decisions, full research reports, reviews, and plan documents open on demand.

- The default creates a private, unchecked preview. It replaces known credentials and home and temporary paths. It also masks assignments detected in the source unless a recorded keep decision applies. Other review values stay visible in the private preview. The terminal report masks findings.
- `--check` checks the same content as `--share`, lists masked findings, and writes no HTML. It exits nonzero while any finding remains unresolved.
- `--keep ID[,ID...]` or `--replace ID[,ID...]` with `--reason "…"` records decisions for current review findings. Use the same summary and research options you checked. Automatic replacements cannot be kept.
- `--omit FILE --reason "…"` leaves a selected file out. Use the file name printed in the preview, such as `RESEARCH/report.md`.
- `--share` regenerates the record and checks the rendered file. It marks the file checked only on success. Once the task resolves, a failed rerun invalidates a previous checked copy at that path.

Read the full result in a browser before sharing. The command runs offline. It leaves publication to the author. See the [record privacy boundary](SECURITY-MODEL.md#engineering-record-privacy).

## Optional toolchain

Use `engentic install --with-tools` to preview adding RTK, ProjectMem, Context-Mode, CodeGraph, Caveman, and Ponytail through Tokless. Tokless v1.0.19 or newer is required. Use `--only codex`, `--only claude-code`, or `--only opencode` to select a harness for the optional toolchain. Pi, Antigravity, Copilot (`github-copilot` alias), and Cursor have core support only. Selecting one with the scripted `--with-tools` flag returns an unsupported-harness error. Interactive setup can install optional tools for the supported subset and skills and rules for every selected harness after you confirm. Plain install works without Tokless for every harness. On apply, a missing or outdated Tokless triggers an approval prompt to install the latest Tokless (see step 2 below).

```sh
engentic install --with-tools --only codex
engentic install --with-tools --only codex --apply
engentic doctor --only codex
```

Preview checks the core install plan, calls `tokless --version` and `tokless --help`, and reports the proposed command. For OpenCode, Engentic requests the `opencode2` target and Tokless detects whether OpenCode v2 is installed. The other provider IDs are `claude` and `codex`. A missing or outdated provider blocks apply until an approved bootstrap provides a capable Tokless. If Tokless skips OpenCode, Engentic still installs skills and rules and reports incomplete optional tool wiring. Tokless v1.0.18 lacks the required flags. The v1.0.19 source advertises all three, so v1.0.19 is the required minimum version. [Provider verification record](RELEASE-VERIFICATION.md#v041-tokless-integration)

Apply runs these steps in order.

1. Check the core plan for conflicts and check provider capabilities. Use ordinary `install --migrate` separately to resolve skill collisions.
2. If no Tokless satisfies the required version and flags, explain that Tokless installs and configures the selected tools and ask for approval to install the latest Tokless. Approval downloads the latest release binary for the host platform, verifies it against the release `SHA256SUMS`, installs it to `<home>/.local/bin/tokless`, and re-checks provider capabilities. Declining (or giving no input) installs nothing and stops before provider or core changes. For core rules and skills only, run `engentic install --apply` without `--with-tools`. Preview never prompts and never downloads.
3. Run `tokless --tools rtk,projectmem,context-mode,codegraph,caveman,ponytail --agents <ids> --add --no-project --no-self-update`. The provider receives closed stdin, writes output to stderr, and runs with `--home` as both `HOME` and its working directory.
4. Plan the core install again against the updated files, then apply it.
5. Check static tool wiring for the selected harnesses.

Use `--with-tools` only with plain install preview or apply. Provider failure skips core apply and can leave partial provider changes. Core failure after provider success also leaves provider changes in place. The ownership manifest records tools per harness, harness-to-provider IDs, provider version, phase results per selected harness, and a timestamp under `integrations.tokless`. Repeated installs add tool selections and retain previous selections per harness. Uninstall forgets only the selected harnesses. Use Tokless to remove its tools and configuration. An engentic rollback restores the core installer’s backup.

Caveman and Ponytail are instruction-only Tokless tools. Tokless writes their sections into the same global instruction files that Engentic core rules use, inside its own managed body. That body also carries a Principles section. Where provider text conflicts with Engentic core rules, the core rules prevail: verification evidence, targeted tests, independent review, and complete reporting still apply in full. Tokless preserves user content outside its managed body. Repeated installs keep the managed body unchanged.

### Doctor evidence

Doctor reports `toolchain` when the ownership manifest records a toolchain expectation. Use `--only` to inspect one harness. The report includes phase results for the selected harnesses under `harness_phases`. `PASS` means doctor found the expected configuration. `FAIL` reports missing wiring or a failed installation phase. An unreadable or malformed configuration can produce `UNVERIFIED` and an incomplete result. Inspect the reported files to diagnose the failure. All checks set `runtime_probed` to `false`.

| Harness | Static evidence |
| :-- | :-- |
| Claude Code | MCP entries in `.claude.json`, RTK’s PreToolUse hook and ProjectMem’s SessionStart hook in Claude settings, and Caveman and Ponytail instruction sections in `CLAUDE.md`. |
| Codex | MCP entries in `config.toml`, the corresponding RTK and ProjectMem hooks in `hooks.json`, and Caveman and Ponytail instruction sections in `AGENTS.md`. |
| OpenCode | Enabled MCP entries for CodeGraph and ProjectMem, a Context-Mode plugin entry, RTK and ProjectMem plugin files, and Caveman and Ponytail instruction sections in the selected directory’s `AGENTS.md`. OpenCode v2 can use the shared configuration and plugin directories. |

Doctor checks OpenCode v2 configuration without launching OpenCode or an MCP server. It uses `OPENCODE_CONFIG_DIR_V2` when set. The shared directory fallback uses `OPENCODE_CONFIG_DIR` or the default `~/.config/opencode` under the configured XDG path. Doctor reports a saved v1 toolchain expectation as unverified and gives the command to refresh it after upgrading.

## Read-only audits (`audit`)

- `engentic audit [--home PATH] [--json]` checks Claude Code, Codex, OpenCode, Pi, Antigravity, Muse Copilot, and Cursor configuration. It defaults to your home directory. Exit status `1` indicates a failed check or an audit error.
- `engentic audit env [repos...] [--json]` reports Git worktrees, CodeGraph index and lock files, and optional Watch Out Kitty status and suggestions. It defaults to the current directory. If `wok` is absent or offline, the Git and CodeGraph checks still run.

The harness audit reports static findings. Measure runtime cache and tool discovery behavior separately.

## Project discovery and overlay initialization (`init`)

`engentic init` runs discovery, prepare, and apply on macOS, Linux, and Windows. On Windows, it accepts native checkout paths and Git paths with forward slashes. Proposal evidence paths always use forward slashes.

`engentic init` runs read-only by default. It inspects allowlisted manifests,
root documentation, and workflow YAML text lines, executes only `git`
(`rev-parse` and `remote get-url`), never accesses the network or a model, never
executes project scripts, and never reads secret-bearing files. Discovery does
not validate CI workflows. Diagnostics (`--verbose`) and errors go to stderr so
stdout stays pure JSON.

Run these examples from the target repository in the same shell. If temporary
directory creation or discovery fails, stop and clean up any directory created.

```sh
proposal_dir="$(mktemp -d /tmp/engentic-init.XXXXXXXXXX)" &&
  engentic init --root . > "$proposal_dir/original.json" &&
  cat "$proposal_dir/original.json"
```

Review the original proposal, including its text and digests, before applying
it to create `.agents/workflow.md`.

```sh
engentic init --root . --apply "$proposal_dir/original.json"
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
engentic init --root . --prepare "$proposal_dir/original.json" \
  --overlay-file "$proposal_dir/overlay.md" > "$proposal_dir/prepared.json"
```

Use a different output file: shell redirection truncates its destination before
the command runs. Preparation checks the original proposal and both digests,
preserves its evidence and checkout identity, validates the supplied text, and
emits a new proposal with updated digests. It also accepts a
`no-overlay-needed` proposal. Preparation does not refresh discovery or create
an overlay. Review the final `overlay.text`, `overlay.sha256`, and
`proposal_digest` before approving and applying it with
`engentic init --root . --apply "$proposal_dir/prepared.json"`. Apply still checks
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

`engentic init --apply FILE` is create-only and atomic: it never overwrites an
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

- On POSIX, directories whose names contain a backslash are skipped during evidence scanning.
- The overlay renderer emits only authoritative offline facts (`## Tracker` when the forge is known) and leaves candidate verification commands and prose convention matches in `candidates` for review. `--prepare` accepts any sections defined in `contracts/OVERLAY-TEMPLATE.md` (including `Docs` `Prose feedback` and optional `Tools` `ProjectMem: off | local`), and the renderer never invents the `Performance` section listed in `contracts/WORKFLOW.md`.
- Canonical remote identity lowercases `owner` and `repo` segments.
- A first-time Gitea checkout on a custom hostname with no existing `.agents/workflow.md` reports `identity.forge: "unknown"` (preserving sanitized `host`, `owner`, `repo`, and `canonical_id`); confirm the forge interactively or declare `Forge: Gitea` in the overlay.

## Offline session sanitizer (`session`)

`engentic session` provides four offline commands:

```sh
engentic session extract input.jsonl -o evals/staging/digest.json
engentic session approve evals/staging/digest.json
engentic session check-approval evals/staging/digest.json
engentic session revoke evals/staging/digest.json
```

Extraction streams one LF-delimited JSON record at a time. It keeps literal Unicode line separators inside JSON strings. Output defaults to structural counts. Use `--include-excerpts` to opt in to redacted excerpts and `--max-snippets` to set the limit for each excerpt type (default 40). Structured error values are replaced with a redaction marker.

Run extraction from the intended workspace. The binary uses `evals/staging/` relative to the working directory. For in-staging extraction, Git must report both the digest and its approval sidecar as ignored. Extraction fails if either file is tracked or Git cannot verify the ignore rules. The binary enforces mode `0700` on managed staging directories and refuses symlinked staging directories. Use `--allow-outside-staging` to explicitly choose another directory. The flag does not bypass the check for in-staging paths. Digest and sidecar files use mode `0600`. On Windows, requested modes map to the read-only bit only; these directories and files rely on the user profile ACLs instead of exact mode bits.

Manually review the digest before approval. Approval binds to the SHA-256 of the exact digest bytes (`check-approval` prints only status and metadata). Commands exit `0` on success, `1` on an operational error or failed approval check, and `2` for invalid arguments.

## Independent review dispatch (`review dispatch`)

`engentic review dispatch` dispatches read-only `/engentic-review` passes to an
independent model pane in `cmux`.

Flags: `--repo PATH` (default `.`), `--head-sha REF` (required unless cleaning
up), `--issue REF`, `--pr REF`, `--branch NAME` (auto-detected when the commit
is reachable from the current branch), `--handoff FILE`, `--reviewer-cmd CMD`
(default `claude`), `--worktree-root DIR`, `--target-surface NAME` (requires
`--surface-cwd DIR`), `--execute`, `--cleanup-worktree PATH`, `--cleanup-all`.
No positional arguments are accepted.

The reviewer runs as a separate session, at its harness's default model and
effort. `--reviewer-cmd` is launched as given with the prompt appended, so it
can carry the caller's settings: `--reviewer-cmd "claude --model opus --effort xhigh"` or
`--reviewer-cmd "codex -m gpt-6.2-sol -c model_reasoning_effort=high"`. Pass the
model too: effort alone starts the reviewer on the user's default model, which
can be a higher tier. Codex 0.177 has no dedicated effort flag: `-c` sets `model_reasoning_effort`, and `codex --help` marks `-c` deprecated; a `-p <profile>` whose profile sets `model` and `model_reasoning_effort` is the alternative. An existing
`--target-surface` keeps its own settings.

Dry run is the default: it resolves the full SHA and branch context and prints
`{"mode":"dry-run", ...plan}` without creating anything. `--execute` creates
the pinned review worktree, registers it, verifies it, and runs `cmux`,
printing `{"mode":"executed", ...result}`; if `cmux` fails, the freshly created
worktree is removed and the registry is left consistent. Cleanup prints the
cleanup document with no `mode` key.

Managed review worktrees are recorded in
`<git-common-dir>/engentic-review-worktrees.json`. Cleanup removes only
registered clean worktrees: unregistered, user-owned, and dirty worktrees are
refused or skipped, and a cleanup that skips dirty worktrees exits `1`.
A missing `--head-sha` without a cleanup flag is a usage error (exit `2`);
runtime failures print `ERROR: <message>` to stderr and exit `1`.

## Output and exit codes

Standard input, output, and error are used directly by the Go subcommands (or inherited when dispatching sub-processes such as `git`, `cmux`, or `sqlite3`).

| Exit code | Meaning |
| :-------- | :------ |
| `0` | Success (`--help`/`--version`, passing check, or completed operation) |
| `1` | Operational error, check failure, or `init --apply` refusal |
| `2` | Usage error, such as an unknown subcommand or invalid flag |

### Output convention

JSON on stdout is the machine contract: converting a human-readable
message to a table never changes any JSON field or stream. Human text goes
to stdout for help and text reports. Diagnostics go to stderr. An
`ERROR:` line reports a failure. A command can succeed with `WARNING:` lines.

General-purpose tables use plain aligned text, rendered
with the standard library `text/tabwriter` through the shared
`internal/tabtext` helper. Cell values have tabwriter structure bytes
replaced with spaces byte-wise, so values from filenames (including invalid
UTF-8) stay copyable and align the same whether piped or on a terminal. The
one exception is byte `0xff`, the tabwriter escape byte, which renders as
`?`.

The table-versus-lines decision is per message:

- Structured records with stable fields become aligned tables (flag
  defaults, audit findings, blocked collision targets).
- Commands such as `validate` and `init` use one line per diagnostic.
- The remaining messages stay lines: the citations report (its text
  format is mirrored by `scripts/verify-citations.py` and tabulating one
  row would cost more than it saves), rollback refusals (fail-fast on a
  single target, not a list) and skipped targets (paths only, no reason),
  and the one-line top-level `--help` command list.
- [Doctor](#doctor-output) uses a terminal-aware report with an optional
  ANSI palette. It defaults to JSON for redirected output. Install and
  migration previews are JSON-only.

Asserted tokens are part of the contract and survive restyling: tests and
scripts match strings such as `<check>: PASS`, the citations summary line,
and refusal phrases. Update those matches only where a layout intentionally
changes.

## Initializer integration seam

External callers and wrappers may invoke `engentic init` directly. The CLI
needs no model credentials, no Python runtime, and no optional MCP
integrations, and it never edits global configuration on its own.
