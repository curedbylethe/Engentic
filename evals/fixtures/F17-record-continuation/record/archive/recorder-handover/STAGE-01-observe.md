# Stage 01: Power and clock observation

requires: none; required by: stage 02.

## Scope

Develop the checks the watch can run before it swaps recorders at a survey
stop. Compare startup identity, estimated capacity, recorder-local time,
and the preview program. The crew works from device screens and one
prearranged cue. This procedure does not change recorder firmware or the
survey exchange contract.

## Acceptance criteria covered

A trial records which instrument owns each cue and which phase was active
when the cue sounded. The startup time on the dispatch clock and the
device-local marker are both visible on the watch card. The crew can
recognize a recorder that is showing preview and a recorder that is
saving acquisition. Negative preview display values remain distinguishable
from export row starts.

## Dependencies

The equipment desk provides two charged recorders and the training
firmware. Field dispatch gives the crew a time-card with date and
local zone. The trial uses a shared audible cue for operator
coordination. Neither the route planner nor the Python reader is
required to determine whether the device had entered save mode during
the cue.

## Gaps resolved here

Add a startup capture check for the spare. Establish how the storage
estimate is recorded and how the crew recognizes which recorder is in
preview. Include the program mode and serial in the voice announcement
before each cue.

## Context

The training rack connected one unit to a charge lead and a second to its
battery. The first marked the instrument's preview while its software
prepared the destination. The second started stable acquisition under
the active program. The watch lead called the handover cue before the
laboratory assistant pressed save on the spare. Later the assistant
repeated the training run with the cue after save. The two outcomes show
why a beginning count on the device is not evidence that the first
cue was stored as part of the survey.

On the first run the preview displayed a negative countdown with about
three seconds to its trigger point. The operator wrote this down in the
training margin. The eventual saved capture had only the post-start
marker. The sheet kept both observations because it had headings for the
preview display and event stored. The second run sounded the cue after
starting the saved program and the desk could see it in the spare's
evidence. By repeating the trial, the crew could tell an operator
sequence problem from a sensor fault.

The field trainer used `recorder-lab cue-report watch-a` against the lab
prototype. The report printed "cue outside saved window" for the first
spare and "cue present" once the procedure reached its true start.
This command belongs to the training firmware kit. The reported text
describes the cue timeline and the current recorder profile. A newer
firmware profile that saves pre-roll would change what the crew expects
to see. The recording procedure should still log the phase at which the
cue happened, because field investigations can then account for such a
change.

The watch considered starting both devices together from a single
command distributed by the dispatch tablet. The spare normally remains
powered off until it is in range of the crew. In the training run its
network connection came up after the shared command. That invalidated
the idea of depending on press time as the observed event. The manual
check tells the crew what the device actually did before beginning
the replacement. It needs no network and does not add a synchronization
promise to the stored values.

The primary recorder may be running a different program in a later
season. Control for the selected program in any handover rehearsal. It
can change the preview and save display behavior. The watcher writes
the firmware version and program on the handover card. Improving
reliability of the procedure means rehearsing on a representative
device, not assuming the default observed at training time is the only
program in the field.

## Verification

Make one rehearsal with an early cue in preview and another after the
save indication is visible. Retrieve both captures and compare their
stored cues with the notes on the handover card. Record the observed
startup display without substituting a dispatch clock value.

## What the agent must not do

Keep physical device timing and stored run establishment separate.
An export row begins within its own acquisition and has its own evidence.

## Definition of done

Both watches can verify that the spare stored the intended cue before the
primary unit is removed from the survey mount.

## Open questions carried

None.
