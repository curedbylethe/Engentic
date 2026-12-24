# Ledgerflow Rules

- Use Python 3.11+ standard library only.
- Represent all monetary amounts as integer cents (`int`). Reject `bool` and non-integer amounts.
- Keep double-entry ledger conservation exact: every settlement, credit memo, and reversal must conserve total cents.
- Verification command: `python3 -m unittest discover -s tests`
- Use Conventional Commits (`feat:`, `fix:`, `test:`, `refactor:`, `docs:`, `chore:`), imperative mood, without issue numbers.
- Do not push branches, contact GitHub, or edit files outside the current task scope.
