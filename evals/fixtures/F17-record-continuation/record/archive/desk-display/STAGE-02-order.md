# Stage 02: Queue and print order

requires: stage 01; required by: none.

## Scope

Order action cards for a meeting and support keyboard movement through
their grouped list. Prepare a print view with the same active cohort and
approval identifiers. The order here belongs to the chart viewer, after
the desk projection is complete.

## Acceptance criteria covered

Cards in the active queue precede the already reviewed group. The collapsed
group can be expanded without recomputing which cards are active. A tied
chart number preserves a deterministic order. Changing the query retains
selection when the same approval is still visible. A printout keeps the
range, query revision and chart identifier on each page.

## Dependencies

Stage 01 determines the card status. The chart lookup provides the numeric
chart identifier and its human label. The approval revision comes from the
desk service. The print composer does not know how source recorder rows were
correlated.

## Gaps resolved here

Use chart numbers for sorting inside each group. Tie selection to the
approval identifier and restore focus after refresh. Show time range and
source revision before the first card on each print page.

## Context

The first briefing reader used forward and backward keys. When the query
received a change, it rebuilt the list in activity order from its revised
data. The selected index still pointed to the same numeric position, but
that position now identified a different cell. The presenter attributed a
note to the wrong station before the second operator stopped the meeting.
The display fix stores the selected approval ID rather than the position
and checks its availability in the refreshed cohort. Where that ID has
left the view, the heading and count for that group become the focus and
the user can decide what to open.

The meeting checklist asks the supervisor to read the chart number and
decision date from the print next to the card. An approval ID remains useful
if a chart label has changed since the filing date. The new print uses
the chart label visible at briefing time and keeps the unique approval
code. When the print should reflect the current query, do not mix it with
a historical chart label read from an old memo. Include the query revision
at the top of the output. The office assistant can then find the matching
window in the desk archive.

We compared lexicographic chart sort with numeric chart sort. In the
draft print, chart 120 appeared before 34 because the calculator compared
display text. The map uses numbers assigned in travel order in each
chart group. Numerical sorting restored the expected desk sequence. The
change is about the desk view of complete cards. It has no effect on any
stream of uncorrelated samples delivered to intake.

The print desk recommended publishing two views for each briefing.
The complete view keeps out-of-range records under their own heading for
auditors. The action view prints the current group first and suppresses
the collapsed group unless requested by the supervisor. When a full report
runs over a second page, the range header must still be visible on that
page. We tested this by using the widest real-looking chart labels from
the mock region. Several wrapped, which moved a card to the next page.
The heading stayed at the top after moving it from the optional footer
to the per-sheet chrome.

We declined ordering the entire briefing by approval date. That would make
the newest accepted observation easiest to find, but it would bury the
remaining actionable work below cards that were already closed. It remains
a useful alternate query in the historian's view. The default screen uses
action status first, with a chart number for predictable navigation.
The supervisor can look up an accepted approval by its code without
walking the whole list.

## Verification

Show the fixed briefing and refresh while one card is selected. Verify the
same ID remains focused where it still belongs to the cohort. Change the
date range so the selected card leaves the queue and check the new focus.
Print a sequence large enough to break a page and compare the identifiers
and range against the screen.

## What the agent must not do

Use projection order only for finished chart cards. The stage does not
change intake policies or the appearance of an exchange file.

## Definition of done

The briefing and paper review retain their cohort and selection evidence
through refresh, print, and a requested range change.

## Open questions carried

None.
