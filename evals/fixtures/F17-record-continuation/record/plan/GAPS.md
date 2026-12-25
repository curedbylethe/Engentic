# Gaps

- The mapping desk needs coverage alongside measured time. Stage 03 exposes the
  missing duration so low coverage can be seen from summary output alone.
- Stage 02 adds the burst program to the recorder. The desk stores the selected
  program on the watch card and reads the interval width from each CSV row.
- Review initial validation separately from the summary patch. A bad elapsed
  interval invalidates anything computed from it. Its start, duration and end
  must be finite before handing the row to a consumer.

## Questions the desk raised when preparing the issue

On the last worksheet one observed interval had a value below the
reference tone and another had a value equal to it. The desk can use
either as a measured value. An absent level is a different state. A
calculation that excludes all low or false-looking values would
invalidate both the duration and mean. The tests should include the
ordinary zero and the absent level in the same input so the distinction
is visible without consulting the hardware.

The summary's duration components need the actual elapsed values. A
caller can concatenate intervals from separate programs. Counting
positions or choosing an assumed period from a route card then treats
different widths alike. Consult the acquisition code and use the field
on each row. This also covers a trial whose stream came through the
CSV reader rather than directly from a generator.

In the older benchmark a presentation display showed a blank labeled
"no result". Several different states could cause it, including filtering
by the meeting range. Our issue concerns a level value absent on an
interval that is already in scope. It requires a duration sum, not a way
to fill missing chart cells. Keep that distinction in the explanation
to the mapping desk.

The dispatch desk files the incoming stream under the run tag from the
watch card. A coverage note issued with the summary should use that same
tag so it can be matched to the capture. A shift may include a recorder
replacement, in which case the operator keeps the old tag and the new tag
on the handover card. The desk retains both captures and assigns any
repeat visit in the route worksheet.

Input validation is tracked in the recorder modes review. The exposure
change deals with intervals delivered to the summary. Desk staff should
route unreadable exchange files to intake, where they can record the
producer and preserve a copy of the original stream.

The issue does not ask the console to decide whether there was enough
coverage. Any threshold depends on the work order and on whether the
time outside the received stream is relevant. The published components
give the downstream desk the numbers it needs to apply a later policy.
Keeping the current arithmetic review at the stream boundary makes it
clear which of those inputs it has actually tested.

The chart desk files any repeat request with the work order and keeps
the original run tag on the request.
Dispatch logs corrections under the same work order.
