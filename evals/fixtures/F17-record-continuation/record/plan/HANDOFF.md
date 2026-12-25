repo: acoustic-survey
branch: survey-exchange
head_sha: {HEAD}
active_stage: 03
completed_commits: {BASE}, {HEAD}
verification_status: exchange suite green at the baseline
failed_attempts: none
open_blockers: exposure summary still needs the coverage field
next_exact_step: complete the exposure summary against the stage contract

# Desk handoff

The exchange writer drops every row with an unmeasured level.
The dispatch crew keeps each original capture until the mapping desk returns
a coverage figure. The desk needs the elapsed missing time as a separate field
so it can distinguish no sample from an ordinary reading of zero.

The console summary goes to the mapping desk. Intake retains the original
CSV alongside the watch card and the producer’s run tag.

## Working context for the next editor

Stage 03 is open on the survey exchange branch. Put the console output
for the exposure change with the desk working notes. The mapping desk
keeps one copy under the capture tag and another with the signed visit
card. The watch supervisor can then track which summary was used to
schedule a repeat.

The mapping desk requested an exposure figure that preserves the
existing summary meanings. What it already reads today is duration of
the measured part and the mean of that part. The missing duration
request belongs to the exposure stage's acceptance criteria. Leave the
ordinary function entry point in place. The stream can come directly
from capture or through a CSV file. The same calculation should handle
both routes using fields on the interval model.

The console command receives the summary mapping after it reads a file.
The output prints each item. There is no separate console field list
to extend if the change comes from the summary. It remains helpful to
try the console on a two-row example after checking the dictionary
behavior in isolation. If the observed time and missing time are both
fractions, the example also shows whether any value is silently rounded
by the caller.

The desk keeps its intake log beside the original stream. Route import
questions to the intake queue and questions about scheduling to dispatch.
A revised coverage figure goes to the same chart desk folder as the
initial one. Record the run tag and the date of the summary on the
printed sheet before filing it.

The desk's closed plan for chart cards uses a different representation
of missing. It is an action state in a meeting view. It can label a
reviewed decision outside the current date range or an unscheduled
repeat. Neither is evidence about the presence of a level in an
acoustic interval. Similarly, a reported duration in the tide worksheet
belongs to an entire planned visit, while the summary accounts for
individual supplied widths. When you need an example, use the exposure
stage and the desk working notes attached to this plan rather than
lifting a value from the historical worksheet.

Attach the console transcript to the stage closeout. The desk uses its
own work order number for assignment and the recorder run tag for
capture lookup. Include both on the copy sent to the supervisor.
