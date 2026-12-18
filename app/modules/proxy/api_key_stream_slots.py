"""Per-API-key account stream slots, published through the ring heartbeat.

Each replica serializes the stream leases its load balancer holds per API key
into ``bridge_ring_members.inflight_json``; the dashboard sums the fresh
replica samples. A slot is an account stream lease, not a logical turn: a
native WebSocket keeps its slot between turns while an idle HTTP bridge
releases it, and model-source streams (separate bulkhead) are not counted.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Literal, Protocol

from app.core.clock import clock_for
from app.modules.proxy.ring_membership import RING_STALE_THRESHOLD_SECONDS

if TYPE_CHECKING:
    from app.modules.proxy.load_balancer import LoadBalancer

STREAM_SLOT_PAYLOAD_VERSION = 1
# A sample is trusted within the same window that keeps its ring member fresh,
# in both directions so a writer clock running ahead is rejected too.
_SAMPLE_WINDOW_SECONDS = float(RING_STALE_THRESHOLD_SECONDS)
# The dashboard client parses counts as JSON numbers; larger values (or totals) only come from corrupt samples.
_MAX_EXACT_COUNT = 2**53 - 1

StreamSlotStatus = Literal["ok", "partial", "unavailable"]


@dataclass(frozen=True, slots=True)
class StreamSlotUsage:
    count: int
    oldest_acquired_at: float  # wall-clock epoch seconds


@dataclass(frozen=True, slots=True)
class StreamSlotAggregate:
    status: StreamSlotStatus
    slots: dict[str, StreamSlotUsage]


class _HasLoadBalancer(Protocol):
    _load_balancer: LoadBalancer


def build_stream_slot_payload(usage: Mapping[str, StreamSlotUsage], *, sampled_at: float) -> str:
    keys = {key: [slot.count, slot.oldest_acquired_at] for key, slot in usage.items()}
    return json.dumps({"v": STREAM_SLOT_PAYLOAD_VERSION, "sampled_at": sampled_at, "keys": keys}, separators=(",", ":"))


async def collect_api_key_stream_slots(proxy_service: _HasLoadBalancer | None) -> str:
    # shortcut: counts account stream leases, not logical turns or model-source streams;
    # add a turn registry if per-request counts, per-turn age, or source coverage are required.
    if proxy_service is None:
        return build_stream_slot_payload({}, sampled_at=clock_for(proxy_service).time())
    runtime, clock = await proxy_service._load_balancer.detached_runtime_with_clock()
    wall_now, mono_now = clock.time(), clock.monotonic()
    usage: dict[str, StreamSlotUsage] = {}
    for state in runtime.values():
        for lease in (state.leases or {}).values():
            if lease.kind != "stream" or lease.api_key_id is None:
                continue
            acquired_at = wall_now - (mono_now - lease.acquired_at)
            current = usage.get(lease.api_key_id)
            usage[lease.api_key_id] = (
                StreamSlotUsage(1, acquired_at)
                if current is None
                else StreamSlotUsage(current.count + 1, min(current.oldest_acquired_at, acquired_at))
            )
    return build_stream_slot_payload(usage, sampled_at=wall_now)


def _epoch(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError("not a number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("not finite")
    datetime.fromtimestamp(number, timezone.utc)  # must be representable as a UTC datetime
    return number


def parse_stream_slot_payload(raw: str | None, *, now_epoch: float) -> dict[str, StreamSlotUsage] | None:
    """Return the sample's per-key slots, or None when it is missing, malformed, or outside the window."""
    if raw is None:
        return None
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict) or payload.get("v") is not STREAM_SLOT_PAYLOAD_VERSION:
            return None
        if abs(now_epoch - _epoch(payload.get("sampled_at"))) > _SAMPLE_WINDOW_SECONDS:
            return None
        keys = payload.get("keys")
        if not isinstance(keys, dict):
            return None
        slots: dict[str, StreamSlotUsage] = {}
        for key, entry in keys.items():
            # Keys are bound into a text query: lone surrogates fail UTF-8 and PostgreSQL text rejects NUL.
            key.encode("utf-8")
            if "\x00" in key:
                return None
            if not isinstance(entry, list) or len(entry) != 2:
                return None
            count = entry[0]
            if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= _MAX_EXACT_COUNT:
                return None
            slots[key] = StreamSlotUsage(count, _epoch(entry[1]))
        return slots
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def merge_stream_slot_samples(raws: Sequence[str | None], *, now_epoch: float) -> StreamSlotAggregate:
    """Sum fresh replica samples; ``raws`` holds one entry per fresh ring member."""
    samples = [parse_stream_slot_payload(raw, now_epoch=now_epoch) for raw in raws]
    valid = [sample for sample in samples if sample is not None]
    if not valid:
        return StreamSlotAggregate(status="unavailable", slots={})
    merged: dict[str, StreamSlotUsage] = {}
    for sample in valid:
        for key, slot in sample.items():
            current = merged.get(key)
            merged[key] = (
                slot
                if current is None
                else StreamSlotUsage(
                    current.count + slot.count, min(current.oldest_acquired_at, slot.oldest_acquired_at)
                )
            )
    if sum(slot.count for slot in merged.values()) > _MAX_EXACT_COUNT:
        return StreamSlotAggregate(status="unavailable", slots={})
    return StreamSlotAggregate(status="ok" if len(valid) == len(samples) else "partial", slots=merged)
