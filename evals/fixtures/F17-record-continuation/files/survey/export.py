"""Write survey exchange rows."""

import csv

from .levels import level_text


def write_intervals(intervals, stream):
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(("station", "start", "duration", "level"))
    for interval in intervals:
        writer.writerow((interval.station, interval.start, interval.duration,
                         level_text(interval.level)))
