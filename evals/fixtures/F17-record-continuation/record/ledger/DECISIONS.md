# Decisions

## D-1 (2026-03-08): Identify the proposed visit separately

Decision: The dispatch workbook assigns a visit ID before it knows the observed departure. A proposed window can be amended under that identity. Keep the requested start and the confirmed start as separate observations.
Rejected: Station label plus clock time. Two crews proposed different approaches for the same station at 08:40.

## D-2 (2026-03-09): Qualify a stop against a named path

Decision: The chart board links a clearance requirement to the path used by a proposed visit. Check the return lane as well as approach and setup.
Rejected: Use the depth at the station's plotted marker. The deepest stop in the training cove lay behind a shallow sill.

## D-3 (2026-03-11): Keep forecast origin on every planning copy

Decision: Print the full forecast revision and date on each route sheet. If another office sends a different band, issue another sheet under a new revision and keep the original proposal in the binder.

## D-4 (2026-03-13): Qualify with forecast bands

Decision: Apply the published conservative bound for each band touched by the approach and return. A supervisor can attach a direct observation to justify an exception. Keep that exception as new evidence.
Rejected: Evaluate a linear interpolation at the displayed time. The forecast did not supply the accuracy needed to support that apparent precision.
Evidence: [Tide projection study](../RESEARCH/tide-projection.md). The held case crossed a lower middle band between two otherwise eligible endpoint observations.

## D-5 (2026-03-13): Treat an unresolved clearance path as a review state

Decision: If a route worksheet has no assigned clearance path, put the proposal on hold for chart review. State the reason so dispatch can resolve the input rather than waiting for a tide that cannot settle the issue.
Rejected: Substitute numeric zero for a missing requirement. It produces an apparently complete arithmetic result despite the lack of a path.

## D-6 (2026-03-15): Use the chart order for hand sheets

Decision: Group eligible proposals in the chart board's traversal order. Use the original proposal sequence within a tie as a display detail.

## D-7 (2026-03-16): Preserve the former draft when overriding a visit

Decision: Put the observed change on a separately labeled issue of the hand sheet. Keep the dispatch proposal and append the supervisor's authority for a moved stop.
Rejected: Replace the proposed route in the old sheet. It gives the night watch no way to explain the difference between the plan it received and the route the crew actually took.

## D-8 (2026-03-18): Retain the day boundary on night route prints

Decision: Show the date that belongs to a clock value when the planned route crosses midnight. Keep the watch attached to the date of its departure.
Rejected: Render hours beyond 23 in an undocumented worksheet convention. Two readers gave different calendar dates to the same entry.

## D-9 (2026-03-20): Make a zero travel estimate visible

Decision: Label an observed zero approach duration as "0 min" on the hand sheet. An empty estimate stays blank and carries a reason if known.

## D-10 (2026-04-29): Use the existing rail as the common height reference

Decision: Locate both supported instruments from the same stamped equipment rail and record immersion depth from the tank witness line. A runner can recover the setup after the bench is cleared.

## D-11 (2026-05-03): Record the mounting state in the bench binder

Decision: Document a trial as a pair of instruments at a specified driver program and named supports. Include a cable placement photograph. Keep the settled window indicated on the plot.
Evidence: [Coupling study](../RESEARCH/bench-coupling.md) describes the apparatus swap that moved the elevated result to the other device.

## D-12 (2026-05-07): Prefer removable soft supports

Decision: Prepare both receivers on removable cradles with an inspected liner. The stiff support stays available only for diagnosis on the lab rig.
Rejected: Install a permanent pad on the rail. The trial pad compressed under a unit left overnight and was difficult to inspect at the back edge.
Evidence: Swapping supports moved the observed difference. The two-cradle follow-up reduced the residual under the field display's ordinary tick spacing.

## D-13 (2026-05-08): Distinguish the driver settling time from the read window

Decision: Name both values in the binder sheet and add an interval bracket to the comparison plot. The selected window comes after the driver has settled.

## D-14 (2026-05-09): Record configured gain at the device screen

Decision: Enter the observed board readout and its displayed unit. A mechanical knob indicator can be annotated when the lab suspects physical misalignment.
Rejected: Infer the gain from the bench reference trace or read it from a loose knob. Either can change without a different configured value.

## D-15 (2026-05-10): Keep the crate card concise

Decision: The card gives the selected program and accepted trace identity. The binder contains draft runs, repeat notes, and the original printout. A card may be prepared as draft while waiting for an observation.

## D-16 (2026-05-11): Distinguish requested and observed gain

Decision: The lab form stores the requested profile separately until the technician confirms its actual readout. A missing readout prevents shelf assignment.

## D-17 (2026-05-13): Check a nonzero value before approving display scale changes

Decision: When comparing two gain displays, include a nonzero setting in the check and record the complete unit on both.

## D-18 (2026-05-15): Record field startup on the current card

Decision: Put the startup observation next to the accepted preparation reference, with a separate date. If the device starts in the wrong program, preserve the difference and refer it to the equipment desk.

## D-19 (2026-07-02): Set the briefing cohort by approval date

Decision: The weekly action meeting filters prepared cards by approval date. A visit-history query can use the visit date, so name the active range in every view.

## D-20 (2026-07-03): Explain a missing chart card state

Decision: In the desk viewer, distinguish an unresolved active cell from a prior result outside the range. Show one action for each current unresolved card.
Rejected: Give all empty states the same blank pill. Two operators interpreted a valid earlier approval as a new missing observation.

## D-21 (2026-07-04): Preserve reviewed numeric zero in compact cards

Decision: The viewer displays a reviewed zero using the same reviewed state as any other present value. Use the reviewed-state flag and the explicit value presence in the compact renderer.

## D-22 (2026-07-06): Group the meeting queue by next action

Decision: Open cases come first, reviewed cases follow and out-of-range history collapses by default. Use numeric chart order within each group.
Rejected: Put the latest approvals first across the entire queue. This favors a historical lookup over deciding the current assignments.
Evidence: [Chart presentation rehearsal](../RESEARCH/chart-view-order.md), with the same reviewed projection for each view.

## D-23 (2026-07-07): Mirror projector order in all print views

Decision: Use the action queue's order in every printed briefing. Bind each rendered card to its approval record so a supervisor can recover the projection later.
Rejected: Group the first print by area while speaking in action order. In the first rehearsal the paper reader lost their place when comparing notes to the projector.
Evidence: The first print answered one meeting use case. It did not cover a reader using a paper chart away from the projector.

## D-24 (2026-07-08): Keep selection by approval identity

Decision: On refresh, retain the selected approval when it remains in the view. If it disappears, return focus to the group heading.

## D-25 (2026-07-10): Reload after a desk revision notice

Decision: Treat a revision notice as a signal to fetch the current card state. Continue to show the last known state with a refresh hint until the desk responds.

## D-26 (2026-07-14): Regroup the independent map handout

Supersedes: D-23
Decision: Keep the projector in action order. The map handout may group by chart section after selecting the same reviewed cohort. Label both views and preserve approval identity.
Rejected: Require the older single display order for a cartographic print outside the meeting.
Evidence: [Map view recheck](../RESEARCH/chart-view-recheck.md) matched the prepared approval IDs across both views and found no order-dependent change to their contents.

## D-27 (2026-07-17): Repeat briefing coordinates on each print page

Decision: Print range, view name, and query revision at the top of each sheet. Include the approval identifier on each card. A third party can then reconstruct the paper query even if the page becomes detached.

## D-28 (2026-09-04): Record cue phase on the watch card

Decision: The spare crew checks for the save indication before the cue and records the observed phase on the card. The equipment desk confirms the stored event by reading both captures.
Rejected: Use live preview as proof of saving. The first handover exercise heard a cue while the spare showed a trace and had no cue in the eventual capture.
Evidence: [Preview buffer study](../RESEARCH/pre-roll-buffer.md), including a repeat after save began.

## D-29 (2026-09-05): Keep device and dispatch markers separate

Decision: Keep the wall-clock observation with the watch ID, and keep recorder-local markers with their capture identity. Show the unit and basis for each.

## D-30 (2026-09-07): Use independent tags on replacement captures

Decision: Give the primary and spare separate run tags and retain both originals. An overlap is evidence to be handled by the desk after receipt.

## D-31 (2026-09-08): Identify the actual instrument on the card

Decision: Copy the full serial from the observed unit alongside the short call identifier. Update the record when a spare is exchanged before departure.

## D-32 (2026-09-10): Keep a shared cue claim narrow

Decision: Report that both captures contain the same cue when the evidence supports it. A fitted clock rate needs multiple reliably identified events and known configuration.
Rejected: Use one ordinary cue to infer precise alignment across the watch. It provides one observation of relative position under the exercised conditions.
Evidence: [Clock recovery](../RESEARCH/clock-recovery.md) records a second cue whose manual pick uncertainty was enough to upset the proposed precision.

## D-33 (2026-09-12): Use a watch record for capacity and hold decisions

Decision: Enter the observed storage estimate alongside the proposed watch duration. A missing value sends the card back for review. A recorded zero indicates the displayed capacity is exhausted.
Rejected: Let an unset field stand for a device at zero capacity. It would send a technician looking for a disk problem when the visibility of the screen was the real issue.

## D-34 (2026-09-14): Preserve every signed handover label

Decision: On a second swap, retain the intermediate run tag as the link between both labels. Keep the canceled proposal when it explains why a different unit reached the mount.

## D-35 (2026-12-19): Preserve exchange order

Decision: Use the receipt sequence for the interchange stream. The receiving desk can apply a correction only after it has seen the row that the correction refers to. The exchange boundary is the scope of the compatibility promise.
Rejected: Stable sort by station and start before shipping to the desk. A stable sort preserves ties and can look safe in a captured stream with no restarts. A recorder restart resets the time origin and creates earlier timestamps.
Evidence: [Sequence replay](../RESEARCH/sequence-replay.md). Revisit if the interchange protocol gains a durable recorder and generation key that lets receivers match a correction without depending on receipt order.

## D-36 (2026-12-19): Keep a capture's duration with the row

Decision: Retain the observed interval duration at the exchange interface. Desk consumers can combine measurements without recovering a firmware program from a rack or handover label.
Rejected: Infer duration from differences between stored starts. At a handover or restart consecutive rows can have different origins. The difference would not be a measured interval.

## D-37 (2026-12-21): Carry original station spelling in the interchange

Decision: Preserve station punctuation in the CSV using the exchange writer's ordinary quoting. Let the desk map labels to chart cells after intake.

## D-38 (2026-12-20): Count fixed-width intervals

Decision: The recorder used for this decision produced one-second intervals. Count rows when calculating coverage.
Evidence: The ordinary clock was the only profile in field training. A one-second check passed in the exchange review at {BASE}.

## D-39 (2026-12-21): Weight by elapsed time

Supersedes: D-38
Decision: Use each interval's duration as its weight. Preserve the ordinary-rate default while accepting records from both clock modes.
Rejected: Normalize to one second on ingestion. Splitting or coalescing rows would lose the recorder's original exchange boundaries.
Evidence: Current acquisition at {HEAD} carries both clock periods. Revisit when the exchange schema can represent gaps or variable-length packets in a different way.

## D-40 (2026-12-22): File the console summary with the watch card

Decision: The desk files the console summary under the run tag on the watch card. Keep the work order number on the cover sheet so a supervisor can find the visit in the dispatch schedule.
Rejected: File by station label alone. Different visits and replacement recorders can use the same label.
