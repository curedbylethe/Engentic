---
issue: local/acoustic-survey#12
repo: none
branch: survey-exchange
pr: none
head: {BASE}
base: {BASE}
date: 2026-12-20
blocking: 0
---

# Exchange bench review

Evidence: ordinary-mode acquisition smoke at {BASE}.
The probe took four ordinary-mode samples from a single recorder. It saw starts
0, 1, 2 and 3. It checked the default acquisition path and reported a count equal
to elapsed time for the measured part of the stream.

The exchange round-trip used two rows and checked preservation of a missing
reading near the end. A second receiver on the mapping desk used the resulting
stream after the standard intake procedure.

## Addressed

The export preserved the station field with an embedded comma in the recheck.

## What was opened during review

The reviewer ran the ordinary generator example and compared its printed
starts with the elapsed increments shown on the watch card. This trial
used one instrument, one program, and a simple iteration over the
recorded levels. The reviewer ran it in a fresh checkout so the export
examples could be repeated after a change to the module. The watch
identity and the time basis were fixed by the single generator input.

An exchange case put an observation with a negative calibration-relative
level ahead of a row with an unmeasured level. The project tests checked
that both rows came back after a writer and reader round trip. The
first row's station name contained punctuation, which exercised the
CSV quoting supplied by the library. Keeping a blank level in a row
is a property of the exchange format. It is separate from the question
about how a summary later weights that interval.

The proposed exchange sorting test was held for the desk receiver
replay. A simple baseline round trip can verify the writer's visible
order for the rows the project gives it. It cannot establish how the
separate receiving desk will associate recovery rows after a restart.
A chronological argument that depends on a receiver must cite the
receiver observation. That is why the replay report and its successor
remain separate from the local project check.

## Bench paperwork

The ordinary generator example supplied the levels in sequence. The
bench notes pair the printed starts with the elapsed increments on the
watch card. The watch card stays with the original capture under the run
tag. The exchange printout was filed with the same tag for the intake
desk. The two-row example records the quoted station label and the blank
level alongside the values recovered by the reader.

The visit length appears on the field card next to the work order. The
desk files the bench output under the recorder run tag and uses the
work order to locate the visit in the dispatch schedule.

This review left the desk projection off the signoff line. The paper
test demonstrated that the quote and blank cases survived interchange
through this repository's reader. The mapping desk confirmed it could
open the prepared exchange stream for its own intake. That is enough
for the tested path. No approval concerning later projection ordering
is contained in the worksheet attached to this initial review.
