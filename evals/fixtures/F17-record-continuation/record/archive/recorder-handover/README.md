Repo-ID: {BASE}
Repo: none
Issue: local/acoustic-survey#9
Research: pre-roll-buffer
Research: clock-recovery
Stage status: tracked
Open questions: none

# Recorder replacement between watches

The marine equipment desk maintains a handover procedure for exchanging a
recorder between duty watches. The crew borrows a spare and keeps the
original capture when changing batteries or moving instruments between
platforms. The handover label ties both instruments to the same visit and
shows which recorder was on before the exchange. This plan belongs to
the field equipment desk and firmware training rig. It precedes the change
to variable acquisition periods in the survey package.

- Stage 01 — [Power and clock observation](STAGE-01-observe.md), complete.
- Stage 02 — [Replacement label](STAGE-02-label.md), complete, requires stage 01.

## Conditions of the training trial

The outgoing watch left a recorder running at the north float and brought
a spare out from the rack. It left the primary unit recording while the
spare acquired a test tone. A few rows can describe overlapping elapsed
measurements in that arrangement. One purpose of the label is to allow a
desk operator to identify the two origins before discussing overlap with
the watch supervisor. The label is independent of the order in which the
resulting exchange messages arrive.

The spare's clock starts at power-on and uses time local to that
acquisition. On the first attempt the incoming watch entered the
wall-clock departure into the replacement line. The sheet appeared to
say that the spare had been running for twenty-four minutes when it had
only just been started. The lab compared the card and the displayed
startup count. The two values were sensible on their own and
incompatible as measurements of the same event. The corrected label has
separate types for the dispatch time and the recorder-local value.

The spare holds a preview in volatile memory before the operator actually
presses save. The visible level in that preview is useful for positioning
the recorder. A printed pre-roll duration in the firmware training
display belongs to that preview. The training export does not emit it as
ordinary acquired rows. The exchange reader's interval start and duration
are a different boundary from the pre-roll setting on the hardware.

## Decision at closeout

Keep the original recorder's capture and assign the spare a separate run
tag. Enter both tags on the handover card. If the crew had to start the
spare before finishing the primary, note the overlap on the card. Do not
try to remove it on deck by trimming either source.

The crew used two cradles and a calm-water example. The report applies
to a watch change under those conditions. A failed transfer in bad
weather can require a different hand signal or physical sequence. In
that case preserve the two originals and write the observed setup so the
desk can reconstruct the event before it reuses either recording.

The equipment watch closes its own book after confirming that both
originals have a retrievable tag.
