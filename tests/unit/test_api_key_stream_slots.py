from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any, cast

import pytest

from app.modules.proxy._load_balancer.types import AccountConcurrencyCaps
from app.modules.proxy.api_key_stream_slots import (
    StreamSlotUsage,
    build_stream_slot_payload,
    collect_api_key_stream_slots,
    merge_stream_slot_samples,
    parse_stream_slot_payload,
)
from app.modules.proxy.load_balancer import LoadBalancer
from tests.simulation.virtual_time import VirtualClock

pytestmark = pytest.mark.unit

_UNCAPPED = AccountConcurrencyCaps(response_create_limit=0, stream_limit=0)
_NOW = 1_800_000_000.0


def _payload(sampled_at: Any, keys: Any, version: Any = 1) -> str:
    return json.dumps({"v": version, "sampled_at": sampled_at, "keys": keys})


async def _acquire(balancer: LoadBalancer, account_id: str, kind: Any, api_key_id: str | None) -> None:
    lease = await balancer.acquire_account_lease(
        account_id, kind=kind, concurrency_caps=_UNCAPPED, api_key_id=api_key_id
    )
    assert lease is not None


def _runtime_view(balancer: LoadBalancer) -> dict[str, tuple[int, int, dict[str, int]]]:
    return {
        account_id: (r.inflight_streams, len(r.leases or {}), dict(r.stream_key_inflight or {}))
        for account_id, r in balancer._runtime.items()
    }


@pytest.mark.asyncio
async def test_snapshot_counts_only_keyed_stream_leases_and_keeps_oldest_wall_time() -> None:
    clock = VirtualClock(monotonic_value=100.0, epoch_value=_NOW)
    balancer = LoadBalancer(cast(Any, None), clock=clock)
    await _acquire(balancer, "acc-a", "stream", "key-1")
    clock.advance(30)
    await _acquire(balancer, "acc-b", "stream", "key-1")
    await _acquire(balancer, "acc-a", "stream", "key-2")
    await _acquire(balancer, "acc-a", "stream", None)
    # Selection can attach a key to a response_create lease; it must not count as a stream slot.
    await _acquire(balancer, "acc-a", "response_create", "key-3")
    before = _runtime_view(balancer)

    payload = json.loads(await collect_api_key_stream_slots(SimpleNamespace(_load_balancer=balancer)))

    assert payload["v"] == 1
    assert payload["sampled_at"] == pytest.approx(_NOW + 30)
    assert payload["keys"] == {"key-1": [2, pytest.approx(_NOW)], "key-2": [1, pytest.approx(_NOW + 30)]}
    assert _runtime_view(balancer) == before


@pytest.mark.asyncio
async def test_snapshot_drops_leases_past_their_stale_ttl_without_reclaiming_live_state() -> None:
    clock = VirtualClock(monotonic_value=100.0, epoch_value=_NOW)
    balancer = LoadBalancer(cast(Any, None), clock=clock)
    await _acquire(balancer, "acc-a", "stream", "key-1")
    clock.advance(10_000_000)

    payload = json.loads(await collect_api_key_stream_slots(SimpleNamespace(_load_balancer=balancer)))

    assert payload["keys"] == {}
    assert balancer._runtime["acc-a"].inflight_streams == 1


@pytest.mark.asyncio
async def test_missing_proxy_service_publishes_a_valid_empty_sample() -> None:
    payload = await collect_api_key_stream_slots(None)

    assert parse_stream_slot_payload(payload, now_epoch=json.loads(payload)["sampled_at"]) == {}


def test_payload_round_trips_through_the_parser() -> None:
    raw = build_stream_slot_payload({"key-1": StreamSlotUsage(2, _NOW - 5)}, sampled_at=_NOW)

    assert parse_stream_slot_payload(raw, now_epoch=_NOW) == {"key-1": StreamSlotUsage(2, _NOW - 5)}


@pytest.mark.parametrize("age", [30.0, -30.0, 0.0])
def test_parser_accepts_samples_inside_the_inclusive_freshness_window(age: float) -> None:
    assert parse_stream_slot_payload(_payload(_NOW - age, {}), now_epoch=_NOW) == {}


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "not json",
        "[]",
        _payload(_NOW, {}, version=2),
        _payload(_NOW, {}, version=True),
        _payload(_NOW - 30.001, {}),
        _payload(_NOW + 30.001, {}),
        _payload(True, {}),
        '{"v":1,"sampled_at":1e999,"keys":{}}',
        '{"v":1,"sampled_at":NaN,"keys":{}}',
        _payload(_NOW, {"k": [0, _NOW]}),
        _payload(_NOW, {"k": [1.5, _NOW]}),
        _payload(_NOW, {"k": [True, _NOW]}),
        _payload(_NOW, {"k": [1, True]}),
        _payload(_NOW, {"k": [1, -1e20]}),
        _payload(_NOW, {"k": [1, 10**400]}),
        _payload(_NOW, {"k": [1]}),
        _payload(_NOW, {"k": "1"}),
        _payload(_NOW, []),
        _payload(_NOW, {"ok": [1, _NOW], "bad": [1, "x"]}),
        # A key that cannot be stored as UTF-8 text (lone surrogate) must not reach the database.
        '{"v":1,"sampled_at":%r,"keys":{"\\ud800":[1,%r]}}' % (_NOW, _NOW),
        _payload(_NOW, {"before\x00after": [1, _NOW]}),
        # Counts the dashboard's JSON-number client cannot represent exactly.
        _payload(_NOW, {"k": [2**53, _NOW]}),
    ],
)
def test_parser_rejects_malformed_or_out_of_window_samples(raw: str | None) -> None:
    assert parse_stream_slot_payload(raw, now_epoch=_NOW) is None


def test_merge_reports_unavailable_without_fresh_members_or_valid_samples() -> None:
    assert merge_stream_slot_samples([], now_epoch=_NOW).status == "unavailable"
    unavailable = merge_stream_slot_samples([None, "broken"], now_epoch=_NOW)
    assert unavailable.status == "unavailable"
    assert unavailable.slots == {}


def test_merge_sums_counts_takes_oldest_and_flags_partial() -> None:
    a = _payload(_NOW, {"key-1": [1, _NOW - 10], "key-2": [3, _NOW - 1]})
    b = _payload(_NOW - 5, {"key-1": [2, _NOW - 60]})

    full = merge_stream_slot_samples([a, b], now_epoch=_NOW)
    assert full.status == "ok"
    assert full.slots == {"key-1": StreamSlotUsage(3, _NOW - 60), "key-2": StreamSlotUsage(3, _NOW - 1)}

    partial = merge_stream_slot_samples([a, None], now_epoch=_NOW)
    assert partial.status == "partial"
    assert partial.slots == {"key-1": StreamSlotUsage(1, _NOW - 10), "key-2": StreamSlotUsage(3, _NOW - 1)}


@pytest.mark.asyncio
async def test_ring_inflight_json_degrades_to_none_when_the_snapshot_fails() -> None:
    from app.main import _ring_inflight_json

    class _Broken:
        async def detached_runtime_with_clock(self) -> Any:
            raise RuntimeError("boom")

    broken_app = SimpleNamespace(state=SimpleNamespace(proxy_service=SimpleNamespace(_load_balancer=_Broken())))
    assert await _ring_inflight_json(cast(Any, broken_app)) is None

    idle_app = SimpleNamespace(state=SimpleNamespace())
    idle = await _ring_inflight_json(cast(Any, idle_app))
    assert idle is not None
    assert parse_stream_slot_payload(idle, now_epoch=json.loads(idle)["sampled_at"]) == {}


def test_merge_treats_an_unrepresentable_total_as_unavailable() -> None:
    near_max = _payload(_NOW, {"key-1": [2**53 - 1, _NOW]})
    one_more = _payload(_NOW, {"key-2": [1, _NOW]})

    merged = merge_stream_slot_samples([near_max, one_more], now_epoch=_NOW)

    assert merged.status == "unavailable"
    assert merged.slots == {}
    assert merge_stream_slot_samples([near_max], now_epoch=_NOW).status == "ok"
