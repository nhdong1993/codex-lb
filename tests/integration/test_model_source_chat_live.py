"""Streaming chat completions reach the client live, for limited keys too (route ``/v1/chat/completions``).

Cloudflare answers 524 when the origin stays silent for 120 s, so neither a
buffered answer nor a source that withholds its headers while it reasons may
leave the client without bytes.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from functools import partial
from typing import Any

import pytest
from aiohttp import web

from app.core.utils.sse import sse_event_name
from app.modules.model_sources import forwarding
from app.modules.proxy import api as proxy_api
from tests.integration.model_source_helpers import (
    _AsgiStream,
    _create_model_source,
    _enable_api_key_auth,
    stub_source_upstreams,
)
from tests.integration.test_model_source_dispatch import (
    _app,
    _create_limited_key,
    _create_unlimited_key,
    _drain,
    _reservations,
    _source_rows,
    _sse,
    _sse_handler,
    _StubState,
)

pytestmark = pytest.mark.integration


_RUNNERS: list[asyncio.Task[None]] = []


@pytest.fixture
async def source_upstream() -> AsyncIterator[Callable[..., Awaitable[str]]]:
    async with stub_source_upstreams() as start:
        yield partial(start, handler_cancellation=True, shutdown_timeout=1.0)
        # A failed assertion leaves the request open; end it before the stub closes.
        while _RUNNERS:
            runner = _RUNNERS.pop()
            runner.cancel()
            await asyncio.wait({runner}, timeout=5)


@pytest.fixture
def fast_keepalives(monkeypatch: pytest.MonkeyPatch) -> None:
    real = proxy_api.inject_sse_keepalives
    monkeypatch.setattr(
        proxy_api, "inject_sse_keepalives", lambda source, _interval, **kwargs: real(source, 0.02, **kwargs)
    )


def _chunk(delta: dict[str, Any], *, usage: dict[str, int] | None = None, finish: str | None = None) -> bytes:
    payload: dict[str, Any] = {
        "id": "chatcmpl_live",
        "object": "chat.completion.chunk",
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }
    if usage is not None:
        payload["usage"] = usage
    return _sse(payload)


_ROLE = _chunk({"role": "assistant"})
_CONTENT = _chunk({"content": "hello from the source"})
_TERMINAL = _chunk({}, finish="stop", usage={"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120})
_DONE = b"data: [DONE]\n\n"


async def _start(
    async_client: Any, base_url: str, model: str, *, limited: bool = True
) -> tuple[_AsgiStream, asyncio.Task[None], str, str]:
    await _enable_api_key_auth(async_client)
    source_id = await _create_model_source(async_client, name=model, model=model, base_url=base_url)
    create_key = _create_limited_key if limited else _create_unlimited_key
    key, key_id = await create_key(async_client, source_id, name=f"{model}-key")
    stream = _AsgiStream(
        app=_app(async_client),
        path="/v1/chat/completions",
        headers={"authorization": f"Bearer {key}"},
        body=json.dumps({"model": model, "messages": [{"role": "user", "content": "hi"}], "stream": True}).encode(),
    )
    runner = asyncio.create_task(stream.run())
    _RUNNERS.append(runner)
    return stream, runner, source_id, key_id


def _error_frame(received: bytes) -> str:
    """The payload of an error chunk that is followed by ``[DONE]`` and nothing else."""
    assert received.endswith(_DONE)
    return received.removesuffix(_DONE).decode().removeprefix("data: ")


async def _finish(async_client: Any, runner: asyncio.Task[None]) -> None:
    await asyncio.wait_for(runner, timeout=5)
    await _drain(async_client)


@pytest.mark.asyncio
@pytest.mark.parametrize("limited", [True, False])
async def test_chat_stream_is_live_and_kept_alive_while_the_source_is_silent(
    async_client, source_upstream, fast_keepalives, limited
) -> None:
    hold = asyncio.Event()
    # The source goes silent in the middle of an event: a keepalive must not split it.
    base_url = await source_upstream(
        _sse_handler(
            _StubState(),
            before_hold=[_ROLE, _CONTENT, _TERMINAL[:40]],
            hold=hold,
            after_hold=[_TERMINAL[40:], _DONE],
        )
    )
    stream, runner, source_id, key_id = await _start(async_client, base_url, f"chat-live-{limited}", limited=limited)

    await stream.wait_for_text("hello from the source", timeout=3)
    await stream.wait_for_text(": keepalive\n\n", timeout=3)
    assert not hold.is_set()
    hold.set()
    await _finish(async_client, runner)

    assert stream.status == 200
    events = stream.received().replace(b": keepalive\n\n", b"")
    assert events == _ROLE + _CONTENT + _TERMINAL + _DONE
    assert [row.status for row in await _source_rows(source_id)] == ["success"]
    if limited:
        (reservation,) = await _reservations(key_id)
        assert (reservation.status, reservation.input_tokens, reservation.output_tokens) == ("finalized", 100, 20)


@pytest.mark.asyncio
async def test_chat_stream_answers_before_a_source_that_withholds_its_headers(
    async_client, source_upstream, fast_keepalives, monkeypatch
) -> None:
    monkeypatch.setattr(forwarding, "SOURCE_CHAT_HEADER_GRACE_SECONDS", 0.05, raising=False)
    headers = asyncio.Event()
    base_url = await source_upstream(
        _sse_handler(_StubState(), before_hold=[_CONTENT, _TERMINAL, _DONE], delay_headers=headers)
    )
    stream, runner, source_id, key_id = await _start(async_client, base_url, "chat-slow-headers")

    await stream.wait_for_text(": keepalive\n\n", timeout=3)
    assert stream.status == 200
    headers.set()
    await _finish(async_client, runner)

    assert stream.received().replace(b": keepalive\n\n", b"") == _CONTENT + _TERMINAL + _DONE
    assert [row.status for row in await _source_rows(source_id)] == ["success"]
    (reservation,) = await _reservations(key_id)
    assert (reservation.status, reservation.output_tokens) == ("finalized", 20)


@pytest.mark.asyncio
async def test_client_leaving_while_the_source_withholds_its_headers_releases_everything(
    async_client, source_upstream, fast_keepalives, monkeypatch
) -> None:
    monkeypatch.setattr(forwarding, "SOURCE_CHAT_HEADER_GRACE_SECONDS", 0.05, raising=False)
    state = _StubState()
    base_url = await source_upstream(
        _sse_handler(state, before_hold=[], delay_headers=asyncio.Event()),
    )
    stream, runner, source_id, key_id = await _start(async_client, base_url, "chat-slow-headers-cancel")

    await stream.wait_for_text(": keepalive\n\n", timeout=3)
    stream.disconnect()
    await _finish(async_client, runner)

    for _ in range(100):
        if state.cancelled:
            break
        await asyncio.sleep(0.02)
    assert state.cancelled == 1
    assert [(r.status, r.error_code) for r in await _source_rows(source_id)] == [("cancelled", "client_disconnected")]
    assert [r.status for r in await _reservations(key_id)] == ["released"]


@pytest.mark.asyncio
async def test_source_rejection_after_the_stream_started_is_reported_in_the_stream(
    async_client, source_upstream, fast_keepalives, monkeypatch
) -> None:
    monkeypatch.setattr(forwarding, "SOURCE_CHAT_HEADER_GRACE_SECONDS", 0.05, raising=False)
    reject = asyncio.Event()

    async def handler(_request: web.Request) -> web.StreamResponse:
        await reject.wait()
        return web.json_response({"error": {"message": "slow down", "code": "rate_limit_exceeded"}}, status=429)

    base_url = await source_upstream(handler)
    stream, runner, source_id, key_id = await _start(async_client, base_url, "chat-late-rejection")
    await stream.wait_for_text(": keepalive\n\n", timeout=3)
    reject.set()
    await _finish(async_client, runner)

    frame = _error_frame(stream.received().replace(b": keepalive\n\n", b""))
    assert json.loads(frame)["error"]["code"] == "rate_limit_exceeded"
    (row,) = await _source_rows(source_id)
    assert (row.status, row.error_code, row.upstream_status_code) == ("error", "rate_limit_exceeded", 429)
    assert [r.status for r in await _reservations(key_id)] == ["released"]


@pytest.mark.asyncio
async def test_source_failure_after_content_ends_the_stream_with_an_error_frame(async_client, source_upstream) -> None:
    async def handler(request: web.Request) -> web.StreamResponse:
        response = web.StreamResponse(status=200, headers={"Content-Type": "text/event-stream"})
        await response.prepare(request)
        await response.write(_CONTENT)
        await asyncio.sleep(0.05)
        assert request.transport is not None
        request.transport.abort()
        return response

    base_url = await source_upstream(handler)
    stream, runner, source_id, key_id = await _start(async_client, base_url, "chat-mid-stream-failure")
    await _finish(async_client, runner)

    received = stream.received()
    assert received.startswith(_CONTENT)
    assert "error" in json.loads(_error_frame(received.removeprefix(_CONTENT)))
    assert [row.status for row in await _source_rows(source_id)] == ["error"]
    assert [r.status for r in await _reservations(key_id)] == ["released"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("frames", "reservation_status", "row_status"),
    [
        ([_ROLE, _CONTENT, _DONE], "finalized", "success"),
        # A source that failed upstream closes with a bare stop chunk: nothing was delivered, nothing is charged.
        ([_chunk({}, finish="stop"), _DONE], "released", "error"),
        ([_chunk({"role": "assistant", "signature": "abc"}), _chunk({}, finish="stop"), _DONE], "released", "error"),
        ([_chunk({"tool_calls": [{"index": 0, "function": {"name": "run"}}]}), _DONE], "finalized", "success"),
        ([_chunk({"reasoning_content": "hmm"}), _DONE], "finalized", "success"),
    ],
)
async def test_limited_key_chat_stream_without_usage(
    async_client, source_upstream, frames, reservation_status, row_status
) -> None:
    base_url = await source_upstream(_sse_handler(_StubState(), before_hold=frames))
    stream, runner, source_id, key_id = await _start(async_client, base_url, f"chat-no-usage-{row_status}")
    await _finish(async_client, runner)

    assert stream.received() == b"".join(frames)
    (reservation,) = await _reservations(key_id)
    assert reservation.status == reservation_status
    if reservation_status == "finalized":
        assert reservation.input_tokens and reservation.output_tokens == 2_048
    assert [row.status for row in await _source_rows(source_id)] == [row_status]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("before_hold", "seen", "reservation_status"),
    [([_ROLE, _CONTENT], "hello from the source", "finalized"), ([_ROLE], "assistant", "released")],
)
async def test_limited_key_chat_cancel_is_charged_only_after_delivered_content(
    async_client, source_upstream, before_hold, seen, reservation_status
) -> None:
    base_url = await source_upstream(
        _sse_handler(_StubState(), before_hold=before_hold, hold=asyncio.Event()),
    )
    stream, runner, source_id, key_id = await _start(async_client, base_url, f"chat-cancel-{reservation_status}")
    await stream.wait_for_text(seen, timeout=3)
    stream.disconnect()
    await _finish(async_client, runner)

    assert [r.status for r in await _reservations(key_id)] == [reservation_status]
    assert [row.status for row in await _source_rows(source_id)] == ["cancelled"]


@pytest.mark.asyncio
@pytest.mark.parametrize("done", [_DONE, b"data:[DONE]\n\n", b"id: 3\r\ndata: [DONE]\r\n\r\n"])
async def test_chat_stream_ends_at_done_while_the_source_keeps_its_body_open(
    async_client, source_upstream, done
) -> None:
    state = _StubState()
    base_url = await source_upstream(
        _sse_handler(state, before_hold=[_CONTENT, _TERMINAL, done], hold=asyncio.Event()),
    )
    stream, runner, source_id, key_id = await _start(async_client, base_url, "chat-done-open-body")
    await _finish(async_client, runner)

    assert stream.received() == _CONTENT + _TERMINAL + done
    assert [row.status for row in await _source_rows(source_id)] == ["success"]
    (reservation,) = await _reservations(key_id)
    assert (reservation.status, reservation.output_tokens) == ("finalized", 20)


@pytest.mark.asyncio
@pytest.mark.parametrize("seen", ["assistant", ": keepalive"])
async def test_limited_key_is_not_charged_for_content_read_ahead_of_its_departure(
    async_client, source_upstream, monkeypatch, seen
) -> None:
    """Role, content and usage share one read; the client leaves during the role chunk or a keepalive before it."""
    released = asyncio.Event()

    async def handler(request: web.Request) -> web.StreamResponse:
        response = web.StreamResponse(status=200, headers={"Content-Type": "text/event-stream"})
        await response.prepare(request)
        if seen == ": keepalive":
            await released.wait()
        await response.write(_ROLE + _CONTENT + _TERMINAL + _DONE)
        await response.write_eof()
        return response

    real = proxy_api.inject_sse_keepalives
    monkeypatch.setattr(
        proxy_api, "inject_sse_keepalives", lambda source, _interval, **kwargs: real(source, 0.02, **kwargs)
    )
    base_url = await source_upstream(handler)
    stream, runner, source_id, key_id = await _start(async_client, base_url, f"chat-read-ahead-{seen[:3]}")
    send = stream._send

    async def stalled_send(message: dict[str, Any]) -> None:
        await send(message)
        if seen.encode() in message.get("body", b""):
            released.set()
            await asyncio.sleep(0.1)
            stream.disconnect()
            await asyncio.Event().wait()

    monkeypatch.setattr(type(stream), "_send", lambda _self, message: stalled_send(message))
    await _finish(async_client, runner)

    assert [r.status for r in await _reservations(key_id)] == ["released"]
    assert [row.status for row in await _source_rows(source_id)] == ["cancelled"]


@pytest.mark.asyncio
@pytest.mark.parametrize("limited", [True, False])
@pytest.mark.parametrize(
    "error",
    [
        _sse({"error": {"message": "overloaded", "code": "busy"}}),
        _sse({"type": "error", "message": "overloaded", "code": "busy"}),
        b"event:error\n" + _sse({"message": "overloaded", "code": "busy"}),
    ],
)
async def test_source_error_event_ends_the_stream_as_a_failure(async_client, source_upstream, limited, error) -> None:
    base_url = await source_upstream(_sse_handler(_StubState(), before_hold=[_CONTENT, error, _CONTENT, _DONE]))
    stream, runner, source_id, key_id = await _start(
        async_client, base_url, f"chat-error-event-{limited}", limited=limited
    )
    await _finish(async_client, runner)

    assert json.loads(_error_frame(stream.received().removeprefix(_CONTENT)))["error"]["code"] == "busy"
    assert [(r.status, r.error_code) for r in await _source_rows(source_id)] == [("error", "busy")]
    if limited:
        assert [r.status for r in await _reservations(key_id)] == ["released"]


@pytest.mark.asyncio
async def test_limited_key_truncated_answer_is_a_failure(async_client, source_upstream) -> None:
    base_url = await source_upstream(_sse_handler(_StubState(), before_hold=[_CONTENT]))
    stream, runner, source_id, key_id = await _start(async_client, base_url, "chat-truncated")
    await _finish(async_client, runner)

    code = json.loads(_error_frame(stream.received().removeprefix(_CONTENT)))["error"]["code"]
    assert code == "model_source_stream_truncated"
    assert [(r.status, r.error_code) for r in await _source_rows(source_id)] == [("error", code)]
    assert [r.status for r in await _reservations(key_id)] == ["released"]


@pytest.mark.asyncio
async def test_content_split_inside_a_character_is_still_charged(async_client, source_upstream) -> None:
    event = 'data: {"choices":[{"index":0,"delta":{"content":"\U0001f642"}}]}\n\n'.encode()
    cut = event.index("\U0001f642".encode()) + 2

    async def handler(request: web.Request) -> web.StreamResponse:
        response = web.StreamResponse(status=200, headers={"Content-Type": "text/event-stream"})
        await response.prepare(request)
        await response.write(event[:cut])
        await asyncio.sleep(0.05)
        await response.write(event[cut:] + _DONE)
        return response

    base_url = await source_upstream(handler)
    stream, runner, _source_id, key_id = await _start(async_client, base_url, "chat-split-character")
    await _finish(async_client, runner)

    assert stream.received() == event + _DONE
    assert [(r.status, r.output_tokens) for r in await _reservations(key_id)] == [("finalized", 2_048)]


@pytest.mark.asyncio
async def test_client_leaving_before_the_stream_starts_cancels_the_source_open(async_client, source_upstream) -> None:
    state = _StubState()
    base_url = await source_upstream(_sse_handler(state, before_hold=[], delay_headers=asyncio.Event()))
    stream, runner, source_id, key_id = await _start(async_client, base_url, "chat-leave-before-start")
    while not state.requests:
        await asyncio.sleep(0.01)
    stream.disconnect()
    await _finish(async_client, runner)

    assert stream.received() == b""
    assert [(r.status, r.error_code) for r in await _source_rows(source_id)] == [("cancelled", "client_disconnected")]
    assert [r.status for r in await _reservations(key_id)] == ["released"]


@pytest.mark.asyncio
async def test_client_leaving_while_a_failure_releases_the_reservation_does_not_strand_it(
    async_client, source_upstream, monkeypatch
) -> None:
    releasing = asyncio.Event()
    real_release = proxy_api._release_reservation

    async def slow_release(reservation: Any) -> None:
        releasing.set()
        await asyncio.sleep(0.1)
        await real_release(reservation)

    monkeypatch.setattr(proxy_api, "_release_reservation", slow_release)
    base_url = await source_upstream(
        _sse_handler(_StubState(), before_hold=[_CONTENT, _sse({"error": {"code": "busy"}})])
    )
    stream, runner, source_id, key_id = await _start(async_client, base_url, "chat-leave-during-release")
    await asyncio.wait_for(releasing.wait(), timeout=3)
    stream.disconnect()
    await _finish(async_client, runner)

    assert [r.status for r in await _reservations(key_id)] == ["released"]
    assert [(r.status, r.error_code) for r in await _source_rows(source_id)] == [("error", "busy")]


@pytest.mark.asyncio
async def test_failed_settlement_after_a_departure_is_logged(async_client, source_upstream, monkeypatch) -> None:
    async def broken_finalize(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("settlement boom")

    monkeypatch.setattr(proxy_api.ApiKeysService, "finalize_usage_reservation", broken_finalize)
    base_url = await source_upstream(_sse_handler(_StubState(), before_hold=[_CONTENT], hold=asyncio.Event()))
    stream, runner, source_id, _key_id = await _start(async_client, base_url, "chat-cancel-settle-fail")
    await stream.wait_for_text("hello from the source", timeout=3)
    stream.disconnect()
    await _finish(async_client, runner)

    rows = await _source_rows(source_id)
    assert [(r.status, r.error_code) for r in rows] == [("error", "usage_settlement_failed")]


@pytest.mark.asyncio
async def test_source_error_event_does_not_reveal_the_source_credential(async_client, source_upstream) -> None:
    async def handler(request: web.Request) -> web.StreamResponse:
        credential = request.headers["Authorization"]
        echoed = _sse({"error": {"message": f"rejected {credential}", "code": "busy", "details": {credential[7:]: 1}}})
        return web.Response(body=echoed, content_type="text/event-stream")

    base_url = await source_upstream(handler)
    stream, runner, source_id, _key_id = await _start(async_client, base_url, "chat-error-credential")
    await _finish(async_client, runner)

    (row,) = await _source_rows(source_id)
    assert row.error_message == "rejected Bearer [REDACTED]"
    assert b"token-chat-error-credential" not in stream.received()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("frames", "broken", "expected"),
    [
        ([_CONTENT, _TERMINAL], False, ("success", None, "finalized")),
        ([_CONTENT, _TERMINAL], True, ("error", "usage_settlement_failed", "released")),
        ([_chunk({}, finish="stop")], False, ("error", "usage_unavailable", "released")),
    ],
)
@pytest.mark.parametrize("leaves_during", ["done", "settlement"])
async def test_departure_after_done_keeps_the_outcome(
    async_client, source_upstream, monkeypatch, frames, broken, expected, leaves_during
) -> None:
    base_url = await source_upstream(_sse_handler(_StubState(), before_hold=[*frames, _DONE]))
    model = f"chat-after-done-{expected[1]}-{leaves_during}"
    stream, runner, source_id, key_id = await _start(async_client, base_url, model)
    real_settle = proxy_api._settle_source_reservation
    send = stream._send

    async def slow_settle(*args: Any, **kwargs: Any) -> bool:
        if leaves_during == "settlement":
            stream.disconnect()
            await asyncio.sleep(0.1)
        return await real_settle(*args, **kwargs)

    async def stalled_send(message: dict[str, Any]) -> None:
        await send(message)
        if leaves_during == "done" and _DONE in message.get("body", b""):
            stream.disconnect()
            await asyncio.Event().wait()

    async def broken_finalize(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("settlement boom")

    monkeypatch.setattr(proxy_api, "_settle_source_reservation", slow_settle)
    monkeypatch.setattr(type(stream), "_send", lambda _self, message: stalled_send(message))
    if broken:
        monkeypatch.setattr(proxy_api.ApiKeysService, "finalize_usage_reservation", broken_finalize)
    await _finish(async_client, runner)

    (row,) = await _source_rows(source_id)
    (reservation,) = await _reservations(key_id)
    assert (row.status, row.error_code, reservation.status) == expected


@pytest.mark.asyncio
async def test_usage_is_read_from_the_delivered_events(async_client, source_upstream) -> None:
    """Usage in an event above the byte parser's cap counts; usage after ``[DONE]`` does not."""
    large = _chunk({"content": "x" * 1_100_000}, usage={"prompt_tokens": 111, "completion_tokens": 29})
    base_url = await source_upstream(_sse_handler(_StubState(), before_hold=[large, _DONE + _TERMINAL]))
    stream, runner, source_id, key_id = await _start(async_client, base_url, "chat-delivered-usage")
    await _finish(async_client, runner)

    assert stream.received() == large + _DONE
    (reservation,) = await _reservations(key_id)
    assert (reservation.status, reservation.input_tokens, reservation.output_tokens) == ("finalized", 111, 29)
    (row,) = await _source_rows(source_id)
    assert (row.status, row.input_tokens, row.output_tokens) == ("success", 111, 29)


@pytest.mark.asyncio
async def test_failed_release_still_closes_the_source_and_keeps_its_error(
    async_client, source_upstream, monkeypatch
) -> None:
    async def broken_release(_reservation: Any) -> None:
        raise RuntimeError("sqlite busy")

    monkeypatch.setattr(proxy_api, "_release_reservation", broken_release)
    state = _StubState()
    error = _sse({"error": {"code": "busy"}})
    base_url = await source_upstream(_sse_handler(state, before_hold=[_CONTENT, error], hold=asyncio.Event()))
    stream, runner, source_id, _key_id = await _start(async_client, base_url, "chat-release-fails")
    await _finish(async_client, runner)

    for _ in range(100):
        if state.cancelled:
            break
        await asyncio.sleep(0.02)
    assert state.cancelled == 1
    assert json.loads(_error_frame(stream.received().removeprefix(_CONTENT)))["error"]["code"] == "busy"
    assert [(r.status, r.error_code) for r in await _source_rows(source_id)] == [("error", "busy")]


@pytest.mark.asyncio
@pytest.mark.parametrize("leaves", [True, False])
async def test_failed_source_close_after_done_keeps_the_settlement(
    async_client, source_upstream, monkeypatch, leaves
) -> None:
    real_close = proxy_api._aclose_stream

    async def broken_close(stream: object) -> None:
        await real_close(stream)
        if getattr(stream, "__name__", "") == "inject_sse_keepalives":
            raise OSError("close failed")

    monkeypatch.setattr(proxy_api, "_aclose_stream", broken_close)
    base_url = await source_upstream(_sse_handler(_StubState(), before_hold=[_CONTENT, _TERMINAL, _DONE]))
    stream, runner, source_id, key_id = await _start(async_client, base_url, f"chat-close-fails-{leaves}")
    send = stream._send

    async def stalled_send(message: dict[str, Any]) -> None:
        await send(message)
        if leaves and _DONE in message.get("body", b""):
            stream.disconnect()
            await asyncio.Event().wait()

    monkeypatch.setattr(type(stream), "_send", lambda _self, message: stalled_send(message))
    await _finish(async_client, runner)

    assert stream.received() == _CONTENT + _TERMINAL + _DONE
    assert [row.status for row in await _source_rows(source_id)] == ["success"]
    assert [(r.status, r.output_tokens) for r in await _reservations(key_id)] == [("finalized", 20)]


@pytest.mark.parametrize(
    ("block", "name"),
    [
        ("event: message\nevent: error\ndata: {}\n\n", "error"),
        ("event: error\nevent: message\ndata: {}\n\n", "message"),
        ("event: error\nevent:\ndata: {}\n\n", None),
        ("event: error\n\n", None),
        ("event:error\r\ndata: overloaded\r\n\r\n", "error"),
    ],
)
def test_sse_event_name_is_the_dispatched_event_type(block, name) -> None:
    assert sse_event_name(block) == name


@pytest.mark.asyncio
@pytest.mark.parametrize("limited", [True, False])
@pytest.mark.parametrize(
    ("tail", "relayed", "row"),
    [
        (_TERMINAL[:40], b"", ("error", "model_source_stream_truncated")),
        (_TERMINAL.rstrip(b"\n") + b"\n", _TERMINAL.rstrip(b"\n") + b"\n\n\n", ("success", None)),
        (_DONE.rstrip(b"\n"), _DONE, ("success", None)),
    ],
)
async def test_unterminated_last_event_leaves_a_decodable_stream(
    async_client, source_upstream, tail, relayed, row, limited
) -> None:
    base_url = await source_upstream(_sse_handler(_StubState(), before_hold=[_CONTENT, tail]))
    stream, runner, source_id, _key_id = await _start(async_client, base_url, f"chat-tail-{len(tail)}", limited=limited)
    await _finish(async_client, runner)

    received = stream.received().removeprefix(_CONTENT)
    assert received.startswith(relayed)
    if row[1] is not None:
        assert json.loads(_error_frame(received))["error"]["code"] == row[1]
    else:
        assert received == relayed
    assert [(r.status, r.error_code) for r in await _source_rows(source_id)] == [row]


@pytest.mark.asyncio
async def test_empty_finish_reason_is_not_an_end(async_client, source_upstream) -> None:
    base_url = await source_upstream(_sse_handler(_StubState(), before_hold=[_chunk({"content": "hi"}, finish="")]))
    stream, runner, source_id, _key_id = await _start(async_client, base_url, "chat-empty-finish")
    await _finish(async_client, runner)
    assert [r.error_code for r in await _source_rows(source_id)] == ["model_source_stream_truncated"]
