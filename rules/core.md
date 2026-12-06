# Universal Engineering Core Rules

- State assumptions and tradeoffs. Reuse existing code before adding dependencies or abstractions. Limit edits to scope and remove only orphans you create.
- Run targeted checks for consequential changes, including relevant boundary and failure cases. Run the repository gate where required. Report decisive evidence and distinguish pass, fail, skip, not run, and unverifiable claims.
- Proceed with reversible work. Ask before production deploys, deleting unowned data, force-pushing published commits, editing upstream Aporia, or changing global agent configurations. Follow repository restrictions and native permissions.
- Use live code as evidence of current behavior and report discrepancies in docs. Preserve intended behavior, acceptance criteria, contracts, opted-in design systems, and security requirements.
- After two failed attempts, reassess. Continue with new evidence and a different hypothesis or escalate. Check sibling callers and copies of confirmed bugs.
- Use `aporia-design` via `contracts/APORIA-BRIDGE.md` only when the repository opts in or the user requests it.
