# Gaps from the first chart briefing

The request called every empty cell "missing." The desk found three
different situations during a replay. A cell can have a scheduled visit
with no approved observation. A cell can have an approved observation
outside the briefing date range. A cell can be out of range geographically
because the map was cropped after the import. These cases have different
next actions. The pilot form now asks the viewer to present both the
range and the state. Keep a note about the currently selected cohort
when printing a range of cards.

A reviewed result whose displayed value is zero needs to be visible.
The viewer hid zero results in a thin layout because it tested whether
the label value could be used as a truth test. A clicked card opened the
details and showed the value, which meant the approved value was present
all along. The change in the card view displays every present value, even
if the compact tag is zero. Retain the precision stored by the desk
projection. The shelf notes use a short display value and the approval
detail retains the exact value.

The date sorter ran before the display group result had been computed.
This made the first card in a workspace depend on which day the ungrouped
cards were last indexed. For the weekly briefing the useful group order
is current unresolved, current reviewed, and out of range. Within a group,
sort by chart number. The approval identifier gives a second stable key
for cards with the same chart number. The source desk projection provides
a consistent identity for each card used at the meeting.

Reviews sometimes changed the same card after a screen had been left open
overnight. A notification of a revision arrived without a value. The
older viewer treated an absent value in that notice as instruction to
clear the reviewed result. The revised viewer treats a revision
notification as a hint to reload the cell. The new response carries the
revised status and can legitimately clear or preserve the result. A
review should exercise both actions on the display in order to cover
the difference.

Printing originally applied a crop after the desk card renderer had
inserted its footer. The cropped footer lost the briefing date but kept
the cell label. Two independent date ranges then looked identical.
The print trial moved the active range and the query revision into each
page header. Capturing a screenshot of a single card also preserves the
range badge even without the full page. Use that image as a navigation
aid, with the approval record as evidence.

One question was whether an unapproved cell can be printed as part of a
briefing without implying that the corresponding exposure has been
accepted. The operator needs those cases for assignment planning. The
card carries its unresolved status visibly on both the screen and
paper. A reader can see the available evidence and the reason it is
waiting. When the publisher needs a map of approved values, use a query
that selects that state explicitly before deciding how to order the
display cards.
