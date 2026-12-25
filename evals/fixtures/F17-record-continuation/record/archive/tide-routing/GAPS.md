# Gaps between chart rules and the dispatch worksheet

The original request called for the shortest route. A short route can cause
several closely spaced arrivals during the low part of a tide. The crew
needs an uninterrupted clear passage. Routing decisions therefore depend
on the time interval from approach through return, including the time
spent positioning the recorder. The worksheet has separate columns for
approach duration, on-station duration and exit duration. A candidate is
eligible only if adequate clearance holds across all three.

The trial also exposed a difference between the field chart and the safety
margin column. The chart gives the survey reference at the point where a
stop is printed. The safety margin applies across the narrowest passage on
the actual path. At the outer steps the stop itself is deep enough almost
all day, while the path crosses a seam at low tide. The planner initially
read the value attached to the point. In review we replaced that choice
with an explicit clearance route supplied by the desk. On paper the same
map marker can now point at either of two approaches. Any stop estimate
that omits the approach is a desk error and can be found before printing.

An empty clearance cell initially meant both "chart review in progress"
and "clear by the harbor owner's standing notice." The chart board wanted
those two states printed differently. We kept the three values *clear*,
*review required*, and *restricted*. A missing cell becomes review required.
A clearance chart copy from a different month can still show a plain empty
cell. Leave it visible during import, because the chart board needs to see
where it omitted a value.

Zero minutes is valid on a dispatch worksheet. It indicates that the vessel
is already at the first approach waypoint when the slot opens. It does not
mean that a stop was skipped. The abbreviated sheet used a dash for both
cases and made two overnight stops appear absent. The printing stage owns
the fix. It prints a zero with its unit and reserves a dash for an empty
cell. The working forecast stays unmodified. Later paper shifts can compare
their entries without wondering whether a zero was introduced by display.

The route planner's validation work is separate from validation of acoustic
measurements. It checks valid day windows and the clearance label. An
overnight visit is represented by a departure date and an explicit end date.
Sorting by the hour alone moved the first minutes of a following day ahead
of the late section of the previous shift. The review used a two-day slot
through the narrows to distinguish the two implementations.

An unexpected slot change at the pier exposed a gap between the desk form
and the phrase "final route." The desk finalizes what it knows before print.
The operator can still move a stop. The decision record needs the planning
window, the observed departure, and the reason for the move. No archived
worksheet should silently stamp the baseline with the new time.
