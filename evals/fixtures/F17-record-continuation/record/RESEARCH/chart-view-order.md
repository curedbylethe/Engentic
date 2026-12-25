Question: Which ordering lets the coordinator complete a chart briefing without losing the active case?
Target: local/acoustic-survey@{BASE}
Sources: local/acoustic-survey@{BASE}
Status: superseded by chart-view-recheck
Issues: local/acoustic-survey#7

## Decision

Group prepared chart cards by their next action, then order by chart
number inside a group. Keep that order for every briefing rendition so
that a reader looking at a paper copy can follow the screen. Preserve
selection using the approval identifier when a query refreshes.
This recommendation was made during the first display rehearsal.
The approved successor concerns when a separate print view may regroup
the same prepared cards.

## Findings

In the first rehearsal the chart viewer put all prepared cards in the
order returned by its desk query. The query preferred the most recent
approval date and included cases with no approval. As a result a group of
completed cases came first, because their dates were readily available.
Cards for unresolved cells appeared later with empty dates. The
briefing lead wanted to spend time on cases that needed a field decision,
and readers could not tell how many were left without advancing through
dismissed cards. This problem motivated the display groups.

The worklist prototype tried three orders on a twelve-cell exercise. The
first sorted by approval date for every card. The second sorted by the
chart number written on the card. The third grouped action states first
and used numeric chart order within each group. The first surfaced
the newest accepted result quickly. It made outstanding cells hard to
count. The chart-only version placed cards along the map sequence but
interspersed completed and unresolved cases. The grouped version let the coordinator identify open crew assignments
before turning to reviewed results. We used the same saved projection
for all three display passes.

The query prepares a list of cards with a chart cell key, an approval
identifier and a status. A card with no complete review can nevertheless
be associated with a work order. Its identity should stay with the
work order and cell until the projection changes. When the query
prepares a replacement approval, the new approval identifier gives a
reason to reset selection or point a reader to the newer card. The
briefer needs the selected result rather than its old list position.
In the first live edit simulation a newly reviewed card appeared
ahead of the selected card. The selected index now pointed at the
newly inserted card even though the briefer had been discussing a
different cell. Testing by identifier resolves that source of errors.

Ordering chart labels as text was adequate for single-digit examples.
A wider rehearsal included labels "4", "34" and "120". Text sort placed
120 before 34. This made the visual sequence cross the chart in an
unfamiliar way. The simplified view did not know the difference between
a number and its printed label. A rehearsal list with the three numbers reproduced the symptom. The fix uses the numeric chart
index from the projection rather than extracting the first digits from
the label. Decorations such as "Outer 34" are meant for the person's
reading and should not introduce a separate collation convention.

The query marks a result in scope if its approval date is inside the
briefing range. The first grouping test was all within the same week.
In a second trial the operator included an earlier result with a more
recent visit date because the approval cadence of the crews differed.
The early card group sometimes merged a historic approval with an
open case in the current window. After retaining the approval date
explicitly, the view placed the historic result under the out-of-range
heading and left the open case visible. The test establishes what
happens under a fixed interpretation of the briefing range. It does
not compare alternative definitions of date for field operations.

The data origin for these experiments was a fixed desk projection after
review. Its status and approval identifiers were already associated with
the intended chart cells. Any change in view order therefore changed
presentation only. The receiver's matching rules were outside this
experiment. A timing result on a view sort does not show that an intake
sort would be safe. We kept references to the query snapshot because a
test replay against a later projection may contain a different set of
cards.

We initially intended to make all PDF views follow the active meeting
queue. The paper operator stood by the plot board and repeatedly lost
his place when the group order and the physical order of the chart
differed. Matching the projector kept the binder useful during the
meeting. It also seemed possible that the route crews would later want
a different print order for reading outside the meeting. We left that
as an open question and required every printed card to retain its
approval ID. This condition makes a safely regrouped view possible in
a later trial.

## Evidence and bounds

The mapping desk exercised `chart-preview briefing --snapshot rehearsal-a`
on its viewer. The command printed the first and final card identities and
the action count beside the queried date range. The original first card
was an accepted cell from the newest review. Under the grouped order it
was the first unresolved cell on the center map. The reviewed cells
were still present and could be selected by approval ID. The print team
looked up one such card to check that the status had not been lost in the
move.

We forced an index shift by inserting a reviewed card ahead of the
selected one while the viewer was open. The old implementation appeared
to retain the selection highlight. On opening details, the highlight
led to a different approval because it followed position. The new
implementation reopened the details for the original approval. A second
variation withdrew that approval, and the viewer focused the group
heading. We accepted the two behaviors because both clearly show what
the selection means. If the viewer silently retained a deleted object,
a presenter could continue discussing a stale accepted result.

A print layout test used long chart names. Six cards fit on the first
sheet and two wrapped onto a second sheet. The original footer
contained the query range and had been accidentally clipped on the
second page. The desk moved the range to a repeated header. A later
confirmation used one ordinary printer and one PDF export. The exercise
did not cover printers with different margins and font substitutions.
If a future form reduces the header width, run a wrap example before
using a printed copy as decision evidence.

The rehearsal notes record counts of open and completed entries, and
identify which approval was selected before and after each refresh.
They do not give latency estimates beyond the response observed on the
local desk. Screening a full survey season can be slower, particularly
when projection and filter state are refreshed together. The author
declined putting seconds from the small exercise into a performance
budget. The display behavior can be correct even though a larger
instance needs a separate performance study.

## Rejected or already tried

We rejected recency as the only default ordering. It served a curator
looking for new approvals but obscured the number of cases the lead had
to assign. We rejected retaining keyboard selection as a numerical
offset. The inserted-card trial proved that a numerical offset retains
location in the list and not the identity of the subject.

We considered sorting by the display value inside the group. A small
approved value can be important in a quiet area and a high value can be
expected near a vessel. Level magnitude does not set action priority for
this view. Sorting by it would be one of several investigation queries,
and invites confusion when a missing observation also prints an empty
number. The ordinary queue uses an independently assigned action state.

## Reopen when

Try a regrouped output for the cartographic crew away from meetings.
Give its pages a named view and keep cohort range and approval identifiers
on every print. Check that a reviewer can trace two orders back to the
same prepared decisions. Do not mix the independent question of raw
input order into this usability exercise.

## Open questions

The room uses one projector and one portable printer. A small screen
reader setting for cards still needs a review that includes focus after
an approval disappears. This affects how a presenter finds the next
card rather than the projection semantics.
