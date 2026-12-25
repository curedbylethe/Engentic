Question: Can we sort station rows before writing the desk exchange stream?
Target: local/acoustic-survey@{BASE}
Sources: local/acoustic-survey@{BASE}
Status: superseded by sequence-recheck
Issues: local/acoustic-survey#12

## Decision

Keep receipt order in all downstream streams until the desk confirms that its
mapping index can join a correction without depending on arrival order.

## Findings

Observed on the [restart bench](../evidence/sequence-bench.md). Two recorder
sweeps reach the desk through one stream. Six recovery rows carry their local
clock positions after a power cycle. A replay uses receipt numbers to compare
arrival sequence with station/start sort order. On the Bellmouth replay, sorting 36 rows moved six recovery samples ahead of the rows they replaced.
The receiving desk's intake processes a correction against the most recent row
for its station. Moving a recovery sample before that row changes which pair
the receiver sees together.

The restart was induced in a bench run with known clock resets. The result
bounds the use of timestamp sorting for reconstruction from this exchange.
It gives no estimate of reset frequency during a shift.

## Rejected or already tried

We tried stable sorting so that equal timestamps retained their order. The
recovery samples in this capture had smaller starts than their predecessors.
A stable sort still moved them.

## Reopen when

The mapping desk can operate on an explicit association between original and
replacement rows.

## Open questions

Can the mapping index regroup rows after correction resolution?

## Replay method and evidentiary limits

The receiving desk's batch exercise used a small set chosen to make the
pairing rule visible. Each recorder lane had five ordinary emissions.
A later recovery emission described the replacement for the fifth entry
in that lane, after its local clock returned to a smaller position.
Receipt numbers identify input positions for the trial. They are kept in
the worksheet so a reader can compare orders without assuming they serve
as physical timestamps.

First we separated the lanes to make the sorted result easy to
inspect. Then we replayed them as one receipt stream through the desk's
routine intake. The desk matches a recovery occurrence with the
currently held row for its lane. In the baseline ordering of the trial,
the relevant earlier row is already held when a recovery occurrence is
seen. In the alternative input the later occurrence arrives first for
each affected lane once the sort has been applied. Waiting to see a
later ordinary row would require the receiver to change its matching
behavior. That change was outside the first exercise.

The [worksheet](../evidence/sequence-bench.md) gives the numeric starts
and receipt numbers. The six ordinary blocks begin in different parts
of the recorder's local time range. The recovery starts are all before
the starts of their corresponding blocks. Consequently no two tied
starts need to be exchanged for this failure to occur. A stable sort
protects the ordering of rows with tied keys and still causes the
movement illustrated here.

The first recommendation was broader than the measured trial. The
desk index had not yet been checked after intake, so the first review
carried the sequence precaution into downstream work as a conservative
default. Treat that extension as a provisional choice made under
missing evidence. The test established a failure at raw matching,
not a failure in reshuffling an independently identified projection.
