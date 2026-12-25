# Stage 01: Route eligibility

requires: none; required by: stage 02.

## Scope

Build the desk rule for qualifying an approach against the dispatch forecast.
This stage concerns the route planner work tray. It consumes signed forecast
sheets and clearance paths. An eligible visit lasts from the first waypoint
until the vessel has returned to the holding lane. The skiff can take
another route if the path in the first proposal is covered by a berth notice.

## Acceptance criteria covered

Return eligibility and the earliest failing segment for any proposed stop.
A worksheet with the same station twice can hold two outcomes when approach
paths differ. Preserve the source forecast row in an explanation so that the
shift supervisor can reconcile it with a revised notice. A rejected slot
does not remove the stop from the provisional queue.

## Dependencies

The tide desk provides forecast heights and timestamp intervals. The chart
owner assigns clearance limits to paths. The plain values in the survey
exchange stream are independent of this stage.

## Gaps resolved here

Compare the proposed visit against the minimum clearance across the whole
route and use the explicit date on both ends. The approach table gets a
separate status for missing clearance. Keep that status when exporting the
proposal for the dispatch desk.

## Context

The trial evaluated the east channel with forecasts at 06:20, 06:40, and
07:00. The chart team entered heights of 1.18, 1.09 and 1.15 metres in the
training sheet. The narrow corner required 1.12 metres. The initial proposed
visit crossed the low point at 06:40. A rule that sampled only at arrival
approved the visit based on the 06:20 observation. The desk switched to a
timetable where all portions of a visit touching a forecast band inherit
the worst height in that band. This conservative convention avoids
interpolating beyond the precision published by the tide desk. The shift
lead can override it with an observed staff gauge reading, which must be
attached separately.

A second visit used a wide approach with a lower clearance requirement. It
fit the same time slot. Clearing the wide route was important because the
first version cached eligibility under the station label. After the cache
was removed, the two proposals remained visible in the work tray. This
result is specific to the desk prototype. The acoustic files have no
clearance-path field.

The supervised command was `route-check east-training.sheet` on the desk
rig. It printed "corner hold until 07:00" and "wide approach eligible" for
the same station. The registration list did not save crew assignments.
It exercised two paths with independent limits and one changing trend.
The north route has a crossing current that was outside this trial, so its
normal clearance margin still comes from the existing chart notice.

A stale forecast can appear current because the date on the briefing is
today's date even when the height table came from yesterday's copy. Show
the forecast date beside the height band in the explanation. If the date
cannot be established, the operator keeps the visit on hold. We considered
inferring date from worksheet modification time. The same sheet was copied
to the shared tray three times with identical content and later timestamps.
We declined that approach.

The desk initially considered sampling seconds instead of a forecast band.
That would produce a crisp time recommendation with spurious precision.
The dispatch crew wanted a legible window and a visible reason. A band
intersection fits both purposes. Print the remaining room in the band
only after subtracting the full visit interval, and show minutes without
rounding them down to a blank.

## Verification

Run the daylight crossing case and the split visit at midnight. Re-run
with the same station on the two clearance paths. Then open the printed
result while a new forecast is loaded at the desk and confirm the old
explanation still names the source row.

## What the agent must not do

Keep the acoustic exchange contract independent of the route forecast.
A route recommendation does not approve any recorder timing assumption.

## Definition of done

The planner reports path-specific explanations and correctly holds a visit
whose return leg crosses a low forecast band.

## Open questions carried

None.
