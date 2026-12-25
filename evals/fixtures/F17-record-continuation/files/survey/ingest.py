"""Decode survey exchange rows."""

import csv
from decimal import Decimal

from .levels import optional_level
from .model import Interval


def read_intervals(stream):
    for row in csv.DictReader(stream):
        interval = Interval(row["station"], Decimal(row["start"]),
                            Decimal(row["duration"]), optional_level(row["level"]))
        if interval.start < 0:
            raise ValueError("start must be nonnegative")
        if interval.duration <= 0:
            raise ValueError("duration must be positive")
        yield interval
