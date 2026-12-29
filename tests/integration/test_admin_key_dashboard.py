from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import update

from app.core.auth.api_key_cache import get_api_key_cache
from app.core.config.settings_cache import get_settings_cache
from app.core.utils.time import utcnow
from app.db.models import ApiKey, ApiKeyLimit, DashboardSettings, LimitType, LimitWindow, RequestLog
from app.db.session import SessionLocal

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

ROUTES = ("overview", "request-logs", "group", "usage-trend")
NOW = datetime(2026, 9, 10, 12, 30)

PROFILE_FIELDS = {
    "name",
    "keyPrefix",
    "isActive",
    "createdAt",
    "expiresAt",
    "lastUsedAt",
    "allowedModels",
    "allowedImageModels",
    "enforcedModel",
    "allowedReasoningEfforts",
    "enforcedReasoningEffort",
    "enforcedServiceTier",
    "trafficClass",
    "transportPolicyOverride",
}
USAGE_FIELDS = {
    "request_count",
    "total_tokens",
    "cached_input_tokens",
    "total_cost_usd",
    "limits",
    "upstream_limits",
    "account_pool_usage",
}
LOG_FIELDS = {
    "requestedAt",
    "requestId",
    "requestKind",
    "clientApp",
    "model",
    "transport",
    "upstreamTransport",
    "serviceTier",
    "requestedServiceTier",
    "actualServiceTier",
    "reasoningEffort",
    "status",
    "errorCode",
    "tokens",
    "inputTokens",
    "outputTokens",
    "outputTokensRaw",
    "reasoningTokens",
    "cachedInputTokens",
    "costUsd",
    "costBreakdown",
    "latencyMs",
    "latencyFirstTokenMs",
    "latencyQueueMs",
}
MEMBER_FIELDS = {
    "name",
    "keyPrefix",
    "isCurrentKey",
    "requestCount",
    "totalTokens",
    "cachedInputTokens",
    "totalCostUsd",
    "dailyUsage",
}


def _url(key_id: str, route: str) -> str:
    return f"/api/api-keys/{key_id}/dashboard/{route}"


def _bearer(key: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {key['key']}"}


async def _create_key(client, name: str, **payload) -> dict:
    response = await client.post("/api/api-keys/", json={"name": name, **payload})
    assert response.status_code == 200
    return response.json()


async def _seed_log(key_id: str, request_id: str, requested_at: datetime) -> None:
    async with SessionLocal() as session:
        session.add(
            RequestLog(
                api_key_id=key_id,
                request_id=request_id,
                archive_request_id=f"private-archive-{request_id}",
                conversation_id=f"private-conversation-{request_id}",
                requested_at=requested_at,
                model="gpt-5.1",
                plan_type="private-plan",
                source="private-source",
                model_source_id="private-model-source",
                useragent="private-agent",
                useragent_group="private-agent-group",
                client_ip="192.0.2.77",
                status="error",
                error_code="rate_limit_exceeded",
                error_message="private-message",
                failure_detail="private-detail",
                input_tokens=100,
                output_tokens=25,
                cached_input_tokens=20,
                cost_usd=0.123,
            )
        )
        await session.commit()


async def _update_key(key_id: str, **values) -> None:
    async with SessionLocal() as session:
        await session.execute(update(ApiKey).where(ApiKey.id == key_id).values(**values))
        await session.commit()
    get_api_key_cache().clear()


async def _set_guest_access(enabled: bool) -> None:
    async with SessionLocal() as session:
        settings = await session.get(DashboardSettings, 1)
        assert settings is not None
        settings.guest_access_enabled = enabled
        settings.guest_password_hash = None
        await session.commit()
    await get_settings_cache().invalidate()


async def test_admin_sees_what_the_active_key_holder_sees(async_client, db_setup, monkeypatch):
    monkeypatch.setattr("app.modules.key_dashboard.service.utcnow", lambda: NOW)
    limits = [{"limitType": "total_tokens", "limitWindow": "weekly", "maxValue": 5000}]
    key = await _create_key(async_client, "Alice", usageGroup="Team A", limits=limits)
    peer = await _create_key(async_client, "Bob", usageGroup="Team A")
    await _seed_log(key["id"], "req-alice", NOW - timedelta(hours=1))
    await _seed_log(peer["id"], "req-bob", NOW - timedelta(hours=1))

    profile = await async_client.get("/api/key-dashboard/profile", headers=_bearer(key))
    usage = await async_client.get("/v1/usage", headers=_bearer(key))
    logs = await async_client.get("/api/key-dashboard/request-logs?limit=5", headers=_bearer(key))
    group = await async_client.get("/api/key-dashboard/group", headers=_bearer(key))
    trend = await async_client.get("/api/key-dashboard/usage-trend", headers=_bearer(key))

    overview = await async_client.get(_url(key["id"], "overview"))
    admin_logs = await async_client.get(_url(key["id"], "request-logs") + "?limit=5")
    admin_group = await async_client.get(_url(key["id"], "group"))
    admin_trend = await async_client.get(_url(key["id"], "usage-trend"))

    for response in (overview, admin_logs, admin_group, admin_trend):
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-store"
    assert overview.json() == {"profile": profile.json(), "usage": usage.json()}
    assert overview.json()["usage"]["limits"][0]["source"] == "api_key_limit"
    assert admin_logs.json() == logs.json()
    assert admin_group.json() == group.json()
    assert admin_trend.json() == trend.json()
    assert sum(hour["requestCount"] for hour in admin_trend.json()["hours"]) == 1

    assert set(overview.json()["profile"]) == PROFILE_FIELDS
    assert set(overview.json()["usage"]) == USAGE_FIELDS
    assert [row["requestId"] for row in admin_logs.json()["requests"]] == ["req-alice"]
    assert set(admin_logs.json()["requests"][0]) == LOG_FIELDS
    assert [member["name"] for member in admin_group.json()["members"]] == ["Alice", "Bob"]
    assert all(set(member) == MEMBER_FIELDS for member in admin_group.json()["members"])
    async with SessionLocal() as session:
        row = await session.get(ApiKey, key["id"])
        assert row is not None
        key_hash = row.key_hash
    for response in (overview, admin_logs, admin_group, admin_trend):
        for secret in (key["key"], key["id"], peer["key"], peer["id"], key_hash, "private-", "192.0.2.77"):
            assert secret not in response.text


@pytest.mark.parametrize(
    "state",
    [{"is_active": False}, {"expires_at": datetime(2026, 1, 1)}],
    ids=["disabled", "expired"],
)
async def test_admin_can_view_keys_the_bearer_routes_reject(async_client, db_setup, state):
    key = await _create_key(async_client, "Retired")
    await _seed_log(key["id"], "req-retired", utcnow() - timedelta(hours=1))
    await _update_key(key["id"], **state)

    assert (await async_client.get("/api/key-dashboard/profile", headers=_bearer(key))).status_code == 401
    overview = await async_client.get(_url(key["id"], "overview"))
    logs = await async_client.get(_url(key["id"], "request-logs"))
    group = await async_client.get(_url(key["id"], "group"))
    trend = await async_client.get(_url(key["id"], "usage-trend"))

    assert overview.status_code == 200
    assert overview.json()["profile"]["name"] == "Retired"
    assert overview.json()["profile"]["isActive"] is state.get("is_active", True)
    assert overview.json()["usage"]["request_count"] == 1
    assert overview.json()["usage"]["total_tokens"] == 125
    assert [row["requestId"] for row in logs.json()["requests"]] == ["req-retired"]
    assert group.status_code == 200
    assert group.json()["groupName"] is None
    assert sum(hour["totalTokens"] for hour in trend.json()["hours"]) == 125


@pytest.mark.parametrize("route", ROUTES)
async def test_missing_and_deleted_keys_are_not_found(async_client, db_setup, route):
    key = await _create_key(async_client, "Deleted")
    await _seed_log(key["id"], "req-history", utcnow() - timedelta(hours=1))
    assert (await async_client.delete(f"/api/api-keys/{key['id']}")).status_code == 204

    for key_id in (key["id"], "unknown-key"):
        response = await async_client.get(_url(key_id, route))
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
        assert "req-history" not in response.text


@pytest.mark.parametrize("route", ROUTES)
async def test_only_administrators_are_admitted(async_client, db_setup, route):
    key = await _create_key(async_client, "Private")
    setup = await async_client.post("/api/dashboard-auth/password/setup", json={"password": "password123"})
    assert setup.status_code == 200
    assert (await async_client.get(_url(key["id"], route))).status_code == 200

    async_client.cookies.clear()
    await _set_guest_access(False)
    for key_id in (key["id"], "unknown-key"):
        for headers in ({}, _bearer(key)):
            assert (await async_client.get(_url(key_id, route), headers=headers)).status_code == 401

    await _set_guest_access(True)
    for key_id in (key["id"], "unknown-key"):
        for headers in ({}, _bearer(key)):
            response = await async_client.get(_url(key_id, route), headers=headers)
            assert response.status_code == 403
            assert response.json()["error"]["code"] == "admin_access_required"


async def test_admin_view_reports_an_elapsed_limit_without_resetting_it(async_client, db_setup):
    key = await _create_key(async_client, "Limited")
    now = utcnow()
    overdue, future = now - timedelta(hours=1), now + timedelta(days=2)
    async with SessionLocal() as session:
        for reset_at, window in ((overdue, LimitWindow.DAILY), (future, LimitWindow.WEEKLY)):
            session.add(
                ApiKeyLimit(
                    api_key_id=key["id"],
                    limit_type=LimitType.TOTAL_TOKENS,
                    limit_window=window,
                    max_value=1000,
                    current_value=420,
                    reset_at=reset_at,
                )
            )
        await session.commit()

    async def stored() -> dict[LimitWindow, tuple[int, datetime]]:
        async with SessionLocal() as session:
            row = await session.get(ApiKey, key["id"])
            assert row is not None and row.last_used_at is None
            await session.refresh(row, ["limits"])
            return {limit.limit_window: (limit.current_value, limit.reset_at) for limit in row.limits}

    # Cache the credential first: authenticating an uncached key resets elapsed limits by itself.
    assert (await async_client.get("/api/key-dashboard/profile", headers=_bearer(key))).status_code == 200
    async with SessionLocal() as session:
        await session.execute(
            update(ApiKeyLimit)
            .where(ApiKeyLimit.api_key_id == key["id"], ApiKeyLimit.limit_window == LimitWindow.DAILY)
            .values(current_value=420, reset_at=overdue)
        )
        await session.commit()
    before = await stored()
    assert before == {LimitWindow.DAILY: (420, overdue), LimitWindow.WEEKLY: (420, future)}

    response = await async_client.get(_url(key["id"], "overview"))
    shown = {limit["limit_window"]: limit for limit in response.json()["usage"]["limits"]}
    assert (shown["daily"]["current_value"], shown["daily"]["remaining_value"]) == (0, 1000)
    assert (shown["weekly"]["current_value"], shown["weekly"]["remaining_value"]) == (420, 580)
    assert await stored() == before

    owner = await async_client.get("/v1/usage", headers=_bearer(key))
    assert owner.json() == response.json()["usage"]
    after = await stored()
    assert after[LimitWindow.DAILY][0] == 0
    assert after[LimitWindow.DAILY][1] > now
    assert after[LimitWindow.WEEKLY] == before[LimitWindow.WEEKLY]
