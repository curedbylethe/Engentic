Question: Can a map-oriented handout regroup reviewed cards while preserving the briefing decisions?
Target: local/acoustic-survey@{BASE}
Sources: local/acoustic-survey@{BASE}
Status: current
Issues: local/acoustic-survey#7

## Decision

Allow the separate map-oriented handout to group completed projection cards
by chart section. Keep the projector queue in action order. Include the
query revision, date range and view name on every handout page, and keep
the approval identifier on each card. If the document is presented as
a companion to the projector rather than as an independent map handout,
use the projector order. This replaces the earlier recommendation to use
one display order for every rendition.

## Findings

During the first printer rehearsal the desk assistant walked the chart
stand and looked for the card nearest each map seam. The projector was
grouped by action. That worked for deciding crew assignments. It made a
cartographic reader cross the room repeatedly between charts because
nearby cells could belong to different statuses. She asked for a
printout that followed the physical map. The earlier recommendation
had assumed the only paper reader was copying notes from the projector
during a meeting. The new use case warranted a second view because
the readers were doing different jobs.

We saved a fixed approved projection of the briefing cells. It contained
an unresolved proposal next to two accepted inspections, another
unresolved case on the outer chart, and an older reviewed case outside
the active date range. The action view started with the two unresolved
cases. The map handout grouped the inner cases together and printed
the outer map on the following sheet. Each view displayed its own
heading and the same query revision. One reader used the workspace list
to locate open work. Another followed the paper map order. They both
found the same underlying case when asked about the approval at the
inner seam.

The first version of the view comparison conflated eligibility with
grouping. The map-oriented layout expanded the outer section and included
a historic result that the action view left collapsed. In the trial
projection the additional card did not belong to the briefing range.
Audit readers noticed the difference in card count sooner than the
presenter did. The revised comparison uses an explicit include or
exclude control for historic cards, chosen before grouping. The ordinary
map handout retains the briefing cohort by default. A printout that
adds earlier material gives those cards their own date column and stable
heading. Changing order alone should not change membership.

We verified the comparison by writing the approval identifiers on the
rehearsal board. One pair of views contained the same identities with
different positions. We crossed them off one by one. Another deliberate
variation held out a cell that was withdrawn at the last revision. The
versions now had different query revisions and made that visible. The approval printed on an old sheet belongs to the revision in its
header. Trying to match records only by position
would confuse both the reorder and the withdrawal.

The old projector view maintained selection by approval ID. The handout
has no persistent selection, but an assistant can align them with the
code on each card. We considered numbering both views over a common list.
The first card in the map handout might then have page number 11 while
the repeated header calls it the first card on the page. That extra
number solved no evidence problem because the approval already provided
an identifier. Numbered pages stay useful for discussing a specific print
format. They need no authority across different views.

The desk's cartographic work includes occasional checks of missing
approval data. A cell can have a printed zero value, a blank observed field,
or a note that the query is outside its date range. The test handout
kept those distinct when a new page began. We added a clip mark around
the date range on the second sheet so an observer could see whether it
had survived the page break. This check is about the desk projection's
presentation. It does not reinterpret any instrument reading. A blank
display cell has no effect on values in an exchange stream.

The first rehearsal used three long labels and an old laser printer. It
fit the page poorly enough that a compact heading wrapped under the
chart margin. The desk moved revision and date to the top left. The
view name can be indicated on one short line. The printable chart
number is visible even if a few characters of station display name wrap
to the next line. For a print attachment the approval code should stay
within the card rather than move to a global footer.

A second reader checked selection after receiving a page while the desk
projection was being refreshed. The paper showed the former query
revision. The live view had the later revision and correctly returned
focus to the chart heading when the selected approval disappeared.
The paper did not change automatically. The change report named the
withdrawn approval and the one that superseded it. An assistant could
keep the older page without treating it as current simply by recording
why the new page replaced it.

## Evidence and bounds

The desk trainer ran `chart-preview briefing --view action` and
`chart-preview briefing --view map` against the same saved projection.
Its page headers agreed on revision and cohort. The action output led
with pending cases, while the map output grouped by chart area. The area
change is visible after the middle card on the first page. Approval
identities matched in the two outputs when the range and filters were
held fixed. Another replay enabled history in one view and showed the
additional results under a separate header. That second replay tests the
label, not the equivalence of the two projections.

The check included a map cell whose latest preparation was approved
previously and retained as reference. The view status was reviewed
outside range rather than lost. A current unresolved cell at a different
scale shared its station label. The view reader was asked for the current
work assignment and found it by chart ID and approval record. The
earlier response that searched by station alone had opened the old card.
The two layout options preserve existing desk identifiers and do not
interchange those results.

The desk timed one walk through the chart board before and after grouping.
The map grouping reduced the number of trips across the room during
that rehearsal. We did not retain the elapsed minutes as general
evidence of time savings, since the two readers knew different parts
of the chart and used different planned routes around the meeting room.
The supported conclusion is that a map reader can follow the handout
in chart order without altering which prepared decisions it contains.

The rehearsal occurred after the projection joined review results to
approved cells. No raw receiver was fed a changed sequence. The desk
would need a different experiment to test recovery-row associations.
A change justified by print usability stays on the presentation side
where each record has an established identity. The correspondence does
not become evidence for sorting raw field rows before their processing
boundary.

## Rejected or already tried

We declined replacing the projector with the map order. Crew assignments
remain the purpose of that part of the meeting. A briefer benefits from
seeing the open work together. We also rejected the universal order
requirement from the earlier rehearsal. It was tied to a single paper
use case and unnecessarily constrained an independent chart handout.

One suggestion was to print every historic result alongside the current
one in each cell. The carefully bounded briefing cohort then becomes
hard to reconstruct from the paper. Keep older results behind an
explicit history option, with the printed range shown. The ordinary
view preserves its target row set while changing order after selection.

## Reopen when

If the desk begins editing approvals directly on its map print view,
the labels might need an independent distinction between a revision
used for display and the revision chosen for mutation. Review the
interaction before permitting a saved form to be used as evidence of
current approval.

## Open questions

A small-format map for handheld devices may show only one chart at a
time. The display team wants to know whether the identity and query
information can remain visible during navigation. Use the same
prepared-cohort tests when working through that layout.
