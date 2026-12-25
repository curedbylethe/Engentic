# Stage 02: Gain label handover

requires: stage 01; required by: none.

## Scope

Replace the abbreviated crate label with a lab card that identifies the
reference tone, gain readout and accepted trial. Keep the hardware check
visible after the instrument has been removed from the bench cable.
Operators should be able to compare a field startup with the accepted
lab configuration.

## Acceptance criteria covered

The card has an instrument serial, accepted run, firmware mode, nominal
reference, observed gain, gain display unit, and a field for observed
startup in the field. Blank means unobserved on paper. A valid zero has a
decimal display value and the chosen unit. An instrument with an
unobserved gain stays on the shelf until someone checks it.

## Dependencies

The bench placement stage supplies a trace identified by the lab binder.
The calibration lead approves its use. The supply desk records which
crate was returned to the crew. Recorder modes appear on the label for
comparison. This plan does not set the sampling periods of those modes.

## Gaps resolved here

Separate a nominal value selected on the equipment from an observed level
measured in a trial. A repeat retains its original bench trace reference.
The printed card shows which attempt was accepted and leaves room for a
follow-up observation.

## Context

During the spring intake, cards printed from the rack utility started with
a row for each of the instruments named in an equipment profile. A profile
could be selected before the instruments arrived. The empty gain field
then looked like a valid zero after the spreadsheet applied its display
defaults. We spread the profiles across a clean workbench and laid the
actual units on the matching cards. A saved filter exposed two cards
without any technician measurement even though all gain cells looked
filled. We changed blank import handling in the lab form. Re-run the
exercise with a genuinely observed zero to ensure the screen still
accepts unity gain.

Use the transducer serial for identification. A service repair can
return a unit in the same crate with a replaced electronics board.
The incoming serial still points to the pickup. The board identifier
records the change as a note and shows up in the firmware line. A fitted
board may use a different display range for the same nominal gain.
Record both the screen text and a normalized number on the binder page.
The printed card uses the text visible to the field technician,
because their first check uses the screen.

The lab chose a prominent accepted-run identifier above the gain fields.
A technician can look it up before trusting a crate card that was left
in the wrong slot. A candidate number can still be written on a draft
card while a reviewer waits for an independent placement check. Keep the
word "draft" visible until the previous stage has cleared the attempt.
We considered printing the entire run history on the card. The smallest
weatherproof sleeve fits a single side. The binder provides the remainder
of the trail without hiding the candidate versus accepted distinction.

A field startup observation takes place before lowering the sensor. Any
change in gain or program needs an explanation. The operator logs the
change, takes a short check at the dock and tells the dispatch desk which
part of the shift it affects. The regular record should retain the
observation separately from the configuration used on the bench. A late
change gives the lab evidence for the next preparation. It should not be
silently rewritten onto the original bench result.

An old reference on a card cannot establish the date of the current
gain. The equipment is checked against the trace on its last accepted
card, then against its startup state. When a technician signs a card,
the binder keeps the date. If the crate sat over winter, use the lab
schedule to decide whether to recertify it. The field list does not
replace the calibration program.

## Verification

Print one accepted cradle trial, one draft with missing gain, and one
actual zero gain. Have a technician who did not take the measurements
retrieve the proper trace for each card. Verify that only the accepted
card can be assigned to the outgoing shelf.

## What the agent must not do

Keep the printed card's blank-field rules inside the lab workflow. A
bench gain field and an absent field reading mean different things.

## Definition of done

The accepted trial and field startup can be compared from the crate card
without losing the original configuration or the bench evidence.

## Open questions carried

None.
