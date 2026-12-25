---
issue: local/acoustic-survey#12
repo: none
branch: survey-exchange
pr: none
head: {HEAD}
base: {BASE}
date: 2026-12-22
blocking: 1
---

# Recorder modes review

## Findings

1. Validate a finite, nonnegative start and a finite, strictly positive duration
before accepting an imported interval. An infinite duration would skew time
weighting and would not describe footage from any recorder.

Status: Addressed in the operator checklist after a replay with start -1.

## Addressed
The single replay submitted a row with start -1. Intake rejected that row before
handing it to the desk. The operator closed their checklist entry in the shift
log.

## Scope of the review

The check at this revision concerns a recorder with two acquisition
programs and a Python exchange reader that can receive decimal durations.
The ordinary four-column format remains usable from both programs.
Timing verification reads the mode and output width together. We did
not sign off on the incomplete exposure summary under this review.
That work has its own acceptance examples and consumes the intervals
already formed by capture or ingest.

For the capture check we used one measured observation, a missing
observation, and a final measured one. The expected behavior is an
increment across all three positions. A recording that consumes no
elapsed time while a level is missing would move the final observation
to the wrong place. That condition calls for checking starts and widths,
not just a count of rows emitted. It is also useful to use different
observed levels so the order is visible to an operator comparing the
written stream.

## Desk handover

Intake keeps the producer's original CSV and writes the intake date on
the work order. The watch card travels separately and gives the recorder
tag, operator, and observed handover time. Use the tag to retrieve the
CSV if a desk reviewer needs to open the corresponding capture. Preserve
the original attachment when a producer sends a corrected copy.

For an exchange review the desk uses a short capture whose two station
labels can be recognized by the shift operator. One label includes a
comma. Retain the punctuation in the CSV and on the review printout so
the person reading the sheet can locate the field on the chart. The
desk's chart lookup uses the complete label. A shortened display name
belongs in the chart view.

The recorder mode is written on the watch card. The package supplies
the interval width on each row. When filing a console summary, keep the
run tag and the acquisition mode beside the chart work order number.
An operator who receives a capture after a recorder exchange can check
the two original tags on the card before filing their summaries.

The desk's next briefing uses the approved chart revision printed at
the top of the route sheet. That revision is used to locate the stop
and the assigned return lane. It is not part of the CSV format. A
staff member requesting a repeated visit puts the route proposal in
the dispatch queue and leaves a note with the earlier capture.
