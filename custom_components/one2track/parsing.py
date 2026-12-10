"""Helpers to read the loosely typed values the One2Track portal returns."""

from datetime import datetime
from typing import Any

from homeassistant.util import dt as dt_util


def to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def to_int(value: Any) -> int | None:
    number = to_float(value)
    return int(number) if number is not None else None


def to_datetime(value: Any) -> datetime | None:
    """Parse a portal timestamp; timestamps without an offset are taken as UTC."""
    if not isinstance(value, str) or not value:
        return None
    parsed = dt_util.parse_datetime(value)
    if parsed is None:
        return None
    return dt_util.as_utc(parsed)
