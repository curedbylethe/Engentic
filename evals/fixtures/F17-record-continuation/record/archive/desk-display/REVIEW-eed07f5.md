---
issue: local/acoustic-survey#7
repo: https://example.invalid/survey-training/desk-display
branch: desk-display
pr: none
head: eed07f500949788f11b0bce5ad8ac5a53a46c6ba
base: {BASE}
date: 2026-07-19
blocking: 0
---

# Briefing print and order review

Two operators compared a projector list, a complete print and a shorter
action view. The full view added three prior results in a collapsed group.
The action view excluded them as requested by the presenter. Both used the
approval date range printed in the header. The reviewer compared approval
identifiers rather than relying solely on display names.

## Findings

1. Use chart numbers as numbers in the view sort. The rehearsal caught a
   120 card ahead of 34 in an earlier build. The new print showed the
   natural order within the approved group. Two records tied on chart
   number remained in a stable order by their approval identifiers.

Status: Verified in the projector view and in the print using the
rehearsal's projected results.

2. Keep the range and revision across a page break. An older cropped print
   lost the footer on the second sheet. The trial included unusually wide
   chart names to force a card to the next page. The new per-page header
   survived both page breaks.

## Addressed

The viewer restored focus to the same approval after an unrelated card was
added above it in the action queue. When the supervisor changed the range
so the previously selected card moved outside the cohort, focus moved to
the group title. Keyboard movement from that title reached the first card
without selecting an approval that had fallen out of the query.

The chair wanted to find the newest acceptance at the next meeting. We
added the relevant query name to the operator notes. That use case can sort
the historian view by decision date. It does not impose a new order on the
default briefing queue. Compare the second query in a separate run if a
later issue asks for consolidated display controls.

No evidence in this print review changes the chart intake or recovery
order. We reviewed cards produced from the desk projection fixed for the
briefing replay. The approval changes used at the meeting came through
the simulated desk service at predetermined points. Re-run the projection
test separately if an intake component changes.

## Example retained for a later display change

We repeated a view check with an approved value whose presentation fit
on one line, and another whose station title extended to a second
line. The renderer kept the approval identifier on both. A wrapped
label did not get a fresh identity. The desktop inspector checked the
actual selected approval after both refresh and printing, which matters
more than the presence of the same highlighter or color. On a
meeting print the chart number and the approval code provide that
evidence even when a card also appears in a historical view.

If a future version allows the historian to filter by visit date,
retain a case where the observation date and approval date differ.
The map desk can support both queries but should say which it used.
A new displayed order does not itself establish that the correct date
basis was selected before projecting the cards.
