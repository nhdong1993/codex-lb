from __future__ import annotations

from datetime import timedelta
from email.utils import format_datetime
from typing import Any

import pytest

from app.db.models import ModelSource
from app.modules.model_sources.forwarding import ModelSourceForwardingError, TimeoutPhase
from app.modules.proxy.source_admission import get_source_bulkhead
from app.modules.proxy.source_pool import SourcePool, retryable_source_error
from tests.simulation.virtual_time import VirtualClock

pytestmark = pytest.mark.unit


def _rejected(status: int, *, code: str = "rejected", **extra: Any) -> ModelSourceForwardingError:
    return ModelSourceForwardingError(
        status_code=status, payload={"error": {"code": code}}, upstream_status_code=status, **extra
    )


def _hung(phase: TimeoutPhase = "header") -> ModelSourceForwardingError:
    return ModelSourceForwardingError(
        status_code=504, payload={"error": {"code": "model_source_timeout"}}, timeout_phase=phase
    )


@pytest.mark.parametrize("hint,seconds", [("date", 90), ("10000", 600), ("0", 1), ("invalid", 60), ("NaN", 60)])
def test_retry_after_bounds_and_half_open_availability(hint: str, seconds: int) -> None:
    clock = VirtualClock()
    source = ModelSource(id="source-retry-after", updated_at=clock.now())
    pool = SourcePool(clock=clock)
    header = format_datetime(clock.now() + timedelta(seconds=90), usegmt=True) if hint == "date" else hint
    pool.failed(source, _rejected(429, retry_after=header), model="m")
    assert pool.choose([source], model="m", excluded=set()) is None
    assert pool.retry_after([source], model="m") == str(seconds)
    clock.advance(seconds)
    assert pool.choose([source], model="m", excluded=set()) is source


def test_least_inflight_beats_rotation_even_without_concurrency_limit() -> None:
    pool = SourcePool()
    idle = ModelSource(id="source-idle")
    busy = ModelSource(id="source-busy")
    pool.choose([idle], model="m", excluded=set())
    slot = get_source_bulkhead().try_acquire(busy.id, None)
    assert slot is not None
    try:
        assert pool.choose([idle, busy], model="m", excluded=set()) is idle
    finally:
        get_source_bulkhead().release(slot)


@pytest.mark.parametrize(
    "error,retryable",
    [
        (_hung("header"), True),
        (_hung("first_frame"), True),
        (_hung("idle"), False),
        (_rejected(400, code="model_not_found"), True),
        (_rejected(404, code="model_not_found"), True),
        (_rejected(404), False),
        (_rejected(400), False),
        (_rejected(503), True),
        (_rejected(503, retry_safe=False), False),
        # The proxy's own refusal never reached a source.
        (ModelSourceForwardingError(status_code=404, payload={"error": {"code": "model_not_found"}}), False),
    ],
)
def test_only_failures_another_source_can_answer_are_retryable(
    error: ModelSourceForwardingError, retryable: bool
) -> None:
    assert retryable_source_error(error) is retryable


def test_a_failing_model_leaves_the_other_models_of_its_source_alone() -> None:
    pool = SourcePool(clock=VirtualClock())
    aggregator = ModelSource(id="aggregator")
    pool.failed(aggregator, _rejected(429), model="broken")
    assert pool.choose([aggregator], model="broken", excluded=set()) is None
    assert pool.choose([aggregator], model="healthy", excluded=set()) is aggregator


@pytest.mark.parametrize("error", [_hung(), _rejected(400, code="model_not_found")])
def test_a_hung_source_is_the_last_choice_but_never_refused(error: ModelSourceForwardingError) -> None:
    clock = VirtualClock()
    pool = SourcePool(clock=clock)
    first, second = ModelSource(id="first"), ModelSource(id="second")
    pool.failed(first, error, model="m")
    assert pool.resting(first, "m") and not pool.resting(second, "m")
    assert all(pool.choose([first, second], model="m", excluded=set()) is second for _ in range(4))
    # One lone timeout on each healthy source must not refuse the next request.
    pool.failed(second, error, model="m")
    assert pool.choose([first, second], model="m", excluded=set()) is not None
    clock.advance(60)
    assert not pool.resting(first, "m")


def test_an_answer_ends_the_avoidance_but_not_a_refusal() -> None:
    pool = SourcePool(clock=VirtualClock())
    source = ModelSource(id="source")
    pool.failed(source, _hung(), model="m")
    pool.recovered(source, "m")
    assert not pool.resting(source, "m")
    pool.failed(source, _rejected(429), model="m")
    pool.recovered(source, "m")
    assert pool.resting(source, "m")


def test_new_credentials_clear_the_failure() -> None:
    pool = SourcePool(clock=VirtualClock())
    source = ModelSource(id="source", api_key_encrypted=b"old")
    pool.failed(source, _hung(), model="m")
    source.api_key_encrypted = b"new"
    assert not pool.resting(source, "m")


@pytest.mark.parametrize("late", ["answer", "refusal", "hang", "lookup"])
def test_the_old_credentials_cannot_touch_the_state_of_the_new_ones(late: str) -> None:
    clock = VirtualClock()
    pool = SourcePool(clock=clock)
    old = ModelSource(id="source", api_key_encrypted=b"old")
    new = ModelSource(id="source", api_key_encrypted=b"new")
    pool.choose([old], model="m", excluded=set())
    pool.failed(new, _rejected(429), model="m")
    if late == "answer":
        pool.recovered(old, "m")
    elif late == "lookup":
        pool.resting(old, "m")
    else:
        pool.failed(old, _rejected(401) if late == "refusal" else _hung(), model="m")
    assert pool.choose([new], model="m", excluded=set()) is None
    assert pool.retry_after([new], model="m") == "60"
    clock.advance(60)
    assert not pool.resting(new, "m")
