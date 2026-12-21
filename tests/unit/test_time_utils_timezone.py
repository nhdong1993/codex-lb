from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.modules.dashboard.service import api_key_usage_since


@pytest.mark.parametrize(
    ("now", "tz", "expected"),
    [
        # Viewer is already on 2026-06-02 while UTC is still on 2026-06-01.
        (datetime(2026, 6, 1, 23, 59, 59), "Asia/Ho_Chi_Minh", datetime(2026, 6, 1, 17, 0, 0)),
        (datetime(2026, 6, 1, 10, 0, 0), "Asia/Kathmandu", datetime(2026, 5, 31, 18, 15, 0)),
        # DST days: 23h and 25h calendar days in New York.
        (datetime(2026, 3, 9, 3, 45, 0), "America/New_York", datetime(2026, 3, 8, 5, 0, 0)),
        (datetime(2026, 11, 2, 4, 45, 0), "America/New_York", datetime(2026, 11, 1, 4, 0, 0)),
        # Exactly local midnight: the window is empty.
        (datetime(2026, 6, 1, 17, 0, 0), "Asia/Ho_Chi_Minh", datetime(2026, 6, 1, 17, 0, 0)),
    ],
)
def test_today_starts_at_local_midnight(now: datetime, tz: str, expected: datetime) -> None:
    assert api_key_usage_since("today", now, tz) == expected


# A deeply segmented name makes ZoneInfo raise RecursionError rather than ValueError.
@pytest.mark.parametrize("tz", [None, "", "Not/AZone", "../etc/passwd", "garbage value", "/".join(["a"] * 351)])
def test_today_falls_back_to_utc_midnight(tz: str | None) -> None:
    assert api_key_usage_since("today", datetime(2026, 6, 1, 23, 59, 59), tz) == datetime(2026, 6, 1)


@pytest.mark.parametrize(("window", "minutes"), [("30m", 30), ("1h", 60), ("4h", 240), ("8h", 480)])
def test_rolling_windows_ignore_timezone(window, minutes) -> None:
    now = datetime(2026, 6, 1, 23, 59, 59)
    expected = now - timedelta(minutes=minutes)
    assert api_key_usage_since(window, now, None) == expected
    assert api_key_usage_since(window, now, "Asia/Ho_Chi_Minh") == expected
