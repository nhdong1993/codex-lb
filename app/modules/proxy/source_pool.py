"""Replica-local selection for equivalent Responses sources; no owned async work."""

from __future__ import annotations

import hashlib
import math
import random
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from app.core.clock import REAL_CLOCK, Clock
from app.db.models import ModelSource
from app.modules.model_sources.forwarding import ModelSourceForwardingError
from app.modules.proxy.source_admission import get_source_bulkhead
from app.modules.proxy.source_dispatch import error_code_from_payload

MAX_SOURCE_ATTEMPTS = 5
MAX_SOURCE_STATES = 10_000
_AVOID_SECONDS = 60.0


type _StateKey = tuple[str, str, datetime | None, str | None, str, int | None]


@dataclass(slots=True)
class _SourceState:
    last_selected: int = 0
    # The source refused: not selectable until then.
    cooldown_until: float = 0.0
    # The source hung or lacks the model: selected only when nothing better is left.
    avoid_until: float = 0.0


def unanswered_source_error(error: ModelSourceForwardingError) -> bool:
    """The source took a streaming request and produced nothing; it may still be executing it."""
    return error.timeout_phase in ("header", "first_frame")


def _lacks_model(error: ModelSourceForwardingError) -> bool:
    return error.upstream_status_code in (400, 404) and error_code_from_payload(error.payload) == "model_not_found"


def retryable_source_error(error: ModelSourceForwardingError) -> bool:
    status = error.upstream_status_code
    return error.retry_safe and (
        error.connection_failed
        or unanswered_source_error(error)
        or _lacks_model(error)
        or status in (401, 403, 429)
        or (status is not None and 500 <= status < 600)
    )


class SourcePool:
    def __init__(self, *, clock: Clock = REAL_CLOCK) -> None:
        self._clock = clock
        # Per public model: one source may front many upstreams.
        self._states: OrderedDict[_StateKey, _SourceState] = OrderedDict()
        self._sequence = 0

    def _state(self, source: ModelSource, model: str) -> _SourceState:
        # A reconfigured source starts clean, and an attempt or lookup that still
        # holds the previous configuration cannot touch the new state.
        # SQLite timestamps can be equal for two edits within one second.
        # Include transport identity without retaining decrypted credentials.
        key = (
            source.id,
            model,
            source.updated_at,
            source.base_url,
            hashlib.sha256(source.api_key_encrypted or b"").hexdigest(),
            source.max_concurrency,
        )
        state = self._states.setdefault(key, _SourceState())
        self._states.move_to_end(key)
        while len(self._states) > MAX_SOURCE_STATES:
            self._states.popitem(last=False)
        return state

    def choose(self, sources: list[ModelSource], *, model: str, excluded: set[str]) -> ModelSource | None:
        bulkhead = get_source_bulkhead()
        now = self._clock.monotonic()
        available: list[tuple[tuple[bool, int, int], ModelSource]] = []
        for source in sources:
            if source.id in excluded:
                continue
            state = self._state(source, model)
            active = bulkhead.in_flight(source.id)
            if state.cooldown_until > now or (source.max_concurrency is not None and active >= source.max_concurrency):
                continue
            available.append(((state.avoid_until > now, active, state.last_selected), source))
        if not available:
            return None
        best = min(rank for rank, _source in available)
        # Avoid synchronized first-source preference across independent replicas.
        selected = random.choice([source for rank, source in available if rank == best])
        self._sequence += 1
        self._state(selected, model).last_selected = self._sequence
        return selected

    def resting(self, source: ModelSource, model: str) -> bool:
        """Whether a recent failure says to prefer any other source for ``model``."""
        state = self._state(source, model)
        return max(state.cooldown_until, state.avoid_until) > self._clock.monotonic()

    def recovered(self, source: ModelSource, model: str) -> None:
        """The source answered, so an earlier hang or missing model no longer counts against it."""
        self._state(source, model).avoid_until = 0.0

    def failed(self, source: ModelSource, error: ModelSourceForwardingError, *, model: str) -> None:
        """Call only after the attempt's reservation and admission are finalized."""
        if not retryable_source_error(error):
            return
        state = self._state(source, model)
        if unanswered_source_error(error) or _lacks_model(error):
            state.avoid_until = self._clock.monotonic() + _AVOID_SECONDS
            return
        status = error.upstream_status_code
        seconds = 300.0 if status in (401, 403) else 60.0 if status == 429 else 5.0
        if error.retry_after:
            try:
                delay = float(error.retry_after)
            except ValueError:
                try:
                    date = parsedate_to_datetime(error.retry_after)
                    delay = date.replace(tzinfo=date.tzinfo or timezone.utc).timestamp() - self._clock.time()
                except (TypeError, ValueError, OverflowError):
                    delay = seconds
            if math.isfinite(delay):
                seconds = min(600.0, max(1.0, delay))
        state.cooldown_until = max(state.cooldown_until, self._clock.monotonic() + seconds)

    def retry_after(self, sources: list[ModelSource], *, model: str) -> str:
        now = self._clock.monotonic()
        delays = [max(1.0, self._state(source, model).cooldown_until - now) for source in sources]
        return str(math.ceil(min(delays, default=1.0)))


_SOURCE_POOL = SourcePool()


def get_source_pool() -> SourcePool:
    return _SOURCE_POOL
