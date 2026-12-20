from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field
from typing import cast

from app.core.auth.refresh import RefreshError
from app.core.cache.invalidation import NAMESPACE_MODEL_REGISTRY, get_cache_invalidation_poller
from app.core.clients.codex_version import get_codex_version_cache
from app.core.clients.http import refresh_http_client
from app.core.clients.model_fetcher import ModelFetchError, _parse_upstream_model, fetch_models_for_plan
from app.core.config.settings import get_settings
from app.core.crypto import TokenEncryptor
from app.core.openai.model_registry import (
    ModelRegistrySnapshot,
    UpstreamModel,
    _merge_service_tier_metadata,
    get_model_registry,
)
from app.core.openai.model_registry_store import (
    encode_registry_export,
    persist_registry_snapshot,
    reconcile_model_registry_from_store,
    registry_publication_lock,
)
from app.core.scheduling.leader_election_handle import get_leader_election as _get_leader_election
from app.core.types import JsonValue
from app.core.upstream_proxy import ResolvedUpstreamRoute, resolve_upstream_route
from app.db.models import Account, AccountStatus
from app.db.session import detach_session_objects, get_background_session
from app.modules.accounts.auth_manager import AuthManager
from app.modules.accounts.background_repository import BackgroundAccountsRepository
from app.modules.accounts.repository import AccountsRepository
from app.modules.proxy.account_cache import get_account_selection_cache

logger = logging.getLogger(__name__)

# Registry refresh cadence (fixed; issue #1340 / PRINCIPLES.md P2). The
# scheduler keeps ``interval_seconds`` as a constructor field so tests can
# exercise the loop with a short interval.
_REFRESH_INTERVAL_SECONDS = 300

# Catalog strings at least this long (instruction templates of tens of KB) are
# shared across accounts within one refresh cycle; see _pool_models.
_POOL_MIN_CHARS = 1024

# While a cycle runs, accounts of plans missing from the registry are looked
# for at most this often, plus once before the first fetch and once before the
# final publish. A cycle over ~2,600 accounts takes ~40 minutes.
_NEW_PLAN_LOOK_INTERVAL_SECONDS = 60
# Lets one or two broken accounts of a plan coexist with a working one while
# keeping a look to a few seconds (~0.9 s per fetch).
_NEW_PLAN_ACCOUNTS_PER_LOOK = 3


@dataclass(slots=True)
class _TransportRecoveryState:
    attempted: bool = False


@dataclass(slots=True)
class _FetchResult:
    models: list[UpstreamModel]
    account_models: dict[str, tuple[str, list[UpstreamModel]]]


@dataclass(slots=True)
class _CycleResults:
    per_plan_results: dict[str, list[UpstreamModel]]
    per_account_results: dict[str, tuple[str, list[UpstreamModel]]]
    active_account_plans: dict[str, str]


async def _warm_codex_version_cache() -> None:
    """Refresh the in-process Codex client version on every replica.

    The version is presented as the outbound fingerprint of non-native
    requests (``codex_cli_rs/<version>``); upstream gates newer models on it.
    It used to be fetched only inside the leader's model refresh, so a
    non-leader replica -- for instance the live color of a blue/green pair
    whose standby still holds the scheduler lease -- served the configured
    fallback version indefinitely and had its non-native ``gpt-6-astra``
    requests rejected with "requires a newer version of Codex". The fetch is
    a public GitHub/npm lookup (no account token) cached for an hour, so
    every replica may perform it, and it must never fail the tick.
    """
    try:
        await get_codex_version_cache().get_version()
    except Exception:  # pragma: no cover - the cache itself already logs and falls back
        logger.warning("Codex client version warm-up failed; keeping the cached or default version", exc_info=True)


@dataclass(slots=True)
class ModelRefreshScheduler:
    interval_seconds: int
    enabled: bool
    _task: asyncio.Task[None] | None = None
    _stop: asyncio.Event = field(default_factory=asyncio.Event)

    async def start(self) -> None:
        if not self.enabled:
            return
        if self._task and not self._task.done():
            return
        self._stop.clear()
        self._task = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        if not self._task:
            return
        self._stop.set()
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task
        self._task = None

    async def _run_loop(self) -> None:
        while not self._stop.is_set():
            await _warm_codex_version_cache()
            await self._refresh_once()
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.interval_seconds)
            except asyncio.TimeoutError:
                continue

    async def _refresh_once(self) -> None:
        ran_as_leader = await _get_leader_election().run_if_leader(self._refresh_as_leader)
        if not ran_as_leader:
            # Never fetch upstream on a non-leader; reconcile from the persisted
            # snapshot instead. This is the TTL backstop for a lost invalidation
            # bump — the 0.5s cache-invalidation poller is the fast path. Also
            # covers losing the lease mid-refresh, where run_if_leader returns
            # None after cancelling the body.
            await reconcile_model_registry_from_store()

    async def _refresh_as_leader(self) -> bool:
        try:
            async with get_background_session() as session:
                accounts_repo = AccountsRepository(session)
                accounts = await accounts_repo.list_accounts()
                detach_session_objects(session)
            grouped = _group_by_plan(accounts)
            if not grouped:
                await _clear_registry_and_bump()
                return True

            encryptor = TokenEncryptor()
            # One pool per leader cycle: every account's catalog repeats the same
            # large instruction strings, so they are held once instead of once
            # per account until registry.update(). Dropped when the cycle ends.
            string_pool: dict[str, str] = {}
            per_plan_results: dict[str, list[UpstreamModel]] = {}
            per_account_results: dict[str, tuple[str, list[UpstreamModel]]] = {}
            active_account_plans: dict[str, str] = {}
            registry = get_model_registry()

            # Accounts of a plan with no models in the snapshot match nothing
            # until the cycle that fetched them ends, so the cycle publishes them
            # early (see openspec change route-new-plans-during-model-refresh).
            last_look_at: float | None = None
            look_tries: Counter[str] = Counter()
            failed_in_look: set[str] = set()
            observed_plans: dict[str, str] = {}
            early_results: dict[str, tuple[str, list[UpstreamModel]]] = {}
            main_after_early: set[str] = set()
            snapshot_before_early: ModelRegistrySnapshot | None = None
            early_snapshot: ModelRegistrySnapshot | None = None
            early_slugs: set[str] = set()
            write_pending = False

            async def look_for_new_plans(*, final: bool = False) -> None:
                """Fetch accounts of missing plans; the final look leaves publishing to the cycle."""
                nonlocal last_look_at, snapshot_before_early, early_snapshot, write_pending
                if (
                    not final
                    and last_look_at is not None
                    and time.monotonic() - last_look_at < _NEW_PLAN_LOOK_INTERVAL_SECONDS
                ):
                    return
                snapshot = registry.get_snapshot()
                if snapshot is None:
                    return
                added: dict[str, tuple[str, list[UpstreamModel]]] = {}
                try:
                    async with get_background_session() as session:
                        accounts_repo = AccountsRepository(session)
                        routable = await accounts_repo.list_routable_account_plans()
                        observed_plans.clear()
                        observed_plans.update(
                            (account_id, plan_type) for account_id, (plan_type, _status) in routable.items()
                        )
                        held_plans = snapshot.account_plans | {
                            account_id: plan_type for account_id, (plan_type, _models) in early_results.items()
                        }
                        picked = _new_plan_candidates(routable, snapshot, held_plans, look_tries, failed_in_look)
                        rows = await accounts_repo.list_accounts_by_ids(picked)
                        detach_session_objects(session)
                    rows_by_plan: dict[str, list[Account]] = {}
                    for row in rows:
                        if row.status == AccountStatus.ACTIVE and row.plan_type == routable[row.id][0]:
                            rows_by_plan.setdefault(row.plan_type, []).append(row)

                    fetched_accounts: dict[str, tuple[str, list[UpstreamModel]]] = {}
                    for plan_rows in rows_by_plan.values():
                        look_tries.update(row.id for row in plan_rows)
                        result = await _fetch_with_failover(plan_rows, encryptor, string_pool=string_pool)
                        fetched = result.account_models if result is not None else {}
                        failed_in_look.update(row.id for row in plan_rows if row.id not in fetched)
                        failed_in_look.difference_update(fetched)
                        fetched_accounts.update(fetched)
                    for account_id, (plan_type, _models) in fetched_accounts.items():
                        # Authentication may adopt a refreshed row with a new plan.
                        observed_plans[account_id] = plan_type
                        main_after_early.discard(account_id)
                    early_results.update(fetched_accounts)
                    added = fetched_accounts
                except Exception:
                    logger.warning("Model registry look for missing plans failed", exc_info=True)
                if not final:
                    async with registry_publication_lock:
                        if write_pending:
                            # A reconcile may have replaced the unpersisted catalogs; add them again.
                            added = {
                                account_id: result
                                for account_id, result in early_results.items()
                                if observed_plans.get(account_id) == result[0]
                            }
                        if added:
                            if registry.get_snapshot() is not early_snapshot:
                                # The first early publish, or a reconcile imported a newer catalog since.
                                snapshot_before_early = registry.get_snapshot()
                            await registry.add_account_catalogs(added, current_plans=observed_plans)
                            early_snapshot = registry.get_snapshot()
                            early_slugs.update(model.slug for _plan, models in added.values() for model in models)
                            get_account_selection_cache().invalidate()
                            logger.info(
                                "Model registry published accounts of missing plans accounts=%d plans=%s",
                                len(added),
                                sorted({plan_type for plan_type, _models in added.values()}),
                            )
                            await _persist_registry_state_and_bump()
                            write_pending = registry.applied_content_hash is None
                # Counted from the end, so slow fetches or writes cannot fill the cycle with looks.
                last_look_at = time.monotonic()

            async def before_main_account(account: Account) -> None:
                await look_for_new_plans()
                if account.id in early_results:
                    main_after_early.add(account.id)

            await look_for_new_plans()
            for plan_type, candidates in grouped.items():
                for account in candidates:
                    active_account_plans[account.id] = plan_type
                result = await _fetch_with_failover(
                    candidates,
                    encryptor,
                    string_pool=string_pool,
                    before_account=before_main_account,
                )
                if result is not None:
                    per_plan_results[plan_type] = result.models
                    per_account_results.update(result.account_models)

            if per_plan_results:
                await look_for_new_plans(final=True)
                if early_results:
                    reconciled = _reconcile_cycle_results(
                        cycle_plans=active_account_plans,
                        main_results=per_account_results,
                        refreshed_plans=per_plan_results.keys(),
                        early_results=early_results,
                        main_after_early=main_after_early,
                        observed_plans=observed_plans,
                    )
                    if not reconciled.active_account_plans:
                        await _clear_registry_and_bump()
                        return True
                    per_plan_results = reconciled.per_plan_results
                    per_account_results = reconciled.per_account_results
                    active_account_plans = reconciled.active_account_plans
                async with registry_publication_lock:
                    await registry.update(
                        per_plan_results,
                        per_account_results=per_account_results,
                        active_account_plans=active_account_plans,
                        carry_over_from=snapshot_before_early if registry.get_snapshot() is early_snapshot else None,
                        early_slugs=early_slugs,
                    )
                    snapshot = registry.get_snapshot()
                    total_models = len(snapshot.models) if snapshot else 0
                    logger.info(
                        "Model registry refreshed plans=%d total_models=%d",
                        len(per_plan_results),
                        total_models,
                    )
                    get_account_selection_cache().invalidate()
                    await _persist_registry_state_and_bump()
            else:
                logger.warning("Model registry refresh failed for all plans")
                # Every upstream fetch failed, so the leader made no change and
                # never advances the persisted ``refreshed_at``. Followers drop
                # to the bootstrap floor once the store row ages past
                # ``model_registry_snapshot_max_age_seconds``; reconcile here so
                # the leader applies the same expiry instead of serving its now
                # stale in-memory catalog indefinitely under a prolonged
                # upstream outage. On a still-fresh row this is a no-op because
                # the leader's applied content hash already matches the store.
                await reconcile_model_registry_from_store()
        except Exception:
            logger.exception("Model registry refresh loop failed")
        # Ran as leader (even on internal failure): signal completion so the
        # caller does not additionally reconcile from the persisted snapshot.
        return True


async def _clear_registry_and_bump() -> None:
    async with registry_publication_lock:
        await get_model_registry().clear()
        get_account_selection_cache().invalidate()
        logger.info("Model registry cleared because no active accounts remain")
        await _persist_registry_state_and_bump()


def _new_plan_candidates(
    routable: Mapping[str, tuple[str, AccountStatus]],
    snapshot: ModelRegistrySnapshot,
    held_plans: Mapping[str, str],
    tries: Counter[str],
    failed: Collection[str],
) -> list[str]:
    """Least-tried active accounts per plan that the snapshot cannot route by catalog yet.

    An account qualifies when neither the snapshot nor this cycle holds a
    catalog for it under its current plan (``held_plans``), and either the plan
    has no models or the account failed an earlier look; siblings of one plan
    can advertise different models.
    """
    by_plan: dict[str, list[str]] = {}
    for account_id, (plan_type, status) in routable.items():
        if status != AccountStatus.ACTIVE or held_plans.get(account_id) == plan_type:
            continue
        if snapshot.plan_models.get(plan_type) and account_id not in failed:
            continue
        by_plan.setdefault(plan_type, []).append(account_id)
    return [
        account_id
        for account_ids in by_plan.values()
        for account_id in sorted(account_ids, key=lambda account_id: (tries[account_id], account_id))[
            :_NEW_PLAN_ACCOUNTS_PER_LOOK
        ]
    ]


def _reconcile_cycle_results(
    *,
    cycle_plans: Mapping[str, str],
    main_results: Mapping[str, tuple[str, list[UpstreamModel]]],
    refreshed_plans: Iterable[str],
    early_results: Mapping[str, tuple[str, list[UpstreamModel]]],
    main_after_early: Collection[str],
    observed_plans: Mapping[str, str],
) -> _CycleResults:
    """Combine the main pass with the catalogs published early, per account.

    Accounts missing from the latest observation are dropped, results recorded
    under a plan the account no longer has are discarded, and of the rest the
    newer one wins. Plan results are rebuilt from the kept accounts, so a
    superseded or withdrawn catalog leaves nothing behind; a refreshed plan
    with no result left stays as an empty entry so ``update`` withdraws it.
    """
    active_account_plans = {
        account_id: observed_plans[account_id]
        for account_id in (*cycle_plans, *early_results)
        if account_id in observed_plans
    }
    per_account_results: dict[str, tuple[str, list[UpstreamModel]]] = {}
    for account_id, plan_type in active_account_plans.items():
        main = main_results.get(account_id)
        early = early_results.get(account_id)
        main = main if main is not None and main[0] == plan_type else None
        early = early if early is not None and early[0] == plan_type else None
        newer = main if main is not None and (early is None or account_id in main_after_early) else early
        if newer is not None:
            per_account_results[account_id] = newer
    plan_results: dict[str, list[list[UpstreamModel]]] = {plan_type: [] for plan_type in refreshed_plans}
    for plan_type, models in per_account_results.values():
        plan_results.setdefault(plan_type, []).append(models)
    return _CycleResults(
        per_plan_results={
            plan_type: _merge_same_plan_model_results(results) for plan_type, results in plan_results.items()
        },
        per_account_results=per_account_results,
        active_account_plans=active_account_plans,
    )


async def _persist_registry_state_and_bump() -> None:
    """Persist the leader's registry state, then bump the bus (write-then-bump).

    A persist failure degrades to leader-local refresh behavior: the in-memory
    registry already holds the refreshed catalog and persistence is retried on
    the next cycle. The applied-hash marker is reset on failure because the
    in-memory state now diverges from the persisted row; leaving the old hash
    in place would make a later reconcile (e.g. after losing leadership) treat
    the store's row as already applied and never converge back to it.
    """
    registry = get_model_registry()
    try:
        export = await registry.export_state()
        encoded = encode_registry_export(export)
        async with get_background_session() as session:
            changed = await persist_registry_snapshot(
                session,
                encoded=encoded,
                leader_id=get_settings().http_responses_session_bridge_instance_id,
            )
        registry.note_applied_content_hash(encoded.content_hash)
    except asyncio.CancelledError:
        # Lease lost mid-persist: let the follower reconcile restore the stored row.
        registry.note_applied_content_hash(None)
        raise
    except Exception:
        registry.note_applied_content_hash(None)
        logger.warning(
            "Model registry snapshot persist failed; serving leader-local refresh until next cycle",
            exc_info=True,
        )
        return
    if changed:
        poller = get_cache_invalidation_poller()
        if poller is not None:
            await poller.bump(NAMESPACE_MODEL_REGISTRY)


def _group_by_plan(accounts: list[Account]) -> dict[str, list[Account]]:
    grouped: dict[str, list[Account]] = {}
    for account in accounts:
        if account.status != AccountStatus.ACTIVE:
            continue
        plan_type = account.plan_type
        if not plan_type:
            continue
        grouped.setdefault(plan_type, []).append(account)
    return grouped


def _error_summary(exc: BaseException) -> str:
    if isinstance(exc, ModelFetchError):
        summary = f"status={exc.status_code} transport={exc.transport_error}"
        if exc.message:
            summary = f"{summary} message={_compact_error_message(exc.message)}"
        return summary
    if isinstance(exc, RefreshError):
        summary = f"code={exc.code} permanent={exc.is_permanent} transport={exc.transport_error}"
        if exc.message:
            summary = f"{summary} message={_compact_error_message(exc.message)}"
        return summary

    message = _compact_error_message(str(exc))
    if message:
        return f"{exc.__class__.__name__}: {message}"
    return exc.__class__.__name__


def _compact_error_message(message: str) -> str:
    return " ".join(message.split())


async def _fetch_with_failover(
    candidates: list[Account],
    encryptor: TokenEncryptor,
    accounts_repo: AccountsRepository | None = None,
    *,
    string_pool: dict[str, str] | None = None,
    before_account: Callable[[Account], Awaitable[None]] | None = None,
) -> _FetchResult | None:
    transport_recovery = _TransportRecoveryState()
    successful_results: list[list[UpstreamModel]] = []
    account_models: dict[str, tuple[str, list[UpstreamModel]]] = {}
    auth_accounts_repo = accounts_repo or BackgroundAccountsRepository()
    auth_manager = AuthManager(auth_accounts_repo)

    for account in candidates:
        if before_account is not None:
            await before_account(account)
        try:
            account = await _ensure_fresh_with_transport_recovery(
                auth_manager,
                account,
                transport_recovery=transport_recovery,
            )
            models = await _fetch_models_with_transport_recovery(
                account,
                encryptor,
                transport_recovery=transport_recovery,
            )
            if string_pool is not None:
                models = _pool_models(models, string_pool)
            successful_results.append(models)
            account_models[account.id] = (account.plan_type, models)
        except ModelFetchError as exc:
            if exc.status_code == 401:
                try:
                    account = await _ensure_fresh_with_transport_recovery(
                        auth_manager,
                        account,
                        force=True,
                        transport_recovery=transport_recovery,
                    )
                    models = await _fetch_models_with_transport_recovery(
                        account,
                        encryptor,
                        transport_recovery=transport_recovery,
                    )
                    if string_pool is not None:
                        models = _pool_models(models, string_pool)
                    successful_results.append(models)
                    account_models[account.id] = (account.plan_type, models)
                    continue
                except Exception as retry_exc:
                    logger.warning(
                        "Model fetch auth retry failed account=%s plan=%s initial_error=%s retry_error=%s",
                        account.id,
                        account.plan_type,
                        _error_summary(exc),
                        _error_summary(retry_exc),
                    )
                    continue
            logger.warning(
                "Model fetch failed account=%s plan=%s error=%s",
                account.id,
                account.plan_type,
                _error_summary(exc),
            )
            continue
        except RefreshError as exc:
            logger.warning(
                "Token refresh failed for model fetch account=%s plan=%s error=%s",
                account.id,
                account.plan_type,
                _error_summary(exc),
            )
            continue
        except Exception as exc:
            logger.warning(
                "Unexpected error during model fetch account=%s plan=%s error=%s",
                account.id,
                account.plan_type,
                _error_summary(exc),
                exc_info=True,
            )
            continue
    merged_models = _merge_same_plan_model_results(successful_results)
    if not successful_results:
        return None
    return _FetchResult(models=merged_models, account_models=account_models)


def _pool_models(models: list[UpstreamModel], pool: dict[str, str]) -> list[UpstreamModel]:
    """Re-parse each model from its raw payload with large strings shared via ``pool``.

    The fetcher builds every model as ``_parse_upstream_model(entry)`` with
    ``raw`` a verbatim copy of ``entry``, so re-parsing the pooled raw yields an
    equal model whose typed fields reference the same canonical strings.
    """
    return [_parse_upstream_model(cast(dict[str, JsonValue], _pool_json(model.raw, pool))) for model in models]


def _pool_json(value: JsonValue, pool: dict[str, str]) -> JsonValue:
    if isinstance(value, str):
        return pool.setdefault(value, value) if len(value) >= _POOL_MIN_CHARS else value
    if isinstance(value, dict):
        return {key: _pool_json(item, pool) for key, item in value.items()}
    if isinstance(value, list):
        return [_pool_json(item, pool) for item in value]
    return value


def _merge_same_plan_model_results(successful_results: list[list[UpstreamModel]]) -> list[UpstreamModel]:
    if not successful_results:
        return []

    merged_by_slug: dict[str, UpstreamModel] = {}
    for models in successful_results:
        for model in models:
            existing = merged_by_slug.get(model.slug)
            merged_by_slug[model.slug] = model if existing is None else _merge_service_tier_metadata(existing, model)
    return list(merged_by_slug.values())


async def _ensure_fresh_with_transport_recovery(
    auth_manager: AuthManager,
    account: Account,
    *,
    transport_recovery: _TransportRecoveryState,
    force: bool = False,
) -> Account:
    try:
        return await auth_manager.ensure_fresh(account, force=force)
    except RefreshError as exc:
        if not exc.transport_error or transport_recovery.attempted:
            raise

        await _refresh_http_client_after_transport_error(account, exc)
        transport_recovery.attempted = True
        return await auth_manager.ensure_fresh(account, force=force)


async def _fetch_models_with_transport_recovery(
    account: Account,
    encryptor: TokenEncryptor,
    *,
    transport_recovery: _TransportRecoveryState,
) -> list[UpstreamModel]:
    access_token = encryptor.decrypt(account.access_token_encrypted)
    account_id = account.chatgpt_account_id
    route = await _resolve_upstream_route_for_account(account, operation="model_discovery")

    try:
        return await fetch_models_for_plan(
            access_token,
            account_id,
            route=route,
            allow_direct_egress=route is None,
        )
    except ModelFetchError as exc:
        if not exc.transport_error or transport_recovery.attempted:
            raise

        await _refresh_http_client_after_transport_error(account, exc)
        transport_recovery.attempted = True
        access_token = encryptor.decrypt(account.access_token_encrypted)
        account_id = account.chatgpt_account_id
        route = await _resolve_upstream_route_for_account(account, operation="model_discovery")
        return await fetch_models_for_plan(
            access_token,
            account_id,
            route=route,
            allow_direct_egress=route is None,
        )


async def _resolve_upstream_route_for_account(account: Account, *, operation: str) -> ResolvedUpstreamRoute | None:
    async with get_background_session() as session:
        return await resolve_upstream_route(
            session,
            account_id=account.id,
            operation=operation,
            scope="account",
        )


async def _refresh_http_client_after_transport_error(account: Account, transport_exc: BaseException) -> None:
    try:
        await refresh_http_client()
    except Exception as refresh_exc:
        logger.warning(
            "Model fetch transport recovery failed account=%s plan=%s transport_error=%s refresh_error=%s",
            account.id,
            account.plan_type,
            _error_summary(transport_exc),
            _error_summary(refresh_exc),
        )
        raise
    logger.info(
        "Refreshed shared HTTP client after model fetch transport error; retrying account=%s plan=%s error=%s",
        account.id,
        account.plan_type,
        _error_summary(transport_exc),
    )


def build_model_refresh_scheduler() -> ModelRefreshScheduler:
    settings = get_settings()
    return ModelRefreshScheduler(
        interval_seconds=_REFRESH_INTERVAL_SECONDS,
        enabled=settings.model_registry_enabled,
    )
