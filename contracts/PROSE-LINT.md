# Optional prose feedback with Vale

Vale is a local command-line checker for prose. Engentic's baseline checks the
names OpenCode and CodeGraph, flags two filler phrases, and suggests replacing
vague verification claims with observable results. For example:

```text
1:12  suggestion  Replace 'works as expected' with an observable result.  Engentic.Verification
```

To opt in after drafting Markdown, add a `Prose feedback` entry under `Docs` in
`.agents/workflow.md`. Use `Vale, Engentic baseline` for the bundled rules or
`Vale, path/to/.vale.ini` with the path to a trusted config relative to the
checkout. An absent entry or `none` leaves feedback off unless the user
requests it. A one-off request without a selected config uses the baseline.

## Install Vale

Use [Vale v3.32.0](https://github.com/vale-cli/vale/releases/tag/v3.32.0).
If Homebrew still offers that version, run `brew install vale` and confirm
`vale --version`. Otherwise, download the pinned release archive for your OS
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
If the pinned version is unavailable, continue normal editorial review.

## Downstream documentation

From the checkout, pass the trusted config the project opts into and list the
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
