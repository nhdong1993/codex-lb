from __future__ import annotations

import asyncio
import contextlib
import errno
import json
import logging
import socket
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import aiohttp
import pytest
from aiohttp.client_reqrep import ConnectionKey

import app.core.auth.refresh as refresh_module
import app.core.clients.model_fetcher as model_fetcher_module
import app.core.openai.model_refresh_scheduler as scheduler_module
from app.core.openai.model_registry import ModelRegistry, ReasoningLevel, UpstreamModel
from app.core.openai.model_registry_store import EncodedRegistrySnapshot, encode_registry_export
from app.core.upstream_proxy import ResolvedProxyEndpoint, ResolvedUpstreamRoute
from app.db.models import Account, AccountStatus

pytestmark = pytest.mark.unit


def _account(account_id: str = "account-1") -> Account:
    return Account(
        id=account_id,
        email=f"{account_id}@example.test",
        plan_type="team",
        chatgpt_account_id=f"chatgpt-{account_id}",
        access_token_encrypted=b"encrypted-access-token",
        refresh_token_encrypted=b"encrypted-refresh-token",
        id_token_encrypted=b"encrypted-id-token",
        last_refresh=datetime(2026, 1, 1),
        status=AccountStatus.ACTIVE,
    )


def _model(slug: str) -> UpstreamModel:
    return UpstreamModel(
        slug=slug,
        display_name=slug,
        description=f"Model {slug}",
        context_window=128000,
        input_modalities=("text",),
        supported_reasoning_levels=(ReasoningLevel(effort="medium", description="balanced"),),
        default_reasoning_level="medium",
        supports_reasoning_summaries=False,
        support_verbosity=False,
        default_verbosity=None,
        prefer_websockets=False,
        supports_parallel_tool_calls=True,
        supported_in_api=True,
        minimal_client_version=None,
        priority=0,
        available_in_plans=frozenset(),
        raw={},
    )


class _StubAuthManager:
    def __init__(self, _repo: object) -> None:
        pass

    async def ensure_fresh(self, account: Account, *, force: bool = False) -> Account:
        return account


def _route() -> ResolvedUpstreamRoute:
    return ResolvedUpstreamRoute(
        mode="account_bound",
        pool_id="pool_1",
        endpoint=ResolvedProxyEndpoint("ep_1", "http", "proxy.test", 8080),
    )


@pytest.mark.asyncio
async def test_fetch_models_for_plan_marks_transport_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    session = MagicMock()
    session.get.side_effect = aiohttp.ClientError("dns failed")

    monkeypatch.setattr(
        model_fetcher_module,
        "get_codex_version_cache",
        lambda: SimpleNamespace(get_version=AsyncMock(return_value="1.2.3")),
    )

    @contextlib.asynccontextmanager
    async def lease_session():
        yield session

    monkeypatch.setattr(model_fetcher_module, "lease_http_session", lease_session)
    monkeypatch.setattr(
        model_fetcher_module,
        "get_settings",
        lambda: SimpleNamespace(upstream_base_url="https://example.test/backend-api"),
    )

    with pytest.raises(model_fetcher_module.ModelFetchError) as excinfo:
        await model_fetcher_module.fetch_models_for_plan("access-token", "account-1", allow_direct_egress=True)

    exc = excinfo.value
    assert exc.status_code == 0
    assert exc.transport_error is True
    assert "dns failed" in exc.message


@pytest.mark.asyncio
async def test_refresh_access_token_marks_transport_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    session = MagicMock()
    session.post.side_effect = aiohttp.ClientError("dns failed")

    monkeypatch.setattr(
        refresh_module,
        "get_settings",
        lambda: SimpleNamespace(
            token_refresh_timeout_seconds=15.0,
        ),
    )

    with pytest.raises(refresh_module.RefreshError) as excinfo:
        await refresh_module.refresh_access_token("refresh-token", session=session, allow_direct_egress=True)

    exc = excinfo.value
    assert exc.code == "transport_error"
    assert exc.is_permanent is False
    assert exc.transport_error is True
    assert "dns failed" in exc.message


@pytest.mark.asyncio
async def test_refresh_access_token_preserves_transient_dns_classification(monkeypatch: pytest.MonkeyPatch) -> None:
    session = MagicMock()
    session.post.side_effect = socket.gaierror(socket.EAI_AGAIN, "Temporary failure in name resolution")
    monkeypatch.setattr(
        refresh_module,
        "get_settings",
        lambda: SimpleNamespace(
            auth_base_url="https://auth.example.test",
            oauth_client_id="client-id",
            oauth_scope="openid profile",
            token_refresh_timeout_seconds=15.0,
        ),
    )

    with pytest.raises(refresh_module.RefreshError) as exc_info:
        await refresh_module.refresh_access_token("refresh-token", session=session, allow_direct_egress=True)

    assert exc_info.value.transport_error is True
    assert exc_info.value.transport_error_code == "proxy_network_unavailable"
    assert exc_info.value.retryable_same_contract is False
    assert exc_info.value.failed_session is session


@pytest.mark.asyncio
async def test_refresh_access_token_marks_typed_connector_dns_failure_replay_safe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = MagicMock()
    key = ConnectionKey("auth.example.test", 443, True, True, None, None, None)
    session.post.side_effect = aiohttp.ClientConnectorError(
        key,
        socket.gaierror(socket.EAI_AGAIN, "Temporary failure in name resolution"),
    )
    monkeypatch.setattr(
        refresh_module,
        "get_settings",
        lambda: SimpleNamespace(
            auth_base_url="https://auth.example.test",
            oauth_client_id="client-id",
            oauth_scope="openid profile",
            token_refresh_timeout_seconds=15.0,
        ),
    )

    with pytest.raises(refresh_module.RefreshError) as exc_info:
        await refresh_module.refresh_access_token("refresh-token", session=session, allow_direct_egress=True)

    assert exc_info.value.transport_error_code == "proxy_network_unavailable"
    assert exc_info.value.retryable_same_contract is True
    assert exc_info.value.failed_session is session


@pytest.mark.asyncio
async def test_refresh_access_token_network_body_read_failure_is_not_replay_safe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _BodyReadFailureResponse:
        status = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return False

        async def json(self, *, content_type=None):
            del content_type
            raise ValueError("invalid partial JSON")

        async def text(self):
            raise OSError(errno.ENETUNREACH, "Network is unreachable")

    session = MagicMock()
    session.post.return_value = _BodyReadFailureResponse()
    monkeypatch.setattr(
        refresh_module,
        "get_settings",
        lambda: SimpleNamespace(
            auth_base_url="https://auth.example.test",
            oauth_client_id="client-id",
            oauth_scope="openid profile",
            token_refresh_timeout_seconds=15.0,
        ),
    )

    with pytest.raises(refresh_module.RefreshError) as exc_info:
        await refresh_module.refresh_access_token("refresh-token", session=session, allow_direct_egress=True)

    assert exc_info.value.transport_error_code == "proxy_network_unavailable"
    assert exc_info.value.retryable_same_contract is False
    assert exc_info.value.failed_session is session


@pytest.mark.asyncio
async def test_fetch_with_failover_refreshes_http_client_after_transport_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account = _account()
    encryptor = MagicMock()
    encryptor.decrypt.return_value = "access-token"
    expected_models = [_model("gpt-5.4")]

    fetch_models_for_plan = AsyncMock(
        side_effect=[
            scheduler_module.ModelFetchError(0, "temporary dns failure", transport_error=True),
            expected_models,
        ]
    )
    refresh_http_client = AsyncMock()

    monkeypatch.setattr(scheduler_module, "AuthManager", _StubAuthManager)
    monkeypatch.setattr(scheduler_module, "fetch_models_for_plan", fetch_models_for_plan)
    monkeypatch.setattr(scheduler_module, "refresh_http_client", refresh_http_client)

    result = await scheduler_module._fetch_with_failover([account], encryptor, MagicMock())

    assert result is not None
    assert result.models == expected_models
    assert result.account_models == {account.id: (account.plan_type, expected_models)}
    refresh_http_client.assert_awaited_once()
    assert fetch_models_for_plan.await_count == 2
    assert encryptor.decrypt.call_count == 2


@pytest.mark.asyncio
async def test_fetch_models_with_transport_recovery_passes_resolved_route(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account = _account()
    encryptor = MagicMock()
    encryptor.decrypt.return_value = "access-token"
    route = _route()
    expected_models = [_model("gpt-5.4")]
    fetch_models_for_plan = AsyncMock(return_value=expected_models)
    resolve_upstream_route = AsyncMock(return_value=route)

    monkeypatch.setattr(scheduler_module, "fetch_models_for_plan", fetch_models_for_plan)
    monkeypatch.setattr(scheduler_module, "resolve_upstream_route", resolve_upstream_route)

    result = await scheduler_module._fetch_models_with_transport_recovery(
        account,
        encryptor,
        transport_recovery=scheduler_module._TransportRecoveryState(),
    )

    assert result == expected_models
    fetch_models_for_plan.assert_awaited_once_with(
        "access-token",
        "chatgpt-account-1",
        route=route,
        allow_direct_egress=False,
    )
    assert resolve_upstream_route.await_args is not None
    assert resolve_upstream_route.await_args.kwargs["account_id"] == "account-1"


@pytest.mark.asyncio
async def test_fetch_with_failover_refreshes_http_client_after_token_refresh_transport_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account = _account()
    encryptor = MagicMock()
    encryptor.decrypt.return_value = "access-token"
    expected_models = [_model("gpt-5.4")]
    ensure_fresh_calls = 0

    class TransportFailingAuthManager:
        def __init__(self, _repo: object) -> None:
            pass

        async def ensure_fresh(self, account: Account, *, force: bool = False) -> Account:
            nonlocal ensure_fresh_calls
            ensure_fresh_calls += 1
            if ensure_fresh_calls == 1:
                raise scheduler_module.RefreshError(
                    "transport_error",
                    "Transport error during token refresh: dns failed",
                    False,
                    transport_error=True,
                )
            return account

    fetch_models_for_plan = AsyncMock(return_value=expected_models)
    refresh_http_client = AsyncMock()

    monkeypatch.setattr(scheduler_module, "AuthManager", TransportFailingAuthManager)
    monkeypatch.setattr(scheduler_module, "fetch_models_for_plan", fetch_models_for_plan)
    monkeypatch.setattr(scheduler_module, "refresh_http_client", refresh_http_client)

    result = await scheduler_module._fetch_with_failover([account], encryptor, MagicMock())

    assert result is not None
    assert result.models == expected_models
    assert result.account_models == {account.id: (account.plan_type, expected_models)}
    refresh_http_client.assert_awaited_once()
    assert ensure_fresh_calls == 2
    fetch_models_for_plan.assert_awaited_once()


@pytest.mark.asyncio
async def test_fetch_with_failover_attempts_transport_recovery_once_when_retry_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    accounts = [_account("account-1"), _account("account-2")]
    encryptor = MagicMock()
    encryptor.decrypt.return_value = "access-token"

    fetch_models_for_plan = AsyncMock(
        side_effect=[
            scheduler_module.ModelFetchError(0, "temporary dns failure", transport_error=True),
            scheduler_module.ModelFetchError(0, "temporary dns failure", transport_error=True),
            scheduler_module.ModelFetchError(0, "temporary dns failure", transport_error=True),
        ]
    )
    refresh_http_client = AsyncMock()

    monkeypatch.setattr(scheduler_module, "AuthManager", _StubAuthManager)
    monkeypatch.setattr(scheduler_module, "fetch_models_for_plan", fetch_models_for_plan)
    monkeypatch.setattr(scheduler_module, "refresh_http_client", refresh_http_client)

    result = await scheduler_module._fetch_with_failover(accounts, encryptor, MagicMock())

    assert result is None
    refresh_http_client.assert_awaited_once()
    assert fetch_models_for_plan.await_count == 3
    assert encryptor.decrypt.call_count == 3


@pytest.mark.asyncio
async def test_fetch_with_failover_preserves_successful_empty_catalogs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    accounts = [_account("account-1"), _account("account-2")]
    encryptor = MagicMock()
    encryptor.decrypt.return_value = "access-token"
    fetch_models_for_plan = AsyncMock(side_effect=[[], []])

    monkeypatch.setattr(scheduler_module, "AuthManager", _StubAuthManager)
    monkeypatch.setattr(scheduler_module, "fetch_models_for_plan", fetch_models_for_plan)

    result = await scheduler_module._fetch_with_failover(accounts, encryptor, MagicMock())

    assert result is not None
    assert result.models == []
    assert result.account_models == {
        accounts[0].id: (accounts[0].plan_type, []),
        accounts[1].id: (accounts[1].plan_type, []),
    }
    assert fetch_models_for_plan.await_count == 2


@pytest.mark.asyncio
async def test_fetch_with_failover_unions_same_plan_tiers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    accounts = [_account("account-1"), _account("account-2")]
    encryptor = MagicMock()
    encryptor.decrypt.return_value = "access-token"
    first_models = [_model("gpt-5.4")]
    first_models[0].raw["service_tiers"] = [{"slug": "default"}]
    second_models = [_model("gpt-5.4")]
    second_models[0].raw["service_tiers"] = [{"slug": "fast"}]
    second_models[0].raw["additional_speed_tiers"] = ["fast"]

    fetch_models_for_plan = AsyncMock(side_effect=[first_models, second_models])

    monkeypatch.setattr(scheduler_module, "AuthManager", _StubAuthManager)
    monkeypatch.setattr(scheduler_module, "fetch_models_for_plan", fetch_models_for_plan)

    result = await scheduler_module._fetch_with_failover(accounts, encryptor, MagicMock())

    assert result is not None
    assert [model.slug for model in result.models] == ["gpt-5.4"]
    assert result.account_models == {
        accounts[0].id: (accounts[0].plan_type, first_models),
        accounts[1].id: (accounts[1].plan_type, second_models),
    }
    service_tiers = result.models[0].raw["service_tiers"]
    assert isinstance(service_tiers, list)
    assert {tier.get("slug") for tier in service_tiers if isinstance(tier, dict)} == {"default", "fast"}
    assert result.models[0].raw["additional_speed_tiers"] == ["fast"]
    assert fetch_models_for_plan.await_count == 2
    assert [call.args[1] for call in fetch_models_for_plan.await_args_list] == [
        "chatgpt-account-1",
        "chatgpt-account-2",
    ]


@pytest.mark.asyncio
async def test_fetch_with_failover_unions_same_plan_account_specific_model_slug(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    accounts = [_account("account-1"), _account("account-2")]
    encryptor = MagicMock()
    encryptor.decrypt.return_value = "access-token"
    first_models = [_model("gpt-5.4"), _model("private-alpha")]
    second_models = [_model("gpt-5.4")]

    fetch_models_for_plan = AsyncMock(side_effect=[first_models, second_models])

    monkeypatch.setattr(scheduler_module, "AuthManager", _StubAuthManager)
    monkeypatch.setattr(scheduler_module, "fetch_models_for_plan", fetch_models_for_plan)

    result = await scheduler_module._fetch_with_failover(accounts, encryptor, MagicMock())

    assert result is not None
    assert [model.slug for model in result.models] == ["gpt-5.4", "private-alpha"]
    assert result.account_models == {
        accounts[0].id: (accounts[0].plan_type, first_models),
        accounts[1].id: (accounts[1].plan_type, second_models),
    }
    assert fetch_models_for_plan.await_count == 2


@pytest.mark.asyncio
async def test_fetch_with_failover_does_not_warn_after_successful_auth_retry(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    account = _account()
    encryptor = MagicMock()
    encryptor.decrypt.return_value = "access-token"
    expected_models = [_model("gpt-5.4")]

    fetch_models_for_plan = AsyncMock(
        side_effect=[
            scheduler_module.ModelFetchError(401, "expired token"),
            expected_models,
        ]
    )

    monkeypatch.setattr(scheduler_module, "AuthManager", _StubAuthManager)
    monkeypatch.setattr(scheduler_module, "fetch_models_for_plan", fetch_models_for_plan)

    with caplog.at_level(logging.WARNING, logger=scheduler_module.logger.name):
        result = await scheduler_module._fetch_with_failover([account], encryptor, MagicMock())

    assert result is not None
    assert result.models == expected_models
    assert result.account_models == {account.id: (account.plan_type, expected_models)}
    assert fetch_models_for_plan.await_count == 2
    assert "Model fetch failed" not in caplog.text


@pytest.mark.asyncio
async def test_refresh_once_closes_account_read_session_before_fetch_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account = _account()
    session_closed = False

    class _Leader:
        async def run_if_leader(self, fn: Callable[[], Awaitable[object]]) -> object:
            return await fn()

    class _Session:
        def expunge_all(self) -> None:
            return None

    @contextlib.asynccontextmanager
    async def _background_session():
        nonlocal session_closed
        session_closed = False
        try:
            yield _Session()
        finally:
            session_closed = True

    class _AccountsRepo:
        def __init__(self, _session: object) -> None:
            pass

        async def list_accounts(self) -> list[Account]:
            return [account]

    class _AuthManager:
        def __init__(self, _repo: object) -> None:
            pass

        async def ensure_fresh(self, account: Account, *, force: bool = False) -> Account:
            return account

    class _Registry:
        async def update(self, *args: Any, **kwargs: Any) -> None:
            return None

        def get_snapshot(self) -> SimpleNamespace:
            return SimpleNamespace(models={"gpt-5.4": object()})

    async def _fetch_models_for_plan(access_token: str, account_id: str | None, **kwargs: Any) -> list[UpstreamModel]:
        assert session_closed is True
        return [_model("gpt-5.4")]

    monkeypatch.setattr(scheduler_module, "_get_leader_election", lambda: _Leader())
    monkeypatch.setattr(scheduler_module, "get_background_session", _background_session)
    monkeypatch.setattr(scheduler_module, "AccountsRepository", _AccountsRepo)
    monkeypatch.setattr(scheduler_module, "AuthManager", _AuthManager)
    monkeypatch.setattr(scheduler_module, "fetch_models_for_plan", _fetch_models_for_plan)
    monkeypatch.setattr(scheduler_module, "get_model_registry", lambda: _Registry())
    monkeypatch.setattr(
        scheduler_module,
        "get_account_selection_cache",
        lambda: SimpleNamespace(invalidate=lambda: None),
    )
    monkeypatch.setattr(scheduler_module, "TokenEncryptor", lambda: SimpleNamespace(decrypt=lambda _value: "access"))
    monkeypatch.setattr(scheduler_module, "_resolve_upstream_route_for_account", AsyncMock(return_value=None))

    scheduler = scheduler_module.ModelRefreshScheduler(interval_seconds=60, enabled=True)
    await scheduler._refresh_once()


@pytest.mark.asyncio
async def test_refresh_once_clears_registry_when_no_active_accounts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Leader:
        async def run_if_leader(self, fn: Callable[[], Awaitable[object]]) -> object:
            return await fn()

    class _Session:
        def expunge_all(self) -> None:
            return None

    @contextlib.asynccontextmanager
    async def _background_session():
        yield _Session()

    class _AccountsRepo:
        def __init__(self, _session: object) -> None:
            pass

        async def list_accounts(self) -> list[Account]:
            return []

    clear = AsyncMock()
    invalidate = MagicMock()
    monkeypatch.setattr(scheduler_module, "_get_leader_election", lambda: _Leader())
    monkeypatch.setattr(scheduler_module, "get_background_session", _background_session)
    monkeypatch.setattr(scheduler_module, "AccountsRepository", _AccountsRepo)
    monkeypatch.setattr(scheduler_module, "get_model_registry", lambda: SimpleNamespace(clear=clear))
    monkeypatch.setattr(
        scheduler_module,
        "get_account_selection_cache",
        lambda: SimpleNamespace(invalidate=invalidate),
    )

    scheduler = scheduler_module.ModelRefreshScheduler(interval_seconds=60, enabled=True)
    await scheduler._refresh_once()

    clear.assert_awaited_once_with()
    invalidate.assert_called_once_with()


@pytest.mark.asyncio
async def test_run_loop_warms_the_codex_version_cache_on_every_replica(monkeypatch: pytest.MonkeyPatch) -> None:
    """A non-leader replica never runs the leader refresh (the only place the
    Codex client version used to be fetched), so it presented the configured
    fallback version indefinitely. The loop tick warms the cache before the
    leader-gated refresh, on every replica, and a warm-up failure never stops
    the tick."""
    get_version = AsyncMock(return_value="0.153.4")
    monkeypatch.setattr(scheduler_module, "get_codex_version_cache", lambda: SimpleNamespace(get_version=get_version))

    class _Follower:
        async def run_if_leader(self, fn: Callable[[], Awaitable[object]]) -> object | None:
            return None

    reconcile = AsyncMock()
    monkeypatch.setattr(scheduler_module, "_get_leader_election", lambda: _Follower())
    monkeypatch.setattr(scheduler_module, "reconcile_model_registry_from_store", reconcile)

    scheduler = scheduler_module.ModelRefreshScheduler(interval_seconds=3600, enabled=True)
    await scheduler.start()
    for _ in range(50):
        if get_version.await_count and reconcile.await_count:
            break
        await asyncio.sleep(0.01)
    await scheduler.stop()
    get_version.assert_awaited_once_with()
    reconcile.assert_awaited_once_with()

    # A failing warm-up is logged and the leader-gated refresh still runs.
    failing = AsyncMock(side_effect=RuntimeError("github down"))
    monkeypatch.setattr(scheduler_module, "get_codex_version_cache", lambda: SimpleNamespace(get_version=failing))
    reconcile.reset_mock()
    scheduler = scheduler_module.ModelRefreshScheduler(interval_seconds=3600, enabled=True)
    await scheduler.start()
    for _ in range(50):
        if reconcile.await_count:
            break
        await asyncio.sleep(0.01)
    await scheduler.stop()
    failing.assert_awaited_once_with()
    reconcile.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_warmed_version_reaches_the_non_native_upstream_fingerprint(monkeypatch: pytest.MonkeyPatch) -> None:
    """Product path of #2170: after the per-replica warm-up, a non-native SDK
    request is forwarded with the fetched Codex version in ``User-Agent`` and
    ``version`` instead of the configured fallback, using the real shared cache."""
    from app.core.clients import proxy as proxy_module
    from app.core.clients.codex_version import CodexVersionCache, get_codex_version_cache
    from app.core.config.settings import get_settings

    cache = get_codex_version_cache()
    await cache.invalidate()
    fallback = get_settings().model_registry_client_version
    fetched = "9.9.9"
    assert fetched != fallback

    async def _stub_fetch(self: CodexVersionCache) -> str | None:
        return fetched

    monkeypatch.setattr(CodexVersionCache, "_fetch_latest_version", _stub_fetch)
    try:
        cold = {"user-agent": "OpenAI/Python 2.24.0", "version": "sdk"}
        proxy_module._normalize_non_native_upstream_fingerprint(cold)
        assert cold["User-Agent"].startswith(f"codex_cli_rs/{fallback} ")
        assert cold["version"] == fallback

        await scheduler_module._warm_codex_version_cache()

        warm = {"user-agent": "OpenAI/Python 2.24.0", "version": "sdk"}
        proxy_module._normalize_non_native_upstream_fingerprint(warm)
        assert warm["User-Agent"].startswith(f"codex_cli_rs/{fetched} ")
        assert warm["version"] == fetched
        assert warm["originator"] == "codex_cli_rs"
    finally:
        await cache.invalidate()


@pytest.mark.asyncio
async def test_scheduler_stop_cancels_and_awaits_pending_version_warmup(monkeypatch: pytest.MonkeyPatch) -> None:
    started = asyncio.Event()
    stopped = asyncio.Event()

    async def pending_version() -> str:
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()
        return "9.9.9"

    monkeypatch.setattr(
        scheduler_module, "get_codex_version_cache", lambda: SimpleNamespace(get_version=pending_version)
    )
    refresh = AsyncMock()
    monkeypatch.setattr(scheduler_module.ModelRefreshScheduler, "_refresh_once", refresh)
    scheduler = scheduler_module.ModelRefreshScheduler(interval_seconds=3600, enabled=True)
    try:
        async with asyncio.timeout(2):
            await scheduler.start()
            await started.wait()
            await scheduler.stop()
        assert stopped.is_set()
        assert scheduler._task is None
        refresh.assert_not_awaited()
    finally:
        await scheduler.stop()


@pytest.mark.asyncio
async def test_disabled_model_scheduler_does_not_start_version_warmup(monkeypatch: pytest.MonkeyPatch) -> None:
    get_version = AsyncMock()
    monkeypatch.setattr(scheduler_module, "get_codex_version_cache", lambda: SimpleNamespace(get_version=get_version))
    scheduler = scheduler_module.ModelRefreshScheduler(interval_seconds=3600, enabled=False)
    await scheduler.start()
    await scheduler.stop()
    assert scheduler._task is None
    get_version.assert_not_awaited()


_CATALOG_FIXTURE = Path(__file__).resolve().parents[2] / "scripts/traffic_analysis/catalogs/codex-models-20260911.json"
_LONG_BASE = "B" * 1500
_LONG_DESCRIPTION = "D" * 1600
_LONG_REASONING = "R" * 1200
_LONG_TEMPLATE = "T" * 2000
# Multi-byte characters pin the threshold to characters, not bytes.
_LONG_LIST_ITEM = "é" * 1024
_SHORT_MARKER = "é" * 1023


def _enriched_catalog_json() -> str:
    catalog = json.loads(_CATALOG_FIXTURE.read_text())
    for model in catalog["models"]:
        model["base_instructions"] = _LONG_BASE
        model["description"] = _LONG_DESCRIPTION
        model["supported_reasoning_levels"].append({"effort": "xhigh", "description": _LONG_REASONING})
        model["model_messages"] = {**(model.get("model_messages") or {}), "instructions_template": _LONG_TEMPLATE}
        model["experimental_supported_tools"] = [*model.get("experimental_supported_tools", []), _LONG_LIST_ITEM]
        model["short_marker"] = _SHORT_MARKER
        model["flag_false"] = False
        model["flag_zero"] = 0
        model["flag_null"] = None
    return json.dumps(catalog)


def _parse_catalog(payload: str) -> list[UpstreamModel]:
    return [model_fetcher_module._parse_upstream_model(entry) for entry in json.loads(payload)["models"]]


def _long_strings(model: UpstreamModel) -> list[str]:
    raw_levels = model.raw["supported_reasoning_levels"]
    assert isinstance(raw_levels, list)
    raw_messages = model.raw["model_messages"]
    assert isinstance(raw_messages, dict)
    raw_tools = model.raw["experimental_supported_tools"]
    assert isinstance(raw_tools, list)
    raw_last_level = raw_levels[-1]
    assert isinstance(raw_last_level, dict)
    return [
        model.base_instructions,
        model.description,
        model.supported_reasoning_levels[-1].description,
        _as_str(model.raw["base_instructions"]),
        _as_str(model.raw["description"]),
        _as_str(raw_last_level["description"]),
        _as_str(raw_messages["instructions_template"]),
        _as_str(raw_tools[-1]),
    ]


def _as_str(value: object) -> str:
    assert isinstance(value, str)
    return value


async def _run_pooling_refresh(
    monkeypatch: pytest.MonkeyPatch,
    *,
    pool_enabled: bool,
    rounds: int,
) -> tuple[
    list[dict[str, tuple[str, list[UpstreamModel]]]],
    list[list[list[UpstreamModel]]],
    EncodedRegistrySnapshot,
]:
    payload = _enriched_catalog_json()
    plus_a = _account("plus-a")
    plus_a.plan_type = "plus"
    plus_retry = _account("plus-retry")
    plus_retry.plan_type = "plus"
    team_a = _account("team-a")
    accounts = [plus_a, plus_retry, team_a]
    registry = ModelRegistry()
    captured_results: list[dict[str, tuple[str, list[UpstreamModel]]]] = []
    captured_merge_inputs: list[list[list[UpstreamModel]]] = []
    retry_pending: set[str] = set()

    class _Leader:
        async def run_if_leader(self, fn: Callable[[], Awaitable[object]]) -> object:
            return await fn()

    class _Session:
        def expunge_all(self) -> None:
            return None

    @contextlib.asynccontextmanager
    async def _background_session():
        yield _Session()

    class _AccountsRepo:
        def __init__(self, _session: object) -> None:
            pass

        async def list_accounts(self) -> list[Account]:
            return accounts

    async def _fetch_models_for_plan(access_token: str, account_id: str | None, **kwargs: Any) -> list[UpstreamModel]:
        if account_id == plus_retry.chatgpt_account_id and account_id in retry_pending:
            retry_pending.discard(account_id)
            raise scheduler_module.ModelFetchError(401, "expired")
        return _parse_catalog(payload)

    original_update = registry.update

    async def _capturing_update(per_plan_results: Any, **kwargs: Any) -> None:
        captured_results.append(dict(kwargs["per_account_results"]))
        await original_update(per_plan_results, **kwargs)

    original_merge = scheduler_module._merge_same_plan_model_results

    def _capturing_merge(successful_results: list[list[UpstreamModel]]) -> list[UpstreamModel]:
        captured_merge_inputs.append(list(successful_results))
        return original_merge(successful_results)

    monkeypatch.setattr(registry, "update", _capturing_update)
    monkeypatch.setattr(scheduler_module, "_merge_same_plan_model_results", _capturing_merge)
    monkeypatch.setattr(scheduler_module, "_get_leader_election", lambda: _Leader())
    monkeypatch.setattr(scheduler_module, "get_background_session", _background_session)
    monkeypatch.setattr(scheduler_module, "AccountsRepository", _AccountsRepo)
    monkeypatch.setattr(scheduler_module, "AuthManager", _StubAuthManager)
    monkeypatch.setattr(scheduler_module, "fetch_models_for_plan", _fetch_models_for_plan)
    monkeypatch.setattr(scheduler_module, "get_model_registry", lambda: registry)
    monkeypatch.setattr(scheduler_module, "_persist_registry_state_and_bump", AsyncMock())
    monkeypatch.setattr(
        scheduler_module,
        "get_account_selection_cache",
        lambda: SimpleNamespace(invalidate=lambda: None),
    )
    monkeypatch.setattr(scheduler_module, "TokenEncryptor", lambda: SimpleNamespace(decrypt=lambda _value: "access"))
    monkeypatch.setattr(scheduler_module, "_resolve_upstream_route_for_account", AsyncMock(return_value=None))
    if not pool_enabled:
        original_fetch = scheduler_module._fetch_with_failover

        async def _unpooled_fetch(*args: Any, string_pool: dict[str, str] | None = None, **kwargs: Any) -> Any:
            return await original_fetch(*args, string_pool=None, **kwargs)

        monkeypatch.setattr(scheduler_module, "_fetch_with_failover", _unpooled_fetch)

    scheduler = scheduler_module.ModelRefreshScheduler(interval_seconds=60, enabled=True)
    for _ in range(rounds):
        retry_pending.add(_as_str(plus_retry.chatgpt_account_id))
        await scheduler._refresh_once()
    encoded = encode_registry_export(await registry.export_state())
    return captured_results, captured_merge_inputs, encoded


@pytest.mark.asyncio
async def test_refresh_pools_large_strings_across_accounts_and_plans_within_one_cycle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    results, merge_inputs, encoded = await _run_pooling_refresh(monkeypatch, pool_enabled=True, rounds=2)

    assert len(results) == 2
    first, second = results
    fixture_slugs = [model.slug for model in _parse_catalog(_enriched_catalog_json())]
    assert len(fixture_slugs) > 1
    for account_id in ("plus-a", "plus-retry", "team-a"):
        assert [model.slug for model in first[account_id][1]] == fixture_slugs
    # Every model of every account, not only the first, shares the canonical strings.
    for index in range(len(fixture_slugs)):
        for canonical, same_plan, other_plan, later in zip(
            _long_strings(first["plus-a"][1][index]),
            _long_strings(first["plus-retry"][1][index]),
            _long_strings(first["team-a"][1][index]),
            _long_strings(second["plus-a"][1][index]),
            strict=True,
        ):
            assert (same_plan is canonical, other_plan is canonical, later is canonical) == (True, True, False)
    plus_a = first["plus-a"][1][0]
    plus_retry = first["plus-retry"][1][0]
    assert plus_a.raw["base_instructions"] is plus_a.base_instructions
    # Below the threshold strings stay per account; scalar types survive verbatim.
    assert plus_retry.raw["short_marker"] == plus_a.raw["short_marker"]
    assert plus_retry.raw["short_marker"] is not plus_a.raw["short_marker"]
    assert plus_a.raw["flag_false"] is False
    assert plus_a.raw["flag_zero"] == 0 and type(plus_a.raw["flag_zero"]) is int
    assert plus_a.raw["flag_null"] is None
    assert plus_a == _parse_catalog(_enriched_catalog_json())[0]
    assert plus_a.raw == _parse_catalog(_enriched_catalog_json())[0].raw

    # The per-plan merge inputs must hold the pooled catalogs too, not a second
    # unpooled copy kept alive until the plan finishes.
    # Each plan merges exactly one pooled list per account, so no account's
    # catalog is dropped or counted twice.
    plus_merge, team_merge = merge_inputs[:2]
    assert [id(models) for models in plus_merge] == [id(first["plus-a"][1]), id(first["plus-retry"][1])]
    assert [id(models) for models in team_merge] == [id(first["team-a"][1])]

    baseline_results, baseline_merges, baseline_encoded = await _run_pooling_refresh(
        monkeypatch, pool_enabled=False, rounds=2
    )
    assert len(baseline_results) == 2
    # The baseline really ran unpooled: per-account strings stay distinct.
    assert baseline_merges[0][1][0].base_instructions is not baseline_merges[0][0][0].base_instructions
    assert encoded.content_hash == baseline_encoded.content_hash
    assert encoded.payload == baseline_encoded.payload


# --- Plans missing from the registry: looks, early publish, final merge ---


def _plan_account(account_id: str, plan_type: str, status: AccountStatus = AccountStatus.ACTIVE) -> Account:
    account = _account(account_id)
    account.plan_type = plan_type
    account.status = status
    return account


_Outcome = list[UpstreamModel] | BaseException


@dataclass
class _Cycle:
    """Fakes around ``_refresh_as_leader``: account rows, upstream catalogs, clock and store."""

    registry: ModelRegistry
    rows: dict[str, Account] = field(default_factory=dict)
    listed: list[str] | None = None
    catalogs: dict[str, list[_Outcome]] = field(default_factory=dict)
    on_fetch: dict[str, Callable[[], None]] = field(default_factory=dict)
    advance: dict[str, float] = field(default_factory=dict)
    adopt_plan: dict[str, str] = field(default_factory=dict)
    read_error: BaseException | None = None
    persist_failures: int = 0
    persist_advance: float = 0.0
    clock: float = 0.0
    open_sessions: int = 0
    events: list[str] = field(default_factory=list)
    persisted_account_plans: list[dict[str, str]] = field(default_factory=list)
    update_calls: int = 0

    def add(self, *accounts: Account) -> None:
        self.rows.update((account.id, account) for account in accounts)

    def fetched(self) -> list[str]:
        return [event.removeprefix("fetch ") for event in self.events if event.startswith("fetch ")]

    def looks(self) -> list[list[str]]:
        """Accounts fetched by each look, in order."""
        looks: list[list[str]] = []
        current: list[str] | None = None
        for event in self.events:
            if event == "look":
                current = []
                looks.append(current)
            elif event.startswith("main "):
                current = None
            elif event.startswith("fetch ") and current is not None:
                current.append(event.removeprefix("fetch "))
        return looks


def _install_cycle(monkeypatch: pytest.MonkeyPatch, cycle: _Cycle) -> scheduler_module.ModelRefreshScheduler:
    real_monotonic = time.monotonic
    monkeypatch.setattr(time, "monotonic", lambda: real_monotonic() + cycle.clock)

    @contextlib.asynccontextmanager
    async def _background_session():
        cycle.open_sessions += 1
        try:
            yield SimpleNamespace(expunge_all=lambda: None)
        finally:
            cycle.open_sessions -= 1

    class _AccountsRepo:
        def __init__(self, _session: object) -> None:
            pass

        async def list_accounts(self) -> list[Account]:
            ids = cycle.listed if cycle.listed is not None else list(cycle.rows)
            return [_copy(cycle.rows[account_id]) for account_id in ids]

        async def list_routable_account_plans(self) -> dict[str, tuple[str, AccountStatus]]:
            cycle.events.append("look")
            if cycle.read_error is not None:
                raise cycle.read_error
            return {
                account.id: (account.plan_type, account.status)
                for account in cycle.rows.values()
                if account.status not in {AccountStatus.PAUSED, AccountStatus.DEACTIVATED}
            }

        async def list_accounts_by_ids(self, account_ids: list[str]) -> list[Account]:
            return [_copy(cycle.rows[account_id]) for account_id in account_ids if account_id in cycle.rows]

    class _AuthManager:
        def __init__(self, _repo: object) -> None:
            pass

        async def ensure_fresh(self, account: Account, *, force: bool = False) -> Account:
            adopted = cycle.adopt_plan.get(account.id)
            if adopted is None:
                return account
            refreshed = _copy(account)
            refreshed.plan_type = adopted
            return refreshed

    async def _fetch_models_for_plan(access_token: str, account_id: str | None, **kwargs: Any) -> list[UpstreamModel]:
        assert cycle.open_sessions == 0, "account read session must be closed before upstream I/O"
        local_id = _as_str(account_id).removeprefix("chatgpt-")
        cycle.events.append(f"fetch {local_id}")
        cycle.clock += cycle.advance.get(local_id, 0.0)
        hook = cycle.on_fetch.get(local_id)
        if hook is not None:
            hook()
        outcomes = cycle.catalogs[local_id]
        outcome = outcomes.pop(0) if len(outcomes) > 1 else outcomes[0]
        if isinstance(outcome, BaseException):
            raise outcome
        # As upstream would send it: the cycle re-parses pooled models from ``raw``.
        return [model_fetcher_module._parse_upstream_model({**model.raw, "slug": model.slug}) for model in outcome]

    async def _persist(session: object, *, encoded: EncodedRegistrySnapshot, leader_id: str | None) -> bool:
        cycle.clock += cycle.persist_advance
        if cycle.persist_failures:
            cycle.persist_failures -= 1
            cycle.events.append("persist failed")
            raise RuntimeError("store unavailable")
        cycle.events.append("persist")
        cycle.persisted_account_plans.append(json.loads(encoded.payload)["snapshot"]["account_plans"])
        return True

    original_update = cycle.registry.update

    async def _counting_update(*args: Any, **kwargs: Any) -> None:
        cycle.update_calls += 1
        await original_update(*args, **kwargs)

    original_fetch = scheduler_module._fetch_with_failover

    async def _tracing_fetch(candidates: list[Account], *args: Any, **kwargs: Any) -> Any:
        before_account = kwargs.get("before_account")
        if before_account is not None:

            async def _traced(account: Account) -> None:
                await before_account(account)
                cycle.events.append(f"main {account.id}")

            kwargs["before_account"] = _traced
        return await original_fetch(candidates, *args, **kwargs)

    monkeypatch.setattr(cycle.registry, "update", _counting_update)
    monkeypatch.setattr(scheduler_module, "_fetch_with_failover", _tracing_fetch)
    monkeypatch.setattr(scheduler_module, "get_background_session", _background_session)
    monkeypatch.setattr(scheduler_module, "AccountsRepository", _AccountsRepo)
    monkeypatch.setattr(scheduler_module, "AuthManager", _AuthManager)
    monkeypatch.setattr(scheduler_module, "fetch_models_for_plan", _fetch_models_for_plan)
    monkeypatch.setattr(scheduler_module, "get_model_registry", lambda: cycle.registry)
    monkeypatch.setattr(scheduler_module, "persist_registry_snapshot", _persist)
    monkeypatch.setattr(scheduler_module, "get_cache_invalidation_poller", lambda: None)
    monkeypatch.setattr(
        scheduler_module, "get_account_selection_cache", lambda: SimpleNamespace(invalidate=lambda: None)
    )
    monkeypatch.setattr(scheduler_module, "TokenEncryptor", lambda: SimpleNamespace(decrypt=lambda _value: "access"))
    monkeypatch.setattr(scheduler_module, "_resolve_upstream_route_for_account", AsyncMock(return_value=None))
    return scheduler_module.ModelRefreshScheduler(interval_seconds=60, enabled=True)


def _copy(account: Account) -> Account:
    return _plan_account(account.id, account.plan_type, account.status)


async def _free_snapshot(*account_ids: str) -> ModelRegistry:
    registry = ModelRegistry()
    models = [_model("free-model")]
    await registry.update(
        {"free": models},
        per_account_results={account_id: ("free", models) for account_id in account_ids},
        active_account_plans=dict.fromkeys(account_ids, "free"),
    )
    return registry


async def _free_cycle(*free_ids: str, advance: float = 0.0) -> _Cycle:
    cycle = _Cycle(registry=await _free_snapshot(*free_ids))
    for account_id in free_ids:
        cycle.add(_plan_account(account_id, "free"))
        cycle.catalogs[account_id] = [[_model("free-model")]]
        cycle.advance[account_id] = advance
    cycle.listed = list(free_ids)
    return cycle


def _plus(cycle: _Cycle, account_id: str, *outcomes: _Outcome) -> None:
    cycle.add(_plan_account(account_id, "plus"))
    cycle.catalogs[account_id] = list(outcomes)


def _fail() -> BaseException:
    return scheduler_module.ModelFetchError(503, "upstream unavailable")


@pytest.mark.asyncio
async def test_look_publishes_missing_plan_before_the_main_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    cycle = await _free_cycle("f1")
    _plus(cycle, "p1", [_model("plus-model")])
    cycle.listed = None
    seen_during_main: list[str | None] = []
    cycle.on_fetch["f1"] = lambda: seen_during_main.append(cycle.registry.get_snapshot().account_plans.get("p1"))  # type: ignore[union-attr]
    scheduler = _install_cycle(monkeypatch, cycle)

    assert await scheduler._refresh_as_leader() is True

    assert cycle.fetched() == ["p1", "f1", "p1"]
    assert seen_during_main == ["plus"]
    assert cycle.events[:3] == ["look", "fetch p1", "persist"]
    assert cycle.registry.account_ids_for_model("plus-model") == frozenset({"p1"})


@pytest.mark.asyncio
async def test_looks_wait_sixty_seconds_and_one_is_forced_before_the_final_publish(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cycle = await _free_cycle("f1", "f2", "f3", "f4", advance=30.0)
    cycle.advance["f4"] = 0.0
    cycle.on_fetch["f4"] = lambda: _plus(cycle, "p1", [_model("plus-model")])
    scheduler = _install_cycle(monkeypatch, cycle)

    await scheduler._refresh_as_leader()

    assert [event for event in cycle.events if not event.startswith("persist")] == [
        "look",
        "main f1",
        "fetch f1",
        "main f2",
        "fetch f2",
        "look",
        "main f3",
        "fetch f3",
        "main f4",
        "fetch f4",
        "look",
        "fetch p1",
    ]
    snapshot = cycle.registry.get_snapshot()
    assert snapshot is not None and snapshot.account_plans["p1"] == "plus"
    assert cycle.persisted_account_plans[-1]["p1"] == "plus"
    assert cycle.update_calls == 1


@pytest.mark.asyncio
async def test_each_look_tries_three_least_tried_accounts_per_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    cycle = await _free_cycle("f1", "f2", "f3", advance=61.0)
    for account_id in ("p5", "p4", "p3", "p2", "p1"):
        _plus(cycle, account_id, _fail())
    cycle.add(_plan_account("t1", "team"))
    cycle.catalogs["t1"] = [_fail()]
    scheduler = _install_cycle(monkeypatch, cycle)

    await scheduler._refresh_as_leader()

    plus_looks = [[account_id for account_id in look if account_id.startswith("p")] for look in cycle.looks()]
    assert plus_looks == [
        ["p1", "p2", "p3"],
        ["p4", "p5", "p1"],
        ["p2", "p3", "p4"],
        ["p5", "p1", "p2"],
    ]
    assert all(look.count("t1") == 1 for look in cycle.looks())
    snapshot = cycle.registry.get_snapshot()
    assert snapshot is not None and "plus" not in snapshot.plan_models
    assert cycle.update_calls == 1  # the cycle still published the free accounts


@pytest.mark.asyncio
async def test_failed_candidate_is_retried_after_a_sibling_succeeded(monkeypatch: pytest.MonkeyPatch) -> None:
    cycle = await _free_cycle("f1", advance=61.0)
    _plus(cycle, "p1", _fail(), [_model("plus-image")])
    _plus(cycle, "p2", [_model("plus-model")])
    scheduler = _install_cycle(monkeypatch, cycle)

    await scheduler._refresh_as_leader()

    assert cycle.looks() == [["p1", "p2"], ["p1"]]
    assert cycle.registry.account_ids_for_model("plus-image") == frozenset({"p1"})
    assert cycle.registry.account_ids_for_model("plus-model") == frozenset({"p2"})


@pytest.mark.asyncio
async def test_slow_failing_candidates_do_not_retrigger_looks(monkeypatch: pytest.MonkeyPatch) -> None:
    cycle = await _free_cycle("f1", "f2", "f3", "f4", advance=0.9)
    _plus(cycle, "p1", _fail())
    cycle.advance["p1"] = 61.0
    scheduler = _install_cycle(monkeypatch, cycle)

    await scheduler._refresh_as_leader()

    # Only the first look and the forced one before the final publish.
    assert cycle.looks() == [["p1"], ["p1"]]


@pytest.mark.asyncio
async def test_slow_failing_writes_do_not_retrigger_looks(monkeypatch: pytest.MonkeyPatch) -> None:
    cycle = await _free_cycle("f1", "f2", "f3", "f4", advance=0.9)
    _plus(cycle, "p1", [_model("plus-model")])
    cycle.persist_failures = 10
    cycle.persist_advance = 61.0
    scheduler = _install_cycle(monkeypatch, cycle)

    await scheduler._refresh_as_leader()

    assert cycle.looks() == [["p1"], []]


@pytest.mark.asyncio
async def test_unexpected_error_in_auth_retry_keeps_other_early_results(monkeypatch: pytest.MonkeyPatch) -> None:
    cycle = await _free_cycle("f1")
    _plus(cycle, "p1", [_model("plus-model")])
    _plus(cycle, "p2", scheduler_module.ModelFetchError(401, "expired"), RuntimeError("pool_unavailable"))
    cycle.add(_plan_account("t1", "team"))
    cycle.catalogs["t1"] = [[_model("team-model")]]
    scheduler = _install_cycle(monkeypatch, cycle)

    await scheduler._refresh_as_leader()

    assert cycle.persisted_account_plans[0] == {"f1": "free", "p1": "plus", "t1": "team"}
    assert cycle.events.index("persist") < cycle.events.index("main f1")  # by the first look already


@pytest.mark.asyncio
async def test_account_with_empty_catalog_is_not_refetched(monkeypatch: pytest.MonkeyPatch) -> None:
    cycle = await _free_cycle("f1", advance=61.0)
    _plus(cycle, "p1", [])
    _plus(cycle, "p2", _fail())
    scheduler = _install_cycle(monkeypatch, cycle)

    await scheduler._refresh_as_leader()

    assert cycle.looks() == [["p1", "p2"], ["p2"]]
    snapshot = cycle.registry.get_snapshot()
    assert snapshot is not None
    assert snapshot.account_plans["p1"] == "plus"
    assert "plus" not in snapshot.plan_models


@pytest.mark.asyncio
async def test_failing_look_does_not_stop_the_cycle(monkeypatch: pytest.MonkeyPatch) -> None:
    cycle = await _free_cycle("f1")
    cycle.catalogs["f1"] = [[_model("free-model"), _model("free-new")]]
    cycle.read_error = RuntimeError("database unavailable")
    scheduler = _install_cycle(monkeypatch, cycle)

    assert await scheduler._refresh_as_leader() is True

    assert cycle.fetched() == ["f1"]
    assert cycle.registry.account_ids_for_model("free-new") == frozenset({"f1"})


@pytest.mark.asyncio
async def test_cancelled_look_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    cycle = await _free_cycle("f1")
    cycle.read_error = asyncio.CancelledError()
    scheduler = _install_cycle(monkeypatch, cycle)

    with pytest.raises(asyncio.CancelledError):
        await scheduler._refresh_as_leader()

    assert cycle.fetched() == []


@pytest.mark.asyncio
async def test_no_look_without_a_registry_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    cycle = _Cycle(registry=ModelRegistry())
    cycle.add(_plan_account("f1", "free"))
    cycle.catalogs["f1"] = [[_model("free-model")]]
    _plus(cycle, "p1", [_model("plus-model")])
    cycle.listed = ["f1"]
    scheduler = _install_cycle(monkeypatch, cycle)

    await scheduler._refresh_as_leader()

    assert "look" not in cycle.events
    assert cycle.fetched() == ["f1"]
    snapshot = cycle.registry.get_snapshot()
    assert snapshot is not None and "p1" not in snapshot.account_plans


@pytest.mark.asyncio
@pytest.mark.parametrize("new_addition", [False, True])
async def test_failed_early_write_is_retried_on_the_next_look(
    monkeypatch: pytest.MonkeyPatch, new_addition: bool
) -> None:
    cycle = await _free_cycle("f1", "f2", advance=61.0)
    _plus(cycle, "p1", [_model("plus-model")])
    cycle.persist_failures = 1
    if new_addition:

        def _add_pro() -> None:
            cycle.add(_plan_account("r1", "pro"))
            cycle.catalogs["r1"] = [[_model("pro-model")]]

        cycle.on_fetch["f1"] = _add_pro
    scheduler = _install_cycle(monkeypatch, cycle)

    await scheduler._refresh_as_leader()

    looks_and_writes = [event for event in cycle.events if event in {"look", "persist", "persist failed"}]
    assert looks_and_writes == ["look", "persist failed", "look", "persist", "look", "persist"]
    assert cycle.fetched().count("p1") == 1
    assert cycle.persisted_account_plans[0] == {
        "f1": "free",
        "f2": "free",
        "p1": "plus",
        **({"r1": "pro"} if new_addition else {}),
    }


@pytest.mark.asyncio
async def test_failed_early_write_survives_a_reconcile_without_refetching(monkeypatch: pytest.MonkeyPatch) -> None:
    cycle = await _free_cycle("f1", "f2", advance=61.0)
    _plus(cycle, "p1", [_model("plus-model")])
    cycle.persist_failures = 1
    stored = await cycle.registry.export_state()

    def _reconcile_older_row() -> None:
        cycle.registry._snapshot = stored.snapshot
        cycle.registry.note_applied_content_hash("older")

    cycle.on_fetch["f1"] = _reconcile_older_row
    scheduler = _install_cycle(monkeypatch, cycle)

    await scheduler._refresh_as_leader()

    assert cycle.persisted_account_plans[0] == {"f1": "free", "f2": "free", "p1": "plus"}
    assert cycle.fetched().count("p1") == 1


@pytest.mark.asyncio
async def test_model_withdrawn_after_a_lost_early_publish_is_suppressed(monkeypatch: pytest.MonkeyPatch) -> None:
    cycle = await _free_cycle("f1")
    _plus(cycle, "p1", [_model("private")], [])
    cycle.listed = None
    cycle.persist_failures = 1
    stored = await cycle.registry.export_state()
    cycle.on_fetch["f1"] = lambda: setattr(cycle.registry, "_snapshot", stored.snapshot)
    scheduler = _install_cycle(monkeypatch, cycle)

    await scheduler._refresh_as_leader()

    assert cycle.registry.is_suppressed_model("private")


@pytest.mark.asyncio
@pytest.mark.parametrize("retried_by_a_look", [True, False])
async def test_failed_refresh_retains_the_catalog_a_reconcile_imported(
    monkeypatch: pytest.MonkeyPatch, retried_by_a_look: bool
) -> None:
    cycle = await _free_cycle("f1", "f2", advance=61.0 if retried_by_a_look else 0.0)
    _plus(cycle, "p1", [_model("plus-model")])
    cycle.persist_failures = 1
    cycle.catalogs["f1"] = [_fail()]
    imported = ModelRegistry()
    current, free = _model("private-current"), _model("free-model")
    await imported.update(
        {"free": [current, free]},
        per_account_results={"f1": ("free", [current]), "f2": ("free", [free])},
        active_account_plans={"f1": "free", "f2": "free"},
    )
    cycle.on_fetch["f1"] = lambda: setattr(cycle.registry, "_snapshot", imported.get_snapshot())
    scheduler = _install_cycle(monkeypatch, cycle)

    await scheduler._refresh_as_leader()

    assert cycle.registry.account_ids_for_model("private-current") == frozenset({"f1"})
    assert cycle.registry.account_ids_for_model("free-model") == frozenset({"f2"})
    assert cycle.registry.account_ids_for_model("plus-model") == frozenset({"p1"})


@pytest.mark.asyncio
async def test_final_publish_keeps_rate_limited_and_adopted_plans_in_one_swap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cycle = await _free_cycle("f1")
    _plus(cycle, "p1", [_model("plus-model")])

    def _mid_cycle() -> None:
        cycle.rows["p1"].status = AccountStatus.RATE_LIMITED
        cycle.add(_plan_account("a1", "pro"))
        cycle.catalogs["a1"] = [[_model("team-model")]]
        cycle.adopt_plan["a1"] = "team"

    cycle.on_fetch["f1"] = _mid_cycle
    scheduler = _install_cycle(monkeypatch, cycle)

    await scheduler._refresh_as_leader()

    assert cycle.looks() == [["p1"], ["a1"]]
    assert cycle.update_calls == 1
    snapshot = cycle.registry.get_snapshot()
    assert snapshot is not None
    assert snapshot.account_plans == {"f1": "free", "p1": "plus", "a1": "team"}
    assert snapshot.plan_models["plus"] == frozenset({"plus-model"})
    assert snapshot.plan_models["team"] == frozenset({"team-model"})
    assert snapshot.account_catalogs_authoritative is True


# Final reconciliation of the main pass with the early results (pure function).


def _r(plan_type: str, *slugs: str) -> tuple[str, list[UpstreamModel]]:
    return plan_type, [_model(slug) for slug in slugs]


def _slugs(results: dict[str, tuple[str, list[UpstreamModel]]]) -> dict[str, tuple[str, list[str]]]:
    return {account_id: (plan, [model.slug for model in models]) for account_id, (plan, models) in results.items()}


@pytest.mark.parametrize(
    ("case", "cycle_plans", "main", "early", "main_after_early", "observed", "expected_accounts", "expected_plans"),
    [
        (
            "main fetch of the early account failed, a sibling succeeded",
            {"e": "plus", "s": "plus"},
            {"s": _r("plus", "a")},
            {"e": _r("plus", "img")},
            {"e"},
            {"e": "plus", "s": "plus"},
            {"s": ("plus", ["a"]), "e": ("plus", ["img"])},
            {"plus": ["a", "img"]},
        ),
        (
            "free account became plus mid-cycle",
            {"a": "free"},
            {"a": _r("free", "fm")},
            {"a": _r("plus", "pm")},
            set(),
            {"a": "plus"},
            {"a": ("plus", ["pm"])},
            {"free": [], "plus": ["pm"]},
        ),
        (
            "main result observed after the early one wins",
            {"a": "plus"},
            {"a": _r("plus", "new")},
            {"a": _r("plus", "old")},
            {"a"},
            {"a": "plus"},
            {"a": ("plus", ["new"])},
            {"plus": ["new"]},
        ),
        (
            "empty main result observed after the early one wins",
            {"a": "plus"},
            {"a": _r("plus")},
            {"a": _r("plus", "old")},
            {"a"},
            {"a": "plus"},
            {"a": ("plus", [])},
            {"plus": []},
        ),
        (
            "early result observed after the main one wins",
            {"a": "plus"},
            {"a": _r("plus", "old")},
            {"a": _r("plus", "new")},
            set(),
            {"a": "plus"},
            {"a": ("plus", ["new"])},
            {"plus": ["new"]},
        ),
        (
            "empty early result observed after the main one wins",
            {"a": "plus"},
            {"a": _r("plus", "old")},
            {"a": _r("plus")},
            set(),
            {"a": "plus"},
            {"a": ("plus", [])},
            {"plus": []},
        ),
        (
            "account adopted its new plan during the main fetch",
            {"a": "free", "e": "plus"},
            {"a": _r("team", "tm")},
            {"e": _r("plus", "pm")},
            set(),
            {"a": "team", "e": "plus"},
            {"a": ("team", ["tm"]), "e": ("plus", ["pm"])},
            {"free": [], "team": ["tm"], "plus": ["pm"]},
        ),
        (
            "later main result under the observed plan beats an early one under an older plan",
            {"a": "plus"},
            {"a": _r("plus", "pm")},
            {"a": _r("free", "fm")},
            set(),
            {"a": "plus"},
            {"a": ("plus", ["pm"])},
            {"plus": ["pm"]},
        ),
        (
            "withdrawn accounts are dropped from every input",
            {"gone": "free", "f": "free", "late": "plus"},
            {"gone": _r("free", "a"), "late": _r("plus", "pm")},
            {"late": _r("plus", "pm"), "paused": _r("pro", "x")},
            set(),
            {"f": "free", "late": "plus"},
            {"late": ("plus", ["pm"])},
            {"free": [], "plus": ["pm"]},
        ),
    ],
)
def test_reconcile_cycle_results(
    case: str,
    cycle_plans: dict[str, str],
    main: dict[str, tuple[str, list[UpstreamModel]]],
    early: dict[str, tuple[str, list[UpstreamModel]]],
    main_after_early: set[str],
    observed: dict[str, str],
    expected_accounts: dict[str, tuple[str, list[str]]],
    expected_plans: dict[str, list[str]],
) -> None:
    del case
    refreshed_plans = {cycle_plans[account_id] for account_id in main}
    reconciled = scheduler_module._reconcile_cycle_results(
        cycle_plans=cycle_plans,
        main_results=main,
        refreshed_plans=refreshed_plans,
        early_results=early,
        main_after_early=main_after_early,
        observed_plans=observed,
    )

    assert _slugs(reconciled.per_account_results) == expected_accounts
    assert {plan: sorted(model.slug for model in models) for plan, models in reconciled.per_plan_results.items()} == (
        expected_plans
    )
    assert reconciled.active_account_plans == {
        account_id: plan for account_id, plan in observed.items() if account_id in cycle_plans or account_id in early
    }


def test_reconcile_keeps_fast_tier_contributed_only_by_the_early_account() -> None:
    fast = replace(_model("shared"), raw={"additional_speed_tiers": ["fast"]})
    reconciled = scheduler_module._reconcile_cycle_results(
        cycle_plans={"s": "plus"},
        main_results={"s": _r("plus", "shared")},
        refreshed_plans={"plus"},
        early_results={"e": ("plus", [fast])},
        main_after_early=set(),
        observed_plans={"s": "plus", "e": "plus"},
    )

    (shared,) = reconciled.per_plan_results["plus"]
    assert shared.raw["additional_speed_tiers"] == ["fast"]


async def _publish_after_early(
    early: dict[str, tuple[str, list[UpstreamModel]]],
    *,
    cycle_plans: dict[str, str],
    main: dict[str, tuple[str, list[UpstreamModel]]],
    observed: dict[str, str],
    main_after_early: set[str] | None = None,
    previous: dict[str, tuple[str, list[UpstreamModel]]] | None = None,
) -> ModelRegistry:
    """Seed a registry, publish ``early`` as a look would, then run the final publish."""
    registry = ModelRegistry()
    seed = previous or {"f": _r("free", "free-model")}
    seed_plans: dict[str, list[UpstreamModel]] = {}
    for plan, models in seed.values():
        seed_plans[plan] = scheduler_module._merge_same_plan_model_results([seed_plans.get(plan, []), models])
    await registry.update(
        seed_plans,
        per_account_results=seed,
        active_account_plans={account_id: plan for account_id, (plan, _models) in seed.items()},
    )
    await registry.add_account_catalogs(early, current_plans=observed)
    reconciled = scheduler_module._reconcile_cycle_results(
        cycle_plans=cycle_plans,
        main_results=main,
        refreshed_plans={cycle_plans[account_id] for account_id in main},
        early_results=early,
        main_after_early=main_after_early or set(),
        observed_plans=observed,
    )
    await registry.update(
        reconciled.per_plan_results,
        per_account_results=reconciled.per_account_results,
        active_account_plans=reconciled.active_account_plans,
    )
    return registry


@pytest.mark.asyncio
@pytest.mark.parametrize("newer", [_r("plus"), _r("plus", "kept")])
async def test_newer_reduced_catalog_leaves_no_model_behind(newer: tuple[str, list[UpstreamModel]]) -> None:
    registry = await _publish_after_early(
        {"e": _r("plus", "kept", "dropped")},
        cycle_plans={"f": "free", "e": "plus"},
        main={"f": _r("free", "free-model"), "e": newer},
        main_after_early={"e"},
        observed={"f": "free", "e": "plus"},
    )

    snapshot = registry.get_snapshot()
    assert snapshot is not None
    assert snapshot.plan_models.get("plus", frozenset()) == frozenset(model.slug for model in newer[1])
    assert "dropped" not in snapshot.models
    assert registry.plan_types_for_model("dropped") == frozenset()


@pytest.mark.asyncio
async def test_moved_account_without_new_plan_catalog_stays_unknown_and_routable_by_plan() -> None:
    registry = await _publish_after_early(
        {"s": _r("plus", "plus-model")},
        previous={"m": _r("free", "free-model"), "f": _r("free", "free-model")},
        cycle_plans={"m": "free", "f": "free"},
        main={"m": _r("free", "free-model"), "f": _r("free", "free-model")},
        observed={"m": "plus", "f": "free", "s": "plus"},
    )

    snapshot = registry.get_snapshot()
    assert snapshot is not None
    assert snapshot.account_plans == {"f": "free", "s": "plus"}
    assert snapshot.account_catalogs_authoritative is False
    assert registry.account_ids_for_model("plus-model") is None
    assert registry.plan_types_for_model("plus-model") == frozenset({"plus"})


@pytest.mark.asyncio
@pytest.mark.parametrize("in_cycle_list", [False, True])
async def test_withdrawn_early_account_is_gone_with_its_only_models(in_cycle_list: bool) -> None:
    registry = await _publish_after_early(
        {"e": _r("plus", "plus-model")},
        cycle_plans={"f": "free", **({"e": "plus"} if in_cycle_list else {})},
        main={"f": _r("free", "free-model"), **({"e": _r("plus", "plus-model")} if in_cycle_list else {})},
        main_after_early={"e"} if in_cycle_list else None,
        observed={"f": "free"},
    )

    snapshot = registry.get_snapshot()
    assert snapshot is not None
    assert snapshot.account_plans == {"f": "free"}
    assert "plus-model" not in snapshot.models
    assert "plus" not in snapshot.plan_models
    assert registry.plan_types_for_model("plus-model") == frozenset()


@pytest.mark.asyncio
async def test_withdrawn_only_main_success_is_gone_while_retained_catalogs_stay() -> None:
    registry = await _publish_after_early(
        {"e": _r("plus", "plus-model")},
        previous={"f1": _r("free", "a"), "f2": _r("free", "a", "b")},
        cycle_plans={"f1": "free", "f2": "free"},
        main={"f1": _r("free", "a", "c")},
        observed={"f2": "free", "e": "plus"},
    )

    snapshot = registry.get_snapshot()
    assert snapshot is not None
    assert snapshot.account_plans == {"f2": "free", "e": "plus"}
    assert snapshot.plan_models["free"] == frozenset({"a", "b"})
    assert registry.account_ids_for_model("b") == frozenset({"f2"})
    assert "c" not in snapshot.models
