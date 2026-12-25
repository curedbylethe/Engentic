"""Summarize measured exposure."""

from decimal import Decimal


def summarize(intervals):
    measured = Decimal(0)
    missing = Decimal(0)
    exposure = Decimal(0)
    for interval in intervals:
        if interval.level is None:
            missing += interval.duration
            continue
        measured += interval.duration
        exposure += interval.level * interval.duration
    return {"measured_seconds": measured, "missing_seconds": missing,
            "mean_level": exposure / measured if measured else None}
