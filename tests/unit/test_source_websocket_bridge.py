from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any, cast

import anyio
import pytest
from starlette.websockets import WebSocketDisconnect

from app.core.clock import REAL_CLOCK, REAL_SCHEDULER
from app.modules.proxy.source_websocket import BridgedSourceEvents, SourceWebSocketSession


def _session() -> SourceWebSocketSession:
    unused = cast(Any, None)
    return SourceWebSocketSession(
        unused,
        unused,
        client_send_lock=anyio.Lock(),
        clock=REAL_CLOCK,
        scheduler=REAL_SCHEDULER,
        request_timeout=60,
        connect_timeout=5,
        idle_timeout=60,
        stream_idle_timeout=60,
        cleanup_scheduler=unused,
        expose_stale_previous_response_classifier=False,
        input_buffer=unused,
        open_http=unused,
        transcript_limit=1024,
    )


@pytest.mark.asyncio
async def test_concurrent_bridge_closers_wait_for_one_transport_close() -> None:
    release = asyncio.Event()
    closes = 0

    async def close_transport() -> None:
        nonlocal closes
        closes += 1
        await release.wait()

    async def blocks():
        if False:
            yield ""

    session = _session()
    session._http = BridgedSourceEvents(blocks(), 200, close_transport)
    # Teardown starts closing; a turn timeout then finishes through the same path.
    teardown = asyncio.create_task(session._close_upstream())
    await asyncio.sleep(0)
    timeout_path = asyncio.create_task(session._close_upstream())
    await asyncio.sleep(0.05)

    # Neither closer may proceed to finalization while the response is open.
    assert not teardown.done() and not timeout_path.done()
    release.set()
    await asyncio.gather(teardown, timeout_path)
    assert closes == 1


class _ObservingOwner:
    """The slice of ``SourceDispatch`` that ``SourceWebSocketSession.send`` touches."""

    def __init__(self) -> None:
        self.observed: list[str | None] = []
        self.usage_holder = None
        self.warmup = False
        self.content_delivered = False

    def observe_relayed_event(self, event_type: str | None, payload: dict[str, Any] | None) -> None:
        del payload
        self.observed.append(event_type)


class _RecordingWebSocket:
    def __init__(self) -> None:
        self.texts: list[str] = []

    async def send_text(self, text: str) -> None:
        self.texts.append(text)


@pytest.mark.asyncio
async def test_send_observes_timing_only_after_taking_the_send_lock() -> None:
    session = _session()
    websocket = _RecordingWebSocket()
    session.websocket = cast(Any, websocket)
    owner = _ObservingOwner()
    turn = cast(Any, SimpleNamespace(owner=owner, terminal_handed_off=False, trace=None))
    delta: dict[str, Any] = {"type": "response.output_text.delta", "delta": "hi"}

    async with session.send_lock:
        queued = asyncio.create_task(session.send(delta, turn=turn))
        await asyncio.sleep(0.01)
        queued.cancel()
        with pytest.raises(asyncio.CancelledError):
            await queued

    # Cancelled while queued for the lock: never handed off, never timed.
    assert owner.observed == [] and websocket.texts == []

    await session.send(delta, turn=turn)
    assert owner.observed == ["response.output_text.delta"]
    assert len(websocket.texts) == 1


def _interruptible_turn() -> Any:
    owner = _ObservingOwner()
    owner.finished = False  # type: ignore[attr-defined]
    return cast(
        Any,
        SimpleNamespace(
            owner=owner,
            terminal_handed_off=False,
            trace=None,
            interrupt_response_id=None,
            interrupt_acknowledged=False,
        ),
    )


def _created(response_id: Any) -> dict[str, Any]:
    response: dict[str, Any] = {} if response_id is None else {"id": response_id}
    return {"type": "response.created", "response": response}


ACK_1 = '{"type":"response.interrupt.accepted","response_id":"resp_1"}'
ACK_2 = '{"type":"response.interrupt.accepted","response_id":"resp_2"}'


@pytest.mark.asyncio
async def test_interrupt_acknowledges_the_latest_created_id_once() -> None:
    session = _session()
    websocket = _RecordingWebSocket()
    session.websocket = cast(Any, websocket)
    turn = session.turn = _interruptible_turn()

    await session.send(_created("resp_1"), turn=turn)
    await session.send(_created("resp_1"), turn=turn)
    assert await session._acknowledge_interrupt(turn, "resp_1")
    await session.send(_created("resp_1"), turn=turn)
    assert await session._acknowledge_interrupt(turn, "resp_1")
    assert websocket.texts.count(ACK_1) == 1
    # A control frame: never counted as content.
    assert turn.owner.content_delivered is False

    for sequence, interrupt, acknowledged in [
        (["resp_1", "resp_2"], "resp_1", False),
        (["resp_1", "resp_2"], "resp_2", True),
        (["resp_1", None], "resp_1", False),
        (["resp_1", ""], "resp_1", False),
        ([None, "resp_2"], "resp_2", True),
    ]:
        websocket.texts.clear()
        turn = session.turn = _interruptible_turn()
        for response_id in sequence:
            await session.send(_created(response_id), turn=turn)
        assert await session._acknowledge_interrupt(turn, interrupt)
        assert (ACK_2 in websocket.texts) is acknowledged, (sequence, interrupt)
        assert ACK_1 not in websocket.texts


@pytest.mark.parametrize("terminal_first", [True, False])
@pytest.mark.asyncio
async def test_interrupt_never_follows_the_terminal(terminal_first: bool) -> None:
    session = _session()
    websocket = _RecordingWebSocket()
    session.websocket = cast(Any, websocket)
    turn = session.turn = _interruptible_turn()
    await session.send(_created("resp_1"), turn=turn)
    terminal: dict[str, Any] = {"type": "response.completed", "response": {"id": "resp_1"}}

    async with session.send_lock:
        first = (
            asyncio.create_task(session.send(terminal, turn=turn))
            if terminal_first
            else asyncio.create_task(session._acknowledge_interrupt(turn, "resp_1"))
        )
        await asyncio.sleep(0.01)
        second = (
            asyncio.create_task(session._acknowledge_interrupt(turn, "resp_1"))
            if terminal_first
            else asyncio.create_task(session.send(terminal, turn=turn))
        )
        await asyncio.sleep(0.01)
    await asyncio.gather(first, second)

    kinds = [json.loads(text)["type"] for text in websocket.texts[1:]]
    assert kinds == (
        ["response.completed"] if terminal_first else ["response.interrupt.accepted", "response.completed"]
    )


class _StalledWebSocket:
    async def send_text(self, text: str) -> None:
        del text
        await asyncio.Event().wait()


class _OneInterrupt:
    received_at = 0.0

    def __init__(self) -> None:
        self.delivered = False

    async def receive(self) -> dict[str, Any]:
        if self.delivered:
            await asyncio.Event().wait()
        self.delivered = True
        return {
            "type": "websocket.receive",
            "text": '{"type":"response.interrupt","response_id":"resp_1","mode":"discard_partial_items"}',
        }


@pytest.mark.asyncio
async def test_interrupt_acknowledgement_write_failure_ends_the_reader() -> None:
    session = _session()
    session.stream_idle_timeout = 0.05
    session.input_buffer = cast(Any, _OneInterrupt())
    turn = session.turn = _interruptible_turn()
    turn.interrupt_response_id = "resp_1"
    session.websocket = cast(Any, _StalledWebSocket())

    # The reader ending is what makes the session close like a disconnect.
    await asyncio.wait_for(session._receive(), 1)


class _FailingAckWebSocket(_RecordingWebSocket):
    async def send_text(self, text: str) -> None:
        if "response.interrupt.accepted" in text:
            raise OSError("peer gone")
        await super().send_text(text)


@pytest.mark.asyncio
async def test_failed_acknowledgement_hands_off_nothing_after_it() -> None:
    session = _session()
    websocket = _FailingAckWebSocket()
    session.websocket = cast(Any, websocket)
    turn = session.turn = _interruptible_turn()
    await session.send(_created("resp_1"), turn=turn)
    terminal: dict[str, Any] = {"type": "response.completed", "response": {"id": "resp_1"}}

    async with session.send_lock:
        ack = asyncio.create_task(session._acknowledge_interrupt(turn, "resp_1"))
        await asyncio.sleep(0.01)
        queued_terminal = asyncio.create_task(session.send(terminal, turn=turn))
        await asyncio.sleep(0.01)
    assert await ack is False
    with pytest.raises(WebSocketDisconnect):
        await queued_terminal

    # Not handed off: the turn settles as a disconnect instead of a delivered success.
    assert turn.terminal_handed_off is False
    assert [json.loads(text)["type"] for text in websocket.texts] == ["response.created"]


@pytest.mark.asyncio
async def test_interrupt_is_not_acknowledged_past_the_deadline() -> None:
    session = _session()
    websocket = _RecordingWebSocket()
    session.websocket = cast(Any, websocket)
    turn = session.turn = _interruptible_turn()
    await session.send(_created("resp_1"), turn=turn)
    session.deadline = REAL_CLOCK.monotonic() - 0.001

    assert await session._acknowledge_interrupt(turn, "resp_1")
    assert ACK_1 not in websocket.texts
