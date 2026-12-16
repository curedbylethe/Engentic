# Optional prose feedback with Vale

Use Vale after drafting Markdown when the user requests it or the project
opts in. Install [Vale v3.32.0](https://github.com/vale-cli/vale/releases/tag/v3.32.0)
from the pinned release for this workflow and confirm the version with
`vale --version`. If Vale is missing or the pin is unavailable, continue the
normal editorial review.

## Downstream documentation

From the checkout, pass the trusted config the project opts into and list the
files you edited. For example, with a trusted config at the project root:

```sh
vale --no-global --config="$PWD/.vale.ini" README.md docs/technical-guide.md
```

If the project opts in without its own config, use Engentic's installed
baseline. These examples use POSIX shell syntax.

```sh
config="$HOME/.agents/engentic/contracts/vale.ini"
vale --no-global --config="$config" README.md docs/technical-guide.md
```

Use a project config only if you trust its rules and any local assets it
references. Set up project styles through the project's documented process.
The Engentic baseline uses bundled rules and needs no `vale sync`.

## Engentic plans and scope notes

Resolve the artifact with `engentic validate resolve-plan --issue '#42'`.
Replace `#42` with your issue reference. For a plan, set `plan_dir` to the
absolute path from the resolver. Pass the index and the stage or supporting
files you edited to the installed Engentic baseline:

```sh
config="$HOME/.agents/engentic/contracts/vale.ini"
vale --no-global --config="$config" "$plan_dir/README.md" "$plan_dir/STAGE-01-change.md"
```

For a fast-lane note, resolve with `--lane fastlane` and pass the resolved
Markdown file by itself. Keep plan findings local. They can quote private prose.

Review each finding in context. The baseline checks two tool names, common
filler, and vague verification language. Keep code, exact terms, and workflow
metadata intact. Run structural plan validation and the required project
checks as usual. Vale findings and tool errors are advisory.
