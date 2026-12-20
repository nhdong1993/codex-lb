"""A plan missing from the registry is routable before the refresh cycle ends.

The leader is the process-global registry the load balancer reads; the
follower is a separate ``ModelRegistry`` fed only through the persisted
snapshot and the ``model_registry`` bump.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime
from typing import Any

import pytest

import app.core.cache.invalidation as invalidation_module
import app.core.openai.model_refresh_scheduler as scheduler_module
import app.core.openai.model_registry_store as store_module
import app.modules.proxy.load_balancer as load_balancer_module
from app.core.cache.invalidation import NAMESPACE_MODEL_REGISTRY, CacheInvalidationPoller
from app.core.clients.model_fetcher import _parse_upstream_model
from app.core.crypto import TokenEncryptor
from app.core.openai.model_registry import ModelRegistry, ModelRegistryExport, UpstreamModel, get_model_registry
from app.core.openai.model_registry_store import reconcile_model_registry_from_store
from app.core.utils.time import utcnow
from app.db.models import Account, AccountStatus
from app.db.session import SessionLocal
from app.modules.accounts.repository import AccountsRepository
from app.modules.api_keys.repository import ApiKeysRepository
from app.modules.proxy.load_balancer import LoadBalancer
from app.modules.proxy.repo_bundle import ProxyRepositories
from app.modules.proxy.sticky_repository import StickySessionsRepository
from app.modules.request_logs.repository import RequestLogsRepository
from app.modules.usage.repository import AdditionalUsageRepository, UsageRepository

pytestmark = pytest.mark.integration

FREE_MODEL = "gpt-free-only"
# A bootstrap slug that the authoritative free-only snapshot suppresses, so
# plan gating (not the unknown-model fallback) decides who may serve it.
PLUS_MODEL = "gpt-5.4"


def _model(slug: str) -> UpstreamModel:
    # Parsed from an upstream payload: the cycle re-parses pooled models from ``raw``.
    return _parse_upstream_model(
        {
            "slug": slug,
            "display_name": slug,
            "context_window": 272000,
            "input_modalities": ["text"],
            "supported_in_api": True,
            "visibility": "list",
        }
    )


async def _add_account(account_id: str, plan_type: str) -> None:
    encryptor = TokenEncryptor()
    async with SessionLocal() as session:
        session.add(
            Account(
                id=account_id,
                chatgpt_account_id=f"chatgpt-{account_id}",
                email=f"{account_id}@example.com",
                plan_type=plan_type,
                access_token_encrypted=encryptor.encrypt("access"),
                refresh_token_encrypted=encryptor.encrypt("refresh"),
                id_token_encrypted=encryptor.encrypt("id"),
                last_refresh=utcnow(),
                status=AccountStatus.ACTIVE,
            )
        )
        await session.commit()


@asynccontextmanager
async def _repo_factory() -> AsyncIterator[ProxyRepositories]:
    async with SessionLocal() as session:
        yield ProxyRepositories(
            accounts=AccountsRepository(session),
            usage=UsageRepository(session),
            request_logs=RequestLogsRepository(session),
            sticky_sessions=StickySessionsRepository(session),
            api_keys=ApiKeysRepository(session),
            additional_usage=AdditionalUsageRepository(session),
        )


async def _selected(model: str) -> str | None:
    selection = await LoadBalancer(_repo_factory).select_account(model=model)
    return selection.account.id if selection.account is not None else None


class _StubAuthManager:
    def __init__(self, _repo: object) -> None:
        pass

    async def ensure_fresh(self, account: Account, *, force: bool = False) -> Account:
        return account


async def _no_route(account: Account, *, operation: str) -> None:
    del account, operation


async def test_new_plan_is_routable_before_the_cycle_ends(db_setup, monkeypatch) -> None:
    del db_setup
    await _add_account("free-1", "free")
    await _add_account("free-2", "free")
    leader = get_model_registry()
    free_models = [_model(FREE_MODEL)]
    await leader.update(
        {"free": free_models},
        per_account_results={"free-1": ("free", free_models), "free-2": ("free", free_models)},
        active_account_plans={"free-1": "free", "free-2": "free"},
    )

    assert leader.is_suppressed_model(PLUS_MODEL)
    assert await _selected(PLUS_MODEL) is None

    clock_offset = [0.0]
    real_monotonic = time.monotonic
    monkeypatch.setattr(time, "monotonic", lambda: real_monotonic() + clock_offset[0])

    free_1_started = asyncio.Event()
    release_free_1 = asyncio.Event()
    free_2_started = asyncio.Event()
    release_free_2 = asyncio.Event()

    async def _fetch_models_for_plan(access_token: str, account_id: str | None, **kwargs: object) -> list:
        if account_id == "chatgpt-plus-1":
            return [_model(PLUS_MODEL)]
        if account_id == "chatgpt-free-1":
            free_1_started.set()
            await release_free_1.wait()
        elif account_id == "chatgpt-free-2":
            free_2_started.set()
            await release_free_2.wait()
        return list(free_models)

    monkeypatch.setattr(scheduler_module, "AuthManager", _StubAuthManager)
    monkeypatch.setattr(scheduler_module, "fetch_models_for_plan", _fetch_models_for_plan)
    monkeypatch.setattr(scheduler_module, "_resolve_upstream_route_for_account", _no_route)
    monkeypatch.setattr(invalidation_module, "_poller", CacheInvalidationPoller(SessionLocal))

    follower = ModelRegistry(ttl_seconds=300.0)
    follower_poller = CacheInvalidationPoller(SessionLocal)
    follower_poller.on_invalidation(NAMESPACE_MODEL_REGISTRY, reconcile_model_registry_from_store)
    await follower_poller._poll_once()

    async def _follower_poll() -> None:
        with monkeypatch.context() as patch:
            patch.setattr(store_module, "get_model_registry", lambda: follower)
            await follower_poller._poll_once()

    async def _follower_selected(model: str) -> str | None:
        with monkeypatch.context() as patch:
            patch.setattr(load_balancer_module, "get_model_registry", lambda: follower)
            return await _selected(model)

    scheduler = scheduler_module.ModelRefreshScheduler(interval_seconds=300, enabled=True)
    cycle = asyncio.create_task(scheduler._refresh_as_leader())
    try:
        await asyncio.wait_for(free_1_started.wait(), timeout=5)
        # The plus account appears after the cycle read its account list.
        await _add_account("plus-1", "plus")
        clock_offset[0] += 61.0
        release_free_1.set()
        await asyncio.wait_for(free_2_started.wait(), timeout=5)

        assert not cycle.done()
        assert await _selected(PLUS_MODEL) == "plus-1"
        assert await _selected(FREE_MODEL) in {"free-1", "free-2"}
        await _follower_poll()
        follower_snapshot = follower.get_snapshot()
        assert follower_snapshot is not None
        assert follower_snapshot.account_plans == {"free-1": "free", "free-2": "free", "plus-1": "plus"}
        assert await _follower_selected(PLUS_MODEL) == "plus-1"
        assert await _follower_selected(FREE_MODEL) in {"free-1", "free-2"}
    finally:
        release_free_1.set()
        release_free_2.set()
        assert await asyncio.wait_for(cycle, timeout=5) is True

    assert await _selected(PLUS_MODEL) == "plus-1"
    assert await _selected(FREE_MODEL) in {"free-1", "free-2"}
    await _follower_poll()
    assert follower.applied_content_hash == leader.applied_content_hash
    assert await _follower_selected(PLUS_MODEL) == "plus-1"
    assert await _follower_selected(FREE_MODEL) in {"free-1", "free-2"}
    leader_snapshot = leader.get_snapshot()
    follower_snapshot = follower.get_snapshot()
    assert leader_snapshot is not None and follower_snapshot is not None
    assert leader_snapshot.account_plans == {"free-1": "free", "free-2": "free", "plus-1": "plus"}
    assert replace(follower_snapshot, fetched_at=0.0) == replace(leader_snapshot, fetched_at=0.0)


async def _persisted_free_registry() -> ModelRegistry:
    registry = get_model_registry()
    free_models = [_model(FREE_MODEL)]
    await registry.update(
        {"free": free_models},
        per_account_results={"free-1": ("free", free_models)},
        active_account_plans={"free-1": "free"},
    )
    await scheduler_module._persist_registry_state_and_bump()
    assert registry.applied_content_hash is not None
    return registry


async def test_cancelled_persist_lets_the_lease_loss_reconcile_restore_the_store(db_setup, monkeypatch) -> None:
    del db_setup
    registry = await _persisted_free_registry()
    plus_models = [_model(PLUS_MODEL)]
    await registry.add_account_catalogs({"plus-1": ("plus", plus_models)}, current_plans={"plus-1": "plus"})

    async def _cancelled(*_args: object, **_kwargs: object) -> bool:
        raise asyncio.CancelledError

    with monkeypatch.context() as patch:
        patch.setattr(scheduler_module, "persist_registry_snapshot", _cancelled)
        with pytest.raises(asyncio.CancelledError):
            await scheduler_module._persist_registry_state_and_bump()

    assert await reconcile_model_registry_from_store() is True
    snapshot = registry.get_snapshot()
    assert snapshot is not None and snapshot.account_plans == {"free-1": "free"}


async def test_stale_reconcile_cannot_land_inside_a_publish(db_setup, monkeypatch) -> None:
    """A load of an older row that finishes during the leader's write must not replace the newer snapshot."""
    del db_setup
    registry = await _persisted_free_registry()
    registry.note_applied_content_hash("handoff")  # the stored row was not applied here yet
    reconcile: asyncio.Task[bool] | None = None
    original_persist = scheduler_module.persist_registry_snapshot

    async def _persist(*args: Any, **kwargs: Any) -> bool:
        nonlocal reconcile
        reconcile = asyncio.create_task(reconcile_model_registry_from_store())
        while not payload_loaded.is_set():
            await asyncio.sleep(0)
        for _ in range(20):
            await asyncio.sleep(0)
        return await original_persist(*args, **kwargs)

    payload_loaded = asyncio.Event()
    original_decode = store_module.decode_registry_payload

    def _decode(payload: str, *, refreshed_at: datetime) -> ModelRegistryExport:
        payload_loaded.set()
        return original_decode(payload, refreshed_at=refreshed_at)

    monkeypatch.setattr(scheduler_module, "persist_registry_snapshot", _persist)
    monkeypatch.setattr(store_module, "decode_registry_payload", _decode)

    async with store_module.registry_publication_lock:
        await registry.add_account_catalogs(
            {"plus-1": ("plus", [_model(PLUS_MODEL)])}, current_plans={"plus-1": "plus"}
        )
        await scheduler_module._persist_registry_state_and_bump()
    assert reconcile is not None
    await asyncio.wait_for(reconcile, timeout=5)

    snapshot = registry.get_snapshot()
    assert snapshot is not None and snapshot.account_plans == {"free-1": "free", "plus-1": "plus"}
    encoded = store_module.encode_registry_export(await registry.export_state())
    assert registry.applied_content_hash == encoded.content_hash


async def test_reconcile_of_an_expired_row_cannot_clear_a_newer_publish(db_setup, monkeypatch) -> None:
    del db_setup
    registry = await _persisted_free_registry()
    registry.note_applied_content_hash("handoff")
    monkeypatch.setattr(store_module, "_snapshot_age_seconds", lambda _header: 10**9)

    async with store_module.registry_publication_lock:
        reconcile = asyncio.create_task(reconcile_model_registry_from_store())
        while not store_module.registry_publication_lock.statistics().tasks_waiting:
            await asyncio.sleep(0)
        await registry.add_account_catalogs(
            {"plus-1": ("plus", [_model(PLUS_MODEL)])}, current_plans={"plus-1": "plus"}
        )
        await scheduler_module._persist_registry_state_and_bump()
        monkeypatch.setattr(store_module, "_snapshot_age_seconds", lambda _header: 0.0)

    assert await asyncio.wait_for(reconcile, timeout=5) is False
    snapshot = registry.get_snapshot()
    assert snapshot is not None and snapshot.account_plans == {"free-1": "free", "plus-1": "plus"}


@pytest.mark.parametrize("ages", [[10**9, 0], [0, 10**9]], ids=["clear-first", "confirmation-first"])
async def test_reconcile_of_an_expired_row_cannot_clear_a_same_content_revival(db_setup, monkeypatch, ages) -> None:
    """One reconcile read the expired row, one the same content after the leader revived it."""
    del db_setup
    registry = await _persisted_free_registry()
    reads = iter(ages)
    monkeypatch.setattr(store_module, "_snapshot_age_seconds", lambda _header: next(reads, 0))

    lock = store_module.registry_publication_lock
    tasks: list[asyncio.Task[bool]] = []
    async with lock:
        for expected_waiters in (1, 2):
            tasks.append(asyncio.create_task(reconcile_model_registry_from_store()))
            while lock.statistics().tasks_waiting < expected_waiters:
                await asyncio.sleep(0)

    await asyncio.wait_for(asyncio.gather(*tasks), timeout=5)
    snapshot = registry.get_snapshot()
    assert snapshot is not None and snapshot.account_plans == {"free-1": "free"}
