Repo-ID: {BASE}
Repo: none
Issue: local/acoustic-survey#7
Research: chart-view-order
Research: chart-view-recheck
Stage status: tracked
Open questions: none

# Mapping desk briefing display

The mapping desk shows a review card for each chart cell at its weekly
briefing. A supervisor must know whether to assign a repeat survey, whether
a cell belongs to the current briefing range, and which work orders can
be signed. The briefing view is a projection from approved intake at the
desk. It has no authority over the interchange stream or the recorder.
The work documented here was implemented on the desk's own chart viewer.

- Stage 01 — [Briefing cell state](STAGE-01-cell.md), complete.
- Stage 02 — [Queue and print order](STAGE-02-order.md), complete, requires stage 01.

## Worked example

The desk prepared twelve cards for a part of the central bank. Six
qualifying cells had completed observations, three held registrations for
a future round, and three were outside the briefing's date range. In the
old briefing view, each group could show a card with an empty result.
The project lead read the empty cards as "keep on this week's list" and
assigned repeat work to a pair of crews. The next briefing determined
that one crew had been sent to an out-of-range station that already had
adequate observations for its last scheduled round.

The new display carries a date range above the card. A card for a surveyed
cell shows a reviewed value and the date of the decision. A card with no
eligible observation displays a repeat proposal if the cell belongs to
the current briefing. A chart cell outside the briefing range goes into a
collapsed group. A repeated station label can occur across the two
groups. The chart viewer uses the cell and the briefing window as its
display identity, and retains the approval identifier issued by the desk.

## Trial conditions

The supervisor used a keyboard to advance cards during the presentation.
A second operator used a print view and briefly lost the selected card
when the station list refreshed. We arranged the groups in order of what
could be acted on. The viewer preserves the selection by approval
identifier when a card remains in the view. If the selection is no longer
eligible, the viewer returns focus to the current group's title. It does
not jump to a new station with the same label.

The cards include a small elapsed-time note for work-order planning. It
describes minutes of crew assignment, not recorder interval duration.
The briefing state also uses a status of validation requested. It means
a chart reviewer needs another desk check before accepting a projection.
It is unrelated to validation of a CSV or the checks in the exposure
summary plan.

The office copy of the results names the view and the cohort. Projection
membership was fixed before either view applied its order. A recheck
can compare the approval IDs on both views. Identical counts are only
a first check because two different sets of cells could produce them.
