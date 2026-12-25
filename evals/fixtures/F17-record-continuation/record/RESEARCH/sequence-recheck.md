Question: Which stages of desk processing depend on the exchange sequence?
Target: local/acoustic-survey@{HEAD}
Sources: local/acoustic-survey@{BASE}, local/acoustic-survey@{HEAD}
Status: current
Issues: local/acoustic-survey#12

## Decision

Keep receipt order in the exchange stream. Allow the mapping index to sort after
its intake resolves recovery rows. Revise the earlier all-streams rule.

## Findings

The receipt-order requirement ends at the exchange boundary.
The second bench run kept the intake phase intact. It compared two projections
of the rows that remained after matching replacements. The desk grouped first
by station and then by chart cell in one projection. It reversed those keys in
the other. Station coverage and final row membership matched.
See the projection totals in the [restart bench](../evidence/sequence-bench.md).

This recheck revises the breadth of the first recommendation. It preserves the
first replay's finding about resets. It does not exercise a receiver that
consumes a sorted raw stream. The desk index runs the sort after matching.

## Rejected or already tried

Changing the sort to station and then timestamp at stream write time would move
the sort across the matching step. Leave that step with the desk.

## Reopen when

The desk replaces its matching phase or adds a new consumer of raw exchange.

## Open questions

Measure the time cost of regrouping after correction when a season of captures
is indexed at once.

## Replay setup and review notes

The second rehearsal held the receipt sequence fixed until the recovery
join was complete. The trial copy of the mapping index then made two
projections of the same accepted row identities. The primary projection
grouped by the issuing station. The alternate grouped by chart area
first, with station identity available as a column. This order change
is possible only because the matched rows have already been assigned
to their intended positions in the desk model.

We compared the approved membership and time totals in each chart cell.
The four worksheet cells include short intervals and ordinary intervals.
The retained row counts agreed, and comparing only counts would not have
been enough. Two different sets could have had the same count. The desk
reader marked the accepted identities before grouping and checked that
they were all represented once after the projection. Summing the
durations independently ensured that the unequal widths were not
accidentally replaced by a count of rows.

The program arranging the publication view uses these projections to
help a person navigate a chart. The view can have a preferred traversal
order that has no relationship to how the receiver stores its
intermediate work. The July display recheck considered a similar
presentation question under a different exercise. It did not send any
changed sequence back across intake. A report that cites both
experiments should specify which part of the processing was compared.

The experiment reused the compact desk input after the routine join.
It did not measure relative speed or memory between the two key
orders. The station totals shown in the worksheet can be used to
verify that case. Choosing the most efficient order for a complete
season would require measuring an approved copy of that larger list.
A publication query update should continue to preserve row identity
even if its performance motivates a different index layout.
