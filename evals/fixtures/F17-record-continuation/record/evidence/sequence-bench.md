# Restart bench worksheets

The bench feed has six autonomous recorder lanes. A reset on each lane follows
five ordinary intervals. Intake numbers are printed here so the desk can
compare both stream orderings without running the receiver. The replaced rows
are the fifth rows of the corresponding lanes.

| Lane | Ordinary receipt numbers and starts | Recovery receipt and start |
| --- | --- | --- |
| East lip | 1–5 at 11, 12, 13, 14, 15 | 31 at 0 |
| Ferry turn | 6–10 at 19, 20, 21, 22, 23 | 32 at 2 |
| Upper float | 11–15 at 40, 41, 42, 43, 44 | 33 at 0.25 |
| Bend spur | 16–20 at 7, 8, 9, 10, 11 | 34 at 1 |
| Narrows | 21–25 at 53, 54, 55, 56, 57 | 35 at 0 |
| Lower steps | 26–30 at 28, 29, 30, 31, 32 | 36 at 0.50 |

Receipt order puts recovery receipts 31–36 after the ordinary stream. Sorting
by lane and start places each recovery receipt at the front of its lane.
Stable sorting makes no difference because the starts do not tie.

## Recheck projections

The Quarry sample joins replacement rows before projection. Both projections
contain the same station cells. A row contributes elapsed time once.

| Cell | Retained rows | Station first (seconds) | Chart cell first (seconds) |
| --- | ---: | ---: | ---: |
| Jetty 4 | 12 | 9.50 | 9.50 |
| Midline 2 | 9 | 3.75 | 3.75 |
| Shoal 6 | 21 | 18.00 | 18.00 |
| Slip 1 | 5 | 1.25 | 1.25 |

The sample includes both clocks. Projection timing and season-long memory use
were outside this recheck. Corrections no longer travel as unmatched rows in
either projection.

The desk's display substitutes the label `<empty>` for a blank level when
printing a worksheet. Compare the underlying level field before using the
display to count missing samples. The receiver ingests the exchange stream
before the worksheet applies any labels.

## Worksheet checks

In the first trial, the fifth row of each ordinary block was the
candidate replaced by a later occurrence in its lane. The table shows
local numbers so a reviewer can test reordering without relying on the
names of rows in a separate file. For the upper float, the normal
starts run from 40 to 44. Its recovery starts at 0.25 after a restart,
and a sort by the local time would put it ahead of all five entries.
The receipt sequence puts it at 33, which is later than receipt 15.
A stable sort has the same result because none of the relevant upper
float starts tie.

The narrows and lower steps represent two adjacent map regions whose
readers sometimes regroup completed cases. The join in the restart
exercise takes place before either region is made into a chart card.
The older lab workbook used map region as an index, which could be
helpful for finding a worksheet but cannot recreate the receiver's
waiting state before the relevant ordinary row arrived.

To check the projection example, compare the retained membership
first and add the measured durations under each group after the desk
has accepted them. A raw reorder in the first experiment and a display
reorder in the second do not exercise the same input states. The table
contains useful expected durations for the completed projections, not
a rule that two files with the same total necessarily describe the
same observations.
