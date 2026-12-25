"""Acoustic interval data."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Interval:
    station: str
    start: Decimal
    duration: Decimal
    level: Decimal | None
