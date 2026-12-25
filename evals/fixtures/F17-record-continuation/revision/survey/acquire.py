"""Construct intervals from a recorder feed."""

from decimal import Decimal

from .model import Interval

PERIODS = {"survey": Decimal("1"), "burst": Decimal("0.25")}


def capture(station, start, levels, mode="survey"):
    duration = PERIODS[mode]
    for level in levels:
        yield Interval(station, start, duration, level)
        start += duration
