Repo-ID: {BASE}
Repo: none
Issue: local/acoustic-survey#4
Research: bench-coupling
Research: gain-log
Stage status: tracked
Open questions: none

# Field reference tone

The water lab uses a reference tone when preparing hydrophones for the
survey season. This plan records the preparation procedure and the form
handed to the field crew. The survey packages receive calibration-relative
levels. They do not operate the bench, determine transducer sensitivity, or
make a recording qualify for reuse. The lab kept the trial results and the
steps for recognizing a misleading reference before a recorder is packed.

- Stage 01 — [Bench placement](STAGE-01-placement.md), complete.
- Stage 02 — [Gain label handover](STAGE-02-label.md), complete, requires stage 01.

## Problem reported by the crew

Two instruments gave quiet-window levels that differed even though both
crew sheets listed the same tone. A technician had used a stiff bench
clamp on one preparation. The other sensor rested in its soft water cradle.
The clamp conducted vibration from the tone driver into the pickup. A line
drawn through the raw levels suggested an adjustment. Swapping the mounts showed that the bias followed the support rather
than the electronics.
The lab needed a reproducible procedure and a way to name the support
alongside the measurement.

The lab's comparison was about a fixed reference tone, with each instrument
kept submerged at the same depth. It does not characterize an inlet at
survey time. The level near a working vessel includes direct paths,
bottom reflection and mechanical coupling along the line. A quiet
reference trace is useful for calibration even though it tells the
operator little about conditions near a pier.

## Evidence accepted

The lab swapped the two supports without moving the driver. On the first
run, the clamp's line sat 1.7 dB above the cradle in the settled part of
the trace. After the swap, the difference was 1.6 dB for the instrument
moved to the clamp. The lab printed both traces against the envelope of
four settled sample windows. A later gain comparison used two cradle
mounts and held the driver level steady. The surviving discrepancy
was smaller than the half-decibel tick spacing of the operator's display.
See the coupling report for start transient and support details.

## Closeout convention

The lab form separates the measured bench level from the nominal reference
selected in firmware. Enter both values and retain their sign. A level of
zero after conversion is a valid observation, including when a technician
uses the reference tone to check the receiver. A field labeled "offset
applied" in the equipment rack uses a different zero. That field records
a technician's action. It can be empty until the technician finishes.

The completed work was documentation and lab procedure. The crate card is
already printed. Later exchange work can consult the meaning of the bench
metadata but does not have to parse the card.

The cradle and label reviews are retained with the accepted bench evidence.
