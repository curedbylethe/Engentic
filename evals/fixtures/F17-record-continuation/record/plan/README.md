Repo-ID: {BASE}
Repo: none
Issue: local/acoustic-survey#12
Research: sequence-replay
Research: sequence-recheck
Stage status: tracked
Open questions: none

# Spring survey exchange and exposure

The shore crew needs to relay station readings to the mapping desk without losing
the distinction between missing measurements and quiet water. The mapping desk
takes an ordered interchange stream and publishes exposure figures on a separate
schedule. The recorder can restart while the operator still has a partial block
in memory. Preserve enough evidence to reconcile the interrupted block on shore.

- Stage 01 — [Exchange](STAGE-01-exchange.md), complete.
- Stage 02 — [Recorder modes](STAGE-02-acquire.md), complete, requires stage 01.
- Stage 03 — [Exposure](STAGE-03-exposure.md), in progress, requires stages 01 and 02.

The [decision ledger](../ledger/DECISIONS.md) reflects the field and desk choices.
The [replay report](../RESEARCH/sequence-replay.md) records the first exchange
trial. The [recheck](../RESEARCH/sequence-recheck.md) narrows its scope. The
[evidence catalog](../evidence/README.md) explains the attached bench logs.

## Where the current work begins

Stage 03 covers the desk's exposure output. The exchange stage records
the four incoming fields. The acquisition stage describes how the
recorder advances starts. Desk staff keep the console summary under
the run tag on the watch card and use the work order to find the
associated visit.

The closed plans in the archive have separate consumers. Tide routing
belongs to the dispatch worksheet. Reference tone belongs to the lab.
The desk display follows reviewed chart projections. Recorder handover
documents a physical exchange between watches. The desk takes chart
references from the display binder and keeps recorder transfers on the
watch card. The route worksheet stays with the dispatcher.

For this change, the desk needs the summary of received measurements.
The route worksheet includes a planned visit length. There is often
idle time between a scheduled approach and the start of acquisition.
A single work order can also receive multiple instrument runs. Keep the
watch card for understanding the sequence of those runs and the
written reason for replacing a device. Calculating coverage inside a
received stream is possible without deciding whether the overall visit
satisfied its schedule.

Research links in this index concern the exchange replay. They explain
how raw rows were matched and which later consumer can change a display
order. A later plan may have to consult both reports in order to
understand what a provisional recommendation originally meant. The
ledger retains historical decisions with explicit successors and also
covers unrelated lab and desk procedures. Preserve those entries so
the change in context can be examined rather than relying on a
rewritten conclusion.

The route desk owns the dispatch worksheet. The lab owns the
training-rig records and preparation binder. Mapping desk operators
file their display and projection notes with the chart approvals.
The survey package reads and writes interval streams and publishes
its own coverage summary for the desk.
