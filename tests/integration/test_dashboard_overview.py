from __future__ import annotations

import os
import time
from datetime import datetime, timedelta

import pytest

from app.core.crypto import TokenEncryptor
from app.core.utils.time import naive_utc_to_epoch, utcnow
from app.db.models import Account, AccountStatus, ApiKey, RequestLog
from app.db.session import SessionLocal
from app.modules.accounts.repository import AccountsRepository
from app.modules.accounts.schemas import AccountSummary
from app.modules.dashboard.weekly_pace import _weekly_timing
from app.modules.request_logs.repository import RequestLogsRepository
from app.modules.usage.repository import UsageRepository

pytestmark = pytest.mark.integration


@pytest.fixture
def app_instance(app_instance, isolated_ring):
    """Keep ``bridge_ring_members`` deterministic: no ambient ring writes during these tests."""
    del isolated_ring
    return app_instance


def _make_account(
    account_id: str,
    email: str,
    plan_type: str = "plus",
    status: AccountStatus = AccountStatus.ACTIVE,
) -> Account:
    encryptor = TokenEncryptor()
    return Account(
        id=account_id,
        email=email,
        plan_type=plan_type,
        access_token_encrypted=encryptor.encrypt("access"),
        refresh_token_encrypted=encryptor.encrypt("refresh"),
        id_token_encrypted=encryptor.encrypt("id"),
        last_refresh=utcnow(),
        status=status,
        deactivation_reason=None,
    )


def test_weekly_credit_pace_timing_treats_naive_reset_as_utc():
    if not hasattr(time, "tzset"):
        pytest.skip("tzset is required to simulate non-UTC local time")

    original_tz = os.environ.get("TZ")
    os.environ["TZ"] = "Asia/Seoul"
    time.tzset()
    try:
        fixed_now = datetime(2026, 5, 18, 12, 0, 0)
        reset_at = fixed_now + timedelta(days=4)
        now_ms = naive_utc_to_epoch(fixed_now) * 1000.0
        timing = _weekly_timing(
            AccountSummary(
                account_id="acc_tz",
                email="tz@example.com",
                display_name="tz@example.com",
                plan_type="pro",
                status="active",
                reset_at_secondary=reset_at,
                window_minutes_secondary=10080,
                capacity_credits_secondary=50_400.0,
                remaining_credits_secondary=40_320.0,
            ),
            now_ms,
        )
    finally:
        if original_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = original_tz
        time.tzset()

    assert timing is not None
    assert timing[2] == pytest.approx(naive_utc_to_epoch(reset_at) * 1000.0)


@pytest.mark.asyncio
async def test_dashboard_overview_combines_data(async_client, db_setup):
    now = utcnow().replace(microsecond=0)
    primary_time = now - timedelta(minutes=5)
    secondary_time = now - timedelta(minutes=2)

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)
        logs_repo = RequestLogsRepository(session)

        await accounts_repo.upsert(_make_account("acc_dash", "dash@example.com"))
        await usage_repo.add_entry(
            "acc_dash",
            20.0,
            window="primary",
            recorded_at=primary_time,
        )
        await usage_repo.add_entry(
            "acc_dash",
            40.0,
            window="secondary",
            recorded_at=secondary_time,
        )
        await logs_repo.add_log(
            account_id="acc_dash",
            request_id="req_dash_1",
            model="gpt-5.1",
            input_tokens=100,
            output_tokens=50,
            latency_ms=50,
            status="success",
            error_code=None,
            conversation_id="conv-dash",
            requested_at=now - timedelta(minutes=1),
        )

    response = await async_client.get("/api/dashboard/overview")
    assert response.status_code == 200
    payload = response.json()

    assert payload["accounts"][0]["accountId"] == "acc_dash"
    assert payload["accounts"][0]["capacityCreditsSecondary"] == pytest.approx(7560.0)
    assert payload["accounts"][0]["remainingCreditsSecondary"] == pytest.approx(4536.0)
    assert payload["timeframe"] == {
        "key": "7d",
        "windowMinutes": 10080,
        "bucketSeconds": 21600,
        "bucketCount": 28,
    }
    assert payload["summary"]["primaryWindow"]["capacityCredits"] == pytest.approx(225.0)
    assert payload["summary"]["cost"]["totalUsd"] == pytest.approx(0.000625)
    assert payload["summary"]["metrics"]["requests"] == 1
    assert payload["summary"]["metrics"]["tokens"] == 150
    assert payload["summary"]["metrics"]["cachedInputTokens"] == 0
    assert payload["summary"]["metrics"]["errorRate"] == pytest.approx(0.0)
    assert payload["summary"]["metrics"]["errorCount"] == 0
    assert payload["windows"]["primary"]["windowKey"] == "primary"
    assert payload["windows"]["secondary"]["windowKey"] == "secondary"
    assert "requestLogs" not in payload
    assert payload["lastSyncAt"] == secondary_time.isoformat() + "Z"

    # Verify trends are present and have 28 data points each
    assert "trends" in payload
    trends = payload["trends"]
    assert len(trends["requests"]) == 28
    assert len(trends["tokens"]) == 28
    assert len(trends["cost"]) == 28
    assert len(trends["errorRate"]) == 28
    assert len(trends["conversations"]) == 28

    # At least one trend point should have non-zero request count
    request_values = [p["v"] for p in trends["requests"]]
    assert any(v > 0 for v in request_values)
    conversation_values = [p["v"] for p in trends["conversations"]]
    assert any(v > 0 for v in conversation_values)


@pytest.mark.asyncio
async def test_dashboard_overview_weekly_pace_opt_out_skips_pace_only(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    now = utcnow().replace(microsecond=0)
    async with SessionLocal() as session:
        await AccountsRepository(session).upsert(_make_account("acc_lite", "lite@example.com"))
        usage_repo = UsageRepository(session)
        await usage_repo.add_entry("acc_lite", 20.0, window="primary", recorded_at=now - timedelta(minutes=5))
        await usage_repo.add_entry(
            "acc_lite",
            40.0,
            window="secondary",
            recorded_at=now - timedelta(minutes=2),
            reset_at=naive_utc_to_epoch(now + timedelta(days=3)),
            window_minutes=10080,
        )

    default = await async_client.get("/api/dashboard/overview")
    assert default.status_code == 200
    assert default.json()["weeklyCreditPace"] is not None

    async def _fail_history_load(*_args, **_kwargs):
        raise AssertionError("weeklyPace=false must not load usage history")

    monkeypatch.setattr("app.modules.dashboard.service._load_projection_histories", _fail_history_load)
    lite = await async_client.get("/api/dashboard/overview", params={"weeklyPace": "false"})
    assert lite.status_code == 200
    lite_payload = lite.json()
    assert lite_payload.pop("weeklyCreditPace") is None
    default_payload = default.json()
    default_payload.pop("weeklyCreditPace")
    assert lite_payload == default_payload


@pytest.mark.asyncio
async def test_dashboard_overview_carries_weekly_runway_fields_and_attribution(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    fixed_now = datetime(2026, 8, 17, 12, 0, 0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)
    reset_at = int(naive_utc_to_epoch(fixed_now + timedelta(hours=4)))

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)
        await accounts_repo.upsert(_make_account("acc-runway", "runway@example.com", plan_type="pro"))
        for minutes_ago, used_percent in (
            (170, 70.0),
            (130, 80.0),
            (110, 80.0),
            (70, 90.0),
            (50, 90.0),
            (1, 95.0),
        ):
            await usage_repo.add_entry(
                "acc-runway",
                used_percent,
                window="secondary",
                window_minutes=10_080,
                reset_at=reset_at,
                recorded_at=fixed_now - timedelta(minutes=minutes_ago),
            )
        session.add(ApiKey(id="key-runway", name="Runway key", key_hash="hash-runway", key_prefix="run"))
        session.add(
            RequestLog(
                account_id="acc-runway",
                api_key_id="key-runway",
                request_id="runway-request",
                requested_at=fixed_now - timedelta(minutes=10),
                model="gpt-5.1",
                status="success",
                input_tokens=100,
                output_tokens=25,
                reasoning_tokens=10,
                cached_input_tokens=20,
            )
        )
        await session.commit()

    response = await async_client.get("/api/dashboard/overview")

    assert response.status_code == 200
    pace = response.json()["weeklyCreditPace"]
    assert pace is not None
    assert pace["headroomPercent"] == pytest.approx(5.0)
    assert pace["headroomCredits"] == pytest.approx(2_520.0)
    assert pace["burnRateRecentCreditsPerHour"] == pytest.approx(4_473.3727810651)
    assert pace["depletionEtaHours"] == pytest.approx(0.5633333333)
    assert pace["nextReliefInHours"] == pytest.approx(4.0)
    assert pace["nextReliefCredits"] == pytest.approx(47_880.0)
    assert pace["runwayStatus"] == "runs_dry"
    assert pace["status"] == "danger"
    assert pace["saturatedAccountCount"] == 0
    assert pace["addProAccounts"] is None
    assert len(pace["resetEvents"]) == 1
    assert pace["topApiKeys"] == [
        {
            "apiKeyId": "key-runway",
            "name": "Runway key",
            "requests": 1,
            "billableTokens": 125,
            "cachedTokens": 20,
            "dominantModel": "gpt-5.1",
        }
    ]
    assert pace["scheduledUsedPercent"] == pytest.approx(97.619, abs=0.01)


@pytest.mark.asyncio
async def test_dashboard_overview_omits_weekly_pace_value_without_weekly_data(
    async_client,
    db_setup,
):
    async with SessionLocal() as session:
        await AccountsRepository(session).upsert(_make_account("acc-no-weekly", "no-weekly@example.com"))

    response = await async_client.get("/api/dashboard/overview")

    assert response.status_code == 200
    assert response.json()["weeklyCreditPace"] is None


@pytest.mark.asyncio
async def test_dashboard_overview_counts_distinct_nonblank_conversations_in_timeframe(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    now = datetime(2026, 4, 3, 10, 37, 0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: now)

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        await accounts_repo.upsert(_make_account("acc_dash_conversations", "dash-conversations@example.com"))
        session.add_all(
            [
                RequestLog(
                    account_id="acc_dash_conversations",
                    request_id="dash-conversation-1",
                    requested_at=now - timedelta(minutes=5),
                    model="gpt-5.1",
                    status="success",
                    conversation_id="conv-a",
                ),
                RequestLog(
                    account_id="acc_dash_conversations",
                    request_id="dash-conversation-2",
                    requested_at=now - timedelta(minutes=4),
                    model="gpt-5.1",
                    status="success",
                    conversation_id="conv-a",
                ),
                RequestLog(
                    account_id="acc_dash_conversations",
                    request_id="dash-conversation-3",
                    requested_at=now - timedelta(minutes=3),
                    model="gpt-5.1",
                    status="success",
                    conversation_id="conv-b",
                ),
                RequestLog(
                    account_id="acc_dash_conversations",
                    request_id="dash-conversation-repeat-other-bucket",
                    requested_at=now - timedelta(hours=1, minutes=5),
                    model="gpt-5.1",
                    status="success",
                    conversation_id="conv-a",
                ),
                RequestLog(
                    account_id="acc_dash_conversations",
                    request_id="dash-conversation-null",
                    requested_at=now - timedelta(minutes=2),
                    model="gpt-5.1",
                    status="success",
                    conversation_id=None,
                ),
                RequestLog(
                    account_id="acc_dash_conversations",
                    request_id="dash-conversation-empty",
                    requested_at=now - timedelta(minutes=1),
                    model="gpt-5.1",
                    status="success",
                    conversation_id="",
                ),
                RequestLog(
                    account_id="acc_dash_conversations",
                    request_id="dash-conversation-whitespace",
                    requested_at=now,
                    model="gpt-5.1",
                    status="success",
                    conversation_id="   ",
                ),
                RequestLog(
                    account_id="acc_dash_conversations",
                    request_id="dash-conversation-tab",
                    requested_at=now,
                    model="gpt-5.1",
                    status="success",
                    conversation_id="\t",
                ),
                RequestLog(
                    account_id="acc_dash_conversations",
                    request_id="dash-conversation-newline",
                    requested_at=now,
                    model="gpt-5.1",
                    status="success",
                    conversation_id="\n",
                ),
                RequestLog(
                    account_id="acc_dash_conversations",
                    request_id="dash-conversation-warmup",
                    requested_at=now - timedelta(minutes=1),
                    model="gpt-5.1",
                    status="success",
                    request_kind="warmup",
                    conversation_id="conv-warmup",
                ),
                RequestLog(
                    account_id="acc_dash_conversations",
                    request_id="dash-conversation-old",
                    requested_at=now - timedelta(days=2),
                    model="gpt-5.1",
                    status="success",
                    conversation_id="conv-old",
                ),
            ]
        )
        await session.commit()

    response = await async_client.get("/api/dashboard/overview?timeframe=1d")

    assert response.status_code == 200
    payload = response.json()
    assert payload["summary"]["metrics"]["conversations"] == 2
    assert payload["summary"]["metrics"]["conversationRequests"] == 4

    populated_conversation_values = [point["v"] for point in payload["trends"]["conversations"] if point["v"] > 0]
    assert populated_conversation_values == [1.0, 2.0]
    assert max(populated_conversation_values) == 2.0
    assert sum(point["v"] for point in payload["trends"]["conversations"]) == 3.0


@pytest.mark.asyncio
async def test_conversation_list_agrees_with_dashboard_activity_window(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    now = utcnow().replace(microsecond=0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: now)
    since = now - timedelta(days=1)

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        await accounts_repo.upsert(_make_account("acc_conversation_window", "conversation-window@example.com"))
        session.add_all(
            [
                RequestLog(
                    account_id="acc_conversation_window",
                    request_id="conversation-window-old",
                    requested_at=now - timedelta(days=2),
                    model="gpt-5.1",
                    status="success",
                    conversation_id="conv-a",
                ),
                RequestLog(
                    account_id="acc_conversation_window",
                    request_id="conversation-window-active",
                    requested_at=now - timedelta(hours=1),
                    model="gpt-5.1",
                    status="success",
                    conversation_id="conv-a",
                ),
                RequestLog(
                    account_id="acc_conversation_window",
                    request_id="conversation-window-outside",
                    requested_at=now - timedelta(days=2),
                    model="gpt-5.1",
                    status="success",
                    conversation_id="conv-b",
                ),
                RequestLog(
                    account_id="acc_conversation_window",
                    request_id="conversation-window-deleted",
                    requested_at=now - timedelta(hours=2),
                    model="gpt-5.1",
                    status="success",
                    conversation_id="conv-deleted",
                    deleted_at=now - timedelta(hours=1),
                ),
            ]
        )
        await session.commit()

    conversations_response = await async_client.get("/api/conversations", params={"since": since.isoformat()})
    dashboard_response = await async_client.get("/api/dashboard/overview?timeframe=1d")

    assert conversations_response.status_code == 200
    assert dashboard_response.status_code == 200
    conversations = conversations_response.json()
    dashboard = dashboard_response.json()
    assert [row["conversationId"] for row in conversations["conversations"]] == ["conv-a"]
    assert conversations["total"] == 1
    assert dashboard["summary"]["metrics"]["conversations"] == 1
    assert dashboard["summary"]["metrics"]["conversationRequests"] == 1
    assert sum(point["v"] for point in dashboard["trends"]["conversations"]) == 1.0


@pytest.mark.asyncio
async def test_dashboard_overview_metrics_keep_soft_deleted_request_logs(async_client, db_setup):
    now = utcnow().replace(microsecond=0)

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        logs_repo = RequestLogsRepository(session)
        await accounts_repo.upsert(_make_account("acc_dash_deleted", "dash-deleted@example.com"))
        await logs_repo.add_log(
            account_id="acc_dash_deleted",
            request_id="req_dash_deleted_1",
            model="gpt-5.1",
            input_tokens=40,
            output_tokens=10,
            latency_ms=40,
            status="success",
            error_code=None,
            requested_at=now - timedelta(minutes=2),
        )

    delete_response = await async_client.delete("/api/accounts/acc_dash_deleted")
    assert delete_response.status_code == 200

    overview = await async_client.get("/api/dashboard/overview")
    assert overview.status_code == 200
    payload = overview.json()

    assert payload["accounts"] == []
    assert payload["summary"]["metrics"]["requests"] == 1
    assert payload["summary"]["metrics"]["tokens"] == 50
    request_values = [point["v"] for point in payload["trends"]["requests"]]
    assert any(value > 0 for value in request_values)


@pytest.mark.asyncio
async def test_dashboard_overview_maps_weekly_only_primary_to_secondary(async_client, db_setup):
    now = utcnow().replace(microsecond=0)

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)

        await accounts_repo.upsert(_make_account("acc_plus", "plus@example.com", plan_type="plus"))
        await accounts_repo.upsert(_make_account("acc_free", "free@example.com", plan_type="free"))

        await usage_repo.add_entry(
            "acc_plus",
            20.0,
            window="primary",
            window_minutes=300,
            recorded_at=now - timedelta(minutes=2),
        )
        await usage_repo.add_entry(
            "acc_free",
            20.0,
            window="primary",
            window_minutes=10080,
            recorded_at=now - timedelta(minutes=1),
        )
        await usage_repo.add_entry(
            "acc_plus",
            40.0,
            window="secondary",
            window_minutes=10080,
            recorded_at=now - timedelta(minutes=1),
        )

    response = await async_client.get("/api/dashboard/overview")
    assert response.status_code == 200
    payload = response.json()

    accounts = {item["accountId"]: item for item in payload["accounts"]}

    assert payload["summary"]["primaryWindow"]["windowMinutes"] == 300
    assert payload["windows"]["primary"]["windowMinutes"] == 300
    assert payload["summary"]["secondaryWindow"]["windowMinutes"] == 10080
    assert accounts["acc_free"]["windowMinutesPrimary"] is None
    assert accounts["acc_free"]["windowMinutesSecondary"] == 10080
    assert accounts["acc_free"]["usage"]["secondaryRemainingPercent"] == pytest.approx(80.0)


@pytest.mark.asyncio
async def test_dashboard_overview_weekly_primary_beats_no_data_secondary_placeholder(async_client, db_setup):
    # Regression: upstream reports the weekly window in the primary slot and an
    # empty no-data secondary placeholder (used_percent=0, no window duration, no
    # reset). Both rows are written milliseconds apart in the same fetch. Before
    # the data-aware tiebreak, the sub-second younger placeholder won and the
    # dashboard weekly remaining jumped to 100%. The real weekly used_percent
    # must drive the secondary remaining percent instead.
    now = utcnow().replace(microsecond=0)
    reset_at = int(naive_utc_to_epoch(now + timedelta(days=2)))

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)

        await accounts_repo.upsert(_make_account("acc_weekly_placeholder", "weekly-placeholder@example.com"))

        # Real weekly window reported in the primary slot.
        await usage_repo.add_entry(
            "acc_weekly_placeholder",
            74.0,
            window="primary",
            window_minutes=10080,
            reset_at=reset_at,
            recorded_at=now - timedelta(milliseconds=13),
        )
        # Empty secondary placeholder written ~13ms later in the same fetch.
        await usage_repo.add_entry(
            "acc_weekly_placeholder",
            0.0,
            window="secondary",
            window_minutes=0,
            reset_at=None,
            recorded_at=now,
        )

    response = await async_client.get("/api/dashboard/overview")
    assert response.status_code == 200
    payload = response.json()

    account = payload["accounts"][0]
    # The weekly primary row (74% used) must be remapped onto the secondary
    # slot, not the no-data placeholder (0% used -> 100% remaining).
    assert account["windowMinutesPrimary"] is None
    assert account["windowMinutesSecondary"] == 10080
    assert account["usage"]["secondaryRemainingPercent"] == pytest.approx(26.0)
    assert account["remainingCreditsSecondary"] == pytest.approx(7560.0 * 0.26)


@pytest.mark.asyncio
async def test_dashboard_overview_exposes_monthly_only_free_account(async_client, db_setup):
    now = utcnow().replace(microsecond=0)

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)

        await accounts_repo.upsert(_make_account("acc_free_monthly", "free-monthly@example.com", plan_type="free"))
        await usage_repo.add_entry(
            "acc_free_monthly",
            20.0,
            window="monthly",
            window_minutes=43200,
            recorded_at=now - timedelta(minutes=1),
        )

    response = await async_client.get("/api/dashboard/overview")
    assert response.status_code == 200
    payload = response.json()

    accounts = {item["accountId"]: item for item in payload["accounts"]}
    account = accounts["acc_free_monthly"]
    assert payload["lastSyncAt"] == (now - timedelta(minutes=1)).isoformat() + "Z"
    assert account["usage"]["monthlyRemainingPercent"] == pytest.approx(80.0)
    assert account["windowMinutesPrimary"] is None
    assert account["windowMinutesSecondary"] is None
    assert account["windowMinutesMonthly"] == 43200


@pytest.mark.asyncio
async def test_dashboard_overview_derives_quota_status_from_current_weekly_usage(async_client, db_setup):
    now = utcnow().replace(microsecond=0)

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)

        await accounts_repo.upsert(_make_account("acc_weekly_full", "weekly-full@example.com"))
        await usage_repo.add_entry(
            "acc_weekly_full",
            5.0,
            window="primary",
            window_minutes=300,
            recorded_at=now - timedelta(minutes=2),
        )
        await usage_repo.add_entry(
            "acc_weekly_full",
            100.0,
            window="secondary",
            window_minutes=10080,
            reset_at=int(naive_utc_to_epoch(now + timedelta(days=2))),
            recorded_at=now - timedelta(minutes=1),
        )

    response = await async_client.get("/api/dashboard/overview")
    assert response.status_code == 200
    payload = response.json()

    accounts = {item["accountId"]: item for item in payload["accounts"]}
    account = accounts["acc_weekly_full"]
    assert account["status"] == "quota_exceeded"
    assert account["usage"]["primaryRemainingPercent"] == pytest.approx(95.0)
    assert account["usage"]["secondaryRemainingPercent"] == pytest.approx(0.0)


@pytest.mark.asyncio
async def test_dashboard_overview_counts_prolite_capacity(async_client, db_setup):
    now = utcnow().replace(microsecond=0)

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)

        await accounts_repo.upsert(_make_account("acc_prolite", "prolite@example.com", plan_type="prolite"))
        await usage_repo.add_entry(
            "acc_prolite",
            0.0,
            window="primary",
            window_minutes=300,
            recorded_at=now - timedelta(minutes=2),
        )
        await usage_repo.add_entry(
            "acc_prolite",
            0.0,
            window="secondary",
            window_minutes=10080,
            recorded_at=now - timedelta(minutes=1),
        )

    response = await async_client.get("/api/dashboard/overview")
    assert response.status_code == 200
    payload = response.json()
    account = payload["accounts"][0]

    assert account["planType"] == "prolite"
    assert account["capacityCreditsPrimary"] == pytest.approx(1125.0)
    assert account["remainingCreditsPrimary"] == pytest.approx(1125.0)
    assert account["capacityCreditsSecondary"] == pytest.approx(37800.0)
    assert account["remainingCreditsSecondary"] == pytest.approx(37800.0)
    assert payload["summary"]["primaryWindow"]["capacityCredits"] == pytest.approx(1125.0)
    assert payload["summary"]["primaryWindow"]["remainingCredits"] == pytest.approx(1125.0)
    assert payload["summary"]["secondaryWindow"]["capacityCredits"] == pytest.approx(37800.0)
    assert payload["summary"]["secondaryWindow"]["remainingCredits"] == pytest.approx(37800.0)


@pytest.mark.asyncio
async def test_dashboard_overview_counts_promax_capacity(async_client, db_setup):
    now = utcnow().replace(microsecond=0)

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)

        await accounts_repo.upsert(_make_account("acc_promax", "promax@example.com", plan_type="promax"))
        await usage_repo.add_entry(
            "acc_promax",
            0.0,
            window="primary",
            window_minutes=300,
            recorded_at=now - timedelta(minutes=2),
        )
        await usage_repo.add_entry(
            "acc_promax",
            0.0,
            window="secondary",
            window_minutes=10080,
            recorded_at=now - timedelta(minutes=1),
        )

    response = await async_client.get("/api/dashboard/overview")
    assert response.status_code == 200
    payload = response.json()
    account = payload["accounts"][0]

    assert account["planType"] == "promax"
    assert account["capacityCreditsPrimary"] == pytest.approx(1500.0)
    assert account["remainingCreditsPrimary"] == pytest.approx(1500.0)
    assert account["capacityCreditsSecondary"] == pytest.approx(50400.0)
    assert account["remainingCreditsSecondary"] == pytest.approx(50400.0)
    assert payload["summary"]["primaryWindow"]["capacityCredits"] == pytest.approx(1500.0)
    assert payload["summary"]["secondaryWindow"]["capacityCredits"] == pytest.approx(50400.0)


@pytest.mark.asyncio
async def test_dashboard_projections_weekly_credit_pace_excludes_inactive_and_stale_accounts(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    fixed_now = datetime(2026, 5, 18, 12, 0, 0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)
    reset_at = int(naive_utc_to_epoch(fixed_now + timedelta(days=4)))

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)

        await accounts_repo.upsert(_make_account("acc_active_fresh", "fresh@example.com", plan_type="pro"))
        await accounts_repo.upsert(
            _make_account(
                "acc_quota_exceeded_fresh",
                "quota@example.com",
                plan_type="pro",
                status=AccountStatus.QUOTA_EXCEEDED,
            )
        )
        await accounts_repo.upsert(_make_account("acc_active_stale", "stale@example.com", plan_type="pro"))
        await accounts_repo.upsert(
            _make_account(
                "acc_inactive_fresh",
                "inactive@example.com",
                plan_type="pro",
                status=AccountStatus.DEACTIVATED,
            )
        )
        await accounts_repo.upsert(
            _make_account(
                "acc_reauth_fresh",
                "reauth@example.com",
                plan_type="pro",
                status=AccountStatus.REAUTH_REQUIRED,
            )
        )

        await usage_repo.add_entry(
            "acc_active_fresh",
            20.0,
            window="secondary",
            window_minutes=10080,
            reset_at=reset_at,
            recorded_at=fixed_now - timedelta(minutes=1),
        )
        await usage_repo.add_entry(
            "acc_quota_exceeded_fresh",
            100.0,
            window="secondary",
            window_minutes=10080,
            reset_at=reset_at,
            recorded_at=fixed_now - timedelta(minutes=1),
        )
        await usage_repo.add_entry(
            "acc_active_stale",
            80.0,
            window="secondary",
            window_minutes=10080,
            reset_at=reset_at,
            recorded_at=fixed_now - timedelta(minutes=10),
        )
        await usage_repo.add_entry(
            "acc_inactive_fresh",
            90.0,
            window="secondary",
            window_minutes=10080,
            reset_at=reset_at,
            recorded_at=fixed_now - timedelta(minutes=1),
        )
        await usage_repo.add_entry(
            "acc_reauth_fresh",
            100.0,
            window="secondary",
            window_minutes=10080,
            reset_at=reset_at,
            recorded_at=fixed_now - timedelta(minutes=1),
        )

    response = await async_client.get("/api/dashboard/projections")
    assert response.status_code == 200
    payload = response.json()

    pace = payload["weeklyCreditPace"]
    assert pace["accountCount"] == 3
    assert pace["staleAccountCount"] == 1
    assert pace["inactiveAccountCount"] == 1
    assert pace["totalFullCredits"] == pytest.approx(151_200.0)
    assert pace["actualUsedPercent"] == pytest.approx(73.333, abs=0.01)
    assert pace["scheduledUsedPercent"] == pytest.approx(42.857, abs=0.01)
    assert pace["scheduleGapCredits"] == pytest.approx(46_080.0, abs=1.0)
    # No account has two fresh samples, so burn is unmeasured and headroom is
    # ~26.7%: the runway verdict is safe, which maps to legacy on_track.
    assert pace["runwayStatus"] == "safe"
    assert pace["status"] == "on_track"


@pytest.mark.asyncio
async def test_dashboard_projections_weekly_credit_pace_forecast_uses_recent_slope_not_full_window_average(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    fixed_now = datetime(2026, 5, 18, 12, 0, 0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)
    reset_at = int(naive_utc_to_epoch(fixed_now + timedelta(days=5, hours=18)))

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)

        await accounts_repo.upsert(_make_account("acc_recent_flat", "flat@example.com", plan_type="pro"))
        await usage_repo.add_entry(
            "acc_recent_flat",
            0.0,
            window="secondary",
            window_minutes=10080,
            reset_at=reset_at,
            recorded_at=fixed_now - timedelta(days=1),
        )
        await usage_repo.add_entry(
            "acc_recent_flat",
            24.0,
            window="secondary",
            window_minutes=10080,
            reset_at=reset_at,
            recorded_at=fixed_now - timedelta(hours=3),
        )
        await usage_repo.add_entry(
            "acc_recent_flat",
            24.0,
            window="secondary",
            window_minutes=10080,
            reset_at=reset_at,
            recorded_at=fixed_now - timedelta(minutes=1),
        )

    response = await async_client.get("/api/dashboard/projections")
    assert response.status_code == 200
    payload = response.json()

    pace = payload["weeklyCreditPace"]
    assert pace["accountCount"] == 1
    assert pace["actualUsedPercent"] == pytest.approx(24.0)
    assert pace["scheduledUsedPercent"] == pytest.approx(17.857, abs=0.01)
    assert pace["scheduleGapCredits"] == pytest.approx(3_096.0, abs=1.0)
    assert pace["projectedShortfallCredits"] == 0
    assert pace["forecastBurnRateCreditsPerHour"] == pytest.approx(0.0)
    assert pace["paceMultiplier"] == pytest.approx(0.0)
    assert pace["pauseForBreakEvenHours"] is None
    assert pace["status"] == "on_track"


@pytest.mark.asyncio
async def test_dashboard_projections_weekly_credit_pace_smooths_displayed_gap(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    fixed_now = datetime(2026, 5, 18, 12, 0, 0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)
    reset_at = int(naive_utc_to_epoch(fixed_now + timedelta(days=5, hours=18)))

    settings_response = await async_client.put("/api/settings", json={"weeklyPaceSmoothingMinutes": 240})
    assert settings_response.status_code == 200

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)

        await accounts_repo.upsert(_make_account("acc_smoothed", "smoothed@example.com", plan_type="pro"))
        await usage_repo.add_entry(
            "acc_smoothed",
            0.0,
            window="secondary",
            window_minutes=10080,
            reset_at=reset_at,
            recorded_at=fixed_now - timedelta(hours=3),
        )
        await usage_repo.add_entry(
            "acc_smoothed",
            24.0,
            window="secondary",
            window_minutes=10080,
            reset_at=reset_at,
            recorded_at=fixed_now - timedelta(minutes=1),
        )

    response = await async_client.get("/api/dashboard/projections")
    assert response.status_code == 200
    payload = response.json()

    pace = payload["weeklyCreditPace"]
    assert pace["paceGapSmoothingMinutes"] == 240
    assert pace["actualUsedPercent"] == pytest.approx(24.0)
    assert pace["deltaPercent"] == pytest.approx(6.142, abs=0.01)
    assert pace["scheduleGapCredits"] == pytest.approx(3_096.0, abs=1.0)
    assert pace["smoothedDeltaPercent"] == pytest.approx(-5.857, abs=0.01)
    assert pace["smoothedScheduleGapCredits"] == 0


@pytest.mark.asyncio
async def test_dashboard_projections_weekly_credit_pace_smoothing_resets_with_quota_window(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    fixed_now = datetime(2026, 5, 18, 12, 0, 0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)
    previous_reset_at = int(naive_utc_to_epoch(fixed_now - timedelta(minutes=5)))
    current_reset_at = int(naive_utc_to_epoch(fixed_now + timedelta(days=7)))

    settings_response = await async_client.put("/api/settings", json={"weeklyPaceSmoothingMinutes": 15})
    assert settings_response.status_code == 200

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)

        await accounts_repo.upsert(_make_account("acc_reset_smooth", "reset-smooth@example.com", plan_type="pro"))
        await usage_repo.add_entry(
            "acc_reset_smooth",
            99.0,
            window="secondary",
            window_minutes=10080,
            reset_at=previous_reset_at,
            recorded_at=fixed_now - timedelta(minutes=10),
        )
        await usage_repo.add_entry(
            "acc_reset_smooth",
            0.0,
            window="secondary",
            window_minutes=10080,
            reset_at=current_reset_at,
            recorded_at=fixed_now - timedelta(minutes=1),
        )

    response = await async_client.get("/api/dashboard/projections")
    assert response.status_code == 200
    payload = response.json()

    pace = payload["weeklyCreditPace"]
    assert pace["actualUsedPercent"] == pytest.approx(0.0)
    assert pace["smoothedDeltaPercent"] == pytest.approx(pace["deltaPercent"])
    assert pace["smoothedScheduleGapCredits"] == 0
    assert pace["status"] == "on_track"


@pytest.mark.asyncio
async def test_dashboard_projections_weekly_credit_pace_uses_configured_working_days(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    fixed_now = datetime(2026, 5, 24, 12, 0, 0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)
    reset_at = int(naive_utc_to_epoch(datetime(2026, 5, 25, 0, 0, 0)))

    settings_response = await async_client.put("/api/settings", json={"weeklyPaceWorkingDays": "0,1,2,3,4"})
    assert settings_response.status_code == 200

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)

        await accounts_repo.upsert(_make_account("acc_weekdays", "weekdays@example.com", plan_type="pro"))
        await usage_repo.add_entry(
            "acc_weekdays",
            80.0,
            window="secondary",
            window_minutes=10080,
            reset_at=reset_at,
            recorded_at=fixed_now - timedelta(minutes=1),
        )

    response = await async_client.get("/api/dashboard/projections")
    assert response.status_code == 200
    payload = response.json()

    pace = payload["weeklyCreditPace"]
    assert pace["accountCount"] == 1
    assert pace["actualUsedPercent"] == pytest.approx(80.0)
    assert pace["scheduledUsedPercent"] == pytest.approx(100.0)
    assert pace["scheduleGapCredits"] == 0
    assert pace["status"] == "on_track"


@pytest.mark.asyncio
async def test_dashboard_projections_compute_depletion_from_recent_db_history(async_client, db_setup):
    now = utcnow().replace(microsecond=0)

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)

        await accounts_repo.upsert(_make_account("acc_depletion", "depletion@example.com"))
        await usage_repo.add_entry(
            "acc_depletion",
            10.0,
            window="primary",
            window_minutes=60,
            reset_at=int(naive_utc_to_epoch(now + timedelta(minutes=45))),
            recorded_at=now - timedelta(minutes=20),
        )
        await usage_repo.add_entry(
            "acc_depletion",
            35.0,
            window="primary",
            window_minutes=60,
            reset_at=int(naive_utc_to_epoch(now + timedelta(minutes=45))),
            recorded_at=now - timedelta(minutes=5),
        )

    response = await async_client.get("/api/dashboard/projections")
    assert response.status_code == 200

    payload = response.json()
    assert payload["depletionPrimary"] is not None
    assert 0.0 <= payload["depletionPrimary"]["risk"] <= 1.0
    assert payload["depletionPrimary"]["riskLevel"] in {"safe", "warning", "danger", "critical"}


@pytest.mark.asyncio
async def test_dashboard_projections_weekly_only_depletion_uses_current_stream(async_client, db_setup):
    now = utcnow().replace(microsecond=0)
    reset_at = int(naive_utc_to_epoch(now + timedelta(minutes=30)))

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)

        await accounts_repo.upsert(_make_account("acc_weekly_depletion", "weekly@example.com", plan_type="free"))

        await usage_repo.add_entry(
            "acc_weekly_depletion",
            0.0,
            window="secondary",
            window_minutes=10080,
            reset_at=reset_at,
            recorded_at=now - timedelta(days=6, minutes=2),
        )
        await usage_repo.add_entry(
            "acc_weekly_depletion",
            5.0,
            window="secondary",
            window_minutes=10080,
            reset_at=reset_at,
            recorded_at=now - timedelta(days=6, minutes=1),
        )
        await usage_repo.add_entry(
            "acc_weekly_depletion",
            6.0,
            window="primary",
            window_minutes=10080,
            reset_at=reset_at,
            recorded_at=now - timedelta(minutes=2),
        )
        await usage_repo.add_entry(
            "acc_weekly_depletion",
            7.0,
            window="primary",
            window_minutes=10080,
            reset_at=reset_at,
            recorded_at=now - timedelta(minutes=1),
        )

    response = await async_client.get("/api/dashboard/projections")
    assert response.status_code == 200

    payload = response.json()
    assert payload["depletionSecondary"] is not None
    assert payload["depletionSecondary"]["risk"] == pytest.approx(0.37, abs=0.02)


def _assert_json_close(actual: object, expected: object, path: str = "$") -> None:
    if isinstance(expected, dict):
        assert isinstance(actual, dict), path
        assert actual.keys() == expected.keys(), path
        for key in expected:
            _assert_json_close(actual[key], expected[key], f"{path}.{key}")
    elif isinstance(expected, list):
        assert isinstance(actual, list) and len(actual) == len(expected), path
        for index, (left, right) in enumerate(zip(actual, expected)):
            _assert_json_close(left, right, f"{path}[{index}]")
    elif isinstance(expected, float) and not isinstance(expected, bool):
        assert actual == pytest.approx(expected, rel=1e-12, abs=1e-12), path
    else:
        assert actual == expected, path


@pytest.mark.asyncio
async def test_dashboard_projections_ewma_tail_cap_matches_uncapped_history(async_client, db_setup, monkeypatch):
    """The projections fetch caps rows older than the equal-weight floor to
    the newest 64 per account. For a dense weekly-only account sourced from
    the primary stream (the production shape) the response must be
    equivalent to the uncapped fetch: exact for the floor-covered weekly
    pace values, within floating-point noise for the EWMA-derived fields."""
    from app.db.models import UsageHistory
    from app.db.session import engine
    from app.modules.dashboard import service as dashboard_service
    from app.modules.dashboard.repository import DashboardRepository

    now = utcnow().replace(microsecond=0)
    # Freeze the service clock so both responses are computed for the same
    # instant and only the fetched history can differ between them.
    monkeypatch.setattr(dashboard_service, "utcnow", lambda: now)
    fetched_row_counts: list[int] = []
    real_bulk_fetch = DashboardRepository.bulk_usage_history_since

    async def _recording_bulk_fetch(self, *args, **kwargs):
        grouped = await real_bulk_fetch(self, *args, **kwargs)
        fetched_row_counts.append(sum(len(rows) for rows in grouped.values()))
        return grouped

    monkeypatch.setattr(DashboardRepository, "bulk_usage_history_since", _recording_bulk_fetch)
    reset_at = int(naive_utc_to_epoch(now + timedelta(days=2)))

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        await accounts_repo.upsert(_make_account("acc_dense_weekly", "dense@example.com", plan_type="pro"))
        # One row every 10 minutes for 7 days on the primary stream carrying
        # the weekly window: ~1000 rows, far more than the 64-row tail
        # between the 7-day cutoff and the 3h floor.
        rows = []
        used = 3.0
        for index in range(7 * 24 * 6, 0, -1):
            used += 0.04 + 0.03 * ((index * 7919) % 11) / 11.0
            rows.append(
                UsageHistory(
                    account_id="acc_dense_weekly",
                    window="primary",
                    window_minutes=10080,
                    used_percent=round(used, 6),
                    reset_at=reset_at,
                    recorded_at=now - timedelta(minutes=10 * (index - 1) + 1),
                )
            )
        session.add_all(rows)
        await session.commit()

    capped = await async_client.get("/api/dashboard/projections")
    assert capped.status_code == 200
    capped_payload = capped.json()
    assert capped_payload["depletionSecondary"] is not None
    assert capped_payload["weeklyCreditPace"] is not None
    assert capped_payload["weeklyCreditPace"]["burnRateRecentCreditsPerHour"] > 0

    # Same database, same instant: lift the cap so every in-cutoff row is
    # hydrated, and compare against the capped response.
    monkeypatch.setattr(dashboard_service, "_PROJECTION_EWMA_TAIL_ROWS", 10**6)
    uncapped = await async_client.get("/api/dashboard/projections")
    assert uncapped.status_code == 200
    uncapped_payload = uncapped.json()

    # One primary-window fetch per request (weekly-only primary-source
    # account, no secondary rows). On PostgreSQL the capped fetch hydrates
    # the 18 rows inside the 3h floor plus the 64-row tail; SQLite serves its
    # shared-floor snapshot cache and ignores the cap.
    assert len(fetched_row_counts) == 2
    capped_rows, uncapped_rows = fetched_row_counts
    assert uncapped_rows == 7 * 24 * 6
    if str(engine.url).startswith("postgresql"):
        assert capped_rows == 18 + 64
    else:
        assert capped_rows == uncapped_rows

    _assert_json_close(
        capped_payload["depletionSecondary"], uncapped_payload["depletionSecondary"], "$.depletionSecondary"
    )
    _assert_json_close(capped_payload["weeklyCreditPace"], uncapped_payload["weeklyCreditPace"], "$.weeklyCreditPace")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("timeframe", "expected_requests", "expected_bucket_count"),
    [
        ("1d", 1, 24),
        ("30d", 2, 30),
    ],
)
async def test_dashboard_overview_respects_selected_timeframe(
    async_client,
    db_setup,
    timeframe: str,
    expected_requests: int,
    expected_bucket_count: int,
):
    now = utcnow().replace(microsecond=0)

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)
        logs_repo = RequestLogsRepository(session)

        await accounts_repo.upsert(_make_account("acc_timeframe", "timeframe@example.com"))
        await usage_repo.add_entry(
            "acc_timeframe",
            20.0,
            window="primary",
            recorded_at=now - timedelta(minutes=5),
        )
        await usage_repo.add_entry(
            "acc_timeframe",
            40.0,
            window="secondary",
            recorded_at=now - timedelta(minutes=2),
        )
        await logs_repo.add_log(
            account_id="acc_timeframe",
            request_id="req_recent",
            model="gpt-5.1",
            input_tokens=100,
            output_tokens=50,
            latency_ms=50,
            status="success",
            error_code=None,
            conversation_id="conv-timeframe-recent",
            requested_at=now - timedelta(hours=3),
        )
        await logs_repo.add_log(
            account_id="acc_timeframe",
            request_id="req_old",
            model="gpt-5.1",
            input_tokens=200,
            output_tokens=100,
            latency_ms=50,
            status="error",
            error_code="rate_limit_exceeded",
            conversation_id="conv-timeframe-old",
            requested_at=now - timedelta(days=2),
        )

    response = await async_client.get(f"/api/dashboard/overview?timeframe={timeframe}")
    assert response.status_code == 200
    payload = response.json()

    assert payload["timeframe"]["key"] == timeframe
    assert payload["timeframe"]["bucketCount"] == expected_bucket_count
    assert all(len(series) == expected_bucket_count for series in payload["trends"].values())
    assert any(point["v"] > 0 for point in payload["trends"]["conversations"])
    assert payload["summary"]["metrics"]["requests"] == expected_requests
    assert payload["summary"]["metrics"]["conversations"] == expected_requests
    if timeframe == "1d":
        assert payload["summary"]["metrics"]["errorCount"] == 0
        assert payload["summary"]["metrics"]["topError"] is None
    else:
        assert payload["summary"]["metrics"]["errorCount"] == 1
        assert payload["summary"]["metrics"]["topError"] == "rate_limit_exceeded"


@pytest.mark.asyncio
async def test_dashboard_overview_error_rate_excludes_cancelled_requests(async_client, db_setup):
    """Regression for #1552: cancelled/client_disconnected terminals are
    normal agent lifecycle — they must not inflate the overview error rate
    or top error, and they surface as a distinct cancelled count."""
    now = utcnow().replace(microsecond=0)

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)
        logs_repo = RequestLogsRepository(session)

        await accounts_repo.upsert(_make_account("acc_cancelled", "cancelled@example.com"))
        await usage_repo.add_entry(
            "acc_cancelled",
            20.0,
            window="primary",
            recorded_at=now - timedelta(minutes=5),
        )
        await usage_repo.add_entry(
            "acc_cancelled",
            40.0,
            window="secondary",
            recorded_at=now - timedelta(minutes=2),
        )
        await logs_repo.add_log(
            account_id="acc_cancelled",
            request_id="req_cx_success",
            model="gpt-5.1",
            input_tokens=100,
            output_tokens=50,
            latency_ms=50,
            status="success",
            error_code=None,
            requested_at=now - timedelta(minutes=10),
        )
        # Cancelled rows dominate the window (multi-agent disconnect churn).
        for index in range(2):
            await logs_repo.add_log(
                account_id="acc_cancelled",
                request_id=f"req_cx_cancelled_{index}",
                model="gpt-5.1",
                input_tokens=10,
                output_tokens=0,
                latency_ms=20,
                status="cancelled",
                error_code="client_disconnected",
                requested_at=now - timedelta(minutes=20 + index),
            )
        await logs_repo.add_log(
            account_id="acc_cancelled",
            request_id="req_cx_error",
            model="gpt-5.1",
            input_tokens=10,
            output_tokens=0,
            latency_ms=20,
            status="error",
            error_code="upstream_500",
            requested_at=now - timedelta(minutes=30),
        )

    response = await async_client.get("/api/dashboard/overview")
    assert response.status_code == 200
    metrics = response.json()["summary"]["metrics"]

    assert metrics["requests"] == 4
    assert metrics["errorCount"] == 1
    assert metrics["errorRate"] == pytest.approx(0.25)
    assert metrics["cancelledCount"] == 2
    assert metrics["topError"] == "upstream_500"


@pytest.mark.asyncio
async def test_dashboard_overview_invalid_timeframe_returns_validation_error(async_client):
    response = await async_client.get("/api/dashboard/overview?timeframe=90d")
    assert response.status_code == 422

    payload = response.json()
    assert payload["error"]["code"] == "validation_error"


@pytest.mark.asyncio
async def test_dashboard_overview_summary_uses_exact_timeframe_even_when_trends_skip_partial_leading_bucket(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    fixed_now = datetime(2026, 4, 3, 10, 37, 0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)
        logs_repo = RequestLogsRepository(session)

        await accounts_repo.upsert(_make_account("acc_partial", "partial@example.com"))
        await usage_repo.add_entry(
            "acc_partial",
            20.0,
            window="primary",
            recorded_at=fixed_now - timedelta(minutes=5),
        )
        await usage_repo.add_entry(
            "acc_partial",
            40.0,
            window="secondary",
            recorded_at=fixed_now - timedelta(minutes=2),
        )
        await logs_repo.add_log(
            account_id="acc_partial",
            request_id="req_partial_error",
            model="gpt-5.1",
            input_tokens=100,
            output_tokens=50,
            latency_ms=50,
            status="error",
            error_code="rate_limit_exceeded",
            requested_at=fixed_now - timedelta(hours=23, minutes=52),
        )

    response = await async_client.get("/api/dashboard/overview?timeframe=1d")
    assert response.status_code == 200

    payload = response.json()
    assert payload["summary"]["metrics"]["requests"] == 1
    assert payload["summary"]["metrics"]["tokens"] == 150
    assert payload["summary"]["metrics"]["errorCount"] == 1
    assert payload["summary"]["metrics"]["topError"] == "rate_limit_exceeded"
    assert all(point["v"] == 0 for point in payload["trends"]["requests"])


@pytest.mark.asyncio
async def test_dashboard_overview_includes_previous_window_summary_when_history_covers_full_cycle(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    fixed_now = datetime(2026, 4, 3, 10, 37, 0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)
        logs_repo = RequestLogsRepository(session)

        await accounts_repo.upsert(_make_account("acc_compare", "compare@example.com"))
        await usage_repo.add_entry(
            "acc_compare",
            20.0,
            window="primary",
            recorded_at=fixed_now - timedelta(minutes=5),
        )
        await usage_repo.add_entry(
            "acc_compare",
            40.0,
            window="secondary",
            recorded_at=fixed_now - timedelta(minutes=2),
        )
        await logs_repo.add_log(
            account_id="acc_compare",
            request_id="req_compare_coverage",
            model="gpt-5.1",
            input_tokens=1,
            output_tokens=0,
            latency_ms=50,
            status="success",
            error_code=None,
            requested_at=fixed_now - timedelta(days=2, minutes=1),
        )
        await logs_repo.add_log(
            account_id="acc_compare",
            request_id="req_compare_previous",
            model="gpt-5.1",
            input_tokens=200,
            output_tokens=100,
            latency_ms=50,
            status="success",
            error_code=None,
            requested_at=fixed_now - timedelta(days=1, hours=1),
        )
        await logs_repo.add_log(
            account_id="acc_compare",
            request_id="req_compare_current",
            model="gpt-5.1",
            input_tokens=100,
            output_tokens=50,
            latency_ms=50,
            status="success",
            error_code=None,
            requested_at=fixed_now - timedelta(hours=2),
        )

    response = await async_client.get("/api/dashboard/overview?timeframe=1d")
    assert response.status_code == 200

    payload = response.json()
    assert payload["summary"]["metrics"]["requests"] == 1
    assert payload["summary"]["metrics"]["tokens"] == 150
    assert payload["summary"]["comparison"] == {
        "canCompare": True,
        "previous": {
            "requests": 1,
            "tokens": 300,
            "costUsd": pytest.approx(0.00125),
        },
    }


@pytest.mark.asyncio
async def test_dashboard_overview_hides_previous_window_summary_when_history_does_not_cover_full_cycle(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    fixed_now = datetime(2026, 4, 3, 10, 37, 0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)
        logs_repo = RequestLogsRepository(session)

        await accounts_repo.upsert(_make_account("acc_partial_compare", "partial-compare@example.com"))
        await usage_repo.add_entry(
            "acc_partial_compare",
            20.0,
            window="primary",
            recorded_at=fixed_now - timedelta(minutes=5),
        )
        await usage_repo.add_entry(
            "acc_partial_compare",
            40.0,
            window="secondary",
            recorded_at=fixed_now - timedelta(minutes=2),
        )
        await logs_repo.add_log(
            account_id="acc_partial_compare",
            request_id="req_partial_previous",
            model="gpt-5.1",
            input_tokens=200,
            output_tokens=100,
            latency_ms=50,
            status="success",
            error_code=None,
            requested_at=fixed_now - timedelta(days=1, hours=1),
        )
        await logs_repo.add_log(
            account_id="acc_partial_compare",
            request_id="req_partial_current",
            model="gpt-5.1",
            input_tokens=100,
            output_tokens=50,
            latency_ms=50,
            status="success",
            error_code=None,
            requested_at=fixed_now - timedelta(hours=2),
        )

    response = await async_client.get("/api/dashboard/overview?timeframe=1d")
    assert response.status_code == 200

    payload = response.json()
    assert payload["summary"]["comparison"]["canCompare"] is False


@pytest.mark.asyncio
async def test_dashboard_overview_exposes_zero_previous_window_totals_when_full_cycle_has_no_usage(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    fixed_now = datetime(2026, 4, 3, 10, 37, 0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)

    async with SessionLocal() as session:
        accounts_repo = AccountsRepository(session)
        usage_repo = UsageRepository(session)
        logs_repo = RequestLogsRepository(session)

        await accounts_repo.upsert(_make_account("acc_zero_compare", "zero-compare@example.com"))
        await usage_repo.add_entry(
            "acc_zero_compare",
            20.0,
            window="primary",
            recorded_at=fixed_now - timedelta(minutes=5),
        )
        await usage_repo.add_entry(
            "acc_zero_compare",
            40.0,
            window="secondary",
            recorded_at=fixed_now - timedelta(minutes=2),
        )
        await logs_repo.add_log(
            account_id="acc_zero_compare",
            request_id="req_zero_coverage",
            model="gpt-5.1",
            input_tokens=1,
            output_tokens=0,
            latency_ms=50,
            status="success",
            error_code=None,
            requested_at=fixed_now - timedelta(days=2, minutes=1),
        )
        await logs_repo.add_log(
            account_id="acc_zero_compare",
            request_id="req_zero_current",
            model="gpt-5.1",
            input_tokens=100,
            output_tokens=50,
            latency_ms=50,
            status="success",
            error_code=None,
            requested_at=fixed_now - timedelta(hours=2),
        )

    response = await async_client.get("/api/dashboard/overview?timeframe=1d")
    assert response.status_code == 200

    payload = response.json()
    assert payload["summary"]["comparison"] == {
        "canCompare": True,
        "previous": {
            "requests": 0,
            "tokens": 0,
            "costUsd": 0.0,
        },
    }


@pytest.mark.asyncio
async def test_dashboard_overview_api_key_usage_today_window_uses_viewer_local_midnight(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    # 23:59:59Z on 2026-06-01 is already 2026-06-02 06:59:59 in Asia/Ho_Chi_Minh (UTC+7).
    fixed_now = datetime(2026, 6, 1, 23, 59, 59)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)

    async with SessionLocal() as session:
        await AccountsRepository(session).upsert(_make_account("acc_today", "today@example.com"))
        keys = {
            "key_before": datetime(2026, 6, 1, 16, 59, 59),
            "key_midnight": datetime(2026, 6, 1, 17, 0, 0),
            "key_at_now": fixed_now,
            "key_utc_day": datetime(2026, 6, 1, 0, 0, 0),
        }
        for key_id, requested_at in keys.items():
            session.add(ApiKey(id=key_id, name=key_id, key_hash=f"hash_{key_id}", key_prefix=key_id[:9]))
            await session.flush()
            session.add(
                RequestLog(
                    account_id="acc_today",
                    api_key_id=key_id,
                    request_id=f"req_{key_id}",
                    model="gpt-5.1",
                    input_tokens=10,
                    output_tokens=5,
                    status="success",
                    requested_at=requested_at,
                )
            )
        await session.commit()

    local = await async_client.get(
        "/api/dashboard/overview",
        params={"timeframe": "7d", "weeklyPace": "false", "apiKeyWindow": "today", "timezone": "Asia/Ho_Chi_Minh"},
    )
    assert local.status_code == 200, local.text
    usage = local.json()["apiKeyUsage"]
    assert usage["window"] == "today"
    assert usage["usedKeyCount"] == 1
    assert [row["apiKeyId"] for row in usage["rows"]] == ["key_midnight"]

    # Unresolvable timezone falls back to UTC midnight: everything from 00:00Z except the request at `now`.
    fallback = await async_client.get(
        "/api/dashboard/overview",
        params={"timeframe": "7d", "weeklyPace": "false", "apiKeyWindow": "today", "timezone": "Not/AZone"},
    )
    assert fallback.status_code == 200, fallback.text
    assert {row["apiKeyId"] for row in fallback.json()["apiKeyUsage"]["rows"]} == {
        "key_before",
        "key_midnight",
        "key_utc_day",
    }


@pytest.mark.asyncio
async def test_dashboard_overview_api_key_usage_top_25_ordering_filters_and_timeframes(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.db.models import ApiKey, RequestLog

    fixed_now = datetime(2026, 4, 15, 10, 45, 0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)

    # Empty state returns { window: "1h", usedKeyCount: 0, rows: [] } for authorized admin caller.
    empty_resp = await async_client.get("/api/dashboard/overview", params={"timeframe": "7d", "weeklyPace": "false"})
    assert empty_resp.status_code == 200
    assert empty_resp.json()["apiKeyUsage"] == {
        "window": "1h",
        "usedKeyCount": 0,
        "rows": [],
        "streamSlots": {"status": "unavailable", "slotCount": 0, "keyCount": 0, "unlistedKeys": []},
    }

    async with SessionLocal() as session:
        await AccountsRepository(session).upsert(_make_account("acc_ku", "ku@example.com"))
        usage_repo = UsageRepository(session)
        await usage_repo.add_entry("acc_ku", 20.0, window="primary", recorded_at=fixed_now - timedelta(minutes=5))
        await usage_repo.add_entry(
            "acc_ku",
            40.0,
            window="secondary",
            recorded_at=fixed_now - timedelta(minutes=2),
            reset_at=naive_utc_to_epoch(fixed_now + timedelta(days=3)),
            window_minutes=10080,
        )

        def _key(key_id: str, name: str) -> ApiKey:
            return ApiKey(
                id=key_id,
                name=name,
                key_hash=f"hash_{key_id}",
                key_prefix=f"sk_{key_id[:6]}",
                is_active=True,
            )

        keys: list[ApiKey] = [
            _key("key_01_mixed", "Mixed Status Key"),
            _key("key_02_tie_high_tok", "Tie High Tokens"),
            _key("key_03_tie_a", "Tie Alpha"),
            _key("key_04_tie_b", "Tie Beta"),
            _key("key_05_null_cached", "Null Cached Key"),
            _key("key_06_unnamed", ""),
            _key("key_07_source_only", "Model Source Key"),
            _key("key_27_old_30d", "Old 30d Key"),
        ]
        for idx in range(8, 27):  # 19 more active keys in 7d -> 26 total active in 7d
            keys.append(_key(f"key_{idx:02d}_extra", f"Extra Key {idx:02d}"))
        session.add_all(keys)
        await session.flush()

        def _row(
            req_id: str,
            *,
            api_key_id: str | None,
            requested_at: datetime,
            status: str = "success",
            input_tokens: int | None = 100,
            output_tokens: int | None = 50,
            cached_input_tokens: int | None = 0,
            reasoning_tokens: int | None = None,
            account_id: str | None = "acc_ku",
            source: str = "codex",
            request_kind: str = "request",
            deleted_at: datetime | None = None,
        ) -> RequestLog:
            return RequestLog(
                account_id=account_id,
                api_key_id=api_key_id,
                request_id=req_id,
                model="gpt-5.1",
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cached_input_tokens=cached_input_tokens,
                reasoning_tokens=reasoning_tokens,
                status=status,
                error_code="upstream_error" if status == "error" else None,
                source=source,
                request_kind=request_kind,
                requested_at=requested_at,
                deleted_at=deleted_at,
            )

        logs: list[RequestLog] = [
            # key_01_mixed: 2 rows in 30m (success, cancelled) + 1 row at 45m (error) =>
            # 30m: requestCount=2, errorCount=0; 1h/4h/8h: requestCount=3, errorCount=1, cached=30
            _row(
                "ku_m1",
                api_key_id="key_01_mixed",
                requested_at=fixed_now - timedelta(minutes=10),
                status="success",
                input_tokens=100,
                output_tokens=40,
                cached_input_tokens=20,
            ),
            _row(
                "ku_m2",
                api_key_id="key_01_mixed",
                requested_at=fixed_now - timedelta(minutes=20),
                status="cancelled",
                input_tokens=50,
                output_tokens=10,
                cached_input_tokens=10,
            ),
            _row(
                "ku_m3",
                api_key_id="key_01_mixed",
                requested_at=fixed_now - timedelta(minutes=45),
                status="error",
                input_tokens=10,
                output_tokens=0,
                cached_input_tokens=None,
            ),
            # key_02_tie_high_tok: 2 requests in 4h (600 tokens)
            _row(
                "ku_t1",
                api_key_id="key_02_tie_high_tok",
                requested_at=fixed_now - timedelta(hours=2),
                input_tokens=200,
                output_tokens=100,
            ),
            _row(
                "ku_t2",
                api_key_id="key_02_tie_high_tok",
                requested_at=fixed_now - timedelta(hours=2, minutes=15),
                input_tokens=200,
                output_tokens=100,
            ),
            # key_03_tie_a and key_04_tie_b: both 2 requests, 300 tokens -> tie-break apiKeyId ASC
            _row(
                "ku_ta1",
                api_key_id="key_03_tie_a",
                requested_at=fixed_now - timedelta(hours=2, minutes=30),
                input_tokens=100,
                output_tokens=50,
            ),
            _row(
                "ku_ta2",
                api_key_id="key_03_tie_a",
                requested_at=fixed_now - timedelta(hours=3),
                input_tokens=100,
                output_tokens=50,
            ),
            _row(
                "ku_tb1",
                api_key_id="key_04_tie_b",
                requested_at=fixed_now - timedelta(hours=2, minutes=30),
                input_tokens=100,
                output_tokens=50,
            ),
            _row(
                "ku_tb2",
                api_key_id="key_04_tie_b",
                requested_at=fixed_now - timedelta(hours=3),
                input_tokens=100,
                output_tokens=50,
            ),
            # key_05_null_cached: 2 requests all NULL cached_input_tokens => cachedInputTokens=0
            _row(
                "ku_nc1",
                api_key_id="key_05_null_cached",
                requested_at=fixed_now - timedelta(hours=2, minutes=30),
                input_tokens=80,
                output_tokens=20,
                cached_input_tokens=None,
            ),
            _row(
                "ku_nc2",
                api_key_id="key_05_null_cached",
                requested_at=fixed_now - timedelta(hours=3),
                input_tokens=80,
                output_tokens=20,
                cached_input_tokens=None,
            ),
            # key_06_unnamed: empty name => "(unnamed)"
            _row(
                "ku_un1",
                api_key_id="key_06_unnamed",
                requested_at=fixed_now - timedelta(hours=3, minutes=15),
                input_tokens=70,
                output_tokens=30,
            ),
            # key_07_source_only: model-source log with account_id=None, reasoning_tokens fallback
            _row(
                "ku_src1",
                api_key_id="key_07_source_only",
                requested_at=fixed_now - timedelta(hours=3, minutes=15),
                account_id=None,
                source="model_source",
                input_tokens=60,
                output_tokens=None,
                reasoning_tokens=15,
                cached_input_tokens=5,
            ),
            # key_27_old_30d: outside 8h window even when overview timeframe=30d
            _row(
                "ku_old1",
                api_key_id="key_27_old_30d",
                requested_at=fixed_now - timedelta(hours=10),
                input_tokens=500,
                output_tokens=500,
            ),
            # Exclusions: deleted key, keyless, warmup, limit_warmup, soft-deleted
            _row("ku_delkey", api_key_id="deleted_key_missing", requested_at=fixed_now - timedelta(minutes=15)),
            _row("ku_keyless", api_key_id=None, requested_at=fixed_now - timedelta(minutes=15)),
            _row(
                "ku_warmup",
                api_key_id="key_01_mixed",
                requested_at=fixed_now - timedelta(minutes=15),
                request_kind="warmup",
            ),
            _row(
                "ku_lwarmup",
                api_key_id="key_01_mixed",
                requested_at=fixed_now - timedelta(minutes=15),
                request_kind="limit_warmup",
            ),
            _row(
                "ku_softdel",
                api_key_id="key_01_mixed",
                requested_at=fixed_now - timedelta(minutes=15),
                deleted_at=fixed_now - timedelta(minutes=5),
            ),
        ]
        for idx in range(8, 27):
            # Place extra keys at 5h ago so 4h drops them and 8h includes them (26 total > 25 cap)
            logs.append(
                _row(
                    f"ku_extra_{idx}",
                    api_key_id=f"key_{idx:02d}_extra",
                    requested_at=fixed_now - timedelta(hours=5),
                    input_tokens=20 + idx,
                    output_tokens=10,
                )
            )
        session.add_all(logs)
        await session.commit()

    full_8h = await async_client.get(
        "/api/dashboard/overview", params={"timeframe": "7d", "weeklyPace": "true", "apiKeyWindow": "8h"}
    )
    lite_8h = await async_client.get(
        "/api/dashboard/overview", params={"timeframe": "7d", "weeklyPace": "false", "apiKeyWindow": "8h"}
    )
    assert full_8h.status_code == 200
    assert lite_8h.status_code == 200
    assert lite_8h.json()["weeklyCreditPace"] is None
    assert full_8h.json()["apiKeyUsage"] == lite_8h.json()["apiKeyUsage"]

    usage_8h = lite_8h.json()["apiKeyUsage"]
    assert usage_8h["window"] == "8h"
    assert usage_8h["usedKeyCount"] == 26
    rows_8h = usage_8h["rows"]
    assert len(rows_8h) == 25
    assert set(rows_8h[0].keys()) == {
        "apiKeyId",
        "name",
        "requestCount",
        "errorCount",
        "totalTokens",
        "cachedInputTokens",
        "lastRequestAt",
        "limits",
        "streamSlots",
        "oldestSlotAcquiredAt",
        "clientApps",
    }

    assert rows_8h[0] == {
        "apiKeyId": "key_01_mixed",
        "name": "Mixed Status Key",
        "requestCount": 3,
        "errorCount": 1,
        "totalTokens": 210,
        "cachedInputTokens": 30,
        "lastRequestAt": "2026-04-15T10:35:00Z",
        "limits": [],
        "streamSlots": 0,
        "oldestSlotAcquiredAt": None,
        "clientApps": [],
    }
    assert [r["apiKeyId"] for r in rows_8h[1:5]] == [
        "key_02_tie_high_tok",
        "key_03_tie_a",
        "key_04_tie_b",
        "key_05_null_cached",
    ]
    assert rows_8h[4]["cachedInputTokens"] == 0
    by_id_8h = {r["apiKeyId"]: r for r in rows_8h}
    assert by_id_8h["key_06_unnamed"]["name"] == "(unnamed)"
    assert by_id_8h["key_07_source_only"] == {
        "apiKeyId": "key_07_source_only",
        "name": "Model Source Key",
        "requestCount": 1,
        "errorCount": 0,
        "totalTokens": 75,
        "cachedInputTokens": 5,
        "lastRequestAt": "2026-04-15T07:30:00Z",
        "limits": [],
        "streamSlots": 0,
        "oldestSlotAcquiredAt": None,
        "clientApps": [],
    }
    assert "deleted_key_missing" not in by_id_8h
    assert "key_27_old_30d" not in by_id_8h

    # Overview timeframe=30d does NOT widen apiKeyWindow=8h (key_27_old_30d at 10h stays excluded)
    resp_30d_8h = await async_client.get(
        "/api/dashboard/overview", params={"timeframe": "30d", "weeklyPace": "false", "apiKeyWindow": "8h"}
    )
    assert resp_30d_8h.status_code == 200
    assert resp_30d_8h.json()["apiKeyUsage"]["usedKeyCount"] == 26
    assert all(r["apiKeyId"] != "key_27_old_30d" for r in resp_30d_8h.json()["apiKeyUsage"]["rows"])

    # 4h excludes the 19 extra keys at 5h ago
    resp_4h = await async_client.get(
        "/api/dashboard/overview", params={"timeframe": "7d", "weeklyPace": "false", "apiKeyWindow": "4h"}
    )
    assert resp_4h.status_code == 200
    assert resp_4h.json()["apiKeyUsage"]["window"] == "4h"
    assert resp_4h.json()["apiKeyUsage"]["usedKeyCount"] == 7
    assert len(resp_4h.json()["apiKeyUsage"]["rows"]) == 7

    # Default omitted apiKeyWindow is 1h (only key_01_mixed has traffic in last 1h)
    resp_default_1h = await async_client.get(
        "/api/dashboard/overview", params={"timeframe": "7d", "weeklyPace": "false"}
    )
    assert resp_default_1h.status_code == 200
    assert resp_default_1h.json()["apiKeyUsage"]["window"] == "1h"
    assert resp_default_1h.json()["apiKeyUsage"]["usedKeyCount"] == 1
    assert resp_default_1h.json()["apiKeyUsage"]["rows"][0]["requestCount"] == 3
    assert resp_default_1h.json()["apiKeyUsage"]["rows"][0]["errorCount"] == 1

    # 30m narrows further (drops the 45m-old error row)
    resp_30m = await async_client.get(
        "/api/dashboard/overview", params={"timeframe": "7d", "weeklyPace": "false", "apiKeyWindow": "30m"}
    )
    assert resp_30m.status_code == 200
    assert resp_30m.json()["apiKeyUsage"]["window"] == "30m"
    assert resp_30m.json()["apiKeyUsage"]["usedKeyCount"] == 1
    assert resp_30m.json()["apiKeyUsage"]["rows"][0]["requestCount"] == 2
    assert resp_30m.json()["apiKeyUsage"]["rows"][0]["errorCount"] == 0

    # Invalid apiKeyWindow rejected with 422
    resp_invalid = await async_client.get("/api/dashboard/overview", params={"apiKeyWindow": "99h"})
    assert resp_invalid.status_code == 422


@pytest.mark.asyncio
async def test_dashboard_overview_e2e_model_source_request_appears_in_logs_and_key_usage(
    async_client,
    db_setup,
):
    from aiohttp import web

    from tests.integration.model_source_helpers import (
        _create_model_source,
        _enable_api_key_auth,
        stub_source_upstreams,
    )

    await _enable_api_key_auth(async_client)

    async def handler(_request: web.Request) -> web.Response:
        return web.json_response(
            {
                "id": "chatcmpl_e2e_overview",
                "object": "chat.completion",
                "created": 1,
                "model": "e2e-overview-model",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "done"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 40,
                    "completion_tokens": 25,
                    "prompt_tokens_details": {"cached_tokens": 8},
                    "completion_tokens_details": {"reasoning_tokens": 11},
                },
            }
        )

    async with stub_source_upstreams() as start:
        base_url = await start(handler)
        source_id = await _create_model_source(
            async_client,
            name="e2e-overview-src",
            model="e2e-overview-model",
            base_url=base_url,
            raw_metadata_json='{"supports_reasoning": true}',
        )
        created = await async_client.post(
            "/api/api-keys/",
            json={"name": "E2E Overview Key", "assignedSourceIds": [source_id]},
        )
        assert created.status_code == 200
        key_id = created.json()["id"]
        raw_key = created.json()["key"]

        proxy_resp = await async_client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {raw_key}"},
            json={
                "model": "e2e-overview-model",
                "messages": [{"role": "user", "content": "hello"}],
                "reasoning_effort": "high",
            },
        )
        assert proxy_resp.status_code == 200

    logs_resp = await async_client.get("/api/request-logs", params={"limit": 10})
    assert logs_resp.status_code == 200
    [entry] = logs_resp.json()["requests"]
    assert entry["model"] == "e2e-overview-model"
    assert entry["apiKeyId"] == key_id

    overview_resp = await async_client.get("/api/dashboard/overview", params={"timeframe": "1d", "weeklyPace": "false"})
    assert overview_resp.status_code == 200
    overview_usage = overview_resp.json()["apiKeyUsage"]
    last_request_at = overview_usage["rows"][0].pop("lastRequestAt")
    assert datetime.fromisoformat(last_request_at) == datetime.fromisoformat(entry["requestedAt"])
    assert overview_usage == {
        "window": "1h",
        "usedKeyCount": 1,
        "rows": [
            {
                "apiKeyId": key_id,
                "name": "E2E Overview Key",
                "requestCount": 1,
                "errorCount": 0,
                "totalTokens": 65,
                "cachedInputTokens": 8,
                "limits": [],
                "streamSlots": 0,
                "oldestSlotAcquiredAt": None,
                "clientApps": ["api_client"],
            }
        ],
        "streamSlots": {"status": "unavailable", "slotCount": 0, "keyCount": 0, "unlistedKeys": []},
    }


@pytest.mark.asyncio
async def test_api_key_usage_query_plan_uses_time_bounded_ranges_after_analyze(db_setup):
    from sqlalchemy import text
    from sqlalchemy.dialects import postgresql

    from app.db.models import ApiKey, RequestLog
    from app.modules.accounts.usage_time_rollup import run_hourly_fold_pass
    from app.modules.accounts.usage_time_rollup_read import build_api_key_usage_window_stmt

    fixed_now = datetime(2026, 4, 30, 10, 45, 0)
    since = fixed_now - timedelta(days=30)

    async with SessionLocal() as session:
        session.add_all(
            [
                ApiKey(id=f"qp_key_{i}", name=f"QP Key {i}", key_hash=f"h_{i}", key_prefix=f"sk_{i}", is_active=True)
                for i in range(10)
            ]
        )
        await session.flush()
        # Bulk 30-day history (folded) + leading partial hour + trailing raw tail
        batch: list[RequestLog] = []
        for idx in range(300):
            ts = since + timedelta(hours=2 + idx * 2)
            if ts >= fixed_now - timedelta(hours=3):
                continue
            batch.append(
                RequestLog(
                    account_id=None,
                    api_key_id=f"qp_key_{idx % 10}",
                    request_id=f"qp_hist_{idx}",
                    model="gpt-5.1",
                    input_tokens=10,
                    output_tokens=5,
                    status="success",
                    requested_at=ts,
                )
            )
        batch.append(
            RequestLog(
                account_id=None,
                api_key_id="qp_key_0",
                request_id="qp_head",
                model="gpt-5.1",
                input_tokens=10,
                output_tokens=5,
                status="success",
                requested_at=since + timedelta(minutes=5),
            )
        )
        batch.append(
            RequestLog(
                account_id=None,
                api_key_id="qp_key_1",
                request_id="qp_tail",
                model="gpt-5.1",
                input_tokens=10,
                output_tokens=5,
                status="success",
                requested_at=fixed_now - timedelta(minutes=15),
            )
        )
        session.add_all(batch)
        await session.commit()

    await run_hourly_fold_pass(now=fixed_now)

    async with SessionLocal() as session:
        if session.get_bind().dialect.name == "sqlite":
            await session.execute(text("ANALYZE"))
        stmt = build_api_key_usage_window_stmt(session, since, fixed_now, limit=25)
        pg_sql = str(stmt.compile(dialect=postgresql.dialect()))
        assert "CASE WHEN" in pg_sql
        assert "sum((" not in pg_sql.lower()

        if session.get_bind().dialect.name == "sqlite":
            compiled = stmt.compile(
                dialect=session.get_bind().dialect,
                compile_kwargs={"literal_binds": True},
            )
            plan_rows = (await session.execute(text(f"EXPLAIN QUERY PLAN {compiled}"))).all()
            plan_text = "\n".join(str(row[-1]) for row in plan_rows)
            folded_lines = [line for line in plan_text.splitlines() if "request_usage_hourly_rollups" in line]
            assert len(folded_lines) == 1, plan_text
            assert (
                "SEARCH request_usage_hourly_rollups" in folded_lines[0]
                and "bucket_epoch>" in folded_lines[0]
                and "bucket_epoch<" in folded_lines[0]
            ), plan_text
            assert "idx_logs_live_api_key" not in plan_text, plan_text
            request_log_lines = [line for line in plan_text.splitlines() if "request_logs" in line]
            # The per-key latest-request lookup runs once (materialized CTE) on the key/time index.
            lookup_lines = [line for line in request_log_lines if "(api_key_id=?" in line]
            assert lookup_lines == [
                "SEARCH request_logs USING INDEX idx_logs_api_key_time "
                "(api_key_id=? AND requested_at>? AND requested_at<?)"
            ], plan_text
            assert plan_text.count("CORRELATED SCALAR SUBQUERY") == 1, plan_text
            assert "MATERIALIZE api_key_usage_candidates" in plan_text, plan_text
            raw_lines = [line for line in request_log_lines if line not in lookup_lines]
            assert len(raw_lines) == 2, plan_text
            assert all(
                "SEARCH request_logs" in line and "requested_at>" in line and "requested_at<" in line
                for line in raw_lines
            ), plan_text


@pytest.mark.asyncio
async def test_dashboard_overview_api_key_usage_clamps_negative_cached_and_total_tokens_before_and_after_fold(
    async_client,
    monkeypatch,
):
    from app.modules.accounts.usage_time_rollup import run_hourly_fold_pass

    fixed_now = datetime(2026, 5, 11, 14, 30, 0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)
    monkeypatch.setattr("app.modules.accounts.usage_time_rollup.utcnow", lambda: fixed_now)

    async with SessionLocal() as session:
        session.add_all(
            [
                ApiKey(id="ku_neg_cache", name="Clamped Cache Key", key_hash="h_neg_cache", key_prefix="sk-neg"),
                ApiKey(id="ku_ctrl_total", name="Control Key", key_hash="h_ctrl_total", key_prefix="sk-ctrl"),
                ApiKey(id="ku_neg_total", name="Negative Total Key", key_hash="h_neg_total", key_prefix="sk-negtot"),
            ]
        )
        session.add_all(
            [
                RequestLog(
                    account_id=None,
                    api_key_id="ku_neg_cache",
                    request_id="neg_cache_1",
                    model="gpt-5.1",
                    input_tokens=100,
                    output_tokens=20,
                    cached_input_tokens=-5,
                    status="success",
                    requested_at=fixed_now - timedelta(hours=5),
                ),
                RequestLog(
                    account_id=None,
                    api_key_id="ku_neg_cache",
                    request_id="neg_cache_2",
                    model="gpt-5.1",
                    input_tokens=100,
                    output_tokens=30,
                    cached_input_tokens=40,
                    status="success",
                    requested_at=fixed_now - timedelta(hours=5, minutes=10),
                ),
                RequestLog(
                    account_id=None,
                    api_key_id="ku_neg_cache",
                    request_id="neg_cache_3",
                    model="gpt-5.1",
                    input_tokens=60,
                    output_tokens=10,
                    cached_input_tokens=999,
                    status="success",
                    requested_at=fixed_now - timedelta(minutes=15),
                ),
                # Control key with 1 request and positive total=4
                RequestLog(
                    account_id=None,
                    api_key_id="ku_ctrl_total",
                    request_id="ctrl_total_1",
                    model="gpt-5.1",
                    input_tokens=2,
                    output_tokens=2,
                    cached_input_tokens=0,
                    status="success",
                    requested_at=fixed_now - timedelta(hours=6),
                ),
                # Malformed subscription usage row yielding net total=-2 -> must floor to 0 before & after fold
                RequestLog(
                    account_id=None,
                    api_key_id="ku_neg_total",
                    request_id="neg_total_1",
                    model="gpt-5.1",
                    input_tokens=1,
                    output_tokens=-3,
                    cached_input_tokens=0,
                    status="success",
                    requested_at=fixed_now - timedelta(hours=6),
                ),
            ]
        )
        await session.commit()

    before = await async_client.get("/api/dashboard/overview?timeframe=7d&weeklyPace=false&apiKeyWindow=8h")
    assert before.status_code == 200
    before_json = before.json()
    assert before_json["apiKeyUsage"] == {
        "window": "8h",
        "usedKeyCount": 3,
        "rows": [
            {
                "apiKeyId": "ku_neg_cache",
                "name": "Clamped Cache Key",
                "requestCount": 3,
                "errorCount": 0,
                "totalTokens": 320,
                "cachedInputTokens": 100,
                "lastRequestAt": "2026-05-11T14:15:00Z",
                "limits": [],
                "streamSlots": 0,
                "oldestSlotAcquiredAt": None,
                "clientApps": [],
            },
            {
                "apiKeyId": "ku_ctrl_total",
                "name": "Control Key",
                "requestCount": 1,
                "errorCount": 0,
                "totalTokens": 4,
                "cachedInputTokens": 0,
                "lastRequestAt": "2026-05-11T08:30:00Z",
                "limits": [],
                "streamSlots": 0,
                "oldestSlotAcquiredAt": None,
                "clientApps": [],
            },
            {
                "apiKeyId": "ku_neg_total",
                "name": "Negative Total Key",
                "requestCount": 1,
                "errorCount": 0,
                "totalTokens": 0,
                "cachedInputTokens": 0,
                "lastRequestAt": "2026-05-11T08:30:00Z",
                "limits": [],
                "streamSlots": 0,
                "oldestSlotAcquiredAt": None,
                "clientApps": [],
            },
        ],
        "streamSlots": {"status": "unavailable", "slotCount": 0, "keyCount": 0, "unlistedKeys": []},
    }

    await run_hourly_fold_pass(now=fixed_now)
    after = await async_client.get("/api/dashboard/overview?timeframe=7d&weeklyPace=false&apiKeyWindow=8h")
    assert after.status_code == 200
    assert after.json()["apiKeyUsage"] == before_json["apiKeyUsage"]


def _recency_log(
    req_id: str,
    api_key_id: str,
    requested_at: datetime,
    *,
    request_kind: str = "request",
    deleted_at: datetime | None = None,
) -> RequestLog:
    return RequestLog(
        account_id=None,
        api_key_id=api_key_id,
        request_id=req_id,
        model="gpt-5.1",
        input_tokens=10,
        output_tokens=5,
        status="success",
        request_kind=request_kind,
        deleted_at=deleted_at,
        requested_at=requested_at,
    )


@pytest.mark.asyncio
async def test_dashboard_overview_api_key_usage_ranks_by_latest_qualifying_request(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.modules.accounts.usage_time_rollup import run_hourly_fold_pass

    fixed_now = datetime(2026, 4, 15, 10, 45, 0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)

    async with SessionLocal() as session:
        busy_ids = [f"busy_{i:02d}" for i in range(25)]
        session.add_all(
            [
                ApiKey(id=key_id, name=key_id, key_hash=f"h_{key_id}", key_prefix=key_id[:6], is_active=True)
                for key_id in busy_ids
            ]
            + [ApiKey(id="fresh", name="Fresh", key_hash="h_fresh", key_prefix="fresh", is_active=True)]
        )
        await session.flush()
        logs: list[RequestLog] = []
        for i, key_id in enumerate(busy_ids):
            # busy_00 is the most recent busy key; busy_01/busy_02 tie on their latest request.
            last = fixed_now - timedelta(hours=5, minutes=5 * (1 if i == 2 else i))
            count = 4 if i == 2 else 3
            logs.extend(_recency_log(f"{key_id}_{n}", key_id, last - timedelta(minutes=n)) for n in range(count))
        # A newer warmup and a newer soft-deleted request must not promote busy_23.
        logs.append(_recency_log("busy_23_warm", "busy_23", fixed_now - timedelta(minutes=1), request_kind="warmup"))
        logs.append(
            _recency_log(
                "busy_23_del", "busy_23", fixed_now - timedelta(minutes=2), deleted_at=fixed_now - timedelta(minutes=1)
            )
        )
        logs.append(_recency_log("fresh_0", "fresh", fixed_now - timedelta(minutes=10)))
        session.add_all(logs)
        await session.commit()

    before = await async_client.get("/api/dashboard/overview", params={"weeklyPace": "false", "apiKeyWindow": "8h"})
    assert before.status_code == 200
    usage = before.json()["apiKeyUsage"]
    assert usage["usedKeyCount"] == 26
    ids = [row["apiKeyId"] for row in usage["rows"]]
    assert len(ids) == 25
    assert ids[0] == "fresh"
    assert usage["rows"][0]["requestCount"] == 1
    assert usage["rows"][0]["lastRequestAt"] == "2026-04-15T10:35:00Z"
    assert ids[1:4] == ["busy_00", "busy_02", "busy_01"]
    assert ids[-1] == "busy_23"
    assert "busy_24" not in ids

    await run_hourly_fold_pass(now=fixed_now)
    after = await async_client.get("/api/dashboard/overview", params={"weeklyPace": "false", "apiKeyWindow": "8h"})
    assert after.status_code == 200
    assert after.json()["apiKeyUsage"] == usage


@pytest.mark.asyncio
async def test_dashboard_overview_api_key_usage_drops_key_without_qualifying_raw_request(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    from sqlalchemy import update

    from app.modules.accounts.usage_time_rollup import run_hourly_fold_pass

    fixed_now = datetime(2026, 4, 15, 10, 45, 0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)

    async with SessionLocal() as session:
        session.add_all(
            [
                ApiKey(id="drained", name="Drained", key_hash="h_drained", key_prefix="drain", is_active=True),
                ApiKey(id="live", name="Live", key_hash="h_live", key_prefix="live", is_active=True),
            ]
        )
        await session.flush()
        session.add_all(
            [
                _recency_log("drained_0", "drained", fixed_now - timedelta(hours=5)),
                _recency_log("drained_1", "drained", fixed_now - timedelta(hours=5, minutes=10)),
                _recency_log("live_0", "live", fixed_now - timedelta(hours=5)),
            ]
        )
        await session.commit()

    await run_hourly_fold_pass(now=fixed_now)

    # A committed account-deletion chunk soft-deletes raw rows before the rollups are finalized.
    async with SessionLocal() as session:
        await session.execute(update(RequestLog).where(RequestLog.api_key_id == "drained").values(deleted_at=fixed_now))
        await session.commit()

    resp = await async_client.get("/api/dashboard/overview", params={"weeklyPace": "false", "apiKeyWindow": "8h"})
    assert resp.status_code == 200
    usage = resp.json()["apiKeyUsage"]
    assert usage["usedKeyCount"] == 1
    assert [row["apiKeyId"] for row in usage["rows"]] == ["live"]
    assert usage["rows"][0]["lastRequestAt"] == "2026-04-15T05:45:00Z"


async def _overview_with_selects(async_client, params: dict[str, str], column: str) -> tuple[dict, int]:
    from sqlalchemy import event

    from app.db.session import engine

    statements: list[str] = []

    def _capture(_conn, _cursor, statement, _parameters, _context, _executemany):
        statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", _capture)
    try:
        response = await async_client.get("/api/dashboard/overview", params=params)
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", _capture)
    assert response.status_code == 200, response.text
    selects = [s for s in statements if s.lstrip().upper().startswith("SELECT") and column in s]
    return response.json(), len(selects)


@pytest.mark.asyncio
async def test_dashboard_overview_api_key_usage_rows_carry_limits(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    from sqlalchemy import select

    from app.db.models import ApiKeyLimit, LimitType, LimitWindow

    fixed_now = datetime(2026, 4, 15, 10, 45, 0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)
    params = {"weeklyPace": "false", "apiKeyWindow": "1h"}

    # No traffic: the limits table is never read.
    payload, limit_selects = await _overview_with_selects(async_client, params, "api_key_limits")
    assert payload["apiKeyUsage"]["rows"] == []
    assert limit_selects == 0

    def _limit(key_id: str, window: LimitWindow, current: int, reset_at: datetime, model: str | None = None):
        return ApiKeyLimit(
            api_key_id=key_id,
            limit_type=LimitType.TOTAL_TOKENS,
            limit_window=window,
            max_value=100,
            current_value=current,
            model_filter=model,
            reset_at=reset_at,
        )

    async with SessionLocal() as session:
        session.add_all(
            [
                ApiKey(id="limited", name="Limited", key_hash="h_limited", key_prefix="limit", is_active=True),
                ApiKey(id="filtered", name="Filtered", key_hash="h_filtered", key_prefix="filte", is_active=True),
                ApiKey(id="open", name="Open", key_hash="h_open", key_prefix="open0", is_active=True),
            ]
        )
        await session.flush()
        session.add_all(
            [
                _limit("limited", LimitWindow.DAILY, 95, fixed_now + timedelta(hours=3)),
                _limit("limited", LimitWindow.WEEKLY, 70, fixed_now - timedelta(seconds=1)),
                _limit("filtered", LimitWindow.DAILY, 60, fixed_now, model="model-alpha"),
                _limit("filtered", LimitWindow.DAILY, 10, fixed_now + timedelta(seconds=1), model="model-beta"),
                _recency_log("limited_0", "limited", fixed_now - timedelta(minutes=1)),
                _recency_log("filtered_0", "filtered", fixed_now - timedelta(minutes=2)),
                _recency_log("open_0", "open", fixed_now - timedelta(minutes=3)),
            ]
        )
        await session.commit()

    payload, limit_selects = await _overview_with_selects(async_client, params, "api_key_limits")
    assert limit_selects == 1
    rows = {row["apiKeyId"]: row for row in payload["apiKeyUsage"]["rows"]}
    assert list(rows) == ["limited", "filtered", "open"]

    def _summary(row: dict) -> set[tuple]:
        return {(r["limitWindow"], r["modelFilter"], r["currentValue"], r["maxValue"]) for r in row["limits"]}

    # Weekly window expired one second ago: reported as reset without touching the row.
    assert _summary(rows["limited"]) == {("daily", None, 95, 100), ("weekly", None, 0, 100)}
    # resetAt equal to and after now: the stored counter stands.
    assert _summary(rows["filtered"]) == {("daily", "model-alpha", 60, 100), ("daily", "model-beta", 10, 100)}
    assert rows["open"]["limits"] == []
    limited_daily = next(r for r in rows["limited"]["limits"] if r["limitWindow"] == "daily")
    assert limited_daily["limitType"] == "total_tokens"
    assert limited_daily["resetAt"] == "2026-04-15T13:45:00Z"

    async with SessionLocal() as session:
        stored = (await session.execute(select(ApiKeyLimit).where(ApiKeyLimit.api_key_id == "limited"))).scalars().all()
        assert sorted(limit.current_value for limit in stored) == [70, 95]
        assert fixed_now - timedelta(seconds=1) in {limit.reset_at for limit in stored}


def _app_log(req_id: str, api_key_id: str, requested_at: datetime, useragent: str | None, **overrides) -> RequestLog:
    log = _recency_log(req_id, api_key_id, requested_at, **overrides)
    log.useragent = useragent
    return log


@pytest.mark.asyncio
async def test_dashboard_overview_api_key_usage_rows_carry_client_apps(
    async_client,
    db_setup,
    monkeypatch: pytest.MonkeyPatch,
):
    fixed_now = datetime(2026, 4, 15, 10, 45, 0)
    since = fixed_now - timedelta(hours=1)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)
    params = {"weeklyPace": "false", "apiKeyWindow": "1h"}

    # No listed key: request logs are not searched for apps.
    payload, app_selects = await _overview_with_selects(async_client, params, "request_logs.useragent")
    assert payload["apiKeyUsage"]["rows"] == []
    assert app_selects == 0

    phone = "Codex Desktop/0.179.0 (Mac OS 27.2.1; arm64) unknown (codex_chatgpt_ios_remote; 1.2026.342)"
    desktop_old = "Codex Desktop/0.178.0 (Windows 10.0.1; x86_64) unknown (Codex Desktop; 1.0)"
    desktop_new = "Codex Desktop/0.179.0 (Windows 10.0.1; x86_64) unknown (Codex Desktop; 1.1)"
    recent = fixed_now - timedelta(minutes=5)
    source_log = _app_log("mixed_source", "mixed", recent, phone)
    source_log.model_source_id = "src_1"

    async with SessionLocal() as session:
        session.add_all(
            [
                ApiKey(id=key_id, name=key_id, key_hash=f"h_{key_id}", key_prefix=key_id[:5], is_active=True)
                for key_id in ("mixed", "tied", "silent")
            ]
        )
        await session.flush()
        session.add_all(
            [
                # Two versions of one app merge, and the window includes its first instant.
                _app_log("mixed_d1", "mixed", recent, desktop_old),
                _app_log("mixed_d2", "mixed", recent, desktop_new),
                _app_log("mixed_start", "mixed", since, "Mozilla/5.0"),
                source_log,
                *[_app_log(f"mixed_p{i}", "mixed", recent, phone) for i in range(3)],
                # Outside the half-open window, or never counted as usage.
                _app_log("mixed_before", "mixed", since - timedelta(seconds=1), "opencode/1.0"),
                _app_log("mixed_end", "mixed", fixed_now, "claude-cli/2.0"),
                _app_log("mixed_warm", "mixed", recent, "curl/8.0", request_kind="warmup"),
                _app_log("mixed_deleted", "mixed", recent, "codex-tui/1.0", deleted_at=fixed_now),
                # Equal counts fall back to the code.
                _app_log("tied_vs", "tied", recent, "codex_vscode/1.0 (Windows 10; x86_64) unknown (VS Code; 1.0)"),
                _app_log("tied_other", "tied", recent, "secret-tool/9.9 (host-42)"),
                _app_log("tied_curl", "tied", recent, "curl/8.0"),
                _app_log("silent_null", "silent", recent, None),
                _app_log("silent_blank", "silent", recent, "  "),
            ]
        )
        await session.commit()

    payload, app_selects = await _overview_with_selects(async_client, params, "request_logs.useragent")
    assert app_selects == 1
    apps = {row["apiKeyId"]: row["clientApps"] for row in payload["apiKeyUsage"]["rows"]}
    assert apps == {
        "mixed": ["codex_mobile", "codex_app", "browser"],
        "tied": ["api_client", "codex_vscode", "other"],
        "silent": [],
    }
    assert "secret-tool" not in str(payload)


# --- API key stream slots (live, ring-heartbeat aggregated) ---


def _epoch(value: datetime) -> float:
    from datetime import timezone

    return value.replace(tzinfo=timezone.utc).timestamp()


def _slot_payload(sampled_at: datetime, keys: dict[str, tuple[int, datetime]]) -> str:
    import json

    return json.dumps(
        {"v": 1, "sampled_at": _epoch(sampled_at), "keys": {k: [c, _epoch(t)] for k, (c, t) in keys.items()}}
    )


async def _seed_ring(members: list[tuple[str, datetime, str | None]]) -> None:
    from sqlalchemy import delete

    from app.db.models import BridgeRingMember

    async with SessionLocal() as session:
        await session.execute(delete(BridgeRingMember))
        for instance_id, heartbeat_at, inflight_json in members:
            session.add(
                BridgeRingMember(
                    instance_id=instance_id,
                    registered_at=heartbeat_at,
                    last_heartbeat_at=heartbeat_at,
                    inflight_json=inflight_json,
                )
            )
        await session.commit()


async def _seed_keys(key_ids: list[str]) -> None:
    async with SessionLocal() as session:
        for key_id in key_ids:
            session.add(ApiKey(id=key_id, name=f"Name {key_id}", key_hash=f"hash-{key_id}", key_prefix="sk-t"))
        await session.commit()


async def _stream_slots(async_client) -> dict:
    response = await async_client.get("/api/dashboard/overview", params={"timeframe": "7d", "weeklyPace": "false"})
    assert response.status_code == 200, response.text
    return response.json()["apiKeyUsage"]


@pytest.mark.asyncio
async def test_dashboard_overview_stream_slots_sum_fresh_replicas_and_report_states(
    async_client, db_setup, monkeypatch: pytest.MonkeyPatch
):
    fixed_now = datetime(2026, 12, 18, 10, 0, 0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)
    async with SessionLocal() as session:
        await AccountsRepository(session).upsert(_make_account("acc_slots", "slots@example.com"))
    await _seed_keys(["key_listed", "key_live_only"])
    async with SessionLocal() as session:
        await RequestLogsRepository(session).add_log(
            account_id="acc_slots",
            request_id="req_slots_1",
            model="gpt-5.1",
            input_tokens=10,
            output_tokens=5,
            latency_ms=10,
            status="success",
            error_code=None,
            requested_at=fixed_now - timedelta(minutes=5),
            api_key_id="key_listed",
        )

    # No fresh member: no observation, never an authoritative zero.
    await _seed_ring([])
    assert (await _stream_slots(async_client))["streamSlots"] == {
        "status": "unavailable",
        "slotCount": 0,
        "keyCount": 0,
        "unlistedKeys": [],
    }
    # Only a registered member without a sample (or a malformed one) is still unavailable.
    await _seed_ring([("replica-a", fixed_now, None), ("replica-b", fixed_now, "{broken")])
    assert (await _stream_slots(async_client))["streamSlots"]["status"] == "unavailable"

    replica_a = _slot_payload(
        fixed_now,
        {"key_listed": (1, fixed_now - timedelta(minutes=3)), "key_live_only": (2, fixed_now - timedelta(minutes=9))},
    )
    replica_b = _slot_payload(
        fixed_now - timedelta(seconds=10),
        {"key_listed": (2, fixed_now - timedelta(minutes=7)), "key_deleted": (4, fixed_now - timedelta(hours=1))},
    )
    stale = _slot_payload(fixed_now - timedelta(seconds=31), {"key_listed": (9, fixed_now - timedelta(hours=2))})
    await _seed_ring(
        [
            ("replica-a", fixed_now, replica_a),
            ("replica-b", fixed_now - timedelta(seconds=10), replica_b),
            ("replica-old", fixed_now - timedelta(seconds=31), stale),
        ]
    )

    usage = await _stream_slots(async_client)
    row = usage["rows"][0]
    assert row["apiKeyId"] == "key_listed"
    assert row["streamSlots"] == 3
    assert row["oldestSlotAcquiredAt"] == "2026-12-18T09:53:00Z"
    # The deleted key is dropped before totals; the stale replica is ignored.
    assert usage["streamSlots"] == {
        "status": "ok",
        "slotCount": 5,
        "keyCount": 2,
        "unlistedKeys": [
            {
                "apiKeyId": "key_live_only",
                "name": "Name key_live_only",
                "streamSlots": 2,
                "oldestSlotAcquiredAt": "2026-12-18T09:51:00Z",
            }
        ],
    }

    # A fresh member without a usable sample makes the sum visibly partial.
    await _seed_ring([("replica-a", fixed_now, replica_a), ("replica-c", fixed_now, None)])
    partial = (await _stream_slots(async_client))["streamSlots"]
    assert partial["status"] == "partial"
    assert partial["slotCount"] == 3

    # A sample whose key cannot be stored as text is rejected on its own; the request still succeeds.
    surrogate = '{"v":1,"sampled_at":%r,"keys":{"\\ud800":[1,%r]}}' % (_epoch(fixed_now), _epoch(fixed_now))
    await _seed_ring([("replica-a", fixed_now, replica_a), ("replica-bad", fixed_now, surrogate)])
    malformed = (await _stream_slots(async_client))["streamSlots"]
    assert malformed["status"] == "partial"
    assert malformed["slotCount"] == 3

    nul_key = _slot_payload(fixed_now, {"before\x00after": (1, fixed_now)})
    await _seed_ring([("replica-a", fixed_now, replica_a), ("replica-nul", fixed_now, nul_key)])
    with_nul = (await _stream_slots(async_client))["streamSlots"]
    assert with_nul["status"] == "partial"
    assert with_nul["slotCount"] == 3


@pytest.mark.asyncio
async def test_dashboard_overview_stream_slots_order_unlisted_keys_by_the_clamped_time(
    async_client, db_setup, monkeypatch: pytest.MonkeyPatch
):
    fixed_now = datetime(2026, 12, 18, 10, 0, 0, 500000)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)
    await _seed_keys(["key_a", "key_z"])
    # A writer clock running ahead reports acquisitions after the reader's time; both clamp to now.
    ahead = _slot_payload(
        fixed_now,
        {"key_z": (1, fixed_now + timedelta(seconds=1)), "key_a": (1, fixed_now + timedelta(seconds=2))},
    )
    await _seed_ring([("replica-a", fixed_now, ahead)])

    unlisted = (await _stream_slots(async_client))["streamSlots"]["unlistedKeys"]

    assert [entry["apiKeyId"] for entry in unlisted] == ["key_a", "key_z"]
    assert {entry["oldestSlotAcquiredAt"] for entry in unlisted} == {"2026-12-18T10:00:00.500000Z"}


@pytest.mark.asyncio
async def test_dashboard_overview_stream_slots_list_every_live_key_outside_the_activity_rows(
    async_client, db_setup, monkeypatch: pytest.MonkeyPatch
):
    fixed_now = datetime(2026, 12, 18, 10, 0, 0)
    monkeypatch.setattr("app.modules.dashboard.service.utcnow", lambda: fixed_now)
    async with SessionLocal() as session:
        await AccountsRepository(session).upsert(_make_account("acc_many", "many@example.com"))
    historical = [f"key_hist_{i:02d}" for i in range(26)]
    live_only = [f"key_live_{i:02d}" for i in range(26)]
    await _seed_keys(historical + live_only)
    async with SessionLocal() as session:
        logs = RequestLogsRepository(session)
        for i, key_id in enumerate(historical):
            await logs.add_log(
                account_id="acc_many",
                request_id=f"req_many_{i}",
                model="gpt-5.1",
                input_tokens=1,
                output_tokens=1,
                latency_ms=1,
                status="success",
                error_code=None,
                requested_at=fixed_now - timedelta(minutes=50 - i),
                api_key_id=key_id,
            )
    # key_hist_00 is the oldest request, so it ranks #26 and falls outside the top-25 rows.
    keys = {key_id: (1, fixed_now - timedelta(seconds=100 + i)) for i, key_id in enumerate(live_only)}
    keys["key_hist_00"] = (1, fixed_now - timedelta(seconds=10))
    await _seed_ring([("replica-a", fixed_now, _slot_payload(fixed_now, keys))])

    usage = await _stream_slots(async_client)
    assert len(usage["rows"]) == 25
    assert "key_hist_00" not in {row["apiKeyId"] for row in usage["rows"]}
    unlisted = [entry["apiKeyId"] for entry in usage["streamSlots"]["unlistedKeys"]]
    assert unlisted == [*reversed(live_only), "key_hist_00"]
    assert usage["streamSlots"]["keyCount"] == 27


@pytest.mark.asyncio
async def test_dashboard_repository_looks_up_live_key_names_in_bounded_batches(
    db_setup, monkeypatch: pytest.MonkeyPatch
):
    from app.modules.dashboard.repository import DashboardRepository

    await _seed_keys(["k1", "k2", "k3", "k5"])
    async with SessionLocal() as session:
        repo = DashboardRepository(session)
        calls: list[int] = []
        execute = session.execute

        async def _counting_execute(statement, *args, **kwargs):
            calls.append(1)
            return await execute(statement, *args, **kwargs)

        monkeypatch.setattr(session, "execute", _counting_execute)
        names = await repo.api_key_names_for(["k1", "k2", "k3", "k4", "k5"], batch_size=2)
        assert names == {"k1": "Name k1", "k2": "Name k2", "k3": "Name k3", "k5": "Name k5"}
        assert len(calls) == 3
        assert await repo.api_key_names_for([], batch_size=2) == {}
        assert len(calls) == 3


@pytest.mark.asyncio
async def test_dashboard_overview_stream_slots_end_to_end_through_the_real_writer(
    async_client, app_instance, isolated_ring, monkeypatch: pytest.MonkeyPatch
):
    from datetime import timezone

    import app.main as main_module
    from app.dependencies import get_proxy_service_for_app
    from app.modules.proxy._load_balancer.types import AccountConcurrencyCaps
    from app.modules.proxy.ring_membership import RingMembershipService
    from tests.simulation.virtual_time import VirtualClock

    clock = VirtualClock(monotonic_value=1_000.0, epoch_value=_epoch(datetime(2026, 12, 18, 10, 0, 0)))

    def _now() -> datetime:
        return datetime.fromtimestamp(clock.epoch_value, timezone.utc).replace(tzinfo=None)

    monkeypatch.setattr("app.modules.dashboard.service.utcnow", _now)
    monkeypatch.setattr("app.modules.proxy.ring_membership.utcnow", _now)
    balancer = get_proxy_service_for_app(app_instance)._load_balancer
    monkeypatch.setattr(balancer, "_clock", clock)
    ring = RingMembershipService(SessionLocal)
    caps = AccountConcurrencyCaps(response_create_limit=0, stream_limit=0)
    await _seed_keys(["key_e2e"])
    await _seed_ring([])

    async def _publish_a() -> None:
        await isolated_ring(ring, "replica-a", inflight_json=await main_module._ring_inflight_json(app_instance))

    async def _publish_b(keys: dict[str, tuple[int, datetime]]) -> None:
        await isolated_ring(ring, "replica-b", inflight_json=_slot_payload(_now(), keys))

    async def _entry() -> tuple[str, dict | None]:
        slots = (await _stream_slots(async_client))["streamSlots"]
        return slots["status"], next((e for e in slots["unlistedKeys"] if e["apiKeyId"] == "key_e2e"), None)

    t0 = _now()
    lease = await balancer.acquire_account_lease("acc-e2e", kind="stream", concurrency_caps=caps, api_key_id="key_e2e")
    await _publish_a()
    await _publish_b({"key_e2e": (1, t0 - timedelta(seconds=60))})
    status, entry = await _entry()
    assert status == "ok"
    assert entry is not None
    assert entry["streamSlots"] == 2
    assert entry["oldestSlotAcquiredAt"] == "2026-12-18T09:59:00Z"

    await balancer.release_account_lease(lease)
    await _publish_a()
    status, entry = await _entry()
    assert entry is not None
    assert entry["streamSlots"] == 1

    clock.advance(120)
    await _publish_b({})
    lease = await balancer.acquire_account_lease("acc-e2e", kind="stream", concurrency_caps=caps, api_key_id="key_e2e")
    await _publish_a()
    status, entry = await _entry()
    assert status == "ok"
    assert entry is not None
    assert entry["streamSlots"] == 1
    assert entry["oldestSlotAcquiredAt"] == "2026-12-18T10:02:00Z"

    await _publish_b({"key_e2e": (1, _now() - timedelta(seconds=5))})

    async def _broken(_service) -> str:
        raise RuntimeError("snapshot failed")

    with monkeypatch.context() as patch:
        patch.setattr(main_module, "collect_api_key_stream_slots", _broken)
        await _publish_a()
    status, entry = await _entry()
    assert status == "partial"
    assert entry is not None
    assert entry["streamSlots"] == 1

    await _publish_a()
    status, entry = await _entry()
    assert status == "ok"
    assert entry is not None
    assert entry["streamSlots"] == 2
    await balancer.release_account_lease(lease)
