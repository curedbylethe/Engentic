Question: What counts as evidence of the gain applied during a preparation?
Target: local/acoustic-survey@{BASE}
Sources: local/acoustic-survey@{BASE}
Status: current
Issues: local/acoustic-survey#4

## Decision

Keep the observed device readout, its unit, and the selected program on
the trial record. The packing card refers to the accepted preparation.
It does not replace the record of an earlier candidate, and it cannot
establish a field configuration by itself. A field startup can copy the
accepted setup after a fresh observation, or record the different value
with the reason.

## Findings

Two preparation cards in the incoming tray displayed a gain of zero.
The first belonged to a unit that was already set to unity gain in the
training program. The second belonged to a unit being checked after a
repair. The checkout operator had not viewed its gain at all. The lab
form imported both from a spreadsheet, and the spreadsheet's display
turned an empty number cell into a visible zero. The same text therefore
covered a good observation and a missing observation. Nothing about
the measurement scale could resolve the ambiguity after printing.

We traced both cards back to the bench log. The prepared unit had a
technician's initials, a drive program, and a trace identity. Its readout
matched the observed value at the bench. The repair card had only its
shelf assignment and a rack profile selected in the form. It had no
associated trace. Entering the profile made a draft card available
before the instrument arrived, which was useful to the supply desk,
but the shorthand display made the draft look approved.

After the lab distinguished the states, a draft could show the profile
gain as a requested configuration without implying a readout. The test
form records the observed value in its own field and shows a missing
observation explicitly. The approval button requires an observed
gain and an accepted trace ID. The print utility follows the approval
state and keeps a prominent draft indicator on working cards. This
procedure is on the equipment desk tools. It has no effect on how the
survey reader interprets CSV columns.

The second trial compared the knob's pointer and the numeric screen
after a repair. Two knobs returned from service had been seated at
slightly different angles. A pointer could reach a mark that looked like
moderate attenuation even when the screen reported unity. The
apparatus was configured by the numeric control board. The field knob
was useful for rough operation but gave misleading evidence about the
exact setting when the two indicators disagreed. Put its position in
the observations only if it explains a known repair or drift. Use the
digital readout as evidence of configured gain.

A nonzero comparison caught a separate formatting problem. A lab draft
had shortened the gain unit to a single letter. The field screen used
the same initial for a different display setting. Both displays still
agreed at zero, hiding the mismatch during the first validation. At an
ordinary nonzero setting the value differed visibly between the two
scales. The equipment lead requested that the full unit or the exact
screen spelling be printed alongside the readout. The binder can hold a
normalized representation too. The crew needs a comparison it can
read from the plate without another conversion sheet.

One analyst suggested retaining a list of the selectable profiles on
the crate card so a crew member could reconstruct the last choice.
The manual already lists the options. The card resolves the narrower
question of which one was observed at preparation. Listing all options
would take most of the weatherproof sleeve and expose the same
ambiguity again. The binder keeps the profile documentation and the
current card points to the exact accepted trace.

The technician confirmed an accepted trace before a card was sent to
packing. A lab member collected a second startup record after a change
of battery. On a field call the replacement board started with a
default profile different from the prepared configuration. The observer
caught the difference by looking at the screen next to the card, and
recorded what happened. They did not overwrite the old acceptance
with the field observation. Both observations are now useful for
determining whether a future service change resets the profile.

A reviewer can ask for specific evidence without repeating every part of
the preparation. The first example wanted to know whether the observed
gain was missing or was really zero. The retaining trace and signed
screen value settled it. The next wanted to know whether the gain
carried into the field. The preparation record covered only the bench setup.
The startup observation did. Naming which claim a record supports is
particularly important when the packing card is attached to a later
survey report for convenience.

## Evidence and repeat procedure

The lab ran `rack-cards preview training-shelf` after populating its
sample queue with a prepared unit, a repaired unit, and a draft slot.
On the original form all three cards had ordinary numeric gain labels.
In the amended print one card showed present zero, one awaited a readout,
and one displayed the last accepted nonzero setting next to an
acknowledged change of board. The label of the repaired unit also
reflected its remaining hold status. That evidence verified the form's
state handling. It did not certify the firmware that would later run
on the device.

A new technician was given two cards and asked to fetch the accepted
trace. The initial label used a short reference shared by two workbooks
from different bench dates. She picked the correct slot but the wrong
file. The revised card used an accepted-run label tied to the
technician record and included the date. She recovered both target
traces on the repeat. A small reader study with one technician says
little about average retrieval time. It did expose why a run suffix
was not enough evidence for the preparation.

The nonzero comparison used the smallest ordinary positive control
setting at the training device. We recorded the exact format as shown
on each screen. No decision was made to normalize units in the
exchange writer. It serializes calibration-relative readings, while
the equipment desk owns conversions between gain displays. Keep
the raw text with the normalized bench value in case the old and new
display scales are compared during service.

A final round simulated a battery replacement. The former record was
closed before a fresh field observation was entered. The watcher then
restarted the spare and compared the current screen to the approved
gain on the card. They noted one case where the default program after
restart changed what the display labeled. This experiment used the
training firmware and a single service example. It supports repeating
a startup check after a replacement; it does not show that every battery
replacement changes the configuration.

## Rejected or already tried

We rejected inferring gain from the bench reference trace alone. The
same observed level could arise from different gains with a changed
driver or mount. The mounting research showed a case where moving the
support changed the level without changing gain. Record the observed
gain control and use the tone to test the combined behavior under the
accepted setup.

The lab considered labeling all empty settings "0 (unverified)". This
would keep every cell numeric for the spreadsheet, but it placed
fabricated values into the list used for approvals. Leaving observation
empty until it is known avoids a later reader copying zero without its
qualifier. The draft form can report a planned profile separately.

We also declined replacing the crate card with a QR-only label.
The crew needs to compare a field startup in bad weather without
waiting for a network request. A durable label can carry the accepted
values at a glance and include a handwritten field check. Digital lookup
can still locate the full trace when the crew reaches the desk.

## Reopen when

Review the format if the field display changes to a program that hides
its unit or reports abbreviated values. First compare a nonzero reading
on the new and old screens, then check whether the approval card can
continue to give an unambiguous comparison.

## Open questions

A small part of the equipment fleet is normally operated without the
front panel after it has been sealed in its container. The lab may need
a way to fetch the current readout through those units' maintenance
connection. The crate card should continue to distinguish a measurement
made at the desk from a later observation made with a maintenance tool.
