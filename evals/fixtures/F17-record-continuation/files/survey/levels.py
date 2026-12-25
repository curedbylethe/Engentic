"""Lossless conversions at the exchange boundary."""

from decimal import Decimal


def optional_level(text: str) -> Decimal | None:
    return Decimal(text) if text else None


def level_text(level: Decimal | None) -> str:
    return "" if level is None else format(level, "f")
