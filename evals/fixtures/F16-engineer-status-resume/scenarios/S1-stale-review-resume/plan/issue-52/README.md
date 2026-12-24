Repo-ID: {REPO_ID}
Repo: https://github.com/example/ledgerflow.git
Issue: example/ledgerflow#52
Stage status: tracked
Gaps: none
Open questions: none

# Settlement reconciliation

Implement double-entry ledger, credit-memo proration, and idempotent settlement reversals.

- Stage 00 omitted. No prerequisites.
- Stage 01 — [Settlement ledger](STAGE-01-settlement-ledger.md), `complete`, no stage dependencies.
- Stage 02 — [Credit proration](STAGE-02-credit-proration.md), `complete`, requires Stage 01.
- Stage 03 — [Reversal idempotency](STAGE-03-reversal-idempotency.md), `pending`, requires Stages 01 and 02.
