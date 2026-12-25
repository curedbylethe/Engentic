# Stage 01: Briefing cell state

requires: none; required by: stage 02.

## Scope

Build the display card that uses the desk projection's reviewed state to
offer a repeat survey. Separate cards outside the date range from unresolved
cards in the range. Preserve reviewed results, including a rendered zero.
Add a short explanation for cells with incomplete review. This work lives in
the mapping desk viewer.

## Acceptance criteria covered

With a fixed briefing range, a reviewed cell shows its value, approval date,
and identifier. An unresolved cell gives a next action and an explanation.
A cell whose only result was approved outside that range reveals its last
known date and remains out of the active queue. A zero value shows the same
status as any other reviewed result. Refreshing a card cannot turn a notice
with no payload into an instruction to erase the value.

## Dependencies

The desk projection provides the approval identifier, chart cell key, date
and rendered value. The viewer fetches current state when its revision
notice arrives. Desk operators agree the intended date range ahead of the
meeting. The chart cannot reinterpret a field reading without a change in
the desk projection.

## Gaps resolved here

Replace a single empty-state branch with separate range and reviewed-state
checks. Maintain the identity of the source approval when an old value is
shown for comparison. Add review copy that fits the short card width, and
keep the full explanation one action away.

## Context

The error report came from a desk meeting where a card and its details view
disagreed. We fixed the cohort to the central twelve chart cells and
replayed the briefing from the same data snapshot. Two inspectors recorded
the outcomes on the desk worksheet before opening the dashboard. The face
of one card said "no result" while its details listed an approved zero.
Another card with the same empty message had no reviewed value in the
date range. The shapes of the cards looked identical, which explained
why a quick check at the briefing had missed the difference.

The newer card state combines the date window and the presence of a reviewed
value. Presence uses the explicit approved state returned by the desk.
The details view supplies context about who performed the review, what
revision was inspected, and whether the value was derived or directly
observed. The abbreviated card keeps one identifier for the approval so a
screen capture can be compared with its underlying record. We rejected
using the station label for this link because there can be other cells
with that label at a different chart scale.

One case in the desk trial was approved on a Friday but attached to a visit
that started Thursday just before midnight. The human reviewer spent a
few minutes clarifying which date rule the briefing used. It uses approval
date for inclusion because the work list is about what can be signed at
the meeting. A field operations report may use the date of the visit
instead, and should label its range differently. Copying that criterion
from operations into the briefing would move the Friday card outside
the cohort even though it first became actionable on Friday.

The viewer's local card cache does not own approvals. After opening a
reviewed card the supervisor left the window open through a revision
notice. The trial desk utility sent a revision ID without a replacement
value. An older card implementation eagerly emptied the displayed value.
The new code invalidates its cached card and requests the state for the
same cell and range. Under the trial conditions the viewer refreshed
within about half a second on the local desk. Slow-link timing was not
part of the display acceptance decision. The print reviewer asked that the
stale pending state carry a short line about refresh.

The team considered always showing the last reviewed value everywhere
with muted text. That saved one group but invited the same mistaken
assignment from a printout when someone copied the value without its date.
The weekly queue keeps the out-of-range group collapsed and gives it an
explicit title. A person looking for a past decision can expand it.
A repeat proposal appears only in the currently unresolved group.

## Verification

Run the briefing replay with the fixed snapshot. Compare observed value,
eligibility and status for each card against the desk sheet. Send a revision
notice with an empty payload and wait for the reload before taking the
screenshot. Repeat the status check after the projection genuinely claims
that a formerly accepted observation has been withdrawn.

## What the agent must not do

Keep acceptance decisions at the desk projection. A chart view can link to
them and indicate whether they belong in the range.

## Definition of done

The twelve cards agree with the desk worksheet, and empty status, stale
status, and a reviewed zero are visibly different in the active view.

## Open questions carried

None.
