# Stage 01: Exchange

Preserve the operator's recovery sequence at the point where a stream crosses the dock.

requires: none; required by: stages 02 and 03.

## Scope

Read and write four fields. Retain the decimal precision the recorder emits. A
station name is a location label and can include a comma. The dispatch sheet uses
names copied from the chart, including a few with internal punctuation.

## Acceptance criteria covered

An export can be consumed again with all four fields intact. Retain input order
even if a correction describes an earlier moment. A calculation can group by
station after intake. The calculation owns its output ordering.

## Dependencies

Python's CSV module handles embedded commas and doubled quote marks.

## Gaps resolved here

Crew exports had inconsistent precision when opened and saved in a spreadsheet.
The interchange contract applies to the stream consumed by the reader. A sheet
copied into a field briefing is a display and may apply different formatting.

## Context the implementing agent needs

Use a stream iterator so a shift with several stations can be exchanged without
building a second copy of the input. Preserve station labels verbatim. Start is
relative to power-on for the particular recorder. Compare start values only
within that recorder block. A row reissued after a battery swap can have the
same displayed start as one received before it.

## Verification

Run the round-trip suite with a comma in the station label and an absent reading.
Check that a negative calibration-relative reading survives intact.

## What the agent must not do

Keep sorting and any correction policy at the receiving desk.

## Definition of done

The exchange rows can be replayed and written again with the same sequence and
values.

## Open questions carried

None.

## Interface review notes

The incoming stream has a station label and three decimal fields. Preserve
its ordinary CSV field order. The receiving desk can recognize a record
from the header without seeing the training mount cards. The station label
can contain a comma, a quote or a chart convention such as "outer, south".
Quoting belongs to the CSV encoder. It keeps the label legible without
rewriting it into an identifier. A desk application can join to its chart
cell index once it has enough information about the capture.

The package and the desk use different identities. An interval is the
observation from its source stream with a station label and its local
start, duration and level. The desk maintains an approval identity for a
consolidated chart card. A card can present an accepted result after
multiple passes have been reconciled. The display review explained how to
change the display order after this work. It should not be used to settle
the sequence of the raw exchange. The linked restart evidence follows the
rows before and after the matching phase.

For the comma case the round trip in `tests/test_survey.py:18-23` sends two
rows to the writer. The first uses a station with a comma and a negative
level. The second uses a blank level. The output is read by the same
exchange reader. This establishes that the decoder can recover both
values from the Python implementation's serialized output. It does not
exercise how a spreadsheet import guesses decimal and quoting conventions.
Operators moving a stream through a spreadsheet should retain the original
exchange file for the mapping desk. A display-ready export can be useful
for a meeting and is not always suitable as its interchange input.

A decimal start of 1.25 in an example is elapsed time, not the fourth
sample's index. The test label uses an ordinary chart name and it has no
prescribed relationship to the previous label in the stream. Source
iteration order is the one property the writer can carry without knowing
any more about the capture. In particular it cannot safely normalize
missing station names by inferring the station from a prior interval.
If a caller needs to perform a separate cleanup, keep the input file
and produce a documented derived stream.

## Stage review examples

Two operators initially proposed introducing a "normal form" for station
and start. When output was sent to a person by email, station names
clustered together and were easier to scan in their prototype. The export
boundary also serves automated intake. A view whose only concern is
reading by station can derive its arrangement after the desk has
associated corrections with the right rows. Keep the stream lossless for
its primary receiver and give the desk's review view the arrangement it
wants. The follow-up research declares where that rearrangement is allowed.

A one-second default duration used to make it tempting to report duration
as a constant in comparison examples. The row format still stores it for
every observation. The writer emits the duration the input supplied.
Keeping that field exposed was cheap at the start and now avoids two
different exchange formats for the current programs. A future longer
window on a recorder must retain its actual duration, and an independent
desk utility can reweight the intervals without needing a lookup from its
equipment service.

The exchange sheet travels with the recorder run tag. Intake keeps
that tag with the source file when it prepares a print for the desk.
For a row referred to in a correction note, include the original
station label and the intake position so the two items can be found
in the receipt list.

Checklist for a later CSV change:

- Confirm that commas and quote characters in a station label survive
  the round trip before comparing any display tidy-up.
- Check rows with a negative observation and rows with no observation.
  They should retain distinct values.
- Keep the writer independent of list indexing. A caller can supply a
  generator for a long exchange transfer.
- Attach the project test log to the exchange change.

The desk accepted the exchange boundary as a compatibility promise. If
a later feature requires an explicit correction ID or capture generation
key, keep the old behavior while evaluating the new contract against the
stored replay. Moving to a new protocol merits a small migration study on
the actual desk receiver. The conclusion about sorting the test examples
should be tied to the operations the specific receiver performs.
