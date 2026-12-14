"""`response.interrupt` on source WebSocket sessions (Codex mailbox preemption and steering)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from aiohttp import WSMsgType, web

from app.modules.proxy.source_admission import get_source_bulkhead
from tests.integration.model_source_helpers import stub_source_upstreams
from tests.integration.test_model_source_websocket import create_key, create_source, websocket_client
from tests.integration.test_model_source_websocket_http_bridge import _rows

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

USAGE = {"input_tokens": 11, "output_tokens": 5, "total_tokens": 16}
TERMINALS = {"response.completed", "response.failed", "response.incomplete", "error"}


def _created(response_id: str) -> dict[str, Any]:
    envelope = {
        "id": response_id,
        "object": "response",
        "model": "source-ws-model",
        "status": "in_progress",
        "output": [],
    }
    return {"type": "response.created", "response": envelope}


def _completed(response_id: str, usage: dict[str, int]) -> dict[str, Any]:
    envelope = {
        "id": response_id,
        "object": "response",
        "model": "source-ws-model",
        "status": "completed",
        "output": [],
        "usage": usage,
    }
    return {"type": "response.completed", "response": envelope}


class _Upstream:
    """One source; turn ``n`` sends ``resp_n`` created + a delta, then waits for ``release(n)``."""

    def __init__(self, native: bool) -> None:
        self.native = native
        self.requests: list[dict[str, Any]] = []
        self.non_create: list[dict[str, Any]] = []
        self._gates: dict[int, asyncio.Event] = {}

    def gate(self, n: int) -> asyncio.Event:
        return self._gates.setdefault(n, asyncio.Event())

    def release(self, n: int) -> None:
        self.gate(n).set()

    def _events(self, payload: dict[str, Any]) -> tuple[int, list[dict[str, Any]], dict[str, Any]]:
        self.requests.append(payload)
        n = len(self.requests)
        rid = f"resp_{n}"
        if payload.get("generate") is False:
            return n, [_created(rid)], _completed(rid, {"input_tokens": 11, "output_tokens": 0, "total_tokens": 11})
        delta = {"type": "response.output_text.delta", "item_id": f"msg_{n}", "delta": "hi"}
        return n, [_created(rid), delta], _completed(rid, USAGE)

    async def handler(self, request: web.Request) -> web.StreamResponse:
        if self.native:
            ws = web.WebSocketResponse()
            await ws.prepare(request)
            async for message in ws:
                if message.type != WSMsgType.TEXT:
                    continue
                payload = json.loads(message.data)
                if payload.get("type") != "response.create":
                    self.non_create.append(payload)
                    continue
                n, prefix, terminal = self._events(payload)
                for event in prefix:
                    await ws.send_json(event)
                await self.gate(n).wait()
                await ws.send_json(terminal)
            return ws
        payload = await request.json()
        n, prefix, terminal = self._events(payload)
        response = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
        await response.prepare(request)
        for event in prefix:
            await response.write(f"data: {json.dumps(event)}\n\n".encode())
        await self.gate(n).wait()
        await response.write(f"data: {json.dumps(terminal)}\n\n".encode())
        await response.write_eof()
        return response


async def _setup(async_client, start, native: bool) -> tuple[_Upstream, str, dict[str, Any]]:
    upstream = _Upstream(native)
    url = await start(upstream.handler, handler_cancellation=True, shutdown_timeout=1)
    source_id = await create_source(async_client, url, enabled=native)
    return upstream, source_id, await create_key(async_client, source_id)


def _create(**extra: Any) -> dict[str, Any]:
    return {"type": "response.create", "model": "source-ws-model", "input": "hi", **extra}


def _interrupt(response_id: Any, **extra: Any) -> dict[str, Any]:
    return {"type": "response.interrupt", "response_id": response_id, "mode": "discard_partial_items", **extra}


async def _until_terminal(ws) -> list[dict[str, Any]]:
    events = []
    while not events or events[-1]["type"] not in TERMINALS:
        events.append(await ws.receive())
    return events


async def _quiet(ws, seconds: float = 0.3) -> None:
    """Assert no frame arrives for ``seconds``."""
    try:
        event = await asyncio.wait_for(ws.receive(), seconds)
    except TimeoutError:
        return
    raise AssertionError(f"unexpected frame {event}")


def _accounting(rows, reservations) -> list[tuple[Any, ...]]:
    return [(row.status, row.input_tokens, row.output_tokens) for row in rows] + [
        (reservation.status, reservation.input_tokens, reservation.output_tokens) for reservation in reservations
    ]


@pytest.mark.parametrize("native", [False, True], ids=["bridged", "native"])
async def test_interrupt_ack_then_continuation(async_client, app_instance, native):
    async with stub_source_upstreams() as start:
        upstream, source_id, key = await _setup(async_client, start, native)
        async with websocket_client(app_instance, "/backend-api/codex/responses", key["key"]) as ws:
            await ws.send(_create())
            assert (await ws.receive())["type"] == "response.created"
            assert (await ws.receive())["type"] == "response.output_text.delta"
            await ws.send(_interrupt("resp_1"))
            assert await ws.receive() == {"type": "response.interrupt.accepted", "response_id": "resp_1"}
            upstream.release(1)
            first = await _until_terminal(ws)
            assert [event["type"] for event in first] == ["response.completed"]

            upstream.release(2)
            await ws.send(
                _create(
                    previous_response_id="resp_1",
                    input=[{"type": "function_call_output", "call_id": "c", "output": "ok"}],
                )
            )
            second = await _until_terminal(ws)
            assert second[-1]["type"] == "response.completed", second
            assert not any(event["type"] == "response.interrupt.accepted" for event in second)
        rows, reservations = await _rows(source_id)
    assert len(upstream.requests) == 2
    assert upstream.non_create == []
    if native:
        assert upstream.requests[1]["previous_response_id"] == "resp_1"
    else:
        assert "previous_response_id" not in upstream.requests[1]
        assert upstream.requests[1]["input"][-1] == {"type": "function_call_output", "call_id": "c", "output": "ok"}
        assert len(upstream.requests[1]["input"]) == 2
    assert _accounting(rows, reservations) == [("success", 11, 5)] * 2 + [("finalized", 11, 5)] * 2
    assert get_source_bulkhead().in_flight(source_id) == 0


async def test_interrupt_wrong_or_late_id_is_ignored(async_client, app_instance):
    async with stub_source_upstreams() as start:
        upstream, source_id, key = await _setup(async_client, start, True)
        async with websocket_client(app_instance, "/v1/responses", key["key"]) as ws:
            await ws.send(_create())
            assert (await ws.receive())["type"] == "response.created"
            assert (await ws.receive())["type"] == "response.output_text.delta"
            for bad in ("resp_other", None, 1, "", " resp_1"):
                await ws.send(_interrupt(bad))
            await _quiet(ws)
            upstream.release(1)
            assert [event["type"] for event in await _until_terminal(ws)] == ["response.completed"]

            await ws.send(_create())
            assert (await ws.receive())["response"]["id"] == "resp_2"
            assert (await ws.receive())["type"] == "response.output_text.delta"
            await ws.send(_interrupt("resp_1"))
            await _quiet(ws)
            upstream.release(2)
            assert [event["type"] for event in await _until_terminal(ws)] == ["response.completed"]
        rows, reservations = await _rows(source_id)
    assert _accounting(rows, reservations) == [("success", 11, 5)] * 2 + [("finalized", 11, 5)] * 2


async def test_interrupt_acknowledged_once(async_client, app_instance):
    async with stub_source_upstreams() as start:
        upstream, _, key = await _setup(async_client, start, False)
        async with websocket_client(app_instance, "/v1/responses", key["key"]) as ws:
            await ws.send(_create())
            assert (await ws.receive())["type"] == "response.created"
            assert (await ws.receive())["type"] == "response.output_text.delta"
            await ws.send(_interrupt("resp_1"))
            await ws.send(_interrupt("resp_1"))
            assert await ws.receive() == {"type": "response.interrupt.accepted", "response_id": "resp_1"}
            await _quiet(ws)
            upstream.release(1)
            assert [event["type"] for event in await _until_terminal(ws)] == ["response.completed"]


@pytest.mark.parametrize("native", [False, True], ids=["bridged", "native"])
async def test_interrupt_queue_full_still_429(async_client, app_instance, native):
    async with stub_source_upstreams() as start:
        upstream, source_id, key = await _setup(async_client, start, native)
        async with websocket_client(app_instance, "/v1/responses", key["key"]) as ws:
            await ws.send(_create())
            assert (await ws.receive())["type"] == "response.created"
            assert (await ws.receive())["type"] == "response.output_text.delta"
            await ws.send(_create())
            await ws.send(_interrupt("resp_1"))
            assert await ws.receive() == {"type": "response.interrupt.accepted", "response_id": "resp_1"}
            await ws.send(_create())
            rejected = await ws.receive()
            assert (rejected["type"], rejected["status"], rejected["error"]["code"]) == (
                "error",
                429,
                "websocket_queue_full",
            )
            upstream.release(1)
            upstream.release(2)
            assert [event["type"] for event in await _until_terminal(ws)] == ["response.completed"]
            assert (await _until_terminal(ws))[-1]["type"] == "response.completed"
        rows, reservations = await _rows(source_id)
    assert len(upstream.requests) == 2
    assert _accounting(rows, reservations) == [("success", 11, 5)] * 2 + [("finalized", 11, 5)] * 2


@pytest.mark.parametrize(
    "frame",
    [_interrupt("resp_1", stream_id="lane"), {"type": "response.cancel", "response_id": "resp_1"}],
    ids=["interrupt_with_stream_id", "response_cancel"],
)
async def test_unsupported_controls_still_rejected(async_client, app_instance, frame):
    async with stub_source_upstreams() as start:
        upstream, source_id, key = await _setup(async_client, start, False)
        async with websocket_client(app_instance, "/v1/responses", key["key"]) as ws:
            await ws.send(_create())
            assert (await ws.receive())["type"] == "response.created"
            assert (await ws.receive())["type"] == "response.output_text.delta"
            await ws.send(frame)
            error = await ws.receive()
            assert (error["type"], error["status"], error["error"]["code"]) == ("error", 400, "unsupported_operation")
            upstream.release(1)
            assert [event["type"] for event in await _until_terminal(ws)] == ["response.completed"]
        rows, reservations = await _rows(source_id)
    assert _accounting(rows, reservations) == [("success", 11, 5), ("finalized", 11, 5)]


async def test_native_warmup_interrupt_not_acknowledged(async_client, app_instance):
    async with stub_source_upstreams() as start:
        upstream, source_id, key = await _setup(async_client, start, True)
        async with websocket_client(app_instance, "/v1/responses", key["key"]) as ws:
            await ws.send(_create(generate=False))
            created = await ws.receive()
            assert created["type"] == "response.created"
            await ws.send(_interrupt(created["response"]["id"]))
            # The reader handles frames in order: this rejection proves the interrupt was seen first.
            await ws.send({"type": "response.cancel"})
            fence = await ws.receive()
            assert (fence["type"], fence["error"]["code"]) == ("error", "unsupported_operation"), fence
            upstream.release(1)
            assert [event["type"] for event in await _until_terminal(ws)] == ["response.completed"]
            await _quiet(ws)
        rows, reservations = await _rows(source_id)
    assert _accounting(rows, reservations) == [("success", 11, 0), ("finalized", 11, 0)]


@pytest.mark.parametrize("after_content", [False, True], ids=["before_content", "after_content"])
async def test_native_disconnect_after_ack(async_client, app_instance, after_content):
    async with stub_source_upstreams() as start:
        upstream, source_id, key = await _setup(async_client, start, True)
        if not after_content:
            # Native created reaches the client before any content: drop the delta for this case.
            original = upstream._events

            def created_only(payload):
                n, prefix, terminal = original(payload)
                return n, prefix[:1], terminal

            upstream._events = created_only  # type: ignore[method-assign]
        async with websocket_client(app_instance, "/v1/responses", key["key"]) as ws:
            await ws.send(_create())
            assert (await ws.receive())["type"] == "response.created"
            if after_content:
                assert (await ws.receive())["type"] == "response.output_text.delta"
            await ws.send(_interrupt("resp_1"))
            assert await ws.receive() == {"type": "response.interrupt.accepted", "response_id": "resp_1"}
            await ws.disconnect()
        for _ in range(50):
            rows, reservations = await _rows(source_id)
            if rows and reservations and reservations[0].status != "reserved":
                break
            await asyncio.sleep(0.05)
        upstream.release(1)
    assert [(row.status, row.error_code, row.input_tokens, row.output_tokens) for row in rows] == [
        ("cancelled", "client_disconnected", None, None)
    ]
    # Before content nothing is charged; after content the existing estimate policy settles the reservation.
    assert [(r.status, r.input_tokens, r.output_tokens) for r in reservations] == [
        ("finalized", 104, 2048) if after_content else ("released", None, None)
    ]
    assert get_source_bulkhead().in_flight(source_id) == 0
