# Optional prose feedback with Vale

Vale is a local command-line checker for prose. Engentic's baseline checks
product names, filler, wordiness, vague verification, and selected Markdown
accessibility and formatting issues.

For project documentation, `engentic-document` checks edited Markdown with
Engentic's baseline when a compatible Vale binary is on PATH. Set `Prose
feedback: none` under `Docs` in `.agents/workflow.md` to skip automatic checks.
For plans and scope notes, enable feedback in the overlay or request it
explicitly. An explicit request without a selected config uses the baseline.

Set `Prose feedback: Vale, path/to/.vale.ini` under `Docs` to opt into a trusted
project config. An explicit user request can also select a trusted config.
Use a path relative to the checkout in the overlay. An absent overlay uses
the installed baseline for project documentation.

## Install Vale

Use compatible Vale 3.x releases starting at 3.30.0. The optional regression
uses [Vale v3.32.0](https://github.com/vale-cli/vale/releases/tag/v3.32.0).
Check the installed version with `vale --version`. To reproduce the regression,
download the pinned release archive for your OS
and architecture and verify it against `vale_3.32.0_checksums.txt` before
extracting it. For example, on Apple silicon, run this in an empty directory:

```sh
release=https://github.com/vale-cli/vale/releases/download/v3.32.0
archive=vale_3.32.0_macOS_arm64.tar.gz
curl -fLO "$release/$archive" &&
  curl -fLO "$release/vale_3.32.0_checksums.txt" &&
  (grep -F "  $archive" vale_3.32.0_checksums.txt | shasum -a 256 -c -) &&
  tar -xzf "$archive" && ./vale --version
```

On Windows, use `Get-FileHash -Algorithm SHA256` on the ZIP and compare the
hash with its entry in the checksum file before extracting it. Put the verified
binary on `PATH` and confirm `vale --version` reports `vale version 3.32.0`.
If a compatible version is unavailable, continue normal editorial review.

## Downstream documentation

From the checkout, pass the selected trusted config explicitly and list the
files you edited. For example, with a trusted config at the project root:

```sh
vale --no-global --config="$PWD/.vale.ini" README.md docs/technical-guide.md
```

To use Engentic's installed baseline, pass its config directly:

```text
vale --no-global --config="$HOME/.agents/engentic/contracts/vale.ini" README.md docs/technical-guide.md
```

Use a project config only if you trust its rules and any local assets it
references. Set up project styles through the project's documented process.
For broader coverage, a project can explicitly add the Google or Microsoft
style package through `Packages` and `BasedOnStyles` in its trusted config.
The Engentic baseline uses bundled rules and needs no `vale sync`.
It covers `.md` and `.markdown` files. For `.mdx` or any other unsupported
extension, a summary that reports `0 files` means Vale checked nothing.

## Engentic plans and scope notes

Resolve the artifact with `engentic validate resolve-plan --issue '#42'`.
Replace `#42` with your issue reference. For a plan, set `plan_dir` to the
absolute path from the resolver. Pass the index and the stage or supporting
files you edited to the installed Engentic baseline:

```text
vale --no-global --config="$HOME/.agents/engentic/contracts/vale.ini" "$plan_dir/README.md" "$plan_dir/STAGE-01-change.md"
```

For a fast-lane note, resolve with `--lane fastlane` and pass the resolved
Markdown file by itself. Keep plan findings local. They can quote private prose.

Review each finding in context. The baseline checks scope-note `Acceptance:`
prose and skips literal `Verification:` commands. Keep code, exact terms, and
workflow metadata intact. Run structural plan validation and the required
project checks as usual. Vale findings and tool errors are advisory.
