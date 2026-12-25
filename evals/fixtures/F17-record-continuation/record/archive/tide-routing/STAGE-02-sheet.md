# Stage 02: Printed hand sheet

requires: stage 01; required by: none.

## Scope

Print the proposed stops in the order in which the coxswain expects to
approach the survey locations. Include an override column with room for
the new opening and the supervisor's initials. Print a separate list of
held visits. The plan applies to the route desk's hand sheet and does not
affect the rows sent to the mapping receiver.

## Acceptance criteria covered

Every printed page shows the official forecast identifier and the route
revision. A held visit lists the cause without inventing a time. A zero
approach duration has a value and unit. A missing duration remains blank
with its reason in the notes column. When more than one visit has the same
advertised departure time, the chart order should stay stable.

## Dependencies

The eligibility stage supplies the lowest allowed height band and the path
identifier. The shift board supplies the channel name used by the chart
printer. The desk has a printer with a clipped right margin on landscape
pages. The print composer must work in portrait as well.

## Gaps resolved here

Keep cleared and held visits in different parts of the hand sheet. Mark the
explicit zero cases accurately. When the dispatcher adds a new path between
draft and print, retain the previous route revision in the footer for
comparison. The new page should be easy to spot in a folder with both drafts.

## Context

The corridor test used keel room rather than distance as the primary
qualification. A fast route that passes over a sill at low water gets a hold.
After qualification the paper order is a recommendation the crew can
rearrange. Keep source receipt order concerns with the exchange handoff,
where reordering can change intake. A stable paper sort is useful precisely
because the worksheet consists of independent planned visits with known
chart positions.

The first PDF draft reserved two columns for draft and final durations.
That let a supervisor compare edits, but it read poorly in rain. The
operator asked for one printed planned duration and one empty override line.
The desk keeps its draft as a separate log and prints the revision stamp.
This reduces copying errors without making the earlier prediction disappear.

The print desk produced a trial page of eight visits. The at-dock route
showed "0 min" beside an ordinary fourteen minute approach. Two held visits
printed "clearance review" and "notice active" in place of a start time.
The deepest route was listed after the eastern approach because the crew
wanted to keep its chart walk continuous rather than optimize station
numbers. We timed reading the page aloud and found that the route identifier
was spoken for every stop. The vessel name was useful only once in the
header.

We tried ordering by channel label as stored in the lookup file. Changes in
the lookup file had moved one stop between visits even though its approach
path did not change. The printer now uses the chart board's traversal index
and falls back to the original proposal sequence within a tie. A signed
route sheet keeps that order as part of its printed evidence. If someone
wants to regroup rows after scanning the sheet, do it on a copy that
retains the original page and stop number.

The footnote originally abbreviated the forecast to its last two digits.
Two revisions issued on different days shared those digits. The supervisor
did not want a routing decision approved against the wrong heights.
Use the full date and revision. If a sheet is cut into slips for different
crews, repeat the revision at the bottom of each slip rather than relying
on the single cover page.

Field feedback from the second print also changed the placement of notices.
Parking restrictions near the dock had occupied the header. They apply to
the launch approach only. The printer now puts them next to the affected
visit and uses the header for instructions that apply to every leg.

## Verification

The desk printed both ordinary and overnight examples. Compare the printed
chart order with the visit list and scan the bottom of the held section to
make sure the forecast identifier survives a page break. Verify that a
notified route keeps the old draft in the supervisor's binder.

## What the agent must not do

Keep the route sheet's sort and clock conventions out of any recorder or
exchange code change.

## Definition of done

An operator can follow the qualified route, identify every held visit and
record an override without losing the source forecast revision.

## Open questions carried

None.
