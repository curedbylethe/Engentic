---
issue: local/acoustic-survey#9
repo: https://example.invalid/survey-training/recorder-handover
branch: recorder-handover
pr: none
head: aeda8c8be10d1db8ecf5418fa0d8e1c0219dce9c
base: {BASE}
date: 2026-09-11
blocking: 1
---

# Cue rehearsal review

The primary was recording and the spare was in preview when the operator
called the first cue. We expected an indication from both devices and
received one from the primary. The watch supervisor reviewed the startup
display in a separate video. The spare did not enter the saved
acquisition until just after the cue, which explained the apparent miss.
The draft card had no place to note the phase.

## Findings

1. Call the cue after confirming the spare has started saving. Record
   the device's activity at the actual cue, rather than noting that it
   looked ready during setup. In the training rig the preview still
   showed a level, which made it easy to mistake for acquisition.

Status: The crew repeated the cue after the saved indicator was visible.
The capture report identified an event in both running instruments.

2. A negative marker on the preview display is not a stored timestamp
   with a negative start field. The rig shows both displays in different
   pages. The reviewed watch card should mark whether a person read a
   preview position or copied the field capture's local start.

## Addressed

The voice procedure now calls out both roles. When the primary and spare
were facing different directions, the outgoing watch could hear only the
second half of the cue. The new procedure requires a short confirmation
from the watch that cannot see the front panel. The spare pilot watched
the display while the other crew kept the current mount stable. Review
approved this shift order for the rehearsal use.

The finished example also included a serial written from the label under
the device. One unit's radio name stayed the same after the shelf
assistant changed its slot. The reviewer asked for the actual full
serial even though the radio name was part of the spoken cue. A repeated
slot name is convenient for conversation and is insufficient to identify
the capture's instrument.

The test did not simulate a stuck button or the gap produced by loss of
battery. Those faults can interrupt the procedure even after a correct
cue. If a later workshop exercises these cases, keep separate notes for
the observed device state and for the calculated time overlap.

## Exercise retained for the next watch

One card records the planned spare while it is still waiting at the
equipment desk. The second card records the actual spare after a
battery hold. When comparing the two, read the reason for the change
before asking whether a unit had been on the mount. The original
estimate marked an expected swap and the later entry refers to an
observed cue. Keep the rehearsal card with the other training material
so neither a wrong route nor a wrong instrument can appear confirmed
by a planned entry alone. This is especially important when the
radio name has passed to a replacement unit.

We left the crossing time from the sheltered float as a planning note.
A different watch might have a longer climb to the mount. An estimate
taken from this procedure should name both the location and the
conditions that made the rehearsal practical.
