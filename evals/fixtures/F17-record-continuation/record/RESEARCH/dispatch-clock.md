Question: Can a visit worksheet use a clock time as the identity of a route event?
Target: local/acoustic-survey@{BASE}
Sources: local/acoustic-survey@{BASE}
Status: current
Issues: local/acoustic-survey#2

## Decision

Use a dispatch event identifier for the scheduled visit and keep the date,
clock, and zone together as properties of that event. A route and a capture
have different clocks. A planned slot can move, and an observed start can
fall outside the planned window. Preserve both when the equipment desk
prepares a replacement label.

The target repository in this note is the archive owner. The prototype
described here was the dispatch desk's local workbook. Its file formats
were used for the replay and remain in the desk binder. No scheduling
functions were added to the Python package.

## Findings

The initial hand sheet contained a station, a start time and a duration.
It had one day shown at the top. An operator could circle a different
start without changing the table. The draft file imported the rows into
a meeting list in clock order and tried to merge consecutive revisions
by choosing the latest row with the same station and start. In the first
run, a busy float had two scheduled visits for the same clock time from
different crews. They belonged to different sections of the chart. The
import dropped the second visit when its key matched the first.

We repeated the trial using the west path and midnight crossing. The
workbook simulation scheduled a fifteen-minute approach at 23:52, a
short cue and a later exit. The predicted arrival was after midnight.
Its clock read 00:07. The older layout placed that arrival before
the same afternoon's 16:00 stop. The parent visit itself still belonged
to the earlier dispatch day. An arrival date is needed to sort the
events correctly, but the dispatch event stays attached to its initial
proposal even if the arrival crosses into the next date.

We created four worksheet variants in the desk prototype. The first
used station and time as a key. The second added a date to resolve the
overnight case. The third used independent event IDs but attached
proposed and observed times to the same field. The fourth kept IDs and
separate times. The fourth retained both visits in the duplication trial
and preserved the observed time when a dispatcher changed the proposal.
The third retained both visits and overwrote the old observed time in one
case. That was a form binding bug. The desk reviewer caught it because
the printed reversal now implied that the watch had arrived earlier
than the clock log. The repaired mapping separates the bindings.

The raw operator input used the site clock rather than the equipment
console clock. The site clock is set before departure, when the
coordinator also writes the working time zone on the printed cover.
A relay crew can copy a departure time from a notice issued in another
zone. In one training variant the sender used a coastal clock one hour
ahead of the receiving station. We replayed the notice as raw data, then
with the correct zone applied. Both records described the same event
after the conversion. The original source and zone remained visible
until the supervisor signed the new route sheet.

A separate operation concerns the threshold for an early visit. The
eligibility worksheet compares an approach duration and a return duration
with the forecast band. The two values are intervals and retain their
meaning even across the date edge. The recorder's sample duration is
irrelevant to the eligibility estimate. A planned work visit can take
twenty minutes while the crew runs a short acquisition near the middle.
The hand sheet should show time on station in a column named for the
visit, and the details can link to the device record if the crew provides
one later.

We tried handling the midnight case by printing a time in the style 24:07.
The dispatch crew understood the shorthand when it remained on a parent's
worksheet. The chart board wanted to search across days. Its importer
converted hours beyond 23 back to hours in the same project date. A
plain clock time was insufficient in that part of the stack. The team
could have specified a custom day-offset convention, but it would have
added work to every client of the hand sheet. An explicit date moves the
convention into a place common tooling already supports.

The site did not experience a seasonal time adjustment during the trial.
We simulated one repeated hour on a worksheet to check the identity rule.
Two otherwise identical clock values remained attached to different
offsets. The cue card was unchanged and continued to name the event ID.
The simulation gives a usable shape for filing work. It does not show
that a particular zone conversion library will choose the correct offset
if the user supplies just the display hour. Enter the offset from a
reliable dispatch source.

## Evidence and repeat procedure

The desk trainer ran `route-check --scenario day-edge` on its training
workbook and kept the printed timeline. The output showed the expected
arrival in the second date. The first snapshot of the query list had the
arrival before departure. The corrected view placed both under the
parent route and showed the date boundary in the detail. The order of
planned stops stayed with the latest authorized route revision.

The collision case used two lines with the same station at 08:40.
One was routed via the shelf, the other via the return channel.
The worksheet appended IDs west-14 and west-22 when the coordinator
entered those lines. After changing the second planned time to 08:55,
both IDs remained visible and the first line retained its old prediction.
A reader checked that the column for actual departure was still blank
on both. The compare print showed an edit to the requested proposal and
did not imply either voyage had taken place.

A final replay opened the worklist after an operator copied a replacement
cue with the wrong source. The desk caught the mislabel because a
recorder-local number had been written next to a dispatch date. Connect
the cue to the event by using the tag on the handover card. An elapsed
reading near zero can be an entirely normal first sample even when the
scheduled route began long before. The site clock only orders the
coordination actions and has no authority over the stored device-local
intervals.

The desk keeps the replay script and annotated workbook with the training
materials. The description here records the input choices and observed
output, which can be reproduced in another worksheet. Direction of
travel, forecast source and weather hold were kept fixed across these
trials. The property we tested was the preservation of distinct visits
under time edits. We did not benchmark calculations of the shortest route
or validate the tide table's source data.

## Rejected or already tried

We rejected identifying a visit by a normalized timestamp with a station
name. A coordinator can move a visit or issue separate slots from the same
site at one time. Shared time is not a shared identity. We also declined
parsing a crew note to recover the changed clock. The note can mention
a proposed time and a real observation in the same sentence. Extracting a
single value would hide a distinction the binder exists to preserve.

We considered locking the dispatch request when the first capture began.
A change of plan after a device fault would then require erasing the
unfinished visit or working around the lock in an unofficial notebook.
The crew needs to keep the approved proposal and add an observed change
with a reason. The stable identity lets it make that addition without
claiming a new visit was automatically authorized.

## Reopen when

Revisit the representation if the dispatch desk combines observations
from two time authorities in one automatically merged workflow. Check
the number of ambiguous events that still need a signed conversion.
If the field hardware gains a reliable external clock, consider adding
evidence beside the local marker. Retain the original basis until the
desk can distinguish measurements from inferred alignment.

## Open questions

The coast's nominal local time is shown on the watch card and approved by
the dispatcher. Some notices arrive from inland management offices.
The receiving desk wants a clearer cue describing how to choose the
source zone when a relay notice lacks an offset. That is a training
question. The explicit date and event ID should stay the same.
