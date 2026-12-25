Question: Which forecast value should a desk worksheet use for approaches that straddle a tide band?
Target: local/acoustic-survey@{BASE}
Sources: local/acoustic-survey@{BASE}
Status: current
Issues: local/acoustic-survey#2

## Decision

Use the minimum available clearance across the actual proposed path and
the entire visit window. For the dispatch forecast, treat a published band
as a bound on that period. Do not invent a finer prediction from the digits
on either side of the band. Keep the forecast identifier and the approach
path visible in the worklist and the paper route.

This report describes the tide desk's training worksheet and the chart
board's procedure. The survey repository is the target of the archival
reference, not the implementation of the worksheet. The task was to choose
a planning convention that dispatch could audit at a glance.

## Findings

The reported mismatch was between the crew's inspection of an eligible
stop and a later sighting of exposed rock along its return lane. The
charted stop was sufficiently deep and remained that way during the
visit. The return lane crossed an exposed seam. Both sources were
internally consistent. The first procedure qualified the location of
the survey marker and did not ask the chart board for the path to get
there. The crew could remain at the marked stop and still lose adequate
room to depart.

We set up a training exercise with two approaches to the same stop.
The wide route could use a deeper lane but took several minutes longer.
The narrow one crossed a shallow section and entered the stop quickly.
The desk chose an initial 06:20 arrival with a return near the trough.
Under the first procedure both routes received approval from the marked
site's depth. The supervisor then compared the route and band timelines.
Only the wide route remained above the required clearance across the
whole calculation. The trial was not tied to a new vendor chart. Both
paths were constructed on the existing training chart with separate
limits published in the exercise.

A second question was whether to require a continuous band projection or
to calculate a single minimum by looking at arrival and return. A band
at the middle of the approach can be lower than both end observations.
We used an example with a fifteen-minute approach, a five-minute setup
and a ten-minute return. The lowest forecast band began just after first
arrival and ended before the predicted departure. Considering only the
endpoints made it look as if there was no clearance problem. Taking
the minimum across all bands touching the traversal revealed the
unacceptable interval. The desk report included the band identifier so
someone could reproduce the hold manually at the chart table.

When a stop spans a band edge, operators need to know whether a boundary
value can be counted in both bands. The desk uses half-open day windows
to avoid duplicate times when joining an exported schedule. A visit
that still occupies a path at an edge overlaps the new band from that
point onward. A visit whose return has completed exactly at the edge
needs no time in the new band. We rehearsed both with a two-minute slack
allocation. The test only qualifies the proposed trajectory. If the crew
expects a delayed exit, use a corresponding margin rather than relying
on exact equality at the edge.

The early planning form offered an interpolated view of estimated height.
Its slope looked realistic in a screen view and users began to cite
minute-specific clearance in the margins. The desk had no evidence about
the curve within the supplied interval. An interpolation would have
made a more precise estimate than the forecast allowed. The conservative
band convention uses the information provided and is straightforward
to explain at the briefing. It may decline a route that would be safe
under direct observation. A supervisor can request that observation and
record an accepted override with the route and source noted.

We considered adding a detailed uncertainty calculation to reduce the
number of holds. Uncertainty was already accounted for differently by
two supplying offices. An estimate based on one source might double
count the forecast margin when applied to the other. The desk adopted a
single conservative band rule and agreed to preserve the incoming
forecast identifier and limitations. A new review can use a vendor's
official error model after verifying which margin the supplied values
include. Until then an apparent gain in visit count would not justify
unexplained assumptions.

## Evidence and replay

On the chart board, pin the same forecast sheet beside the notes for the
two approaches. Mark the initial and return times with different colors.
Run the desk training command `route-check --explain east-approach.sheet`.
The archived output printed a hold for the corner approach and an approval
for the wide route under the same station label. The narrow route's
explanation included the low band starting at 06:40. The second reader
sketched the timeline from the times in the explanation and came to the
same result without consulting the function implementation.

We also ran the case where a route ended as a forecast band began. The
first trace from the worksheet showed a rounded return duration. Rounding
had made the end look exactly on the boundary even though the arithmetic
still reached into the next band. We printed duration at the working
precision and kept the hand sheet's estimate in whole minutes separately.
The deck supervisor asked to use the exact end in the qualification
reason. Printed minutes are convenient for dispatch and do not determine
band membership.

One case had no clearance path. The earlier desk form had accepted it
using a numeric zero in the required-depth cell, which made it effectively
impossible for ordinary positive heights to fail this particular check.
The repaired form gave "review required". That result is different from
a hold due to a forecast value. The chart owner has to assign the path
before the desk can assess a visit. An impossible clearance value should
not be synthesized merely to get a reliable rejection from an arithmetic
comparison. Preserve incomplete input as an explicit review state.

For repeatability we kept the chart detail and forecast in the binder
under the exercise date. One reader used a new copy of the workbook and
one used the printed sheet. Both could explain the different path
results. The desk acknowledged a limitation: neither tested how the
wide route changes under traffic management. If a floating obstruction
forces it to cross the shallow seam, the assigned path must be amended
before the original eligibility result can be used.

A comparison to direct depth measurements was scoped out because the
team had no qualified survey during the training day. The available
results are comparisons among policies on labeled examples. They show
that checking the complete path corrects the observed worksheet error.
They do not estimate how many visits active dispatch would lose to the
more conservative band rule. Collect actual held route cases before
optimizing thresholds.

## Rejected or already tried

We rejected a shortest-time route without a clearance check. Dispatch
can optimize travel time once it has eligible options. A way to combine
these goals in a score was discussed, but a short duration cannot
compensate for a lack of room on the return route. Using duration as
the first filter would obscure the clearer approval chain.

Looking up the depth by station code was the original defect. It can be
useful for completing a station description, but it cannot substitute for
the path proposal. A separate cache keyed by path and forecast revision
could help a large worksheet avoid repeated work. We did not retain the
prototype cache keyed only by station, because the two-route trial proved
that key was insufficient.

## Reopen when

Consider a more detailed height model when the forecast desk publishes
within-band bounds or direct staff gauge updates for the relevant route
windows. Compare the candidate rules on actual declined visits and
record how many could safely have proceeded. Keep permission to use a
direct reading with the supervising chart officer.

## Open questions

The outer opening also has a current limit and requires one-way traffic
during some notices. Neither condition was varied in the training
worksheet. A future planner should combine clearance with explicit
current and traffic constraints. It should not collapse them into one
unnamed baseline margin.
