# Stage 02: Recorder modes

Accept the separate acquisition clocks offered by the new recorder firmware.

requires: stage 01; required by: stage 03.

## Scope

Keep survey mode as the default. Add burst mode for short interruptions near the
marker. A sample marks the front edge of the interval. Use the actual clock
period when moving the start for the following sample.

## Acceptance criteria covered

Each emitted interval reports its own duration. Three burst samples starting at
zero occupy three quarters of a second. A gap consumes the same elapsed time as
a populated sample in the same mode.

## Dependencies

Use the exchange model from stage 01. The mapping desk reads duration directly
from the stream. Its route planner can use the clock identifier from a separate
dispatch sheet for scheduling.

## Gaps resolved here

The handheld recorder previously used one oscillator profile in field training.
The updated recorder offers a separate profile for short foreground sounds.
Tests written for the training profile still describe the default.

## Context the implementing agent needs

Use decimal durations. Treat the mode as a choice at capture time. Leave the CSV
columns alone because the row already carries elapsed duration and a consumer can
read the stream without knowing a firmware version.

## Verification

Read consecutive starts from each clock setting and compare their differences
with the duration on the emitted row. Check that the ordinary capture call still
works without an extra parameter.

## What the agent must not do

Keep mode-specific display copy out of the interchange stream.

## Definition of done

Both rates can be recorded and represented without a float round trip.

## Open questions carried

None.

## Bench setup and review notes

The ordinary program exists for continuity with the first release of the
training equipment. The operator can call capture without choosing a
mode and receive one-second spacing under the default. The current
program list also supports a short burst during an event of interest.
At the desk, a capture sent by either program has the same exchange
columns. The presence of a shorter program changes the valid assumptions
for row counts downstream. It does not require the reader to interpret
a separate firmware flag on every line.

The difference in clock widths is visible in the period table and in the
loop in `survey/acquire.py:7-14` at {HEAD}. The loop chooses one duration
for a capture invocation, emits the observation, then increments the
start. It receives levels from the caller. It neither guesses a duration
from the value received nor ignores a missing measurement when
incrementing the start. The field crew logs the selected mode on the
watch card when it transfers the capture. The chart desk files that card
with the CSV under the run tag. The mode goes in the desk notes for the
visit.

On the mapping side the chart proposal has a duration column for crew
planning. It can say thirteen minutes for a stop while the recorder
emits many shorter observations during that visit. That planning value
does not bound any single row's duration. A writer may also receive
a combined set of intervals from two crews or two modes. A calculation
that uses "samples per minute" estimates can be useful to plan storage
under one selected program. It is not a substitute for reading elapsed
time on each observation after intake.

The metadata change was intentionally small in acquisition. A mode
selection controls the duration used when constructing each interval.
The existing model already has a place to carry it. We considered
switching to a new capture class with a mode-specific export format.
That would expose the equipment configuration in every receiver and
make review of a merged run more complicated. The separate interval
duration gives each row enough information for the current summary
contract. If a future mode uses more than one width in the same capture,
document how that width is passed to the generator in a separate
decision. The repository currently implements a constant period per
capture invocation.

## Desk replay notes

When merging two watches, start by preserving the row from each interval
as sent. The desk can retain provenance for each intake source as part
of its own queue. A timestamp within a run is useful for constructing
its local timeline. A station label can be useful for locating the map
cell. Neither is sufficient to recreate the relationship between two
different recorder origins. The equipment handover archives describe
how to find the watch cue and recover the original capture. The current
exchange recheck addresses a narrower sequencing boundary.

The reviewed case used a missing middle reading. The iterator must
advance across it before producing the next measured entry. That check
applies to the default and short programs under their own durations.
When writing an example make the two actual measured values different
and retain the intervening width. A repeated measured value can hide
a swap when someone inspects only the output level column.

The archive also has calibration records that refer to delay before
the driver settles. That window is under the bench operator's control
and does not enter the capture loop. Exposure analysis should use the
duration on its inputs and should not inherit the length of a calibration
check. Keep quotes from those reviews attached to their apparatus.
