"""Construct intervals from a recorder feed."""

from decimal import Decimal

from .model import Interval


def capture(station, start, levels):
    duration = Decimal("1")
    for level in levels:
        yield Interval(station, start, duration, level)
        start += duration
