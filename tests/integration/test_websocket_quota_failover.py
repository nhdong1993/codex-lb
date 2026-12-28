"""Quota-rejected Codex WebSocket turns move to another account.

Real account selection, sticky mapping and health persistence run against the
test database; only the upstream sockets (and token refresh) are faked.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

import app.modules.proxy.api as proxy_api_module
import app.modules.proxy.service as proxy_module
from app.core.auth.refresh import RefreshError
from app.core.crypto import TokenEncryptor
from app.core.errors import openai_error
from app.db.models import Account, AccountStatus, StickySession, StickySessionKind
from app.db.session import SessionLocal
from app.modules.api_keys.service import ApiKeyData, ApiKeyUsageReservationData
from app.modules.proxy import affinity as affinity_module
from app.modules.proxy._service.websocket import mixin as websocket_mixin_module
from app.modules.proxy.account_cache import RoutingAvailabilityCache
from tests.integration.test_proxy_websocket_responses import (
    _FakeUpstreamMessage,
    _SequencedUpstreamWebSocket,
    _websocket_response_batch,
)

pytestmark = pytest.mark.integration

_PATH = "/backend-api/codex/responses"
_HEADERS = {"session_id": "quota-session", "thread-id": "quota-thread"}
_ENCRYPTED_INPUT = [
    {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "hi"}]},
    {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "ciphertext"},
    {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "go on"}]},
]
_NEUTRAL_INPUT = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "hi"}]}]


def _frame(payload: dict[str, Any]) -> list[_FakeUpstreamMessage]:
    return [_FakeUpstreamMessage("text", text=json.dumps(payload))]


def _quota(**extra: Any) -> list[_FakeUpstreamMessage]:
    error = {"type": "usage_limit_reached", "message": "The usage limit has been reached", **extra}
    return _frame({"type": "error", "status": 429, "error": error})


def _auth_failure() -> list[_FakeUpstreamMessage]:
    error = {"type": "authentication_error", "code": "invalid_api_key", "message": "token invalidated"}
    return _frame({"type": "error", "status": 401, "error": error})


def _turn(input_items: list[dict[str, Any]] | None = None, **extra: Any) -> dict[str, Any]:
    return {
        "type": "response.create",
        "model": "gpt-5.4",
        "instructions": "",
        "input": _ENCRYPTED_INPUT if input_items is None else input_items,
        "stream": True,
        **extra,
    }


@dataclass
class _Pool:
    client: TestClient
    availability: RoutingAvailabilityCache
    frames: list[list[_FakeUpstreamMessage]] = field(default_factory=list)
    opened: list[str] = field(default_factory=list)
    sockets: list[_SequencedUpstreamWebSocket] = field(default_factory=list)
    states: list[Any] = field(default_factory=list)
    penalties: list[tuple[str, dict[str, Any], str]] = field(default_factory=list)
    lease_owners: list[str | None] = field(default_factory=list)
    leases_at_selection: list[str] = field(default_factory=list)

    def held_leases(self) -> list[str]:
        leases = [state.account_response_create_lease for state in self.states]
        return [lease.account_id for lease in leases if lease is not None]

    def call(self, function: Callable[..., Any], *args: Any) -> Any:
        assert self.client.portal is not None
        return self.client.portal.call(function, *args)

    def seed(self, names: str) -> None:
        self.call(_seed_accounts, names)
        self.call(self.availability.refresh_from_db)

    @property
    def dispatched(self) -> list[str]:
        return [
            account for account, socket in zip(self.opened, self.sockets, strict=True) for _text in socket.sent_text
        ]

    def run(self, payload: dict[str, Any], *, headers: dict[str, str] | None = None) -> list[dict[str, Any]]:
        events = []
        with self.client.websocket_connect(_PATH, headers=_HEADERS if headers is None else headers) as websocket:
            websocket.send_json(payload)
            while not events or events[-1]["type"] not in {"response.completed", "response.failed", "error"}:
                events.append(websocket.receive_json())
        return events


async def _seed_accounts(names: str) -> None:
    encrypted = TokenEncryptor().encrypt("test-only")
    async with SessionLocal() as session:
        session.add_all(
            Account(
                id=f"account_{name}",
                chatgpt_account_id=f"account_{name}",
                email=f"{name}@example.com",
                plan_type="plus",
                access_token_encrypted=encrypted,
                refresh_token_encrypted=encrypted,
                id_token_encrypted=encrypted,
                last_refresh=datetime.now(timezone.utc),
                status=AccountStatus.ACTIVE,
            )
            for name in names
        )
        await session.commit()


async def _pin(key: str, kind: StickySessionKind, account_id: str) -> None:
    async with SessionLocal() as session:
        session.add(StickySession(key=key, kind=kind, account_id=account_id))
        await session.commit()


async def _sticky_owner(key: str, kind: StickySessionKind) -> str | None:
    async with SessionLocal() as session:
        query = select(StickySession.account_id).where(StickySession.key == key, StickySession.kind == kind)
        return (await session.execute(query)).scalar_one_or_none()


async def _account(account_id: str) -> Account:
    async with SessionLocal() as session:
        account = await session.get(Account, account_id)
        assert account is not None
        return account


def _thread_key() -> str:
    key = affinity_module._codex_backend_identity(_HEADERS).thread_selection_key
    assert key is not None
    return key


class _UpstreamSocket(_SequencedUpstreamWebSocket):
    def __init__(self, pool: _Pool, frames: list[_FakeUpstreamMessage]) -> None:
        super().__init__([], deferred_message_batches=[frames])
        self._pool = pool

    async def send_text(self, text: str) -> None:
        self._pool.lease_owners.extend(self._pool.held_leases() or [None])
        await super().send_text(text)


@pytest.fixture
def pool(app_instance, monkeypatch) -> Iterator[_Pool]:
    service_type = proxy_module.ProxyService
    original_penalty = service_type._handle_stream_error
    original_admission = service_type._acquire_request_state_response_create_admission
    original_select = proxy_module.LoadBalancer.select_account

    async def allow_key(_authorization, **_kwargs):
        return None

    async def allow_firewall(_websocket):
        return None

    async def open_upstream(self, account, headers, **_kwargs):
        frames = current.frames.pop(0)
        if isinstance(frames, Exception):
            current.opened.append(account.id)
            current.sockets.append(_SequencedUpstreamWebSocket([]))
            raise frames
        socket = _UpstreamSocket(current, frames)
        current.opened.append(account.id)
        current.sockets.append(socket)
        return socket

    async def penalty(self, account, error, code, *args, **kwargs):
        current.penalties.append((account.id, dict(error), code))
        return await original_penalty(self, account, error, code, *args, **kwargs)

    async def admission(self, state, **kwargs):
        if state not in current.states:
            current.states.append(state)
        await original_admission(self, state, **kwargs)

    async def select_account(self, *args, **kwargs):
        current.leases_at_selection.extend(current.held_leases())
        return await original_select(self, *args, **kwargs)

    async def ensure_fresh(self, account, **_kwargs):
        return account

    monkeypatch.setattr(proxy_api_module, "validate_proxy_api_key_authorization", allow_key)
    monkeypatch.setattr(proxy_api_module, "_websocket_firewall_denial_response", allow_firewall)
    monkeypatch.setattr(service_type, "_open_upstream_websocket", open_upstream)
    monkeypatch.setattr(service_type, "_handle_stream_error", penalty)
    monkeypatch.setattr(service_type, "_acquire_request_state_response_create_admission", admission)
    monkeypatch.setattr(service_type, "_ensure_fresh", ensure_fresh)
    monkeypatch.setattr(proxy_module.LoadBalancer, "select_account", select_account)
    availability = RoutingAvailabilityCache(SessionLocal)
    monkeypatch.setattr(websocket_mixin_module, "is_account_routing_unavailable", availability.is_unavailable)
    with TestClient(app_instance) as client:
        current = _Pool(client, availability)
        current.seed("abc")
        yield current


def _assert_no_retained_lease(pool: _Pool) -> None:
    assert pool.states
    assert pool.lease_owners == pool.dispatched
    assert pool.leases_at_selection == []
    for state in pool.states:
        assert state.account_response_create_lease is None
        assert state.api_key_reservation is None


@pytest.mark.parametrize("resets_in_seconds", [5, 600])
def test_quota_rejected_turn_moves_to_another_account(pool, resets_in_seconds):
    pool.call(_pin, _thread_key(), StickySessionKind.PROMPT_CACHE, "account_a")
    pool.frames = [_quota(resets_in_seconds=resets_in_seconds), _websocket_response_batch("resp_ok")]

    events = pool.run(_turn())

    assert [event["type"] for event in events] == ["response.created", "response.completed"]
    assert pool.dispatched[0] == "account_a"
    assert len(set(pool.dispatched)) == 2
    assert "ciphertext" in pool.sockets[1].sent_text[0]
    state = pool.states[0]
    assert state.affinity_policy.kind == StickySessionKind.PROMPT_CACHE
    assert state.affinity_policy.codex_session_source == "thread_header"
    assert pool.call(_sticky_owner, _thread_key(), StickySessionKind.PROMPT_CACHE) == pool.dispatched[1]
    _assert_no_retained_lease(pool)


def test_second_quota_rejection_reaches_third_account(pool):
    pool.frames = [_quota(), _quota(), _websocket_response_batch("resp_ok")]

    events = pool.run(_turn())

    assert events[-1]["type"] == "response.completed"
    assert sorted(pool.dispatched) == ["account_a", "account_b", "account_c"]
    _assert_no_retained_lease(pool)


def test_connection_telemetry_before_the_refusal_does_not_block_the_move(pool):
    telemetry = _frame({"type": "codex.rate_limits", "plan_type": "free", "rate_limits": {"allowed": False}})
    pool.frames = [telemetry + _quota(), _websocket_response_batch("resp_ok")]

    events = pool.run(_turn())

    assert [event["type"] for event in events] == ["codex.rate_limits", "response.created", "response.completed"]
    assert len(set(pool.dispatched)) == 2


def test_all_exhausted_accounts_surface_the_quota_error_after_three_bodies(pool):
    pool.frames = [_quota(), _quota(), _quota(), _websocket_response_batch("never")]

    terminal = pool.run(_turn())[-1]

    assert "usage_limit_reached" in json.dumps(terminal)
    assert sorted(pool.dispatched) == ["account_a", "account_b", "account_c"]
    _assert_no_retained_lease(pool)


def test_no_replacement_account_releases_the_turn(pool, monkeypatch):
    order = _keyed(monkeypatch)
    original_select = proxy_module.LoadBalancer.select_account
    pool.frames = [_quota(resets_in_seconds=600)]

    async def only_first(self, *args, **kwargs):
        if pool.dispatched:
            kwargs["exclude_account_ids"] = {"account_a", "account_b", "account_c"}
        return await original_select(self, *args, **kwargs)

    async def no_wait(*_args, **_kwargs):
        return False

    monkeypatch.setattr(proxy_module.LoadBalancer, "select_account", only_first)
    monkeypatch.setattr(websocket_mixin_module, "_sleep_for_account_selection_recovery", no_wait)

    terminal = pool.run(_turn())[-1]

    assert "previous_response_owner_unavailable" not in json.dumps(terminal)
    assert len(pool.dispatched) == 1
    assert len([step for step in order if step in {"settle", "release"}]) == 1
    _assert_no_retained_lease(pool)


@pytest.mark.parametrize("position", [0, 1, 2])
@pytest.mark.parametrize("shape", ["nested", "flat", "failed", "failed_malformed_param"])
def test_reset_hint_reaches_account_health(pool, position, shape):
    hint = {"message": "The usage limit has been reached", "resets_in_seconds": 7200}
    hinted = {
        "nested": {"type": "error", "status": 429, "error": {"type": "usage_limit_reached", **hint}},
        "flat": {"type": "error", "code": "usage_limit_reached", **hint},
        "failed": {
            "type": "response.failed",
            "response": {"status": "failed", "error": {"code": "usage_limit_reached", **hint}},
        },
        "failed_malformed_param": {
            "type": "response.failed",
            "response": {"status": "failed", "error": {"code": "usage_limit_reached", "param": [], **hint}},
        },
    }[shape]
    pool.frames = [_quota() for _ in range(position)] + [_frame(hinted)]
    if position < 2:
        pool.frames.append(_websocket_response_batch("resp_ok"))

    started = time.time()
    pool.run(_turn())

    rejected = pool.dispatched[position]
    assert [error.get("resets_in_seconds") for account, error, _code in pool.penalties if account == rejected] == [7200]
    account = pool.call(_account, rejected)
    assert account.status == AccountStatus.RATE_LIMITED
    assert account.reset_at == pytest.approx(started + 7200, abs=30)


def test_output_bearing_quota_terminal_is_not_replayed_and_keeps_reset_hint(pool):
    pool.frames = [
        _frame(
            {
                "type": "response.failed",
                "response": {
                    "status": "failed",
                    "error": {
                        "code": "usage_limit_reached",
                        "message": "The usage limit has been reached",
                        "resets_in_seconds": 7200,
                    },
                    "usage": {"input_tokens": 1, "output_tokens": 2, "total_tokens": 3},
                },
            }
        ),
        _websocket_response_batch("never"),
    ]

    terminal = pool.run(_turn())[-1]

    assert "usage_limit_reached" in json.dumps(terminal)
    assert len(pool.dispatched) == 1
    assert pool.penalties[0][1]["resets_in_seconds"] == 7200


def test_legacy_hard_owner_stays_on_its_account(pool, monkeypatch):
    async def no_wait(*_args, **_kwargs):
        return False

    monkeypatch.setattr(websocket_mixin_module, "_sleep_for_account_selection_recovery", no_wait)
    pool.call(_pin, _HEADERS["session_id"], StickySessionKind.CODEX_SESSION, "account_b")
    pool.frames = [_quota(resets_in_seconds=600), _websocket_response_batch("never")]

    terminal = pool.run(_turn())[-1]

    assert terminal["type"] != "response.completed"
    assert pool.dispatched == ["account_b"]


@pytest.mark.parametrize("owner", ["previous_response", "file", "turn_state", "conversation"])
def test_owned_turn_stays_on_its_account(pool, monkeypatch, owner):
    async def resolve_owner(self, **_kwargs):
        return "account_b"

    async def no_wait(*_args, **_kwargs):
        return False

    monkeypatch.setattr(websocket_mixin_module, "_sleep_for_account_selection_recovery", no_wait)
    headers = dict(_HEADERS)
    payload = _turn()
    if owner == "previous_response":
        monkeypatch.setattr(proxy_module.ProxyService, "_resolve_websocket_previous_response_owner", resolve_owner)
        payload = _turn(previous_response_id="resp_owned")
    elif owner == "file":
        from app.dependencies import get_proxy_service_for_app

        service = get_proxy_service_for_app(pool.client.app)
        pool.call(service._pin_file_account, "file-owned", "account_b")
        file_part = {"type": "input_file", "file_id": "file-owned"}
        payload = _turn([{"type": "message", "role": "user", "content": [file_part]}])
    elif owner == "turn_state":
        monkeypatch.setattr(proxy_module.ProxyService, "_resolve_compact_turn_state_owner", resolve_owner)
        headers["x-codex-turn-state"] = "client-turn-state"
    else:
        pool.call(_pin, _HEADERS["session_id"], StickySessionKind.CODEX_SESSION, "account_b")
        payload = _turn(conversation="conv_owned")
    pool.frames = [_quota(resets_in_seconds=600), _websocket_response_batch("never")]

    terminal = pool.run(payload, headers=headers)[-1]

    assert terminal["type"] != "response.completed"
    assert pool.dispatched == ["account_b"]


@pytest.mark.parametrize("quota_rejections", [1, 2])
def test_auth_recovery_still_works_after_quota_rejections(pool, quota_rejections):
    pool.frames = [_quota()] * quota_rejections + [_auth_failure(), _websocket_response_batch("resp_ok")]

    events = pool.run(_turn(_NEUTRAL_INPUT))

    assert events[-1]["type"] == "response.completed"
    assert len(set(pool.dispatched)) == quota_rejections + 1
    # The token refresh retries the same account.
    assert pool.dispatched[-1] == pool.dispatched[-2]


def test_auth_failover_after_quota_rejections_takes_its_own_lease(pool):
    pool.seed("d")
    pool.frames = [_quota(), _quota(), _auth_failure(), _auth_failure(), _websocket_response_batch("resp_ok")]

    events = pool.run(_turn(_NEUTRAL_INPUT))

    assert events[-1]["type"] == "response.completed"
    assert len(set(pool.dispatched)) == 4
    assert pool.lease_owners == pool.dispatched


def test_refresh_contention_after_quota_rejections_takes_its_own_lease(pool, monkeypatch):
    pool.seed("d")

    async def ensure_fresh(self, account, *, force=False, **_kwargs):
        if force:
            raise RefreshError("refresh_claim_timeout", "claim held elsewhere", False, transport_error=True)
        return account

    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh", ensure_fresh)
    pool.frames = [_quota(), _quota(), _auth_failure(), _websocket_response_batch("resp_ok")]

    events = pool.run(_turn(_NEUTRAL_INPUT))

    assert events[-1]["type"] == "response.completed"
    assert len(set(pool.dispatched)) == 4
    assert pool.lease_owners == pool.dispatched


@pytest.mark.parametrize(
    "relayed",
    [
        {"type": "response.output_text.delta", "response_id": "resp_pre", "sequence_number": 5, "delta": "hi"},
        {"type": "response.created", "response": {}},
        {"type": "response.created", "response": {}, "sequence_number": 0},
    ],
)
def test_relayed_event_of_an_unannounced_response_keeps_the_turn_on_its_account(pool, relayed):
    refusal = {"id": "resp_pre", "status": "failed", "error": {"code": "usage_limit_reached", "message": "limit"}}
    pool.frames = [
        _frame(relayed) + _frame({"type": "response.failed", "response": refusal}),
        _websocket_response_batch("never"),
    ]

    events = pool.run(_turn())

    assert [event["type"] for event in events] == [relayed["type"], "response.failed"]
    assert len(pool.dispatched) == 1


def test_quota_after_stale_anchor_recovery_stays_on_owner(pool, monkeypatch):
    async def resolve_owner(self, **_kwargs):
        return "account_b"

    monkeypatch.setattr(proxy_module.ProxyService, "_resolve_websocket_previous_response_owner", resolve_owner)
    stale = {
        "type": "invalid_request_error",
        "code": "previous_response_not_found",
        "message": "Previous response with id 'resp_owned' not found.",
        "param": "previous_response_id",
    }
    pool.frames = [
        _frame({"type": "error", "status": 400, "error": stale}),
        _quota(),
        _websocket_response_batch("never"),
    ]

    terminal = pool.run(_turn(previous_response_id="resp_owned"))[-1]

    assert terminal["type"] != "response.completed"
    assert pool.dispatched == ["account_b", "account_b"]


def test_handshake_rejection_before_dispatch_does_not_pin_the_account(pool):
    pool.frames = [
        proxy_module.ProxyResponseError(429, openai_error("usage_limit_reached", "The usage limit has been reached")),
        _websocket_response_batch("resp_ok"),
    ]

    events = pool.run(_turn())

    assert events[-1]["type"] == "response.completed"
    assert len(set(pool.opened)) == 2
    assert len(pool.dispatched) == 1


def _key(*account_ids: str) -> ApiKeyData:
    return ApiKeyData(
        id="key-scope",
        name="scope",
        key_prefix="sk-test",
        allowed_models=None,
        enforced_model=None,
        enforced_reasoning_effort=None,
        enforced_service_tier=None,
        expires_at=None,
        is_active=True,
        created_at=datetime(2026, 1, 1),
        last_used_at=None,
        account_assignment_scope_enabled=True,
        assigned_account_ids=list(account_ids),
    )


def _keyed(monkeypatch, *, settled: bool = True) -> list[str]:
    """Run turns under an API key; returns the order of settlements, releases and penalties."""
    service_type = proxy_module.ProxyService
    order: list[str] = []
    reservation = ApiKeyUsageReservationData(reservation_id="reservation", key_id="key-scope", model="gpt-5.4")
    penalty = service_type._handle_stream_error

    async def allow_key(_authorization, **_kwargs):
        return _key("account_a", "account_b", "account_c")

    async def refreshed_key(self, api_key):
        return api_key

    async def reserve(self, *_args, **_kwargs):
        return reservation

    async def settle(self, _api_key, settled_reservation, *_args, **_kwargs):
        assert settled_reservation is reservation
        order.append("settle")
        return settled

    async def release(self, released):
        if released is not None:
            order.append("release")

    async def record_penalty(self, account, *args, **kwargs):
        order.append(account.id)
        return await penalty(self, account, *args, **kwargs)

    monkeypatch.setattr(proxy_api_module, "validate_proxy_api_key_authorization", allow_key)
    monkeypatch.setattr(service_type, "_refresh_websocket_api_key_policy", refreshed_key)
    monkeypatch.setattr(service_type, "_reserve_websocket_api_key_usage", reserve)
    monkeypatch.setattr(service_type, "_settle_stream_api_key_usage", settle)
    monkeypatch.setattr(service_type, "_release_websocket_reservation", release)
    monkeypatch.setattr(service_type, "_handle_stream_error", record_penalty)
    return order


def test_keyed_turn_settles_once_and_before_the_last_penalty(pool, monkeypatch):
    order = _keyed(monkeypatch)
    pool.frames = [_quota(), _quota(), _quota()]

    pool.run(_turn())

    first, second, third = pool.dispatched
    assert order == [first, second, "settle", third]


@pytest.mark.parametrize("settled", [True, False])
def test_owned_turn_is_settled_before_its_account_is_penalized(pool, monkeypatch, settled):
    async def resolve_owner(self, **_kwargs):
        return "account_b"

    monkeypatch.setattr(proxy_module.ProxyService, "_resolve_websocket_previous_response_owner", resolve_owner)
    order = _keyed(monkeypatch, settled=settled)
    pool.frames = [_quota(resets_in_seconds=7200)]

    pool.run(_turn(previous_response_id="resp_owned"))

    assert order == (["settle", "account_b"] if settled else ["settle"])
    if settled:
        assert pool.penalties[0][1]["resets_in_seconds"] == 7200


def test_replacement_uses_the_refreshed_scope_of_the_api_key(pool, monkeypatch):
    async def handshake_key(_authorization, **_kwargs):
        return _key("account_a", "account_b", "account_c")

    async def refreshed_key(self, _api_key):
        return _key("account_a", "account_c")

    async def no_reservation(self, *_args, **_kwargs):
        return None

    monkeypatch.setattr(proxy_api_module, "validate_proxy_api_key_authorization", handshake_key)
    monkeypatch.setattr(proxy_module.ProxyService, "_refresh_websocket_api_key_policy", refreshed_key)
    monkeypatch.setattr(proxy_module.ProxyService, "_reserve_websocket_api_key_usage", no_reservation)
    pool.call(_pin, _thread_key(), StickySessionKind.PROMPT_CACHE, "account_a")
    pool.frames = [_quota(resets_in_seconds=600), _websocket_response_batch("resp_ok")]

    events = pool.run(_turn())

    assert events[-1]["type"] == "response.completed"
    assert pool.dispatched == ["account_a", "account_c"]
