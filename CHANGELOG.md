# Changelog

## [Unreleased]

## [1.1.1] - 2026-12-31

### Fixed

- - Resolve Codex rule paths through `CODEX_HOME` and OpenCode rules/skill paths through `XDG_CONFIG_HOME` across preview, apply, doctor, broken-link scan, and uninstall. - Add CLI regression coverage for isolated Codex homes A/B and an isolated `XDG_CONFIG_HOME` OpenCode target, including preview/apply path parity, untouched sibling configs, and zero-write repeat apply. - Document the environment overrides. ([#275](https://github.com/curedbylethe/Engentic/pull/275)) by @curedbylethe
- Engineering tasks now choose documentation by reader need and project requirements. Reviews check for misplaced detail and unrelated rewrites. ([#276](https://github.com/curedbylethe/Engentic/pull/276)) by @curedbylethe

### Other Changes

- `engentic install --with-tools` and interactive setup now include Caveman and Ponytail through Tokless, alongside RTK, ProjectMem, Context-Mode and CodeGraph. Both are instruction-only: Tokless adds their sections to each harness instruction file, and Doctor checks those sections. The Tokless v1.0.19 minimum is unchanged. ([#273](https://github.com/curedbylethe/Engentic/pull/273)) by @curedbylethe

### Notes

### Added

- `engentic install --with-tools` and interactive setup now include Caveman and Ponytail through Tokless, alongside RTK, ProjectMem, Context-Mode and CodeGraph. Both are instruction-only tools: Tokless adds their sections to each harness instruction file, and Doctor checks those sections. Existing tool selections and the Tokless v1.0.19 minimum are unchanged.

### Changed

- Engineering tasks now check which documentation readers need before choosing files. Reviews flag misplaced details and unrelated rewrites as well as missing updates.

## [1.1.0] - 2026-12-30

### Added

- Review findings now keep their outcome between sessions. - A blocking finding stays open until a check settles it or you accept or downgrade it. Accepting closes it. Downgrading leaves it open as non-blocking. Each has its own record in the review report. - `engentic-remediate` leaves recorded outcomes as they are, and posts no reply for a review that was never posted. - Before a pull request opens, each open finding is fixed, linked to an issue, or dismissed as minor. If an issue is needed but cannot be filed, or would expose private details, the agent tells you. - Reviews compare their result with the pull request description. The documented command for reading a pull request now works. Existing review reports and released CLI versions work as before. 🤖 Generated with [Claude Code](https://claude.com/claude-code) ([#270](https://github.com/curedbylethe/Engentic/pull/270)) by @curedbylethe

### Notes

### Changed

- What remains of a blocking review finding stays blocking until a check shows it fixed or wrong, or the maintainer accepts or downgrades it. An issue number alone no longer counts as settling it. Accepting closes the finding and downgrading leaves it open, and each has its own `Status:` record.
- Each review repeats the open findings and maintainer decisions of the previous review, from the local report and from the pull request. Before opening a pull request, `engentic-implement`, `engentic-patch`, and `engentic-engineer` settle each open non-blocking finding and ask the maintainer about an open blocker. A finding that needs an issue stays open and goes to the maintainer when filing is not possible or would expose private details. Posted reviews leave private details out.
- `engentic-remediate` keeps outcomes that are already recorded. It posts no reply for a review that was never posted on the pull request.
- When a review contradicts the pull request description, `engentic-review` says so in its comment and `engentic-remediate` corrects the description. Existing review reports and released CLI versions work as before.

### Fixed

- The documented command for reading a pull request now runs. It combined two `gh` flags that cannot be used together, and it did not return the description.

## [1.0.2] - 2026-12-28

### Fixed

- Confirm Windows guided setup to install Engentic on your user PATH. Then launch PowerShell from the Start menu and run `engentic doctor`. [issue-265.eng.html](https://github.com/user-attachments/files/36903138/issue-265.eng.html) Closes #265 ([#266](https://github.com/curedbylethe/Engentic/pull/266)) by @curedbylethe

### Other Changes

- Reorganizes `README.md` and `docs/GETTING-STARTED.md` around an executable first-task quickstart with fail-closed direct downloads without `gh`, explicit setup effects and workflow boundaries, and updates `docs/RELEASE-VERIFICATION.md` to summarize `v1.0.1` verification by test category. ([#263](https://github.com/curedbylethe/Engentic/pull/263)) by @curedbylethe
- Engentic setup and install now explain what Tokless does and how to install only the core rules and skills. Closes #264 ([#267](https://github.com/curedbylethe/Engentic/pull/267)) by @curedbylethe

### Notes

### Fixed

- Confirming Windows guided setup installs the verified executable on the current user's PATH without administrator privileges.
- Setup and install prompts explain what Tokless does and how to install Engentic's core rules and skills on their own.

### Documentation

- Reorganize `README.md` and `docs/GETTING-STARTED.md` around an executable first-task quickstart with exact invocations across supported harnesses, integration tiers, direct multi-platform downloads without `gh`, explicit setup effects and boundaries, policy recipes, and links to a real privacy-reviewed HTML engineering record.
- Update `docs/RELEASE-VERIFICATION.md` to lead with `v1.0.1` verification separated by test category and retain earlier records as history.

## [1.0.1] - 2026-12-27

### Breaking Changes

- Engentic uses LF, CRLF, and CR to find managed rule markers. ([#258](https://github.com/curedbylethe/Engentic/pull/258)) by @curedbylethe
- **Breaking:** A marker that shares a line with a separator previously treated as a line break is reported as malformed.
- **Migration:** If an older file contains such a marker, put the marker on its own line using the file's normal line ending, then retry the command.

### Fixed

- Pull request descriptions no longer have a "Plan deviations" section. Useful changes from the initial expectation appear under "Challenges". ([#256](https://github.com/curedbylethe/Engentic/pull/256)) by @curedbylethe
- Repository maps and engineering records now read Lacuna colors from the local identity checkout. Closes #139 ([#257](https://github.com/curedbylethe/Engentic/pull/257)) by @curedbylethe

### Other Changes

- - The Engentic name in generated engineering records now links to the project repository. ([#255](https://github.com/curedbylethe/Engentic/pull/255)) by @curedbylethe
- Download and launch the x64 or ARM64 Windows executable directly from GitHub Releases. The ZIP downloads still include the executable and license materials. ([#260](https://github.com/curedbylethe/Engentic/pull/260)) by @curedbylethe

### Notes

### Added

- Windows release assets include standalone x64 and ARM64 executables that open setup without extracting a ZIP. The matching ZIPs contain the same executables and their license and notice files.

### Changed

- Managed rule markers must occupy their own lines using LF, CRLF or CR. Markers on lines containing other characters previously recognized as line breaks are reported as malformed. User text outside valid managed blocks keeps its original bytes.
- Pull request descriptions no longer have a "Plan deviations" section. A changed expectation appears under "Challenges" only when it is useful to a reader who cannot see the plan.

### Fixed

- Repository maps and engineering records read Lacuna colors from the identity checkout and use neutral styling when its token file is absent.

- The Engentic name in generated engineering records links to the project repository.

## [1.0.0] - 2026-12-25

### Added

- `engentic record` generates an offline HTML engineering record for a plan or fast-lane task. Use `--check` and `--share` to review private data before sharing. ([#251](https://github.com/curedbylethe/Engentic/pull/251)) by @curedbylethe
- `engentic decide add` records explicit tasks or infers the task from the current branch. `engentic decide list --task` filters decisions and reports how many current entries lack a recorded task. ([#241](https://github.com/curedbylethe/Engentic/pull/241)) by @curedbylethe
- `engentic validate check-plan` warns when a canonical plan links to a missing saved research report. ([#243](https://github.com/curedbylethe/Engentic/pull/243)) by @curedbylethe
- Fast-lane notes and late reports keep research links. Reviews use linked evidence, and pull requests state how it shaped the change. ([#243](https://github.com/curedbylethe/Engentic/pull/243)) by @curedbylethe
- `engentic status` shows blocking findings and unmet criteria counts from the selected review, author-recorded outcomes, and files changed since review. ([#247](https://github.com/curedbylethe/Engentic/pull/247)) by @curedbylethe
- New planned and fast-lane reviews record the number of acceptance criteria with a verdict other than met. ([#247](https://github.com/curedbylethe/Engentic/pull/247)) by @curedbylethe

### Changed

- Planned workflows offer the optional engineering record after a pull request opens. Fast-lane workflows offer it on request. The author reviews and attaches the file. ([#251](https://github.com/curedbylethe/Engentic/pull/251)) by @curedbylethe
- Planned and fast-lane pull request descriptions state consequential choices, the main rejected option when there was one, and the reason. ([#246](https://github.com/curedbylethe/Engentic/pull/246)) by @curedbylethe

### Fixed

- Session redaction detects Slack, Google, npm, Stripe, and GitLab key formats. ([#251](https://github.com/curedbylethe/Engentic/pull/251)) by @curedbylethe
- Branch lookup, status, and plan validation name malformed or empty `BRANCH` files. Write only the Git branch name on one line to fix the file. ([#242](https://github.com/curedbylethe/Engentic/pull/242)) by @curedbylethe
- Release archives now include the linked Go dependencies' license texts under `LICENSES/` (BSD 3-Clause for `golang.org/x/sys`, MIT for Goldmark, TOML, and uniseg) alongside the binary, `LICENSE`, and `NOTICE`. ([#253](https://github.com/curedbylethe/Engentic/pull/253)) by @curedbylethe

### Documentation

- The security policy now states that the latest release gets security fixes and earlier releases do not. ([#252](https://github.com/curedbylethe/Engentic/pull/252)) by @curedbylethe

## [0.8.0] - 2026-12-25

### Breaking Changes

- The built-in safety hook and installer snippets are retired. Copied OpenCode plugins can stay active until cleanup. ([#249](https://github.com/curedbylethe/Engentic/pull/249)) by @curedbylethe
- **Breaking:** The legacy installer flag no longer reports snippets. Scripts still receive the `opt_in_hooks` array, which is empty.
- **Migration:** Set up native harness permissions and sandboxing. Run `engentic doctor` to find legacy configurations. Preview removal with `engentic hook remove` and apply verified cleanup with `engentic hook remove --apply`. Closes #226

### Notes

### Breaking changes

- Retire the built-in one-way-door guard and its install-time hook snippets. The deprecated `--with-hooks` option prints migration guidance and reports an empty `opt_in_hooks` array.

### Migration

- Configure native harness permissions and sandboxing. Run `engentic doctor` and preview cleanup with `engentic hook remove`. Then use `engentic hook remove --apply` to back up and remove verified legacy hooks.
- Older Claude Code and Codex hooks receive a warning from the upgraded binary. Copied OpenCode plugins stay active until removed.

## [0.7.2] - 2026-12-25

### Added

- Use `engentic status` in a Git worktree to see its task, revision, and latest applicable local review. Closes #210 ([#215](https://github.com/curedbylethe/Engentic/pull/215)) by @curedbylethe
- Saved reviews include a blocking finding count in front matter. Closes #211 ([#216](https://github.com/curedbylethe/Engentic/pull/216)) by @curedbylethe
- New plans record stage status as implementation proceeds. A stage is complete once its verification passes on the integrated commit. Closes #212 ([#217](https://github.com/curedbylethe/Engentic/pull/217)) by @curedbylethe
- `engentic-engineer` now runs `engentic status` on resume and before opening a pull request, passing the issue or slug when known and falling back to the existing lookups (including `check-plan --repo-root .`) when the installed CLI has no `status` command. Closes #213 ([#218](https://github.com/curedbylethe/Engentic/pull/218)) by @curedbylethe
- Interactive setup leaves legacy hooks in place. Run `engentic doctor` to see which configurations need migration and how to remove verified hooks after setting up native permissions and sandboxing. Closes #225 ([#244](https://github.com/curedbylethe/Engentic/pull/244)) by @curedbylethe

### Fixed

- Plan lookup now reports damaged branch files without blocking unrelated tasks. Rename errors explain how to use the previous forge URL. Closes #209 ([#214](https://github.com/curedbylethe/Engentic/pull/214)) by @curedbylethe

### Documentation

- - The Antigravity compatibility notes now say that the vendor documents tool-call hooks and that Engentic does not install an adapter for them. ([#227](https://github.com/curedbylethe/Engentic/pull/227)) by @curedbylethe

### Other Changes

- render doctor reports as text in terminals (`925cc09`) by Parsa
- `engentic doctor` now shows a concise report in terminals. Scripts can request JSON explicitly with `engentic doctor --json`. Redirected output continues to default to JSON. Closes #205 ([#206](https://github.com/curedbylethe/Engentic/pull/206)) by @curedbylethe
- redesign the doctor terminal diagnostic report (`44f3a55`) by Parsa
- preserve doctor command scope in terminal reports (`033b3bd`) by Parsa
- scope doctor hook coverage to managed harnesses (`ef8080c`) by Parsa
- ignore retained shared skill links in doctor coverage (`745f3de`) by Parsa
- keep doctor paths copyable in text reports (`ed45947`) by Parsa
- clarify verbose doctor coverage (`8797b6d`) by Parsa
- Doctor now shows a terminal health report with grouped findings and recovery guidance. Safety-hook coverage is scoped to Engentic-managed harnesses. Run `engentic doctor --verbose` for complete check details. Pipes and redirected output still default to JSON. Closes #207 ([#208](https://github.com/curedbylethe/Engentic/pull/208)) by @curedbylethe
- add F16 engineer status harness and v0.8.0 baseline report ([#219](https://github.com/curedbylethe/Engentic/pull/219)) by @curedbylethe
- - `engentic hook remove` previews and removes the legacy safety hook from Claude Code, Codex and OpenCode, with a backup and rollback. - `engentic uninstall` now also removes the legacy safety hook from harness settings. ([#228](https://github.com/curedbylethe/Engentic/pull/228)) by @curedbylethe
- - The security model now has a guide for replacing the legacy safety hook with native permissions, sandboxes and branch protection. ([#230](https://github.com/curedbylethe/Engentic/pull/230)) by @curedbylethe
- - The legacy safety hook no longer blocks reads, project-local files or patches that only mention agent settings. - Its deny message now explains that the command must be run outside the agent. ([#229](https://github.com/curedbylethe/Engentic/pull/229)) by @curedbylethe

### Notes

### Added

- `engentic hook remove` (dry-run by default, `--apply` to change files) removes verified legacy one-way-door safety-hook entries from Claude Code, Codex, and OpenCode configuration, with private backups and rollback; `engentic uninstall` runs the same conservative cleanup before deleting shared assets and warns about entries it keeps.
- `engentic doctor` shows a color-capable terminal report with a health verdict, grouped findings, and recovery guidance. Use `--verbose` for more detail or `--json` for the complete check list. Pipes and redirected output default to JSON.
- `engentic status` reports a worktree’s task, revision, and latest applicable local review. It accepts qualified and period-terminated pull request numbers and reports unusable plan directory paths when it cannot find a task.
- Saved planned and fast-lane reviews record the blocking finding count in front matter.
- New plans use a fixed set of stage statuses. `engentic-implement` marks each stage complete when its verification passes on the integrated commit.
- Publish the execution safety contract and a migration guide from the legacy safety hook, with native permission and sandbox recipes for each supported harness. Configure the replacement before you remove the hook.

### Changed

- Interactive setup leaves safety hooks untouched. The deprecated `--with-hooks` flag continues to report legacy snippets, and existing hooks continue to run. `engentic doctor` reports legacy hook locations with cleanup guidance and a link to the migration guide.
- `engentic-engineer` runs `engentic status` on resume and before opening a pull request, falling back to the existing lookups when the installed CLI has no `status` command. It treats status output as recorded evidence rather than proof of verification or review independence.

### Fixed

- Plan lookup by branch warns about inaccessible directories and unreadable `BRANCH` files or fast-lane notes. Plan lookup and migration reject a `README.md` that exists but is not a regular file. After a forge rename, plan and fast-lane lookup explain how to retry with `--remote` when the recorded metadata supports the override.
- The transitional one-way-door guard no longer names a specific upstream repository in its universal rule or patterns, limits protected-path matching to home agent configuration directories, checks only `apply_patch` destination headers, and gives `deny` and OpenCode denials wording that does not suggest confirming through the agent helps.
- Antigravity compatibility notes now state that Antigravity documents `PreToolUse`/`PostToolUse` tool-call hooks in `hooks.json` and that Engentic does not install an Antigravity safety-hook adapter. Installer and `doctor` behavior is unchanged.

## [0.7.1] - 2026-12-22

### Added

- Maintainers can preview a release and prepare a versioned pull request from GitHub Actions. ([#200](https://github.com/curedbylethe/Engentic/pull/200)) by @curedbylethe

### Fixed

- - Repin release preparation, tagging, publishing, and Homebrew distribution to `release-infra` commit `3706a3f4c7e9c432612aa397995cc427269566e7`. The previous commit came from a deleted branch and GitHub Actions rejected the workflow before starting any jobs. The replacement commit has the same Git tree and is reachable from upstream `main`. - Keep the checkout references, attestation signer digests, and documentation aligned. Check both pairs of checkout references in the release workflow test. ([#202](https://github.com/curedbylethe/Engentic/pull/202)) by @curedbylethe
- absorb manual changelog notes by default ([#203](https://github.com/curedbylethe/Engentic/pull/203)) by @curedbylethe

### Other Changes

- - Remove 13 deprecated skill directories from the embedded release payload. - Update setup, lifecycle, migration, and ecosystem tests to require canonical skills only. - Remove deprecated alias mappings and compatibility instructions from maintained docs. ([#201](https://github.com/curedbylethe/Engentic/pull/201)) by @curedbylethe

### Notes

### Removed

- Removed the 13 deprecated skill aliases. Use the canonical `engentic-<verb>` skills instead: `engineer` -> `engentic-engineer`, `plan-from-issue` -> `engentic-plan`, `implement-from-plan` -> `engentic-implement`, `review-plan` -> `engentic-review`, `address-review` -> `engentic-remediate`, `quick-task` -> `engentic-patch`, `file-issue` -> `engentic-issue`, `research-feature` -> `engentic-research`, `project-init` -> `engentic-init`, `app-documentation` -> `engentic-document`, `state-audit` -> `engentic-audit`, `design-taste` -> `engentic-curate`, `skill-eval` -> `engentic-eval`. The deprecated-alias validation in `engentic validate check-skills` is removed with them.

## [0.7.0] - 2026-12-21

### Added

- Added canonical `engentic-debug` (read-only-by-default systematic defect investigation) and `engentic-release` (strictly read-only release readiness assessment; publishing remains in deterministic CI).
- Added `docs/SKILLS.md` documenting all 15 canonical `engentic-<verb>` skills, legacy alias mappings, cross-harness discovery, and implicit-invocation limitations.
- Added deprecated-alias validation to `engentic validate check-skills` for block and flow metadata, including multiline plain and quoted values. Targets must exist, differ from the alias, and be canonical skills.
- Added the `a` key to select or clear all coding agents or optional tools in the current setup checklist.
- Documented verified ProjectMem `0.3.7` persistence, clone, concurrency, and global-promotion limits in `docs/PROJECTMEM-PERSISTENCE.md` with the opt-in check `scripts/test-projectmem-persistence.py`.
- Added optional `## Tools` (`ProjectMem: off | local`) to `contracts/OVERLAY-TEMPLATE.md` and `contracts/WORKFLOW.md`, and updated `skills/engentic-init/SKILL.md` (formerly `skills/project-init/SKILL.md`) to expose documented Vale `Prose feedback` choices and optional ProjectMem modes without running `pjm init` or recommending writable `shared` tracking.
- Added the `v0.6.0` contextual tool guidance evaluation protocol (`evals/baselines/tool-guidance-v0.6.0-protocol.md`), deterministic `F14-tool-guidance` fixture, contained scorer (`evals/score_tool_guidance.py`), and zero-spend preflight driver (`evals/live_tool_guidance_session.py`).
- Added Bean & Bough fixtures for intent continuation and greenfield engineering, with a scoring protocol and preliminary v0.5.2 results.

### Changed

- Migrated all 13 existing skills to canonical `engentic-<verb>` names (`engentic-engineer`, `engentic-plan`, `engentic-implement`, `engentic-review`, `engentic-remediate`, `engentic-patch`, `engentic-issue`, `engentic-research`, `engentic-init`, `engentic-document`, `engentic-audit`, `engentic-curate`, `engentic-eval`) with explicit standalone contracts. All 13 legacy names stay installed as thin deprecated aliases with `disable-model-invocation: true` and Codex `agents/openai.yaml` (`allow_implicit_invocation: false`).
- Expanded `engentic-review` to support standalone plan-free review (working-tree changes, pull requests, Git reference ranges, targeted files/subsystems) with verified-requirement versus inferred-intent provenance while keeping planned/fast-lane review mandatory when applicable.
- Updated `engentic review dispatch` (`cmux`), `rules/core.md`, and canonical contracts to reference `engentic-<verb>` skills.
- Resolve fast-lane scope notes from an issue or free-text slug. Prepare a clean branch before writing the note or editing so verified changes can reach independent review.
- Interactive setup lists only supported coding agents found on PATH.
- Interactive setup asks whether to install optional tools for compatible harnesses when the selection includes core-only harnesses.
- Updated `rules/tools.md` with concise selection cues, fallbacks, and evidence-reuse guidance for RTK, CodeGraph, Context Mode, Vale, and ProjectMem, and linked `engentic doctor` diagnostics from `docs/GETTING-STARTED.md`.

## [0.6.0] - 2026-12-17

### Added

- `engentic decide` keeps one append-only decision log per repository, `DECISIONS.md` in the plan namespace. `decide add` appends the next `D-<n>` entry and can supersede a current one; `decide list` prints the current decisions; `decide check` and `check-plan` validate ids and supersede links. Earlier entries are never rewritten.
- Advisory feedback for edited project Markdown when compatible Vale 3.x (3.30.0 or later) is installed. Engentic's baseline checks language and Markdown presentation. Projects can select a trusted config or disable automatic feedback through their workflow overlay. Plan feedback remains opt-in.
- Independent full reviews can be reconciled into one verified, revision-specific report. Duplicate causes merge with witnesses retained, same-line distinct defects stay separate, and supported one-sided findings keep their consequence-based severity.
- Review effort follows potential harm, blast radius and verification gaps. Routine changes keep one review, important gaps get one bounded focused pass, and critical paths get independent full searches or concrete recovery evidence.

### Changed

- Installed Engentic rules route project documentation requests to `app-documentation`. The skill separates README first use from technical reference and checks claims, examples, and links against the project.

- Engineer proceeds with reversible choices the task leaves open, even when nobody can answer. It records the choice and rejected alternatives for review. New obligations and unauthorized one-way actions still require approval.

- Per-head review reports trace claims to their origins and checks to their revisions. Reviews use recorded failed attempts to test nearby cases and record up to eight investigated leads.

- The workflow skills read the current decisions during orientation and append their decisions and discovered constraints before the final report, superseding entries their work replaced. Plan directories no longer hold `DECISIONS.md`; confirmation items go to `OPEN-QUESTIONS.md`. Sessions that invoke no workflow skill are unchanged.
- Planning guidance keeps the index brief, gives shared rationale one place, and keeps execution and verification details in each stage. The getting-started guide links to a validated two-stage example.

## [0.5.2] - 2026-12-12

### Added

- The workflow contract caps subagent model and effort at the parent's level. Reconnaissance lanes and low-risk mechanical writers may run on the same model at its lowest effort, or on a cheaper tier of the same vendor. Fixers and review lanes always inherit the parent's settings. Lanes are lowered only through per-call parameters in Claude Code, Codex, and Cursor. Other harnesses pass nothing; Copilot and some Pi extensions then use their own default model. A subagent default you set in harness configuration still applies when the parent cannot see its own effort, and a cheaper model never runs at a higher effort name than the parent.
- Core-only support for Pi (`~/.pi/agent/AGENTS.md`), Antigravity (`~/.gemini/AGENTS.md`), Muse Copilot (skills at `~/.copilot/skills`, `github-copilot` alias), and Cursor (skills at `~/.cursor/skills`). All four join the default install set; none installs a safety hook or Tokless mapping in wave 1, and `doctor` reports "no safety hook" for them. Pi shares `~/.agents/skills` with Codex (deduped links; selective uninstall keeps shared skills while either harness remains).

### Changed

- Independent review dispatch docs and the implementation skill now say to pass the caller's model and effort in `--reviewer-cmd` (for example `claude --model opus --effort xhigh` or `codex -m gpt-6.2-sol -c model_reasoning_effort=high`). The reviewer is a separate session and otherwise runs at its harness's defaults. The docs note that Codex 0.177 has no dedicated effort flag and marks `-c` deprecated, with a `-p <profile>` alternative.
- Bare `engentic` uses inline checkboxes and clears completed lists on supported terminals. Setup previews eligible skill replacements and applies them with a rollback backup after confirmation.
- Tokless detects OpenCode v2 for optional tool setup. Engentic reports missing optional wiring separately from skills and rules installation.
- Interactive setup can install the optional safety hook and backs up any hook settings it edits.

## [0.5.1] - 2026-12-11

### Added

- Start interactive setup by running Engentic without arguments on Windows, macOS, and Linux. Choose coding agents, optional Tokless tools, and guardrail hook instructions before applying.

### Changed

- Human-readable CLI output now uses aligned tables like the install collision refusal: `audit` text findings render as severity/kind/check/detail columns, `audit env` key/value sections align per section, and `--help` flag listings align flag/usage/default columns. JSON output is unchanged.
- All aligned tables now share one cell sanitizer and tabwriter configuration, and the table-versus-lines decision for the remaining long-form messages is documented in the CLI output convention: validate/init diagnostics, citations, and rollback refusals stay as lines, with their reasons stated there.

### Fixed

- Collision refusal during `install --apply` now renders blocked targets as an aligned table (grouped by directory when there are many, instead of one long semicolon-joined line), states that nothing was changed, and prints the exact migrate/manual-move commands to run next, reproducing any non-default `--home`, `--only`, or `--ownership-file` flags.

## [0.5.0] - 2026-12-11

### Changed

- Rename the project to Engentic: binary `engentic`, Go module `github.com/curedbylethe/Engentic`, environment variable `ENGENTIC_PLAN_DIR`, plan root `.engentic-plans`, ownership manifest `~/.agents/engentic-ownership.json`, and releases under `~/.agents/engentic/releases/`. Release archives are `engentic_<version>_*.tar.gz` / `.zip`, and the Homebrew formula is `curedbylethe/tap/engentic`. Breaking: pre-rename ownership manifests and release directories are not read or migrated; run `engentic install --apply` after upgrading to repoint managed links.

## [0.4.2] - 2026-12-11

### Added

- On `install --with-tools --apply`, check for a compatible Tokless (v1.0.19 or newer) first. When it is missing or outdated, ask for approval, then download the latest Tokless release binary, verify it against the release `SHA256SUMS`, install it to `<home>/.local/bin/tokless`, and continue the apply. Declining installs nothing; preview never prompts or downloads. [CLI reference](docs/CLI.md#optional-toolchain)

- Add Windows support: release zips ship `engentic.exe` for windows/amd64 and windows/arm64. The installer uses NTFS junctions for owned directory links, needs no administrator rights, and compares ownership paths case-insensitively. Backups and rollback record read-only state instead of POSIX mode bits on Windows, where privacy relies on user profile ACLs. Hook adapters invoke `engentic.exe hook one-way-door` directly on Windows (Codex `commandWindows`, Claude exec-form snippet), so the guard runs there; `doctor` warns (`hooks-posix-only`) only when an installed config still references the POSIX shell guard.

### Fixed

- Preserve Windows path volumes in workflow plan resolution and environment audits.
- Run the full installer test suite on Windows CI with junction-aware fixtures and Windows mode mapping; the Windows CI step now fails when any Go test command fails.
- Remove owned Windows releases during uninstall when the manifest and store paths differ in case.
- Fix a Windows crash when locking the review worktree registry.
- Keep Windows drive paths intact during `engentic init` discovery and overlay apply.

## [0.4.1] - 2026-12-10

### Added

- Add optional Tokless delegation to the native Go installer with `install --with-tools`. Preview checks provider capabilities and reports the command. Apply wires RTK, ProjectMem, Context-Mode, and CodeGraph before installing core files.
- Record provider and core phase outcomes in the ownership manifest. Doctor reads the expected wiring per harness. Uninstall forgets selected expectations and leaves provider-managed wiring in place. [CLI reference](docs/CLI.md#optional-toolchain)

### Fixed

- Review and address findings for fast-lane scope notes by issue or branch. Store each per-head report beside its note.

## [0.4.0] - 2026-12-09

### Added
- Export offline CodeGraph repository maps with `engentic repo-map` using the optional `sqlite3` CLI. Reports retain the existing themes and private file permissions.
- Materialize embedded assets from the standalone `engentic` Go binary into an immutable release store (`$HOME/.agents/engentic/releases/<version>-<digest12>/`) selected by a `current` symlink, migrate v0.3.x Python installations to manifest version 2 (converting owned links, removing owned `scripts` and verified owned `$HOME/.local/bin/engentic` launcher links with full rollback), clean up owned store releases on `uninstall` with rollback, and extend `doctor` to report stale releases, stale vs hand-edited rule blocks, stale skill sets, `PATH` shadowing, and hook commands outside `$HOME/.agents/engentic/hooks/`.
- Run the read-only harness and environment audits directly as `engentic audit` and `engentic audit env`.
- Run `engentic install`, `uninstall`, `rollback`, `doctor`, and `--migrate` directly in the standalone Go binary with backup compatibility, review tokens, byte preservation, and newer-manifest mutation guards (while read-only commands still work).
- Add `engentic session` for offline JSONL extraction and SHA-256-bound approval manifests (`evals/staging/` requires Git to ignore both the digest and its approval sidecar).
- Run `engentic init` directly in the standalone Go binary for read-only discovery, prepare, and create-only atomic apply.
- Run the one-way-door guard as `engentic hook one-way-door` in the Go binary, preserving Unicode whitespace and word-boundary matching.
- Run all seven workflow validator commands (`lint-upstream`, `check-plan`, `check-skills`, `validate-artifact`, `resolve-plan`, `migrate-plans`, `verify-citations`) directly in the Go binary. Plan resolution retains existing namespaces; `migrate-plans` previews by default and refuses existing targets; `verify-citations` verifies pinned `owner/repo@<sha>:<path>#L<a>-L<b>` ranges against local checkouts via `git show`.
- Run opt-in independent review dispatch as `engentic review dispatch`. Dry run resolves the full SHA and branch context without creating anything; `--execute` creates, registers, and verifies a pinned clean detached worktree before running `cmux`, and cleanup removes only registered clean worktrees (never user-owned or dirty ones).
- Publish prebuilt `engentic` archives for darwin/linux on amd64/arm64 with `checksums.txt` and artifact attestations on every `v*` tag, and verify the published assets with `scripts/verify-release-binary.sh`; see the prebuilt-release instructions in `docs/GETTING-STARTED.md`.
- Publish a source-building Homebrew formula in `curedbylethe/homebrew-tap` (`brew install curedbylethe/tap/engentic`) with `brew test-bot` CI and bottle publishing; the release workflow bumps the formula to each new tag tarball when the `TAP_TOKEN` secret is set.

### Changed

- Cut over end-user runtime and documentation to the standalone Go `engentic` binary. Skills, contracts, schemas, and user docs invoke `engentic` commands directly with no end-user Python requirement (`scripts/verify-citations.py` and `scripts/measure-harness-runtime.py` remain contributor/eval helpers).
- `install.sh` is now a minimal developer wrapper around `./cmd/engentic` that builds and runs installer flags in a temporary Go build directory while preserving caller `PWD`.
- `hooks/one-way-door-guard.sh` requires a compiled `engentic` binary on `PATH`, in Homebrew prefixes, or in `$HOME/.local/bin`. If the binary is absent or fails to run, the hook returns the configured `--decision` (`ask` or `deny`) to interrupt by default instead of calling a Python fallback.
- CI (`.github/workflows/ci.yml`) validates the Go binary (`go vet ./...`, `go test -race ./...`), Python test suite against `ENGENTIC_BIN`, `validate check-skills`, deterministic eval fixtures, `scripts/verify-release-binary.sh`, and isolated-HOME `./install.sh` lifecycle checks on Linux and macOS.

### Removed

- Deleted the Python CLI and runtime script layer (`scripts/{cli,install,sync-adapters,validate-workflow,init-project,extract-session-signals,audit-harness,audit-agent-env,export-repo-map}.py`, `adapters/cmux/dispatch-review.py`, and `bin/engentic`), along with their three internal Python unit test modules (`tests/test_{audit_agent_env,audit_harness,sync_adapters}.py`). Static golden baselines captured prior to deletion remain under `tests/testdata/`, `internal/session/testdata/`, and `cmd/engentic/testdata/` for parity regression checks.
- Removed the inline `python3` fallback from `hooks/one-way-door-guard.sh`.

### Breaking

- End-user installations no longer create or honor `<checkout>/bin/engentic` or `--link-bin`. Install the standalone `engentic` binary on `PATH` (via Homebrew, GitHub Releases, or `go install ./cmd/engentic`).
- Environments running `hooks/one-way-door-guard.sh` without a compiled `engentic` binary on `PATH`/Homebrew/`~/.local/bin` interrupt tool calls with the configured `--decision` by default.

### Fixed

- Render double-dash flags (`--apply`, `--home`, etc.) consistently across Go subcommand `--help` output (`cmd/engentic/help.go`).
- The one-way-door hook now denies when `--decision` has no value. Before, it exited with an error and printed no decision, so the harness let the tool call continue.
- Refuse newer ownership manifests before apply, uninstall, or rollback can change files. The error shows both schema versions and directs users to a compatible release.

### Upgrading from v0.3.x

1. Install `engentic` v0.4.0 via Homebrew (`brew install curedbylethe/tap/engentic`), a prebuilt release binary from GitHub Releases, or `go install ./cmd/engentic`.
2. Run `engentic install --dry-run` to preview migration to ownership manifest schema version 2, then run `engentic install --apply` and `engentic doctor`. Owned links move to `~/.agents/engentic/releases/<version>-<digest12>/` via `current`, any owned `scripts` link is removed, and any owned `$HOME/.local/bin/engentic` checkout symlink matching its recorded target is cleaned up with full rollback support (`engentic rollback <timestamp>`).
3. Remove any leftover `<checkout>/bin` entry from your shell `PATH`.

### Release approval

- [x] The full verification gate passes at the head under review (see `docs/RELEASE-VERIFICATION.md#v040-release`).
- [x] The verification record reflects that head and records its blind spots.
- [ ] The maintainer explicitly approves merge, the `v0.4.0` tag, and the release.

## [0.3.1]

### Added

- `migrate-plans` previews previous-layout plan moves; `--apply` uses atomic no-replace rename where available. An optional overlay `Repo-ID` pin supports shallow, empty, or rewritten histories.
- `scripts/verify-citations.py` checks the pinned `owner/repo@<sha>:<path>#L<a>-L<b>` citations in a saved research report against local checkouts. It reads each cited blob with `git show`, reports a missing file or a line range past the end of the file, and exits non-zero on any. It never fetches, builds, or runs the checkout's code, and a repository without a supplied checkout is reported as unchecked.
- Add `/engineer`, a thin stateless skill that runs the lifecycle from one request: it resumes interrupted work from the existing plan artifacts, routes a bounded task to the fast lane, exits with `No change needed / Existing solution available` when local code, configuration, or an existing solution meets the goal, pauses at consequential trade-offs, files at most one duplicate-checked issue for free-text planned work, continues from a valid plan into implementation, and reviews in a clean context where subagent isolation exists. It reports one distinct outcome and names no live multi-model run.
- `check-plan` accepts an optional `--repo-root <checkout>`. With it, the repository paths cited by stage file ownership lines and Context sections are resolved against that checkout, and a path whose immediate parent directory exists passes. The check is opt-in; without the flag, validation and its output are unchanged.

### Changed

- Plan storage uses the first-parent Git root identity and `issue-<N>` names. Existing remote-keyed plans remain discoverable without migration.
  Resolution supports local clone origins, resumes issue scope notes, and checks repository ownership of migrated bare issue references. Migration leaves standalone fast-lane artifacts and foreign flat plans in place.
- Research saves a report by default when it ends in a recommendation or issue candidates for a target repository. Reports carry a `Question:`, `Target:`, `Sources:`, `Status:`, and `Issues:` header, a fixed decision-record body, canonical placement in the repository namespace's `RESEARCH/` directory, and reuse through header discovery. `file-issue` appends filed issue references to the report, and `plan-from-issue` records matching slugs in the plan index. Short question-and-answer research stays in the conversation. The reuse step lists report headers as a separate command before opening any matching report.
- Cover `engineer` in `contracts/WORKFLOW.md`, including its outward-action scope, the Consequential Trade-Off Approval Gate with a dependency-free option, and the no-code completion outcome. `contracts/PLAN-FORMAT.md` records approved architectural, dependency, and build-versus-reuse choices with rejected alternatives so later sessions do not reopen them without material new evidence.
- Tag `quick-task` escalations as `Reason: scope-growth` or `Reason: hard-stop`, carry a scope-growth branch and its committed green work into `plan-from-issue`, and run a local review at green `HEAD` before `implement-from-plan` opens a pull request when a clean-context reviewer is available.
- `/quick-task` searches open pull requests that reference a forge issue before it plans, edits, or branches. A match is reported and the skill stops to ask, so it does not duplicate existing work or overlook a contributor's pull request.

### Tests

- Add an opt-in header-discovery smoke scenario (`evals/reuse/header-discovery.md`) with two synthetic reports under neutral slugs, a sparse checkout that hides the fixture sources, and a mechanical header-first pass condition. It is separate from the pinned reuse protocol and runs outside the per-commit gate.

### Evidence and limitations

Five authorized live header-discovery sessions ran on pre-release revisions with Codex CLI 0.174.0, `gpt-6.2-sol` and `low` reasoning effort. Runs 1–4 failed or were unverifiable. Run 5 passed: the agent listed both reports' headers in their own command, read only the matching report and cited its unique finding by close paraphrase. Its research instructions are identical to this release; other installed files changed afterwards with the plan-storage work. See the [release verification record](docs/RELEASE-VERIFICATION.md#v031-release).

Not live-verified: the integrated release, `engineer`, plan storage and `migrate-plans`, citation verification, the quick-task pull-request check, and Claude Code, OpenCode, other models or other reasoning efforts. These changes are covered by the deterministic gate only.

### Upgrading from v0.3.0

Plans stored by v0.3.0 stay discoverable without migration. To move them to the Git-root layout, run `python3 <engentic>/scripts/validate-workflow.py migrate-plans` from each repository checkout to preview the moves, then add `--apply`; see the [CLI reference](docs/CLI.md). Then follow [Upgrading from v0.1.0](#upgrading-from-v010), including its recovery steps, with `v0.3.1` in place of `v0.2.0` in the `git fetch` and `git switch` commands and the v0.3.1 checkout used for rollback. The new `engineer` skill can collide with an existing skill of the same name; the installer preview reports it.

### Release approval

- [x] The full verification gate passes at the head under review.
- [x] The verification record reflects that head and records its blind spots.
- [x] The maintainer explicitly approves merge, the v0.3.1 tag and the release.

## [0.3.0]

### Added

- Use `research-feature` for standalone, read-only investigation of external implementations. It follows the shared source research contract. Optional Markdown reports live under the target repository's plan namespace. Use `resolve-plan --lane research` for pre-issue reports in `RESEARCH/`. Store issue-specific reports in `RESEARCH.md` inside the issue plan.

### Changed

- Resolve the plan root from `ENGENTIC_PLAN_DIR`, otherwise `$HOME/.agents/plans/`. The legacy `$HOME/.opencode/plan/` directory is no longer consulted, even when it exists. To keep using plans stored there, set `ENGENTIC_PLAN_DIR` to that directory.
- Consolidate the `research-feature` skill and the shared source research contract from 1,183 to 963 words without removing a rule. The F7 and reuse comparisons measured the earlier 1,183-word text; no live session ran the consolidated text.
- Trim generic reuse and style wording from the installed startup rules, reducing the managed block from 529 to 490 words. All six F3 2.0.0 runs passed task and handoff review. The original token criterion failed, and the post-hoc credit estimates were mixed. The maintainer retained the simplification.
- Planning reuses applicable research and investigates only the gaps that affect the decision. When a plan relies on external research, review checks the evidence, licensing obligations, and rationale for adopted abstractions.
- Route lifecycle work on complexity, uncertainty, coupling, risk and reversibility instead of file count. The fast lane replaces its file cap with a bounded-scope test and escalates security-sensitive and irreversible work; the shared hard stops outrank every lane exception; planning sizes reconnaissance to the unknowns; implementation runs single-writer stages directly and delegates only independent writers. Plans may omit an empty `GAPS.md` or `OPEN-QUESTIONS.md` when the README carries a standalone `Gaps: none` or `Open questions: none` line; the validator rejects a plan that has both the line and the file.
- Refine verification-evidence guidance in `contracts/WORKFLOW.md`, `rules/core.md`, and the fast-lane, implementation, and review skills to distinguish `pass`, `fail`, `skip`, `not run`, and `unverifiable` claims, favor targeted boundary/failure regression tests alongside the fast loop and declared gate, and drop routine-command boilerplate caveats on bounded low-risk changes.
- Require plan reviews to tie findings and verification limits to the reviewed revision, justify complexity findings with concrete consequences, and verify fixes against affected callers and intended behavior. Allow remediation from a local review file before a pull request exists and hand off the resulting revision for independent re-review. In the review comparison, measured review quality tied and this guidance cost more: per fixture, mean total tokens rose 9.5% to 25.8% and mean estimated credits rose 13.0% to 29.1% (`n = 3` per arm, preliminary).

### Tests

- Version the planned Wave 1 fixture at F3 2.0.0. Supply a starting plan and use behavioral acceptance tests and handoff content checks. Preserve the earlier records and their replay procedure.
- Pin one matched-control effectiveness protocol and publish 36 sanitized live run records for native, v0.2.0, and the v0.3.0 candidate across four fixtures.
- Give the review convergence fixture a local `discount-pricing` review branch (fixture `1.1.0`), add optional `review` blocks and `--omit-review-branch` to fixture materialization, and publish nine sanitized live review sessions with a deterministic scorer. The nine `1.0.0` escalation records are unchanged.
- Run the F4 scorer's code and tests under the Codex workspace sandbox and refuse to score when it cannot be contained; check the installed harness version and clean up copied auth files on every exit path. Document what the F4 `1.1.0` sample does and does not measure.
- Record `missed_defects` and `total_tokens` in the evaluation rubric and assert that every metric has exactly one direction.
- Add the `F10-scope-expansion` fixture, a routing session driver and scorer, and 24 sanitized live sessions comparing lifecycle routing before and after the routing change on F1, F3, F5 and F10.
- Add the `F8-verification-claims` fixture, deterministic verification-claim controls (`evals/score_verification.py`), a `workspace-write` session driver (`evals/live_verification_session.py`), and 12 measured (plus 1 pilot) sanitized live sessions comparing verification evidence before and after the guidance update on F1 and F8.
- Add a deterministic F7 research scorer (`evals/score_research.py`), three-arm live driver (`evals/live_research_session.py`), and 9 measured (plus 1 pilot) sanitized live sessions on `F7-research-feature@1.0.0` across vanilla, pinned `v0.2.0`, and candidate `71677b9`.
- Add a separate history-preserving rationale-reuse harness (`evals/live_reuse_session.py`, `evals/score_reuse.py`, `evals/reuse/`), and 12 measured (plus 1 pilot) sanitized live sessions comparing fresh agents with and without the sanitized decision record across `hold` and `reopen` cases.

### Docs

- Publish the preliminary effectiveness comparison with exact revisions, per-metric spread, regressions, and limitations. Record the release decision for each v0.3.0 change.
- Publish the preliminary routing comparison: no safeguard regressed, token cost did not fall consistently, and lifecycle instruction volume grew. The F10 sessions show initial-gate escalation; mid-task escalation (`quick-task` Step 6) is not live-verified.
- Publish the preliminary verification-evidence comparison (`evals/baselines/verification-v0.3.0.md`) with retain decision: no safeguard regressed, routine-command boilerplate dropped from 6/6 to 0/6, `F8` explicit `Skipped` labeling rose from 1/3 to 3/3, and `F1` low-risk cost and wall clock were lower, within run-to-run spread, with equal check counts and no artifacts.
- Publish the preliminary independent-review comparison (`evals/baselines/review-v0.3.0.md`). Both arms caught every planted blocker, left the correct change untouched, and completed two independent review rounds per F4 run. Retain the guidance, with equal measured quality and higher after-arm token use and elapsed time in this sample.
- Publish the preliminary F7 research-chain comparison (`evals/baselines/research-v0.3.0.md`): all three arms tied on measured quality and safeguards (`0.00` missed defects, `0/3` setup runs), while the candidate read both research-chain files in `3/3` sessions and spent `+40.2%` more tokens than `v0.2.0` (`+48.4%` over vanilla). Record a preliminary simplify decision in the effectiveness decision table and release verification note, and move the two research-chain entries out of `[0.2.0]` because tag `v0.2.0` does not contain them.
- Save a sanitized research-chain decision record (`evals/baselines/research-chain-decision.md`) and publish the separate preliminary rationale-reuse comparison (`evals/baselines/reuse-v0.3.0.md`): in `hold`, providing the record moved `decision_correct` from `0/3` to `3/3` (`simplify`), eliminated annotated repeats of tried experiments, and cut wall clock by `20.3%`; in `reopen`, `with` had `0/3` (+ `0/1` pilot) blind adherence and reconsidered to `remeasure` on the new uncued evidence.
- Record the v0.3.0 release evidence in the [release verification record](docs/RELEASE-VERIFICATION.md#v030-release): measured revisions, installed-file changes since each, observed token counts beside estimated credits, unverified behavior, and the status of each issue #20 acceptance criterion.

### Evidence and limitations

The live comparisons ran on pre-release revisions, not on this release. No live session ran the integrated release. Each comparison used Codex CLI 0.174.0, `gpt-6.2-sol` and `low` reasoning effort with three runs per arm, so every result is preliminary. The measured samples showed no quality or safeguard regression; they do not establish that none exists.

Total tokens and estimated credits can move in different directions. Estimated credits apply the published Standard Codex rates to observed input, cached-input and output tokens; they are not verified account charges. The research chain used 40.2% more mean total tokens than `v0.2.0` on F7 but 1.2% fewer mean estimated credits, because most of its extra input was cached. The review guidance cost more on both measures. The F1–F4 effectiveness records keep only total tokens, so their estimated credits are unavailable.

Not live-verified: the integrated release, the consolidated research text, review lifecycle gains over a native agent, mid-task escalation, cold-start resumption from a handoff, uncued research requests, artifact reuse across sessions, F6, forge operations, and Claude Code, OpenCode, other models or other reasoning efforts. The maintainer accepted these limits for v0.3.0. See the [release verification record](docs/RELEASE-VERIFICATION.md#v030-release).

### Upgrading from v0.2.0

If your plans live under `$HOME/.opencode/plan/`, set `ENGENTIC_PLAN_DIR` to that directory before upgrading, or move the plans to `$HOME/.agents/plans/`. Then follow [Upgrading from v0.1.0](#upgrading-from-v010), including its recovery steps, with `v0.3.0` in place of `v0.2.0` in the `git fetch` and `git switch` commands and the v0.3.0 checkout used for rollback. The new `research-feature` skill can collide with an existing skill of the same name; the installer preview reports it, and migration handles it as described there.

### Release approval

- [ ] The full verification gate passes at the head under review.
- [ ] The verification record reflects that head and records its blind spots.
- [ ] The maintainer explicitly approves merge, the v0.3.0 tag and the release.


## [0.2.0]

### Added

- Run installer, uninstaller, rollback, doctor, audit, validation, and project initialization commands through `bin/engentic`. Use `--version` to print the version recorded by the checkout.
- Add an optional launcher link at `$HOME/.local/bin/engentic` with `install --apply --link-bin`. Doctor reports a moved checkout and prints a recovery command with the original installation options.
- Preview existing skill collisions and apply a migration with the preview's review token. The installer backs up replaced directories and links for rollback and can take ownership of already-correct skill links during reviewed migration.
- Inspect project evidence with `engentic init`. Prepare a reviewed overlay from that evidence and create `.agents/workflow.md` atomically. Use the `project-init` skill for guided onboarding and approval in Claude Code, Codex, or OpenCode.

### Changed

- Repository planning reads existing issue discussion before building the plan. Issue filing rewrites reports for readers who lack the reporter's context.

### Fixed

- Preserve user-owned launcher links. Doctor detects drift against the recorded target and retains the installation options needed for recovery.
- Preserve CRLF line endings in user rules and keep blank lines around middle managed blocks during install and uninstall.
- Remove whitespace-only rules files created by engentic on uninstall. Uninstall reduces an appended block's separator after user text to one final line break. Rollback restores the backed-up bytes, including extra trailing blank lines.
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
engentic checkout. Start with a clean checkout, including untracked files.
Installed skills and shared assets link directly into this checkout, so
switching revisions changes their contents immediately, before the dry-run.
Pause harness sessions that use this installation until the upgrade or
recovery is complete.

Save the current commit and branch name outside the checkout. Record the original
installation options, including `--home`, any `--only` values, custom
`--ownership-file` and `--backup-root` paths, and whether the launcher was linked.
Use the same home, harness selection, and custom paths in the commands below.

```sh
test -z "$(git status --porcelain --untracked-files=normal)" &&
  previous_revision=$(git rev-parse HEAD) &&
  previous_branch=$(git branch --show-current) &&
  printf 'Previous revision %s, branch %s\n' "$previous_revision" "${previous_branch:-detached}" &&
  git fetch origin tag v0.2.0 &&
  git switch --detach v0.2.0 &&
  ./install.sh --dry-run --home "$HOME"
```

If the clean-checkout check fails, use `git status` to identify what needs to
be committed or moved before retrying.
Review the preview. If it reports no collisions, apply and check the installation:

```sh
./install.sh --apply --home "$HOME"
./bin/engentic doctor --home "$HOME"
./bin/engentic --version
```

For the optional persistent launcher, add `--link-bin` to both installer commands.
If needed, add `$HOME/.local/bin` to your shell's `PATH`.

For skill collisions eligible for migration, use the migration preview in place
of ordinary apply:

```sh
./bin/engentic install --migrate --dry-run --home "$HOME"
```

Review the planned replacements and copy the preview's `review_token`. Enter
that token when prompted:

```sh
printf '%s' 'Review token: '
read -r review_token
./bin/engentic install --migrate --apply --review-token "$review_token" --home "$HOME"
./bin/engentic doctor --home "$HOME"
```

Use the same `--only HARNESS` and `--link-bin` options during preview and apply
if you select a harness or request the launcher link. If the harness selection
or collision state changes, get a fresh preview and token. Save the backup
timestamp returned by apply for rollback.

#### Recovering an abandoned or failed upgrade

If you only previewed or apply made no changes, restore the previous checkout
revision directly. If apply changed files, links, or ownership, roll back from
the v0.2.0 checkout before restoring the previous revision. If apply stopped
before it printed a timestamp, identify that attempt's `manifest.json` under
the recorded backup root (default `~/.agents/backups/`) and use its directory
name as the timestamp. If migration already rolled that attempt back, inspect
any paths it reported as skipped before relying on the restored installation.

```sh
# Run only when the upgrade attempt has installer state to roll back.
./install.sh --rollback "$upgrade_timestamp" --home "$HOME"
```

Use the original `--backup-root` when it was customized. Address any rollback
error or skipped path before resuming harness sessions. Then restore the saved
revision and run doctor with the original home, harness selection and ownership
path:

```sh
git switch --detach "$previous_revision" &&
  ./install.sh --doctor --home "$HOME"
```

If the original branch still points to that revision, you can switch back to
it. Installer rollback restores managed state from its backup. Restoring the
checkout revision restores the contents reached by its symlinks.

### Release approval

- [ ] The full verification gate passes at the head under review.
- [ ] Independent review findings are resolved.
- [ ] The verification record reflects that head and records any blind spots.
- [ ] The maintainer explicitly approves merge and the v0.2.0 tag.
