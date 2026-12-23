from __future__ import annotations

from datetime import datetime, timedelta
from typing import cast

import pytest

from app.modules.api_keys.repository import ApiKeyTrendBucket
from app.modules.key_dashboard.repository import KeyDashboardRepository
from app.modules.key_dashboard.service import KeyDashboardService
from app.modules.request_logs.repository import RequestLogsRepository

pytestmark = pytest.mark.unit


class _SparseRepository:
    async def hourly_usage(self, key_id: str, since: datetime, until: datetime) -> dict[datetime, ApiKeyTrendBucket]:
        assert (key_id, until) == ("key", datetime(2026, 9, 10, 12))
        return {since: ApiKeyTrendBucket(bucket_epoch=0, total_tokens=7, total_cost_usd=0.5, request_count=3)}


@pytest.mark.asyncio
async def test_usage_trend_fills_a_fixed_week(monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime(2026, 9, 10, 12)
    monkeypatch.setattr("app.modules.key_dashboard.service.utcnow", lambda: now)
    service = KeyDashboardService(cast(RequestLogsRepository, None), cast(KeyDashboardRepository, _SparseRepository()))

    hours = (await service.get_usage_trend("key")).hours

    assert [hour.start for hour in hours] == [now - timedelta(hours=back) for back in range(167, -1, -1)]
    assert (hours[0].request_count, hours[0].total_tokens, hours[0].total_cost_usd) == (3, 7, 0.5)
    assert all(hour.request_count == hour.total_tokens == hour.total_cost_usd == 0 for hour in hours[1:])
