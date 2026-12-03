# Source-Based Feature Research (`plan-from-issue` Reference)

Lightweight, clean-room methodology for studying how open-source repositories solve a feature during `plan-from-issue` Step 3 (Reconnaissance), without binary reverse-engineering dependencies (no Ghidra, Hopper, or IDA).

Adapted from the evidence-first methodology of Copybook's REA tip (`@Voxyz_ai`, CC BY 4.0: https://copybook.page/t/reverse-engineer-a-feature-with-rea).

## When to Load

Load only when an issue references an external open-source project or asks how another codebase implements a mechanism (parsing, layout, protocol handling, caching, state transitions). Skip for ordinary single-repo issues.

## Procedure

1. **Verify source authorization and license first.** Confirm the target is open source or explicitly authorized for inspection. Record the repository URL, exact commit SHA or tag, and license (`MIT`, `Apache-2.0`, `BSD`, `GPL`, etc.). Stop if license terms prohibit clean-room study or the target is closed-source without authorization.
2. **Trace the mechanism layer by layer.** Read only the relevant modules (entry point, core state/types, edge-case guards, tests).
3. **Separate verified evidence from inference.** Every verified claim must cite `owner/repo@<sha>:<path>#L<a>-L<b>`. Any hypothesis not directly observed in source is marked `inferred`.
4. **Produce a clean-room minimal proposal.** Summarize the smallest idiomatic design tailored to the current repository's conventions and types. Never copy source code verbatim; if a permissive snippet or pattern requires attribution, note the license requirement in `GAPS.md` and `docs/LICENSES-AND-ATTRIBUTION.md`.
5. **Feed into the plan.** Place findings into `GAPS.md` (constraints/invariants discovered) and the affected `STAGE-*.md` Context sections so the implementer does not re-read the external repository.
