repo: acoustic-survey
branch: desk-display
head_sha: {BASE}
active_stage: closed
completed_commits: {BASE}
verification_status: desk replay and print checked
failed_attempts: carry selection as a list index
open_blockers: none for the standard briefing
next_exact_step: use the reviewed query revision for the first meeting

# Chart briefing handover

Keep the printed view and the projector on the same query revision. We
had a briefing where the projector moved to the new revision while the
printed guide still represented the prior range. The range was correct
on both, but the newer projection had withdrawn a card after a reviewer
found a duplicate approval. The supervisor could still read the old
accepted card on paper. Use the revision in the header to identify the
difference. Reprint the affected page if the approval changed during
the meeting and mark the superseded paper with its replacement. The
screen cache can restore focus only if the approval is present in the
new query.

The ordinary briefing starts with open work and then shows reviewed cells.
A recent approval might have an older observed field date. The active
window uses the approval date. The action queue will remain stable where
several cells have the same chart label. Keep the report's chart number
and approval identifier together so a supervisor can find a card after
refreshing a range.

A printed card can show a zero value with its standard tick units. An empty
card is not the same status, even if the details screen was collapsed when
the presenter took a capture. Review the rendered result and the status
line before advising a repeat visit. An out-of-range card cannot be treated
as a missing observation for the selected range. It can still carry a
helpful prior approval for the chart historian.

The update notification from the desk contains a revision and a key.
Placement of a value on that notification is not part of the contract.
The viewer reloads from the projection and uses the returned state. In
a slow network, it can mark the card as refreshing and continue to show
the old evidence until the desk responds. If a meeting needs to continue
without connectivity, switch to an explicitly dated printed snapshot.

The archived display trial covered two widths and a portrait printout.
A separate accessibility review is open for how a screen reader announces
focus when the current record vanishes. The issue concerns the heading
announcement and does not change the stored work result. Whoever revisits
the behavior should test a card moving out of the query range and a card
being deleted from the approved list.

A change to the query can arrive while somebody still has an older
print open on the chart table. File the print under its original
revision and add the new decision alongside it. If the meeting about
that old report is replayed later, a fresh dashboard query may not
contain the same cards. Use the approved snapshot cited by the paper
instead of treating the dashboard as a reconstruction of past meetings.
