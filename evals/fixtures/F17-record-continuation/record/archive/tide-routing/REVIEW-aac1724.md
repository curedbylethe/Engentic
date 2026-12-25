---
issue: local/acoustic-survey#2
repo: https://example.invalid/survey-training/tide-routing
branch: tide-routing
pr: none
head: aac17241ec7ebf93515f6b8c8a0034bcbea41dc7
base: {BASE}
date: 2026-03-16
blocking: 1
---

# First route desk review

The candidate worked for all direct visits in the east exercise. It
failed a route with a short approach and a long wait inside the survey
area. The worksheet approved the keel depth at entry but discarded the
time between reaching the station and returning to the route lane. The
tide band fell during that time. The chart reviewer marked the desk test
as blocking because a printed approval would make it hard to see which
leg still needed a clearance check.

## Findings

1. Check clearance through the return leg. Add the entire visit to the
   forecast query. Preserve the identity of the band edge that caused the
   hold so the supervisor can reason about how long to defer.

Status: The route desk showed a hold for the corner approach after using
the full interval. The review asked for a repeat with a visit that touches
two adjacent date bands.

2. Keep the explanation for missing path metadata. The third worksheet
   used a route label that belonged to a suspended chart revision. It now
   reports "review required". The row remains visible and the shift desk
   can ask the chart board to authorize an approach. This is separate
   from the low clearance result.

## Addressed

The desk changed the eligibility call and reprinted the example at the
review desk. Seeing the why column helped the supervisor compare the
result with the notations on the old sheet. An attempt to use the height
below the stop alone gave the same result for two routes with different
approach depths, which confirmed why the path identity matters.

The alternate case used an arrival in one band and a return in the next.
It exercised the newer worksheet layout with the full path label visible.
The signed sheet was stored beside the initial draft so interested
operators could see the former approval and the subsequent hold. Moving
the height value directly in the forecast table would have obscured that
difference.

## Remaining questions

The test covered one chart notice. A traffic patrol might issue two
overlapping notices for the same passage. The planner needs an independent
desk check when that happens. There was no request to bring notice
precedence into the Python survey repository. The route desk can update
its own reference tables after a separate review.

## Paper evidence

One duplicate stop had a path approved for a later departure. During the print review the dispatcher covered the map with a separate
copy of the route sheet and read the channel and forecast ID from the print.
The relevant path could still be recovered without a live worksheet.
The test exercised a duplicate display label rather than a duplicated
authorization. Both print lines remain meaningful because they record
different proposed approaches and each has a different clearance state.

A forecast print with a missing revision must go back to the desk
before it is used for scheduling. The record's date alone is
insufficient because the forecasting office can issue more than one
revision on a day. A hand-written notice kept with the print can
establish why a permitted route changed, and should include the observed
time and the responsible desk.
