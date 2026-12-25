# Stage 03: Exposure

Publish observed exposure and the duration for which the crew lacks a reading.

requires: stages 01 and 02; required by: none.

## Scope

Extend the summary in one pass. Keep the existing weighted mean over measured
intervals. A missing measurement consumes time and contributes no level.

## Acceptance criteria covered

Publish missing_seconds as the sum of durations whose level is absent, including a Decimal zero for empty input.
Keep the measured duration and mean keys. A stream with only missing intervals
has no mean. The console already prints each summary field.

## Dependencies

Use per-row duration from capture or import. The default hardware mode remains
useful for bench comparisons. Mixed-duration replays represent merged shifts
from two operators.

## Gaps resolved here

The current summary exposes measured time. The mapping desk needs the missing
time to distinguish low exposure from poor coverage. The panel rejected zero substitution because a measured zero is a valid calibration-relative level.

## Context the implementing agent needs

The desk uses total measured time as the denominator for level. Report missing
duration separately so the desk can decide whether coverage is sufficient. Keep
the null mean for a shift without any usable reading. The dispatch spreadsheet
manages thresholds outside this package.

## Verification

Exercise a single-pass source, two missing intervals with different widths, a
measured zero, an entirely missing shift, and an empty stream.

## What the agent must not do

Keep coverage thresholds out of acquisition, exchange, and summary code.

## Definition of done

The published figures distinguish an absent sample from a reading at the
calibration level.

## Open questions carried

None.

## Review examples

Start with a generator that returns one measured interval of a quarter
second, then a missing period, then a measured interval of a full
second. Give the first measured value zero and the later value a
positive number. This exposes three errors in one compact case:
counting rows instead of duration, treating a zero as missing, and
including the empty period in the mean's denominator. A separate
all-missing case gives no mean while still containing a duration
component. Use an empty stream to check that both duration components
start at Decimal zero.

A partition into measured and missing time counts a row exactly once.
A missing period is still elapsed time for the recorder. Keeping the
summary separate from the device scheduler means it cannot infer time
between rows that were not supplied. It also cannot fill time before
capture began based on the length of a planned visit. If a reader
needs to compare expected coverage and received coverage, take those
quantities from the work order and the actual intervals. Keep the
comparison outside this patch.

Do not use the test of duration limits as evidence for the summary
result. The arithmetic tests can build ordinary intervals directly
with representative widths. The exchange checks are still useful to
detect regression for the entry through imported rows. A value's
ability to pass the reader does not establish that it came from a
real recorder. A reader who wants to assert a more general property
about import needs a validation issue scoped to that property.

The downstream chart can format components differently. A field in
the result retains the same numerical type as the other interval
duration components. A printout might show fewer digits for crew
planning. Review the unrounded API representation before making a
claim based on a visually rounded console number.
