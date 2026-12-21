from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def resolve_timezone(timezone_name: str | None) -> ZoneInfo | timezone:
    """The named zone when the tz database resolves it, else UTC."""
    if not timezone_name:
        return timezone.utc
    try:
        return ZoneInfo(timezone_name)
    # A deeply segmented name ("a/a/.../a") overflows the importlib lookup with RecursionError.
    except (ValueError, ZoneInfoNotFoundError, RecursionError):
        return timezone.utc


def local_midnight_to_utc_naive(value: date, timezone_info: ZoneInfo | timezone) -> datetime:
    return to_utc_naive(datetime.combine(value, datetime.min.time(), tzinfo=timezone_info))


def naive_utc_to_epoch(dt: datetime) -> int:
    """Convert a naive-UTC datetime to Unix epoch seconds."""
    return int(dt.replace(tzinfo=timezone.utc).timestamp())


def from_epoch_seconds(value: int | float | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromtimestamp(value, tz=timezone.utc)
