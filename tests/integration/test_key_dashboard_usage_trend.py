from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import delete

from app.db.models import RequestLog
from app.db.session import SessionLocal
from app.modules.accounts.usage_time_rollup import run_hourly_fold_pass

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

NOW = datetime(2026, 9, 10, 12, 30)
EMPTY = {"requestCount": 0, "totalTokens": 0, "totalCostUsd": 0}


async def _create_key(client, name: str) -> dict:
    response = await client.post("/api/api-keys/", json={"name": name})
    assert response.status_code == 200
    return response.json()


async def _seed(key: dict, *requested_at: datetime, kind: str = "normal") -> None:
    async with SessionLocal() as session:
        session.add_all(
            RequestLog(
                api_key_id=key["id"],
                request_id=f"{key['id']}-{at}-{kind}",
                requested_at=at,
                model="gpt-5.1",
                status="success",
                request_kind=kind,
                input_tokens=100,
                output_tokens=None,
                reasoning_tokens=25,
                cost_usd=0.123,
            )
            for at in requested_at
        )
        await session.commit()


async def _trend(client, key: dict, query: str = ""):
    return await client.get(f"/api/key-dashboard/usage-trend{query}", headers={"Authorization": f"Bearer {key['key']}"})


def _used(hours: list[dict]) -> dict[str, tuple[int, int, float]]:
    return {
        hour["start"]: (hour["requestCount"], hour["totalTokens"], hour["totalCostUsd"])
        for hour in hours
        if hour["requestCount"]
    }


@pytest.mark.parametrize("now", [NOW, datetime(2026, 9, 10, 12)], ids=["mid-hour", "exact-hour"])
async def test_trend_is_a_dense_week_of_utc_hours(async_client, db_setup, monkeypatch, now):
    monkeypatch.setattr("app.modules.key_dashboard.service.utcnow", lambda: now)
    key = await _create_key(async_client, "Alice")
    first = datetime(2026, 9, 3, 13)
    before_now = now - timedelta(microseconds=1)
    await _seed(key, first, first + timedelta(minutes=59), before_now)
    await _seed(key, first - timedelta(microseconds=1), now + timedelta(hours=1))
    await _seed(key, now - timedelta(hours=2), kind="warmup")
    await _seed(key, now - timedelta(hours=2), kind="limit_warmup")

    hours = (await _trend(async_client, key)).json()["hours"]

    assert [hour["start"] for hour in hours] == [
        (first + timedelta(hours=offset)).isoformat() + "Z" for offset in range(168)
    ]
    assert hours[-1]["start"] == "2026-09-10T12:00:00Z"
    assert _used(hours) == {
        "2026-09-03T13:00:00Z": (2, 250, 0.246),
        before_now.replace(minute=0, second=0, microsecond=0).isoformat() + "Z": (1, 125, 0.123),
    }
    assert {key: value for key, value in hours[1].items() if key != "start"} == EMPTY


async def test_trend_survives_folding_and_log_retention(async_client, db_setup, monkeypatch):
    monkeypatch.setattr("app.modules.key_dashboard.service.utcnow", lambda: NOW)
    key = await _create_key(async_client, "Alice")
    await _seed(key, NOW - timedelta(days=3), NOW - timedelta(days=3, minutes=5), NOW - timedelta(minutes=1))
    before = (await _trend(async_client, key)).json()
    assert sorted(count for count, _, _ in _used(before["hours"]).values()) == [1, 2]

    assert await run_hourly_fold_pass(now=NOW) > 0
    assert (await _trend(async_client, key)).json() == before

    async with SessionLocal() as session:
        await session.execute(delete(RequestLog).where(RequestLog.requested_at < NOW - timedelta(days=1)))
        await session.commit()
    assert (await _trend(async_client, key)).json() == before


async def test_trend_belongs_to_the_presented_key_only(async_client, db_setup, monkeypatch):
    monkeypatch.setattr("app.modules.key_dashboard.service.utcnow", lambda: NOW)
    key, other = await _create_key(async_client, "Alice"), await _create_key(async_client, "Bob")
    await _seed(key, NOW - timedelta(hours=1))
    await _seed(other, NOW - timedelta(hours=2), NOW - timedelta(hours=3))

    response = await _trend(async_client, key, f"?key_id={other['id']}&api_key_id={other['id']}")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert "Authorization" in response.headers["vary"]
    assert set(response.json()) == {"hours"}
    assert all(set(hour) == {"start", *EMPTY} for hour in response.json()["hours"])
    assert list(_used(response.json()["hours"])) == ["2026-09-10T11:00:00Z"]
    for secret in (key["id"], key["key"], other["id"]):
        assert secret not in response.text


@pytest.mark.parametrize("credential", ["missing", "invalid", "inactive", "expired"])
async def test_trend_requires_a_usable_key(async_client, db_setup, credential):
    headers = {} if credential == "missing" else {"Authorization": "Bearer invalid"}
    if credential in ("inactive", "expired"):
        key = await _create_key(async_client, "Denied")
        payload = {"isActive": False} if credential == "inactive" else {"expiresAt": "2020-01-01T00:00:00Z"}
        assert (await async_client.patch(f"/api/api-keys/{key['id']}", json=payload)).status_code == 200
        headers = {"Authorization": f"Bearer {key['key']}"}
    response = await async_client.get("/api/key-dashboard/usage-trend", headers=headers)
    assert response.status_code == 401
    assert "hours" not in response.text
