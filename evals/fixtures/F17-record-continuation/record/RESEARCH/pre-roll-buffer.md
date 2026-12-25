Question: What does the preview countdown prove about acquisition on the replacement recorder?
Target: local/acoustic-survey@{BASE}
Sources: local/acoustic-survey@{BASE}
Status: current
Issues: local/acoustic-survey#9

## Decision

Use the recorder's save indication and a stored cue to establish when the
spare started the acquisition. Record the preview countdown separately
from a stored interval's start. Keep a negative display marker as an
observation of the countdown and identify which surface the crew read.
The training kit's preview and its saved capture have separate scopes.

## Findings

The spring training session included a handover where the old recorder
heard a cue and the new capture did not show it. The spare's display
had shown usable levels through the handover. The incoming crew took
the live level trace as evidence that the unit was recording. The older
watch thought the support line had muffled the audible cue and wanted
to change it. The training examiner compared the crew's video against
the controls and found that the spare was showing preview until after
the cue. The saved program started later. The recording did not contain
a period covering the cue.

We repeated the handover twice. In the first replay the watch sounded
the cue during preview with the save indicator still off. The spare's
screen showed a trace and a negative countdown because the scheduled
start point was ahead of the displayed cursor. The capture inspected
at the desk started later and had no cue. In the second replay the
trainer waited for the save indication. The cue appeared in both
captures. Their device-local markers were different because the
instruments powered on at different times. Both trials were performed
at the training float with the same cue position and similar conditions.
We did not move the source around the mount, so accuracy of the sound
path remains outside the experiment.

The term pre-roll has two uses on the rig. The profile screen shows
the duration of preview retained in volatile memory. The event screen
shows a countdown or position relative to a trigger. The readout may
be negative while the operator is previewing a point before start.
The desk trainee compared it to an ordinary row's stored start and tried
to align the two using a simple offset. No stored sample corresponds to
the countdown in the exercise where recording had not begun. The
identity of the row and its stored interval must come from the capture.
A visual trace before recorder start does not create an exchange row.

One prototype card used the same field for cue time and equipment screen
reading. This made a blank ambiguous. An instructor could leave the
field empty when no cue was stored, while a field operator might leave
it empty because she never saw the screen. The revised card records
the announced cue, reported device phase and recovered event in
separate places. Validation of the written card checks the presence of
a run tag and labels for each claimed time. It does not declare any
capture usable merely because an operator entered a number.

We also saw a default preview duration in the equipment setup menu.
The menu retained the last configured value even during a power cycle.
A complete check should establish which profile was active after
boot. In one desk simulation the current menu selection was the same
as the label recorded at the previous trial, but the firmware applied
the trainee profile on startup. The status screen served as evidence
of the actual current program. The label helped the watch recognize
the discrepancy and the saved log confirmed what the device did.

The ordinary crew cue lasts less than their device setup interval. The
handbook originally used a countdown from the dispatcher to trigger the
cue. A crew member who was still finishing the spare setup then missed
the cue even though the dispatcher followed the stated clock. The
revised procedure calls the cue after the spare watch has confirmed
save. Dispatch time remains a coordination reference. It is not
evidence that a sample was stored. The outgoing unit stays running until
the second crew reports both the intended device mode and its cue.

The timing of the indicator matters because it can change when a storage
rollover occurs. One instructor prepared a fake capacity warning to see
whether a watcher would treat the appearance of an activity icon as proof
that a new destination was ready. The unit displayed preview while an
earlier destination had become read-only after filling. The watch
detected the mismatch by checking the named state and retained a note
rather than inventing elapsed times for the attempted cue. We did not
exercise a real disk fill in this experiment. The warning was a
prescribed operator prompt on the training rig.

## Evidence and bounds

The command `recorder-lab cue-report watch-a` printed one entry per
capture. On the first attempt it showed that the cue was outside the
spare's saved window. On the repeat there was a stored cue in each
file. The lab notes named the firmware program and identified which
screen recorded the preliminary countdown. A second reader opened the
original captures and found the corresponding event in the accepted
example. The command belongs to the equipment lab and was not
executed through the Python exchange repository.

The two clocks differed by about eleven seconds at the cue on the second
trial. This was consistent with the earlier boot of the outgoing
recorder on the training sheet. Its observed cue marker was larger
than the spare's marker. We did not use this one point to estimate drift
or align the whole recording series. Drift requires comparing at least
two events separated by enough time, with distinct uncertainty about
cue recognition. A single shared event can link a pair around the
handover and nothing in the report should be read as a general clock
synchronization technique.

One excerpt of the cue was too short to identify by ear without the
training notes. The instructor had lowered the cue volume to avoid
startling a neighboring group. The recording displayed a visible change
near the labeled event but the evidence remained suggestive rather than
conclusive. In the final repeat the cue was distinct and both observers
agreed about location. Do not equate any abrupt change in signal
with the intended cue unless the physical sequence supports it.
The equipment trainer can arrange a more distinctive signal under
safe working conditions when the background is busy.

We checked what the CLI intake can establish when a value reaches it.
The rule at `survey/ingest.py:14-18` in {BASE} refuses a start below zero
and refuses a duration at or below zero. This statement concerns the
conditions in that revision, and does not justify a broader claim that
every numeric validity condition is covered. A negative display position
in the equipment video is not a request to change intake. Find the
origin of the field before treating a screen value as an exported start.
The training run's evidence at the handover adds context and does not
test the limits of decimal parsing.

We documented the two trials in a small form with event name, instrument,
role, observed phase and whether an event was found in the capture.
We could link the capture using the spare's run name. A station name
would have produced two ambiguous results, because both recorders
were at the same float. We retained the form and the evidence path in
the equipment binder. Its goal is to preserve the check, not to
require the production writer to emit a separate cue type.

## Rejected or already tried

We rejected taking live display as the evidence of recording. The first
training replay disproved it. We rejected shifting an entire capture
so the first visible preview fits at an expected start. The preview
does not belong to the saved file in the exercised mode. That operation
would move all subsequent rows without adding evidence of what was
actually captured.

The equipment lead considered forcibly saving the preview. It would
assist some field investigations but introduces storage and privacy
questions about what is sampled before the crew deliberately starts
recording. The current procedure works without changing the recorder
mode. Any firmware proposal to preserve pre-roll belongs to a separate
specification and a new trial.

## Reopen when

Repeat the cue test when a recorder program begins preserving buffered
pre-roll, or when the meaning of the activity indicator changes.
Document how to find the stored boundary rather than assuming it
starts at the countdown's zero mark. Repeat the rehearsal with the new
firmware and keep an old record for comparison.

## Open questions

The training rig can label the start of saved acquisition on the same
screen as its trigger marker. Some portable models show only the
countdown by default. The equipment group is considering a smaller
reference card for those models. The recorder identity and phase should
remain explicit on that card.
