from __future__ import annotations

import asyncio
import json
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.core.auth.dashboard_access import guest_principal
from app.core.auth.dependencies import validate_dashboard_session
from app.core.config.settings_cache import get_settings_cache
from app.core.utils.time import utcnow
from app.db.models import AuditLog, DashboardSettings, RequestLog
from app.db.session import SessionLocal
from tests.integration.test_settings_audit_changed_fields import _wait_for_settings_changed_audit_log

pytestmark = pytest.mark.integration

USERAGENT = "Android Studio/0.172.0 (Mac OS 13.7.8; x86_64) unknown (Android Studio; 2026.2)"
TAG = {"match": "android studio", "label": "Android Studio", "color": "sky"}
CODE = "custom:sky:Android Studio"


async def _save(client, tags, **extra):
    return await client.put("/api/settings", json={"clientAppTags": tags, **extra})


async def _stored_tags() -> list[dict[str, str]]:
    async with SessionLocal() as session:
        row = await session.get(DashboardSettings, 1)
        assert row is not None
        return json.loads(row.client_app_tags_json)


async def test_saved_tag_applies_to_existing_logs_everywhere(async_client, db_setup):
    key = (await async_client.post("/api/api-keys/", json={"name": "tagged"})).json()
    async with SessionLocal() as session:
        session.add(
            RequestLog(
                api_key_id=key["id"],
                request_id="tagged-1",
                requested_at=utcnow() - timedelta(minutes=1),
                model="gpt-5.1",
                status="success",
                useragent=USERAGENT,
                input_tokens=1,
                output_tokens=1,
            )
        )
        await session.commit()

    async def codes() -> list[object]:
        logs = await async_client.get("/api/request-logs?limit=1")
        owner = await async_client.get(
            "/api/key-dashboard/request-logs?limit=1", headers={"Authorization": f"Bearer {key['key']}"}
        )
        admin_view = await async_client.get(f"/api/api-keys/{key['id']}/dashboard/request-logs?limit=1")
        overview = await async_client.get("/api/dashboard/overview?weeklyPace=false&apiKeyWindow=1h")
        assert USERAGENT not in owner.text
        return [
            *(response.json()["requests"][0]["clientApp"] for response in (logs, owner, admin_view)),
            overview.json()["apiKeyUsage"]["rows"][0]["clientApps"],
        ]

    assert await codes() == ["other", "other", "other", ["other"]]
    assert (await _save(async_client, [TAG])).status_code == 200
    assert await codes() == [CODE, CODE, CODE, [CODE]]
    assert (await _save(async_client, [])).status_code == 200
    assert await codes() == ["other", "other", "other", ["other"]]


async def test_tags_survive_unrelated_saves_and_clear_only_explicitly(async_client, db_setup):
    initial = (await async_client.get("/api/settings")).json()
    assert initial["clientAppTags"] == []

    saved = await _save(async_client, [{**TAG, "match": USERAGENT}], expectedVersion=initial["version"])
    assert saved.status_code == 200, saved.text
    assert saved.json()["clientAppTags"] == [TAG]
    assert await _stored_tags() == [TAG]
    audit = await _wait_for_settings_changed_audit_log()
    assert audit.details is not None
    assert json.loads(audit.details)["changed_fields"] == ["client_app_tags"]

    stale = await _save(async_client, [], expectedVersion=initial["version"])
    assert stale.status_code == 409
    for unrelated in ({"prohibitFastMode": True}, {"clientAppTags": None}):
        kept = await async_client.put("/api/settings", json=unrelated)
        assert kept.status_code == 200, kept.text
        assert kept.json()["clientAppTags"] == [TAG]

    cleared = await _save(async_client, [])
    assert cleared.json()["clientAppTags"] == []
    assert await _stored_tags() == []


@pytest.mark.parametrize(
    "invalid",
    [
        [TAG, {**TAG, "match": "Android Studio/2", "label": "Again"}],
        [{**TAG, "match": ""}],
        [{**TAG, "label": " "}],
        [{**TAG, "color": "#0ea5e9"}],
        {},
        "[]",
    ],
)
async def test_invalid_tags_change_nothing(async_client, db_setup, invalid):
    assert (await _save(async_client, [TAG])).status_code == 200
    response = await _save(async_client, invalid, prohibitFastMode=True)
    assert response.status_code == 422, response.text
    current = (await async_client.get("/api/settings")).json()
    assert current["clientAppTags"] == [TAG]
    assert current["prohibitFastMode"] is False


async def test_guest_neither_sees_nor_changes_tags(app_instance, async_client, db_setup):
    assert (await _save(async_client, [TAG])).status_code == 200
    app_instance.dependency_overrides[validate_dashboard_session] = guest_principal
    try:
        response = await async_client.get("/api/settings")
    finally:
        app_instance.dependency_overrides.pop(validate_dashboard_session, None)
    assert response.status_code == 200
    assert response.json()["clientAppTags"] is None
    assert "android studio" not in response.text

    # The real session check, with guest access on and no login.
    setup = await async_client.post("/api/dashboard-auth/password/setup", json={"password": "password123"})
    assert setup.status_code == 200
    async with SessionLocal() as session:
        await session.execute(update(DashboardSettings).values(guest_access_enabled=True))
        await session.commit()
    await get_settings_cache().invalidate()
    async_client.cookies.clear()
    assert (await async_client.get("/api/settings")).json()["clientAppTags"] is None
    assert (await _save(async_client, [])).status_code == 403
    assert await _stored_tags() == [TAG]


async def test_corrupt_stored_tags_break_neither_logs_nor_settings(async_client, db_setup):
    await async_client.get("/api/settings")
    async with SessionLocal() as session:
        session.add(RequestLog(request_id="r", model="m", status="success", useragent="codex-tui/1.0"))
        await session.execute(update(DashboardSettings).values(client_app_tags_json="{broken"))
        await session.commit()
    await get_settings_cache().invalidate()

    logs = await async_client.get("/api/request-logs?limit=1")
    assert logs.json()["requests"][0]["clientApp"] == "codex_tui"
    assert (await async_client.get("/api/settings")).json()["clientAppTags"] == []

    # Another card's save must not replace what this version cannot read.
    assert (await async_client.put("/api/settings", json={"prohibitFastMode": True})).status_code == 200
    async with SessionLocal() as session:
        row = await session.get(DashboardSettings, 1)
        assert row is not None and row.client_app_tags_json == "{broken"

    assert (await _save(async_client, [])).status_code == 200
    assert await _stored_tags() == []
    async with asyncio.timeout(5):
        while True:
            async with SessionLocal() as session:
                details = (await session.execute(select(AuditLog.details).order_by(AuditLog.id))).scalars().all()
            if any("client_app_tags" in (detail or "") for detail in details):
                break
            await asyncio.sleep(0.02)
    assert (await _save(async_client, [TAG])).json()["clientAppTags"] == [TAG]
