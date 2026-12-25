Question: Can a handover log establish a precise mapping between two recorder clocks?
Target: local/acoustic-survey@{BASE}
Sources: local/acoustic-survey@{BASE}
Status: current
Issues: local/acoustic-survey#9

## Decision

Use shared events to explain specific handovers. Preserve the local start
of each capture and the recorder identity. Claim a broader clock
alignment only when the evidence includes enough distinct, reliable
events and the operating mode is known. The equipment desk should
retain each original regardless of whether a later model reconciles
their time bases.

## Findings

The firmware training exercise saved a primary recording before
starting its spare. At the handover both units stored the audible cue.
The desk looked at two markers with a gap of about eleven seconds
between their displayed positions. An early proposal was to subtract
that difference from every later sample of the primary. That would
match the cue at the handover. It would also assume that the rate of
both recorder clocks was the same during the whole overlap. The watch
did not have evidence for that second claim.

The crew made a second cue after the handover to explore the question.
The primary recorder had already been removed from the mount and sat in
its case. It logged a waveform with the lid ajar. The spare was still
in the water. According to the control sheet both signals were part of
the same physical cue, but their recording paths differed. The
markers picked by listeners varied depending on whether they chose
the first visible rise or the stronger second transient. The
difference on the screen was within the uncertainty of identification.
A straight-line fit using only those two estimates would produce a
numerical drift with more apparent precision than the exercise
supported.

We considered a better reference in the bench. A maintenance timer can
send a deliberate pulse through two input ports without going through
air or water. Both units can retain the scheduled input and the first responding
sample when their mode records those ports. Such a trial would separate most path delay from actual
rate differences. It would be a lab measurement of those devices in
that mode, not a reconstruction of actual events in the original
field capture. The field technique still needs identifiable events
on the devices while both are collecting useful samples.

The watch card uses the dispatch event time to locate the handover.
A crew member logs it in whole minutes while performing other work.
The draft analysis combined that time with a precise device-local
cue and quoted a tenth-second alignment. The dispatch clock was not
read at the instant of the waveform peak. The handwritten entry
supports finding the right observation within the watch, while the
two device records support the comparison at the cue. Avoid allowing
the apparent precision of one source to obscure the granularity of
the other.

The late presentation of a cue to the mapping desk can look like a
guessed duplicate. The desk should retain the two capture tags, the
author's observation about overlap, and any cross-reference used for
the review. Sorting events by displayed relative start alone loses the
different power-on origins. An appropriate downstream view might group
by capture, show the matching event and annotate the uncertainty.
This archive entry leaves the desk's independent exchange-order
decision to its own evidence.

The operator tried recording a note on a spare while it was still in
preview. That note appears in the handover form but no matching
waveform appears in the eventual capture. This example guards against
assuming that one missing event is evidence of a large clock error.
Check when the device began saving and whether the marker is within
the capture. If the event occurred outside saved acquisition, any
attempt to align the data by that missing cue is unsupported regardless
of how the clocks ran.

We evaluated how ordinary bench duration labels might be mistaken for
sampling intervals. The firmware lab uses "window" for the time from
when the operator starts the scripted check until it prints an
acknowledgment. A successful window duration includes the equipment's
startup delay. The survey exchange uses a duration on each observed
interval. The two values should never be combined without checking
which question is being asked. One fixed firmware test window says
little about what widths another program can emit. Rate and elapsed
observation depend on the specific program and the collection period.

The reserve instrument had a pause mode that blanked its display for
an operator to move the mount. After restarting, the local markers
continued from its ordinary run basis. The watch attached a note
saying the screen went dark for a short period. A desk operator showed
the note as if it were evidence of a power cycle and proposed starting
the time axis again. The hardware log showed the same run identity and
a continued marker count. Screen blanking and resetting the underlying
capture clock mean different things. Review both before choosing a
new origin.

## Evidence and bounds

The training replay prints the two capture run tags and the cue offset
from each run's own start. In the accepted example the primary's offset
was later in its run than the spare's. We cross-checked device labels
with the watch card and the cue positions with the graphic viewer on
the desk rig. Clock readings were observed under the rehearsal program
and cannot establish what will happen after any future configuration
change.

A workbook example described identical physical events in two clocks
using arbitrary offsets and a small hypothetical drift. The workbook
passed an exercise with two perfectly measured alignment markers but
failed when the second marker was perturbed by a small manual pick
difference. This demonstrated sensitivity to the observation model.
It is an analysis exercise, not evidence that the real units have that
drift. The watch card should not print an alignment result with more
significant digits than the marker identification supports.

The training command `recorder-lab cue-report watch-b` displayed cue
status and recorder-local offsets for its two inputs. The command
did not report a drift estimate. The lab lead saved two view exports
of a disputed event and annotated where the readers put markers.
The observation placed both marker choices within the same short
visible segment. The desk can document that bound without producing
a fitted clock rate. A reader who needs an absolute alignment should
use a separate source of time evidence and say which uncertainty
applies.

The exercise checks a word used in the equipment report, "aligned".
A handover can be aligned well enough to explain which watch heard
a cue first without being aligned well enough to combine high-rate
waveforms. The handwritten form now says "common cue found" when
that is all the evidence establishes. A separate field shows whether
the service computer performed a formal synchronization check and
its source revision or software build. A blank formal check means
there is no recorded proof of that stronger claim.

Another training variant used one recorder that rebooted during its
visit. The field tag stayed the same because the crew still referred
to the same visit, but the firmware opened a second capture. The
clock markers after the restart had a different origin. The operator
identified both originals on one card. This is a case where careful
record indexing does more than a precise sort of sample start.
The ordering issue remains whether a consumer can establish the correct
origin and identity before it rearranges the events.

## Rejected or already tried

We rejected one constant offset for every interval from a device. A
known shift is useful near a single identified marker but may not
represent drift, a program change or a reboot. We also rejected the
idea of overwriting original capture times to make a desk workbook
simpler. A derived projection can carry an alternative time estimate
while retaining its source and stated assumptions.

We declined controlling both recorders' query clocks through the dispatch
tablet during ordinary crew exchange. Adding a communications dependency
to the on-deck process would make it fragile in the very situation where
a replacement is needed. A separate experimental synchronized rig
could still provide evidence about known laboratory devices under
controlled conditions.

## Reopen when

Revisit alignment if a later chart product requires a combined waveform
or if a new field kit includes a hardware sync input. Start with a
documented pilot that measures the marker identification uncertainty and
the effect of reboot. Preserve the comparative trial as evidence about
the chosen program and devices.

## Open questions

The desk sometimes receives equipment exports that omit the firmware
program. The handover label can provide the missing context when it
was filled in, but older cards may not contain it. The equipment team
needs an explicit rule for when an unidentified program keeps a capture
out of a time-sensitive comparison.
