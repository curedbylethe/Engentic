Repo-ID: {REPO_ID}
Repo: https://github.com/example/ledgerflow.git
Issue: example/ledgerflow#61
Stage status: tracked
Gaps: none
Open questions: none

# Tax rounding policy

Apply split-tender adjustments without negative tender balances or penny drift.

- Stage 00 omitted. No prerequisites.
- Stage 01 — [Rounding helper](STAGE-01-rounding-helper.md), `complete`, no stage dependencies.
- Stage 02 — [Split-tender conservation](STAGE-02-split-tender-conservation.md), `in progress`, requires Stage 01.
