Question: Why did two preparations at the same reference setting show different levels?
Target: local/acoustic-survey@{BASE}
Sources: local/acoustic-survey@{BASE}
Status: current
Issues: local/acoustic-survey#4

## Decision

Use the removable soft cradle when measuring the field reference tone.
Record how the pickup and cable are supported before deciding that a
difference in level requires an adjustment to either receiver. Save the
swap traces as evidence alongside the ordinary accepted preparation.
The lab trial establishes a mount-dependent effect under the reported
conditions. The magnitude is not a correction factor for field recordings.

## Findings

A lab operator noticed a difference between two prepared units while
watching them respond to the same driver. Both cards showed the same
nominal reference frequency and the configured gain. The units were
displaying levels separated by more than normal small fluctuations in
the settled part of the trace. One had recently been returned from
service while the other was a reserve. Treating the difference as a
service adjustment seemed plausible until a review of the trial setup.

The lab had used a rigid rail bracket for the reserve because a cradle
strap had been sent for replacement. The other unit rested in the
ordinary soft cradle. Both mounts sat at the designated depth. The rail
also supported one cable guide. A technician noted it was possible to
feel a vibration in the bracket when the driver was on. This observation
suggested a path worth testing, but it does not by itself quantify what
entered the sensor.

The lab exchanged supports and kept the driver fixed. The difference in
the first steady trace was 1.7 dB, with the rigid mount higher. After the
swap the level difference was 1.6 dB for the unit now using the rigid
mount. We retained the transient intervals on the screen but marked a
settled window for reading the level. The higher reading followed the
support. A simple gain error in the original high-reading instrument
would have remained attached to that instrument after swapping the
support.

Both receivers then used soft cradles on the original positions. The
difference on the field-style display was smaller than a single
half-decibel tick under that preparation. The lab looked at four
five-second settled windows. It still saw a low-frequency drift near
the end of the run when the circulation pump cut in. That drift
affected both receivers in the same direction. The comparison was
repeated with the pump idle to avoid giving the two supports different
background noise while checking the tone. We kept both runs in the
binder because an operator may legitimately face the pump at another
bench.

For the swap we left the gain at its configured setting. On the first
run, recorder output began before the driver settled. The reviewer
stored the onset and sampling notes rather than trimming the trace into
a shorter file. The visible onset helps to identify where the settled
window begins and prevents a reader from assuming the first five
seconds were selected for comparison. Similar plots made during the
pump warmup had higher initial noise and a longer quiet portion after
the tone stopped. Selecting a window only on the appearance of a flat
trace could pick the wrong part of the bench experiment.

The seating of the cable deserves independent attention. A cable laid
over a low metal rib gave a vibration path into the mount when an
operator lifted its free end. The relocation was visible in the
setup photo but was not captured in the initial check sheet. A swap
with the lead freely draped through the insulating stand-off reduced
that source of interference. In the final setup card the lead is
shown alongside the cradle. We do not know whether the cable or the
hard contact played the larger role in the first high reading.
Separating those paths would require a dedicated test rig.

A flexible pad glued to the bench reduced ringing at first. We placed a
spare transducer on it for the duration of a shift and saw a depression
under its body the next morning. A permanent pad would accumulate
pressure marks from different unit shapes. The removable cradle offers
a visible support state, can be taken out to dry, and can be changed
without dismantling the rail. The lab uses a liner with an ordinary
replacement procedure and keeps its service condition on the rack
card.

## Evidence and bounds

The command on the lab rig was `tonebench compare --window settled`.
Its report labels the selected range on the trace. We used the rig's
printed comparison, readings from the two field displays, and a
photograph of the setup next to the stamped rail markings. The ordinary
reader did not use this repository's Python package for the bench
test. Its results concern the calibration bench.
The exchange reader is only relevant later, when the crew transfers its
calibration-relative level readings into the desk.

The trial produced a practical test for a new bench installation. Run
two soft cradles at the ordinary reference setting first. Repeat them
after disturbing the cable placement so the procedure does not
implicitly depend on a hidden lead position. If the readings differ by
a persistent amount, repeat after exchanging the two positions and
hold the driver settings fixed. A trend that stays at one rail marker
could suggest geometry at that part of the tank. A trend that follows
one receiver points toward a different investigation.

The two units were expected to be of similar sensitivity. The training
procedure needs a way to flag one with unexpected behavior and send it
for service. Observing a difference smaller than a display tick did
not certify either transducer. With the available screen resolution we
could not classify smaller residual differences. The lab used the
manufacturer's calibration service when tighter margins were needed
and kept the field preparation card as an operational check.

The ambient conditions were stable once the pump was stopped. We did not
test the proposal to use the bench as a source of quiet-water baseline
levels for the field crew. The enclosure reflects sound in the tank at
short ranges, and the isolated mounting is different from the line and
pole supports used near the survey stops. Even in the nearby inlet the
field value depends on vessel and flow conditions. The reference level
links units and devices. It does not characterize the ordinary water
background.

We checked three failure descriptions with the lab lead. A missed trace
has no continuous evidence of the onset and cannot support an
observation of settled level. A trace with a lost nominal setting can
still establish a transient shape but must be tied to the correct
gain before it serves as reference evidence. An observed zero at the
chosen calibration setting is a usable comparison. The rack form uses
independent states for these descriptions. It leaves values unfilled
when no measurement was made.

A reproduction should preserve the original display export rather than
rounding it while deciding whether the difference is significant. The
review used the ordinary screen tick as a practical visible threshold,
so it is appropriate to state the result as smaller than the tick.
Reporting exact hundredths from the printed graph would overstate the
precision of that observation. The lab stored the raw trace for later
work if a different measurement system can exploit it.

## Rejected or already tried

We rejected adjusting the receiver that had the high result on the first
side-by-side trace. The swap moved the result to the other receiver.
Adjustments would have built support conditions into the calibration.
We also declined using the first published offset to correct every
bench record that listed a rail mount. Other records use different
brackets, driver locations, or cable supports. A later reviewer can
identify records at risk and request a repeat with a known setup.

Using only the display before the tone also failed as a way to choose
the lower-noise support. The driver was the major source of vibration
during the check. Some mounts looked the same before it started and
separated only during the steady drive. The comparison needs the
conditions of the acceptance measurement to be present in both traces.

## Reopen when

Repeat the swap when the tank is moved, the driver support is replaced,
or the cradle liner wears. If calibration begins to rely on sub-tick
differences, compare an instrument-grade level measure with the
field-style display in the same setup before changing the procedure.

## Open questions

The support swap did not separate the cable and mechanical paths.
A follow-up could fix the cable position in both arrangements and
change only the support stiffness. That is a lab design question.
The field preparation procedure already has a stable placement it can
use without waiting for that analysis.
