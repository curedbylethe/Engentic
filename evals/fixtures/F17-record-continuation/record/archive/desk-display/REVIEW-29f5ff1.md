---
issue: local/acoustic-survey#7
repo: https://example.invalid/survey-training/desk-display
branch: desk-display
pr: none
head: 29f5ff1e1fc5bf2404e0ea3a8a31f967e652bf60
base: {BASE}
date: 2026-07-12
blocking: 1
---

# Briefing state review

The reviewer ran the central bank replay and recorded the cohort before
opening the viewer. One value of zero was approved and two missing results
were still within scope. The older layout placed all three behind a blank
pill until the reader opened them. The requirement concerns the face of the
card because the presenter usually advances with the details closed.

## Findings

1. Preserve an approved zero on a compact card. Its details were available
   under the approval identifier even while the label showed a blank.
   The comparison should use the viewer's present result state instead
   of relying on the truth of the rendered number.

Status: The display reviewer checked the fixed compact card and the same
card after a refresh. The reviewed result stayed visible in both views.

2. A revision notice without a value should prompt the card to reload.
   The desk deliberately omitted the payload on the notification in the
   replay. During refresh the old card remained visible with its last
   revision. On successful reload the newer state replaced it.

## Addressed

The team retested with an actual withdrawal so the renderer can still show
a newly unresolved status. The loss of the reviewed result in that case
came from a fresh projection response rather than from the structural
shape of the notice. This evidence resolves the display issue and leaves
the desk in control of how it records withdrawals.

The supervisor recommended marking the active range on clipboard captures.
Someone had pasted a card into a weekly agenda with an earlier range and
the chair could not tell which projected result was being shown. The
capture layout now retains the range line just below the location name.
There is not enough room to include both the full visit log and the card's
state explanation, so the approval ID links back to the full details.

The display test covered a withdrawal and a simple overwrite. It did not
exercise a change of map scale during an open session. If the chart moves
to a different map scale, repeat the test of view identity before making
claims about retaining selection in that case.

## Repeat procedure

Keep a copy of the central-bank projection so a repeat uses the same
case labels and approval state. Start with a small enough date range
to include both an unresolved cell and an approved zero. Print the
screen's current range before recording the state. If there is a
withdrawal in the test, record the query revision after it arrives so
the reader can distinguish the old approval from the newer whole-card
response. Ask the second operator to inspect the resulting print
without being told which card was held. She should be able to find it by
chart and approval identity.

The older print and the current output can both be retained as
evidence. Views shown at different times can legitimately differ even
when they use the same labels. In particular a print date on its own
does not identify the query revision used by the projector.
