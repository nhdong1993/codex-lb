"""Requests and conversations move to another source of the same model when one fails or hangs."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import pytest
from aiohttp import web
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from starlette.requests import Request

from app.db.models import ModelSource, RequestLog
from app.db.session import SessionLocal
from app.dependencies import get_proxy_service_for_app
from app.modules.model_sources import forwarding
from app.modules.model_sources.forwarding import ModelSourceForwardingError
from app.modules.proxy import api as proxy_api
from app.modules.proxy.service import ProxyService
from app.modules.proxy.source_pool import SourcePool, get_source_pool
from tests.integration import test_model_source_pool as pool_fixtures
from tests.integration.test_model_source_pool import MODEL, body, reservations
from tests.integration.test_model_source_websocket import websocket_client
from tests.integration.test_model_source_websocket_http_bridge import _receive_turn, _sse, _turn_events
from tests.integration.test_source_stale_revision_projection import (
    _revisions,
    _seed,
    assistant,
    call,
    call_output,
    reasoning,
    user,
    without_id,
)
from tests.simulation.virtual_time import VirtualClock

make_pool = pool_fixtures.make_pool
pool_clock = pool_fixtures.pool_clock
pytestmark = pytest.mark.integration
ROUTES = ["/v1/responses", "/backend-api/codex/responses"]
A, B, C = "pool-0", "pool-1", "pool-2"
HUNG = ModelSourceForwardingError(status_code=504, payload={}, timeout_phase="header")

type Behaviour = Callable[[web.Request, dict[str, Any]], Awaitable[web.StreamResponse]]


def refuse(status: int, code: str = "server_error", **headers: str) -> Behaviour:
    async def respond(_request: web.Request, _sent: dict[str, Any]) -> web.StreamResponse:
        return web.json_response({"error": {"message": "refused", "code": code}}, status=status, headers=headers)

    return respond


async def hang(_request: web.Request, _sent: dict[str, Any]) -> web.StreamResponse:
    await asyncio.Event().wait()
    raise AssertionError("unreachable")


async def hang_after_headers(request: web.Request, _sent: dict[str, Any]) -> web.StreamResponse:
    response = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
    await response.prepare(request)
    await asyncio.Event().wait()
    return response


@dataclass
class Sources:
    """Scripted upstreams told apart by token; an unscripted request is answered with the next output."""

    script: dict[str, list[Behaviour]] = field(default_factory=lambda: defaultdict(list))
    outputs: dict[str, list[list[dict[str, Any]]]] = field(default_factory=lambda: defaultdict(list))
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    async def handler(self, request: web.Request) -> web.StreamResponse:
        token = request.headers["Authorization"].removeprefix("Bearer token-")
        multipart = request.content_type == "multipart/form-data"
        sent = {"form": await request.read()} if multipart else await request.json()
        self.calls.append((token, sent))
        if self.script[token]:
            return await self.script[token].pop(0)(request, sent)
        if not request.path.endswith("/responses"):
            return _answer(request.path, sent, token)
        result = {
            "id": f"resp_{token}_{len(self.calls)}",
            "object": "response",
            "status": "completed",
            "model": sent["model"],
            "output": self.outputs[token].pop(0) if self.outputs[token] else [],
            "usage": {"input_tokens": 3, "output_tokens": 1, "total_tokens": 4},
        }
        if sent.get("stream"):
            return web.Response(
                text="data: " + json.dumps({"type": "response.completed", "response": result}) + "\n\n",
                content_type="text/event-stream",
            )
        return web.json_response(result)

    @property
    def order(self) -> list[str]:
        return [token for token, _ in self.calls]


def _answer(path: str, sent: dict[str, Any], token: str) -> web.Response:
    """A Chat, Embeddings or Audio result that names the source which produced it."""
    usage = {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4}
    if path.endswith("/embeddings"):
        vector = {"object": "embedding", "index": 0, "embedding": [0.1]}
        return web.json_response({"object": "list", "served_by": token, "data": [vector], "usage": usage})
    if path.endswith("/audio/transcriptions"):
        return web.json_response({"text": token, "usage": usage})
    choice = {"index": 0, "finish_reason": "stop"}
    if not sent["stream"]:
        message = {"role": "assistant", "content": token}
        return web.json_response({"id": "chat", "choices": [{**choice, "message": message}], "usage": usage})
    chunk = {"id": "chat", "choices": [{**choice, "delta": {"content": token}}], "usage": usage}
    return web.Response(text=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n", content_type="text/event-stream")


async def _pool(make_pool: Any, count: int = 2) -> tuple[Any, Sources]:
    sources = Sources()
    return await make_pool(count, sources.handler), sources


async def _budget(async_client: Any, pool: Any, seconds: int, *indexes: int) -> None:
    """The header and first-frame waits are capped by the source's total budget."""
    for index in indexes:
        updated = await async_client.patch(f"/api/model-sources/{pool.ids[index]}", json={"timeoutSeconds": seconds})
        assert updated.status_code == 200, updated.text


async def _conversation(async_client: Any, pool: Any, sources: Sources, output: list[dict[str, Any]]) -> list[Any]:
    """One turn answered by source A; returns the transcript the client resends."""
    sources.outputs[A].append(output)
    first = await async_client.post("/v1/responses", headers=pool.headers, json=body(input=[user("u0")]))
    assert first.status_code == 200 and sources.order == [A], first.text
    return [user("u0"), *output, user("u1")]


async def _statuses(pool: Any) -> list[str]:
    return sorted(row.status for row in await reservations(pool))


async def _log_rows() -> list[tuple[str | None, str]]:
    async with SessionLocal() as session:
        rows = await session.scalars(select(RequestLog).order_by(RequestLog.id))
        return [(row.model_source_id, row.status) for row in rows]


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize(
    "failure", [refuse(503), refuse(429), refuse(401), refuse(400, "model_not_found"), refuse(404, "model_not_found")]
)
async def test_a_refused_request_is_answered_by_the_other_source(
    async_client: Any, make_pool: Any, route: str, stream: bool, failure: Behaviour
) -> None:
    pool, sources = await _pool(make_pool)
    sources.script[A].append(failure)
    response = await async_client.post(route, headers=pool.headers, json=body(stream=stream))
    assert response.status_code == 200 and "response" in response.text, response.text
    assert sources.order == [A, B]
    assert await _statuses(pool) == ["finalized", "released"]
    assert await _log_rows() == [(pool.ids[0], "error"), (pool.ids[1], "success")]


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("failure", [hang, hang_after_headers])
async def test_a_hung_source_does_not_hang_the_request(
    async_client: Any, make_pool: Any, route: str, failure: Behaviour
) -> None:
    pool, sources = await _pool(make_pool)
    await _budget(async_client, pool, 1, 0)
    sources.script[A].append(failure)
    response = await async_client.post(route, headers=pool.headers, json=body(stream=True))
    assert response.status_code == 200 and "response.completed" in response.text, response.text
    assert sources.order == [A, B]
    # The next request does not wait for A again.
    await async_client.post(route, headers=pool.headers, json=body(stream=True))
    assert sources.order == [A, B, B]
    assert await _statuses(pool) == ["finalized", "finalized", "released"]


async def test_lone_timeouts_on_every_source_do_not_refuse_the_next_request(async_client: Any, make_pool: Any) -> None:
    pool, sources = await _pool(make_pool)
    await _budget(async_client, pool, 1, 0, 1)
    sources.script[A].append(hang)
    sources.script[B].append(hang)
    failed = await async_client.post("/v1/responses", headers=pool.headers, json=body(stream=True))
    assert failed.status_code == 504 and failed.json()["error"]["code"] == "model_source_timeout"
    after = await async_client.post("/v1/responses", headers=pool.headers, json=body(stream=True))
    assert after.status_code == 200, after.text


@pytest.mark.parametrize("stream", [False, True])
async def test_a_conversation_continues_on_the_other_source_and_stays_there(
    async_client: Any, make_pool: Any, pool_clock: Any, stream: bool
) -> None:
    pool, sources = await _pool(make_pool)
    transcript = await _conversation(async_client, pool, sources, [reasoning(1), call(1), call_output(1), assistant(1)])
    sources.script[A].append(refuse(503))
    sources.outputs[B] = [[reasoning(2), assistant(2)], [reasoning(3), assistant(3)]]

    moved = await async_client.post("/v1/responses", headers=pool.headers, json=body(input=transcript, stream=stream))
    assert moved.status_code == 200, moved.text
    assert sources.order == [A, A, B]
    # B never sees A's ciphertext or item IDs; messages, calls and results survive.
    assert sources.calls[-1][1]["input"] == [
        user("u0"),
        without_id(call(1)),
        call_output(1),
        without_id(assistant(1)),
        user("u1"),
    ]

    # A is healthy again, yet the conversation stays where its last answer came from.
    pool_clock.advance(120)
    second = [*transcript, reasoning(2), assistant(2), user("u2")]
    stayed = await async_client.post("/v1/responses", headers=pool.headers, json=body(input=second))
    assert stayed.status_code == 200, stayed.text
    assert sources.order[-1] == B
    sent = sources.calls[-1][1]["input"]
    assert "cipher_1" not in json.dumps(sent) and sent[-3:] == [reasoning(2), assistant(2), user("u2")]

    # B fails in turn: back to A, without B's state.
    sources.script[B].append(refuse(503))
    third = [*second, reasoning(3), assistant(3), user("u3")]
    back = await async_client.post("/v1/responses", headers=pool.headers, json=body(input=third))
    assert back.status_code == 200, back.text
    assert sources.order[-2:] == [B, A]
    assert not {"cipher_2", "cipher_3"} & set(json.dumps(sources.calls[-1][1]["input"]).split('"'))


async def test_a_second_source_added_later_takes_over_a_running_conversation(
    async_client: Any, make_pool: Any, pool_clock: Any
) -> None:
    pool, sources = await _pool(make_pool)

    async def assign(ids: list[str]) -> None:
        assigned = await async_client.patch(f"/api/api-keys/{pool.key_id}", json={"assignedSourceIds": ids})
        assert assigned.status_code == 200, assigned.text

    async def ask(transcript: list[Any]) -> Any:
        return await async_client.post("/v1/responses", headers=pool.headers, json=body(input=transcript))

    await assign(pool.ids[:1])
    transcript = await _conversation(async_client, pool, sources, [reasoning(1), assistant(1)])
    await assign(pool.ids)
    sources.script[A].append(refuse(503))
    sources.outputs[B] = [[reasoning(2), assistant(2)]]
    assert (await ask(transcript)).status_code == 200 and sources.order == [A, A, B]
    pool_clock.advance(120)
    transcript += [reasoning(2), assistant(2), user("u2")]
    assert (await ask(transcript)).status_code == 200 and sources.order[3:] == [B]
    sources.script[A].append(refuse(503))
    sources.script[B].append(refuse(502))
    failed = await ask(transcript)
    assert failed.status_code == 503 and failed.json()["error"]["message"] == "refused", failed.text
    assert sources.order[4:] == [B, A]


async def test_an_anchor_of_the_new_source_keeps_it_when_the_old_one_recovers(
    async_client: Any, make_pool: Any, pool_clock: Any
) -> None:
    pool, sources = await _pool(make_pool)
    transcript = await _conversation(async_client, pool, sources, [reasoning(1), assistant(1)])
    sources.script[A].append(refuse(503))
    sources.outputs[B] = [[call(2)]]
    moved = await async_client.post("/v1/responses", headers=pool.headers, json=body(input=transcript))
    assert moved.status_code == 200, moved.text
    pool_clock.advance(120)
    anchored = await async_client.post(
        "/v1/responses",
        headers=pool.headers,
        json=body(input=[*transcript, call(2), call_output(2)], previous_response_id=moved.json()["id"]),
    )
    assert anchored.status_code == 200, anchored.text
    assert sources.order[-1] == B and "cipher_1" not in json.dumps(sources.calls[-1][1])


@pytest.mark.parametrize("state", ["response", "compaction", "container"])
async def test_state_only_its_source_can_read_is_never_sent_elsewhere(
    async_client: Any, make_pool: Any, state: str
) -> None:
    pool, sources = await _pool(make_pool)
    compaction = {"type": "compaction", "id": "cmp_1", "encrypted_content": "cipher_compaction"}
    await _declare_code_interpreter(async_client, pool)
    transcript = await _conversation(
        async_client, pool, sources, [compaction] if state == "compaction" else [assistant(1)]
    )
    payload = body(input=transcript)
    if state == "response":
        payload = body(input=[user("u1")], previous_response_id=f"resp_{A}_1")
    elif state == "container":
        (revision,) = await _revisions(pool, "item", "msg_1")
        await _seed(pool, "container", "cntr_1", source_id=pool.ids[0], revision=revision)
        payload = body(input=transcript, tools=[{"type": "code_interpreter", "container": "cntr_1"}])
    sources.script[A].append(refuse(503))
    failed = await async_client.post("/v1/responses", headers=pool.headers, json=payload)
    assert failed.status_code == 503 and failed.json()["error"]["message"] == "refused", failed.text
    assert sources.order == [A, A]


@pytest.mark.parametrize("change", ["unassigned", "disabled"])
async def test_a_source_withdrawn_during_the_first_attempt_is_not_used(
    async_client: Any, make_pool: Any, change: str
) -> None:
    pool, sources = await _pool(make_pool)

    async def withdraw_then_fail(request: web.Request, sent: dict[str, Any]) -> web.StreamResponse:
        path, payload = (
            (f"/api/api-keys/{pool.key_id}", {"assignedSourceIds": pool.ids[:1]})
            if change == "unassigned"
            else (f"/api/model-sources/{pool.ids[1]}", {"isEnabled": False})
        )
        changed = await async_client.patch(path, json=payload)
        assert changed.status_code == 200, changed.text
        return await refuse(503)(request, sent)

    sources.script[A].append(withdraw_then_fail)
    failed = await async_client.post("/v1/responses", headers=pool.headers, json=body())
    assert failed.status_code == 503 and sources.order == [A], failed.text


async def test_a_source_outside_the_key_never_serves_it(async_client: Any, make_pool: Any) -> None:
    pool, sources = await _pool(make_pool, 3)
    scoped = await async_client.patch(f"/api/api-keys/{pool.key_id}", json={"assignedSourceIds": pool.ids[:2]})
    assert scoped.status_code == 200, scoped.text
    sources.script[A].append(refuse(503))
    sources.script[B].append(refuse(503))
    failed = await async_client.post("/v1/responses", headers=pool.headers, json=body())
    assert failed.status_code == 503 and sources.order == [A, B]


CODE_INTERPRETER = {"type": "code_interpreter", "container": {"type": "auto"}}


async def _declare_code_interpreter(async_client: Any, pool: Any, *indexes: int, timeout: int = 1) -> None:
    """Let the sources at ``indexes`` (default: all) run the tool; the others get requests without it."""
    for index, source_id in enumerate(pool.ids):
        tools = ["code_interpreter"] if not indexes or index in indexes else []
        metadata = {"upstream_model": "same-upstream", "experimental_supported_tools": tools}
        updated = await async_client.patch(
            f"/api/model-sources/{source_id}",
            json={"models": [{"model": MODEL, "rawMetadataJson": json.dumps(metadata)}], "timeoutSeconds": timeout},
        )
        assert updated.status_code == 200, updated.text


TOOL_BUNDLE = {"type": "additional_tools", "role": "developer", "tools": [CODE_INTERPRETER]}


async def test_a_hosted_tool_declared_in_the_input_counts_too(
    async_client: Any, app_instance: Any, make_pool: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(forwarding, "SOURCE_HEADER_DEADLINE_CAP_SECONDS", 0.5)
    pool, sources = await _pool(make_pool)
    await _declare_code_interpreter(async_client, pool, 0, timeout=30)
    transcript = [TOOL_BUNDLE, *await _conversation(async_client, pool, sources, [reasoning(1), assistant(1)])]
    ask = {"headers": pool.headers, "json": body(input=transcript, stream=True)}
    sources.script[A] = [hang]
    hung = await async_client.post("/v1/responses", **ask)
    assert hung.status_code == 504 and sources.order == [A, A], hung.text
    assert sources.calls[-1][1]["input"][0]["tools"] == [CODE_INTERPRETER]
    get_source_pool()._states.clear()
    sources.script[A] = [drop, say("resp_a", assistant(2))]
    async with _connect(app_instance, pool) as ws:
        assert (await _turn(ws, *transcript))["type"] == "response.completed"
    assert sources.order == [A] * 4
    sources.script[A] = [refuse(503)]
    assert (await async_client.post("/v1/responses", **ask)).status_code == 200
    assert sources.order[4:] == [A, B]


@pytest.mark.parametrize("stall", [hang, hang_after_headers])
@pytest.mark.parametrize(
    "able,status,order",
    [
        # Nobody runs a hosted tool: any source may repeat the request.
        ((9,), 200, [A, A, B, C]),
        # A may be running it, whether or not the others would.
        ((), 504, [A, A]),
        ((0,), 504, [A, A]),
        # C would run it after A may have answered; B's clear refusal does not lift that.
        ((2,), 503, [A, A, B]),
    ],
)
async def test_after_a_hang_only_a_repeatable_request_moves(
    async_client: Any, make_pool: Any, able: tuple[int, ...], status: int, order: list[str], stall: Behaviour
) -> None:
    pool, sources = await _pool(make_pool, 3)
    await _declare_code_interpreter(async_client, pool, *able)
    transcript = await _conversation(async_client, pool, sources, [reasoning(1), assistant(1)])
    sources.script[A].append(stall)
    sources.script[B].append(refuse(503))
    response = await async_client.post(
        "/v1/responses", headers=pool.headers, json=body(input=transcript, stream=True, tools=[CODE_INTERPRETER])
    )
    assert response.status_code == status and sources.order == order, response.text


async def test_a_refusal_moves_a_request_with_a_hosted_tool(async_client: Any, make_pool: Any) -> None:
    pool, sources = await _pool(make_pool)
    await _declare_code_interpreter(async_client, pool)
    transcript = await _conversation(async_client, pool, sources, [reasoning(1), assistant(1)])
    sources.script[A].append(refuse(503))
    response = await async_client.post(
        "/v1/responses", headers=pool.headers, json=body(input=transcript, tools=[CODE_INTERPRETER])
    )
    assert response.status_code == 200 and sources.order == [A, A, B], response.text


REQUESTS = ["responses", "responses-stream", "compact", "chat", "chat-stream", "embeddings", "audio"]


async def _request(async_client: Any, pool: Any, kind: str) -> Any:
    if kind == "compact":
        return await async_client.post("/v1/responses/compact", headers=pool.headers, json=body())
    if kind.startswith("responses"):
        return await async_client.post("/v1/responses", headers=pool.headers, json=body(stream=kind.endswith("stream")))
    return await _ask(async_client, pool, kind)


async def _ready(async_client: Any, make_pool: Any, kind: str) -> tuple[Any, Sources]:
    pool, sources = await _family_pool(async_client, make_pool)
    if kind == "compact":
        for name in (A, B):
            sources.script[name] = [compacted]
    return pool, sources


async def compacted(request: web.Request, _sent: dict[str, Any]) -> web.StreamResponse:
    item = {"type": "compaction", "id": "cmp_1", "encrypted_content": "cipher_compaction"}
    return await _sse(request, _turn_events("resp_compact", [item]))


@pytest.fixture
def request_clock(app_instance: Any, monkeypatch: pytest.MonkeyPatch) -> VirtualClock:
    clock = VirtualClock()
    monkeypatch.setattr(get_proxy_service_for_app(app_instance), "_clock", clock)
    return clock


@pytest.mark.parametrize("kind", REQUESTS)
@pytest.mark.parametrize("seconds,moves", [(80, True), (114, True), (115, False)])
async def test_a_replacement_starts_only_inside_the_client_wait(
    async_client: Any, make_pool: Any, request_clock: VirtualClock, kind: str, seconds: int, moves: bool
) -> None:
    pool, sources = await _ready(async_client, make_pool, kind)

    async def refuse_late(request: web.Request, sent: dict[str, Any]) -> web.StreamResponse:
        request_clock.advance(seconds)
        return await refuse(503)(request, sent)

    sources.script[A].insert(0, refuse_late)
    response = await _request(async_client, pool, kind)
    assert (response.status_code, sources.order) == ((200, [A, B]) if moves else (503, [A])), response.text


@pytest.mark.parametrize("kind", REQUESTS)
@pytest.mark.parametrize("event", ["expired", "client left"])
async def test_a_replacement_prepared_too_late_is_never_sent(
    async_client: Any,
    make_pool: Any,
    monkeypatch: pytest.MonkeyPatch,
    request_clock: VirtualClock,
    kind: str,
    event: str,
) -> None:
    pool, sources = await _ready(async_client, make_pool, kind)
    sources.script[A].insert(0, refuse(503))
    reserve, reserved, left = proxy_api._enforce_request_limits, 0, False
    is_disconnected = Request.is_disconnected

    async def slow_reserve(*args: Any, **kwargs: Any) -> Any:
        nonlocal reserved, left
        reservation = await reserve(*args, **kwargs)
        reserved += 1
        if reserved == 2 and event == "expired":
            request_clock.advance(116)
        elif reserved == 2:
            left = True
        return reservation

    async def departed(self: Request) -> bool:
        return left or await is_disconnected(self)

    monkeypatch.setattr(proxy_api, "_enforce_request_limits", slow_reserve)
    monkeypatch.setattr(Request, "is_disconnected", departed)
    await _request(async_client, pool, kind)
    assert reserved == 2 and sources.order == [A]
    assert await _statuses(pool) == ["released", "released"]
    assert await _log_rows() == [(pool.ids[0], "error")]


@pytest.mark.parametrize("kind", ["responses", "responses-stream", "compact"])
async def test_a_replacement_body_built_too_late_is_never_sent(
    async_client: Any, make_pool: Any, monkeypatch: pytest.MonkeyPatch, request_clock: VirtualClock, kind: str
) -> None:
    pool, sources = await _ready(async_client, make_pool, kind)
    sources.script[A].insert(0, refuse(503))
    reserve, shape, reserved = proxy_api._enforce_request_limits, proxy_api._shape_source_responses_payload, 0

    async def count_reservations(*args: Any, **kwargs: Any) -> Any:
        nonlocal reserved
        reserved += 1
        return await reserve(*args, **kwargs)

    def slow_shape(*args: Any, **kwargs: Any) -> Any:
        if reserved == 2:
            request_clock.advance(116)
        return shape(*args, **kwargs)

    monkeypatch.setattr(proxy_api, "_enforce_request_limits", count_reservations)
    monkeypatch.setattr(proxy_api, "_shape_source_responses_payload", slow_shape)
    failed = await _request(async_client, pool, kind)
    assert failed.status_code == 503 and sources.order == [A], failed.text
    assert await _statuses(pool) == ["released", "released"]
    assert await _log_rows() == [(pool.ids[0], "error")]


@pytest.mark.parametrize("kind", ["responses-stream", "compact"])
async def test_a_hung_replacement_is_cut_at_the_budget(
    async_client: Any, make_pool: Any, request_clock: VirtualClock, kind: str
) -> None:
    pool, sources = await _ready(async_client, make_pool, kind)

    async def refuse_late(request: web.Request, sent: dict[str, Any]) -> web.StreamResponse:
        request_clock.advance(114.7)
        return await refuse(503)(request, sent)

    sources.script[A].insert(0, refuse_late)
    sources.script[B].insert(0, hang)
    # Far below the source's own 20-second header deadline.
    failed = await asyncio.wait_for(_request(async_client, pool, kind), 10)
    assert failed.status_code == 504 and failed.json()["error"]["code"] == "model_source_timeout", failed.text
    assert sources.order == [A, B] and await _statuses(pool) == ["released", "released"]


@pytest.mark.parametrize("kind", ["responses", "chat", "embeddings", "audio"])
@pytest.mark.parametrize(
    "change,moves",
    [
        ({"allowedReasoningEfforts": ["low"]}, False),
        ({"enforcedServiceTier": "flex"}, False),
        ({"limits": [{"limitType": "total_tokens", "limitWindow": "weekly", "maxValue": 200_000}]}, False),
        ({"name": "renamed", "allowedModels": ["gpt-5.4", MODEL]}, True),
    ],
)
async def test_only_a_changed_key_policy_ends_the_failover(
    async_client: Any, make_pool: Any, kind: str, change: dict[str, Any], moves: bool
) -> None:
    pool, sources = await _family_pool(async_client, make_pool)
    allowed = await async_client.patch(f"/api/api-keys/{pool.key_id}", json={"allowedModels": [MODEL, "gpt-5.4"]})
    assert allowed.status_code == 200, allowed.text

    async def change_then_fail(request: web.Request, sent: dict[str, Any]) -> web.StreamResponse:
        changed = await async_client.patch(f"/api/api-keys/{pool.key_id}", json=change)
        assert changed.status_code == 200, changed.text
        return await refuse(503)(request, sent)

    sources.script[A].append(change_then_fail)
    response = await _request(async_client, pool, kind)
    assert (response.status_code, sources.order) == ((200, [A, B]) if moves else (503, [A])), response.text


@pytest.mark.parametrize("kind", ["responses", "chat", "embeddings", "audio"])
async def test_an_unreadable_key_policy_is_a_lookup_failure(
    async_client: Any, make_pool: Any, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    pool, sources = await _family_pool(async_client, make_pool)

    async def unavailable(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("database is unavailable")

    monkeypatch.setattr(ProxyService, "_refresh_websocket_api_key_policy", unavailable)
    sources.script[A].append(refuse(503))
    failed = await _request(async_client, pool, kind)
    assert failed.status_code == 502 and failed.json()["error"]["code"] == "model_source_lookup_failed", failed.text
    assert sources.order == [A] and await _statuses(pool) == ["released"]


@pytest.mark.parametrize("kind", ["responses", "responses-stream", "compact"])
async def test_an_answer_ends_the_avoidance_of_a_source(async_client: Any, make_pool: Any, kind: str) -> None:
    pool, sources = await _ready(async_client, make_pool, kind)
    for source_id in pool.ids:
        await _mark_hung(source_id)
    assert (await _request(async_client, pool, kind)).status_code == 200
    (served,) = sources.order
    sources.script[A].clear()
    sources.script[B].clear()
    assert (await _request(async_client, pool, "responses")).status_code == 200
    assert sources.order == [served, served]


@pytest.mark.parametrize("overriding", [0, 1])
async def test_a_source_that_rewrites_the_prompt_is_no_substitute(
    async_client: Any, make_pool: Any, overriding: int
) -> None:
    pool, sources = await _pool(make_pool)
    metadata = {"upstream_model": "rewriting", "source_request_overrides": {"input": "Replacement"}}
    updated = await async_client.patch(
        f"/api/model-sources/{pool.ids[overriding]}",
        json={"models": [{"model": MODEL, "rawMetadataJson": json.dumps(metadata)}]},
    )
    assert updated.status_code == 200, updated.text
    sources.script[A].append(refuse(503))
    failed = await async_client.post("/v1/responses", headers=pool.headers, json=body())
    assert failed.status_code == 503 and sources.order == [A], failed.text


async def test_the_overrides_of_an_unused_source_do_not_stop_the_failover(async_client: Any, make_pool: Any) -> None:
    pool, sources = await _pool(make_pool, 3)
    await _conversation(async_client, pool, sources, [call(1)])
    await _override(async_client, pool, 2, {"input": [call(1), call_output(1)]})
    sources.script[A] = [refuse(503)]
    # A goes first.
    await _mark_hung(pool.ids[1])
    await _mark_hung(pool.ids[2])
    answered = await async_client.post("/v1/responses", headers=pool.headers, json=body(input=[user("fresh")]))
    assert answered.status_code == 200 and sources.order == [A, A, B], answered.text


async def test_a_single_source_is_never_rested(async_client: Any, make_pool: Any) -> None:
    pool, sources = await _pool(make_pool, 1)
    sources.script[A].append(refuse(429))
    refused = await async_client.post("/v1/responses", headers=pool.headers, json=body())
    after = await async_client.post("/v1/responses", headers=pool.headers, json=body())
    assert (refused.status_code, after.status_code) == (429, 200)


# --- Client WebSocket sessions bridged to HTTP sources ---


def say(response_id: str, *items: dict[str, Any]) -> Behaviour:
    async def respond(request: web.Request, _sent: dict[str, Any]) -> web.StreamResponse:
        return await _sse(request, _turn_events(response_id, list(items)))

    return respond


async def drop(request: web.Request, _sent: dict[str, Any]) -> web.StreamResponse:
    """End the stream after ``response.created``."""
    return await _sse(request, _turn_events("resp_dropped", [])[:1])


async def overloaded(request: web.Request, _sent: dict[str, Any]) -> web.StreamResponse:
    failed = {"id": "resp_busy", "status": "failed", "error": {"code": "server_is_overloaded", "message": "busy"}}
    return await _sse(request, [{"type": "response.failed", "response": failed}])


async def _turn(ws: Any, *items: dict[str, Any], previous: str | None = None, **extra: Any) -> dict[str, Any]:
    anchor = {"previous_response_id": previous} if previous else {}
    await ws.send({"type": "response.create", "model": MODEL, "input": list(items), **anchor, **extra})
    return (await _receive_turn(ws))[-1]


def _connect(app_instance: Any, pool: Any) -> Any:
    return websocket_client(app_instance, "/v1/responses", pool.headers["Authorization"].removeprefix("Bearer "))


async def _override(async_client: Any, pool: Any, index: int, overrides: dict[str, Any]) -> None:
    metadata = {"upstream_model": f"upstream-{index}", "source_request_overrides": overrides}
    updated = await async_client.patch(
        f"/api/model-sources/{pool.ids[index]}",
        json={"models": [{"model": MODEL, "rawMetadataJson": json.dumps(metadata)}]},
    )
    assert updated.status_code == 200, updated.text


async def test_a_bridged_session_moves_to_the_other_source_and_stays_there(
    app_instance: Any, make_pool: Any, pool_clock: Any
) -> None:
    pool, sources = await _pool(make_pool)
    sources.script[A] = [say("resp_a1", reasoning(1), assistant(1)), refuse(503)]
    sources.script[B] = [say("resp_b1", reasoning(2), assistant(2)), say("resp_b2", assistant(3))]
    async with _connect(app_instance, pool) as ws:
        assert (await _turn(ws, user("u0")))["type"] == "response.completed"
        moved = await _turn(ws, user("u1"), previous="resp_a1")
        assert moved["type"] == "response.completed" and sources.order == [A, A, B], moved
        assert sources.calls[-1][1]["input"] == [user("u0"), without_id(assistant(1)), user("u1")]
        pool_clock.advance(120)
        stayed = await _turn(ws, user("u2"), previous="resp_b1")
        assert stayed["type"] == "response.completed" and sources.order == [A, A, B, B], stayed
    sent = sources.calls[-1][1]["input"]
    assert "cipher_1" not in json.dumps(sent) and sent[-3:] == [reasoning(2), assistant(2), user("u2")]
    assert await _statuses(pool) == ["finalized", "finalized", "finalized", "released"]


@pytest.mark.parametrize("failure", [drop, overloaded, say("resp_empty")])
async def test_a_bridged_turn_that_dies_before_content_is_answered_by_the_other_source(
    app_instance: Any, make_pool: Any, failure: Behaviour
) -> None:
    pool, sources = await _pool(make_pool)
    sources.script[A] = [say("resp_a1", reasoning(1), assistant(1)), failure]
    sources.script[B] = [say("resp_b1", assistant(2))]
    async with _connect(app_instance, pool) as ws:
        await _turn(ws, user("u0"))
        moved = await _turn(ws, user("u1"), previous="resp_a1")
    assert moved["type"] == "response.completed" and moved["response"]["id"] == "resp_b1", moved
    assert sources.order == [A, A, B] and "cipher_1" not in json.dumps(sources.calls[-1][1])


@pytest.mark.parametrize("over_websocket", [False, True])
async def test_the_item_id_of_a_finished_tool_call_does_not_follow_the_conversation(
    async_client: Any, app_instance: Any, make_pool: Any, pool_clock: Any, over_websocket: bool
) -> None:
    pool, sources = await _pool(make_pool)
    if over_websocket:
        sources.script[A] = [say("resp_a1", call(1)), refuse(503)]
        # B answers with a call alone, so nothing in the next turn is bound to B either.
        sources.script[B] = [say("resp_b1", call(2)), say("resp_b2", assistant(2))]
        async with _connect(app_instance, pool) as ws:
            await _turn(ws, user("u0"))
            assert (await _turn(ws, call_output(1), previous="resp_a1"))["type"] == "response.completed"
            # A is available again, and nothing but the session itself points to B.
            pool_clock.advance(120)
            assert (await _turn(ws, call_output(2), previous="resp_b1"))["type"] == "response.completed"
    else:
        transcript = await _conversation(async_client, pool, sources, [call(1), call_output(1)])
        # Nothing in it is bound to A, so it rotates; one request to B makes A next.
        await async_client.post("/v1/responses", headers=pool.headers, json=body())
        sources.script[A] = [refuse(503)]
        sources.outputs[B] = [[reasoning(2), assistant(1)]]
        for later in ([], [reasoning(2), assistant(1), user("u2")]):
            answered = await async_client.post(
                "/v1/responses", headers=pool.headers, json=body(input=[*transcript, *later])
            )
            assert answered.status_code == 200, answered.text
    refused, moved, continued = sources.calls[-3:]
    assert [refused[0], moved[0], continued[0]] == [A, B, B] and refused[1]["input"][1] == call(1)
    for _, sent in (moved, continued):
        assert sent["input"][1:3] == [without_id(call(1)), call_output(1)]
    # B still gets its own items back unchanged.
    assert (call(2) if over_websocket else assistant(1)) in continued[1]["input"]


async def test_only_the_source_that_made_a_tool_call_gets_its_item_id(async_client: Any, make_pool: Any) -> None:
    pool, sources = await _pool(make_pool)
    transcript = await _conversation(async_client, pool, sources, [call(1), call_output(1)])
    for _ in range(3):
        rotated = await async_client.post("/v1/responses", headers=pool.headers, json=body(input=transcript))
        assert rotated.status_code == 200, rotated.text
    assert sources.order == [A, B, A, B]
    for name, sent in sources.calls[1:]:
        assert sent["input"][1:3] == [call(1) if name == A else without_id(call(1)), call_output(1)]


@pytest.mark.parametrize("able,order", [((0,), [A, A, A]), ((2,), [A, A, B])])
async def test_a_dropped_turn_moves_only_while_it_stays_repeatable(
    async_client: Any, app_instance: Any, make_pool: Any, able: tuple[int, ...], order: list[str]
) -> None:
    pool, sources = await _pool(make_pool, 3)
    await _declare_code_interpreter(async_client, pool, *able, timeout=30)
    sources.script[A] = [say("resp_a1", reasoning(1), assistant(1)), drop, refuse(503)]
    sources.script[B] = [refuse(503)]
    async with _connect(app_instance, pool) as ws:
        await _turn(ws, user("u0"))
        failed = await _turn(ws, user("u1"), previous="resp_a1", tools=[CODE_INTERPRETER])
    assert failed["type"] == "error" and failed["status"] == 503 and sources.order == order, failed


async def test_a_bridged_turn_that_cannot_move_is_replayed_on_its_own_source(app_instance: Any, make_pool: Any) -> None:
    pool, sources = await _pool(make_pool)
    compaction = {"type": "compaction", "id": "cmp_1", "encrypted_content": "cipher_compaction"}
    sources.script[A] = [say("resp_a1", compaction), drop, say("resp_a2", assistant(2))]
    async with _connect(app_instance, pool) as ws:
        await _turn(ws, user("u0"))
        replayed = await _turn(ws, user("u1"), previous="resp_a1")
    assert replayed["type"] == "response.completed" and sources.order == [A, A, A], replayed


async def test_a_replay_never_returns_to_a_source_that_failed_in_this_turn(
    app_instance: Any, make_pool: Any, pool_clock: Any
) -> None:
    pool, sources = await _pool(make_pool)

    async def drop_after_the_other_recovered(request: web.Request, sent: dict[str, Any]) -> web.StreamResponse:
        pool_clock.advance(120)
        return await drop(request, sent)

    sources.script[A] = [refuse(503)]
    sources.script[B] = [drop_after_the_other_recovered, say("resp_b1", assistant(1))]
    async with _connect(app_instance, pool) as ws:
        answered = await _turn(ws, user("u0"))
    assert answered["type"] == "response.completed" and sources.order == [A, B, B], answered


async def test_a_bridged_turn_tries_at_most_five_sources(
    app_instance: Any, make_pool: Any, demote_after_open: list[str]
) -> None:
    pool, sources = await _pool(make_pool, 6)
    names = [f"pool-{index}" for index in range(5)]
    demote_after_open.append(names[4])
    for name in names[:4]:
        sources.script[name] = [refuse(503)]
    sources.script[names[4]] = [drop, say("resp_e", assistant(1))]
    async with _connect(app_instance, pool) as ws:
        answered = await _turn(ws, user("u0"))
    assert answered["type"] == "response.completed" and sources.order == [*names, names[4]], answered


async def _mark_hung(source_id: str) -> None:
    """Another request found this source hanging."""
    async with SessionLocal() as session:
        source = await session.get(ModelSource, source_id, options=[selectinload(ModelSource.models)])
    assert source is not None
    get_source_pool().failed(source, HUNG, model=MODEL)


@pytest.fixture
def demote_after_open(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Names of sources that another request finds hanging right after they opened a response."""
    names: list[str] = []
    recovered = SourcePool.recovered

    def recover_then_demote(self: SourcePool, source: ModelSource, model: str) -> None:
        recovered(self, source, model)
        if source.name in names:
            self.failed(source, HUNG, model=model)

    monkeypatch.setattr(SourcePool, "recovered", recover_then_demote)
    return names


async def test_a_replay_on_the_same_source_ignores_that_it_rests(
    async_client: Any, app_instance: Any, make_pool: Any, demote_after_open: list[str]
) -> None:
    pool, sources = await _pool(make_pool)
    await _declare_code_interpreter(async_client, pool, timeout=30)
    sources.script[A] = [say("resp_a1", reasoning(1), assistant(1)), drop, say("resp_a2", assistant(2))]
    async with _connect(app_instance, pool) as ws:
        await _turn(ws, user("u0"))
        demote_after_open.append(A)
        replayed = await _turn(ws, user("u1"), previous="resp_a1", tools=[CODE_INTERPRETER])
    assert replayed["type"] == "response.completed" and sources.order == [A, A, A], replayed


@pytest.mark.parametrize(
    "index,overrides,order",
    [
        (1, {}, [A, B]),
        (1, {"generate": True}, [A, B]),
        (1, {"input": "Replacement"}, [A, A]),
        (0, {"input": "Replacement"}, [A, A]),
        (1, {"generate": False}, [A, A]),
    ],
)
async def test_a_session_leaves_a_resting_source_only_for_the_same_operation(
    async_client: Any, app_instance: Any, make_pool: Any, index: int, overrides: dict[str, Any], order: list[str]
) -> None:
    pool, sources = await _pool(make_pool)
    await _override(async_client, pool, index, overrides)
    sources.script[A] = [say("resp_a1", assistant(1)), say("resp_a2", assistant(2))]
    sources.script[B] = [say("resp_b1", assistant(2))]
    async with _connect(app_instance, pool) as ws:
        await _turn(ws, user("u0"))
        await _mark_hung(pool.ids[0])
        answered = await _turn(ws, user("u1"), previous="resp_a1")
    assert answered["type"] == "response.completed" and sources.order == order, answered


@pytest.mark.parametrize("hosted_tool", [False, True])
async def test_a_hung_bridged_turn_moves_only_when_repeatable(
    async_client: Any, app_instance: Any, make_pool: Any, monkeypatch: pytest.MonkeyPatch, hosted_tool: bool
) -> None:
    monkeypatch.setattr(forwarding, "SOURCE_HEADER_DEADLINE_CAP_SECONDS", 0.5)
    pool, sources = await _pool(make_pool)
    await _declare_code_interpreter(async_client, pool, timeout=30)
    sources.script[A] = [say("resp_a1", reasoning(1), assistant(1)), hang]
    sources.script[B] = [say("resp_b1", assistant(2))]
    extra = {"tools": [CODE_INTERPRETER]} if hosted_tool else {}
    async with _connect(app_instance, pool) as ws:
        await _turn(ws, user("u0"))
        answered = await _turn(ws, user("u1"), previous="resp_a1", **extra)
    if hosted_tool:
        assert answered["error"]["code"] == "model_source_timeout" and sources.order == [A, A], answered
    else:
        assert answered["type"] == "response.completed" and sources.order == [A, A, B], answered


async def test_a_single_source_is_never_rested_over_websocket(app_instance: Any, make_pool: Any) -> None:
    pool, sources = await _pool(make_pool, 1)
    sources.script[A] = [refuse(429), say("resp_a1", assistant(1))]
    async with _connect(app_instance, pool) as ws:
        assert (await _turn(ws, user("u0")))["status"] == 429
    async with _connect(app_instance, pool) as ws:
        assert (await _turn(ws, user("u0")))["type"] == "response.completed"


# --- Chat Completions, Embeddings and Audio ---

FAMILIES = ["chat", "chat-stream", "embeddings", "audio"]


async def _family_pool(async_client: Any, make_pool: Any, count: int = 2) -> tuple[Any, Sources]:
    pool, sources = await _pool(make_pool, count)
    for source_id in pool.ids:
        updated = await async_client.patch(
            f"/api/model-sources/{source_id}", json={"supportsEmbeddings": True, "supportsAudioTranscriptions": True}
        )
        assert updated.status_code == 200, updated.text
    return pool, sources


async def _ask(async_client: Any, pool: Any, family: str, **extra: Any) -> Any:
    if family == "embeddings":
        return await async_client.post(
            "/v1/embeddings", headers=pool.headers, json={"model": MODEL, "input": "hello", **extra}
        )
    if family == "audio":
        return await async_client.post(
            "/v1/audio/transcriptions",
            headers=pool.headers,
            data={"model": MODEL, "language": "vi"},
            files={"file": ("hello.wav", b"RIFF-audio", "audio/wav")},
        )
    chat = {"model": MODEL, "messages": [{"role": "user", "content": "hello"}], "stream": family == "chat-stream"}
    return await async_client.post("/v1/chat/completions", headers=pool.headers, json={**chat, **extra})


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("failure", [refuse(503), refuse(429), refuse(401), refuse(400, "model_not_found")])
async def test_other_endpoints_are_answered_by_the_other_source(
    async_client: Any, make_pool: Any, family: str, failure: Behaviour
) -> None:
    pool, sources = await _family_pool(async_client, make_pool)
    sources.script[A].append(failure)
    response = await _ask(async_client, pool, family)
    assert response.status_code == 200 and B in response.text, response.text
    assert sources.order == [A, B]
    if family == "audio":
        assert all(b"RIFF-audio" in sent["form"] and b"language" in sent["form"] for _, sent in sources.calls)
    assert await _statuses(pool) == ["finalized", "released"]
    assert await _log_rows() == [(pool.ids[0], "error"), (pool.ids[1], "success")]


@pytest.mark.parametrize("family", FAMILIES)
async def test_other_endpoints_rotate_and_skip_a_resting_source(
    async_client: Any, make_pool: Any, pool_clock: Any, family: str
) -> None:
    pool, sources = await _family_pool(async_client, make_pool)
    for _ in range(4):
        assert (await _ask(async_client, pool, family)).status_code == 200
    assert sources.order == [A, B, A, B]
    sources.script[A].append(refuse(429))
    for _ in range(3):
        assert (await _ask(async_client, pool, family)).status_code == 200
    assert sources.order[4:] == [A, B, B, B]
    pool_clock.advance(120)
    await _ask(async_client, pool, family)
    assert sources.order[-1] == A


@pytest.mark.parametrize("family", FAMILIES)
async def test_other_endpoints_report_the_last_failure_and_then_wait(
    async_client: Any, make_pool: Any, family: str
) -> None:
    pool, sources = await _family_pool(async_client, make_pool)
    sources.script[A].append(refuse(503))
    sources.script[B].append(refuse(429, "slow_down", **{"Retry-After": "37"}))
    failed = await _ask(async_client, pool, family)
    assert failed.status_code == 429 and failed.json()["error"]["code"] == "slow_down", failed.text
    assert failed.headers["Retry-After"] == "37" and sources.order == [A, B]
    waiting = await _ask(async_client, pool, family)
    assert waiting.status_code == 503 and waiting.json()["error"]["code"] == "model_source_busy", waiting.text
    assert "Retry-After" in waiting.headers and sources.order == [A, B]
    assert await _statuses(pool) == ["released", "released"]


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("failure", [refuse(400), refuse(404), refuse(422)])
async def test_other_endpoints_do_not_repeat_a_bad_request(
    async_client: Any, make_pool: Any, family: str, failure: Behaviour
) -> None:
    pool, sources = await _family_pool(async_client, make_pool)
    sources.script[A].append(failure)
    failed = await _ask(async_client, pool, family)
    assert 400 <= failed.status_code < 500 and sources.order == [A], failed.text


@pytest.mark.parametrize("kind", ["responses", "responses-stream", *FAMILIES])
async def test_an_unreachable_source_is_replaced(async_client: Any, make_pool: Any, kind: str) -> None:
    pool, sources = await _family_pool(async_client, make_pool)
    moved = await async_client.patch(f"/api/model-sources/{pool.ids[0]}", json={"baseUrl": "http://127.0.0.1:1/v1"})
    assert moved.status_code == 200, moved.text
    answered = await _request(async_client, pool, kind)
    assert answered.status_code == 200 and sources.order == [B], answered.text
    assert await _statuses(pool) == ["finalized", "released"]
    assert await _log_rows() == [(pool.ids[0], "error"), (pool.ids[1], "success")]


@pytest.mark.parametrize("family", FAMILIES)
async def test_a_failure_behind_a_redirect_is_not_repeated(async_client: Any, make_pool: Any, family: str) -> None:
    pool, sources = await _family_pool(async_client, make_pool)

    async def redirect(request: web.Request, _sent: dict[str, Any]) -> web.StreamResponse:
        return web.Response(status=307, headers={"Location": f"{request.path}?again=1"})

    sources.script[A] = [redirect, refuse(503)]
    failed = await _ask(async_client, pool, family)
    assert failed.status_code == 503 and sources.order == [A, A], failed.text


@pytest.mark.parametrize("family", FAMILIES)
async def test_other_endpoints_keep_a_single_source_available(async_client: Any, make_pool: Any, family: str) -> None:
    pool, sources = await _family_pool(async_client, make_pool, 1)
    sources.script[A].append(refuse(429))
    assert (await _ask(async_client, pool, family)).status_code == 429
    assert (await _ask(async_client, pool, family)).status_code == 200


@pytest.mark.parametrize("family", FAMILIES)
async def test_other_endpoints_respect_a_key_changed_during_the_first_attempt(
    async_client: Any, make_pool: Any, family: str
) -> None:
    pool, sources = await _family_pool(async_client, make_pool)

    async def unassign_then_fail(request: web.Request, sent: dict[str, Any]) -> web.StreamResponse:
        changed = await async_client.patch(f"/api/api-keys/{pool.key_id}", json={"assignedSourceIds": pool.ids[:1]})
        assert changed.status_code == 200, changed.text
        return await refuse(503)(request, sent)

    sources.script[A].append(unassign_then_fail)
    failed = await _ask(async_client, pool, family)
    assert failed.status_code == 503 and sources.order == [A], failed.text


@pytest.mark.parametrize(
    "state",
    [
        {"audio": {"voice": "alloy", "format": "wav"}, "modalities": ["text", "audio"]},
        {"previous_response_id": "resp_1"},
        {"messages": [{"role": "assistant", "audio": {"id": "audio_1"}}, {"role": "user", "content": "go on"}]},
        {
            "messages": [
                {"role": "assistant", "content": "x", "encrypted_content": "c"},
                {"role": "user", "content": "y"},
            ]
        },
    ],
)
async def test_chat_with_provider_state_stays_on_the_first_source(
    async_client: Any, make_pool: Any, state: dict[str, Any]
) -> None:
    pool, sources = await _family_pool(async_client, make_pool)
    for _ in range(2):
        served = await _ask(async_client, pool, "chat", **state)
        assert served.status_code == 200, served.text
    sources.script[A].append(refuse(503))
    failed = await _ask(async_client, pool, "chat", **state)
    assert failed.status_code == 503 and sources.order == [A, A, A], failed.text


@pytest.mark.parametrize("family", FAMILIES)
async def test_an_unreleased_attempt_is_logged_and_not_repeated(
    async_client: Any, app_instance: Any, make_pool: Any, monkeypatch: pytest.MonkeyPatch, family: str
) -> None:
    pool, sources = await _family_pool(async_client, make_pool)
    release, releases = proxy_api._release_reservation, 0

    async def fail_once(reservation: Any) -> None:
        nonlocal releases
        releases += 1
        if releases == 1:
            raise RuntimeError("database is unavailable")
        await release(reservation)

    monkeypatch.setattr(proxy_api, "_release_reservation", fail_once)
    sources.script[A].append(refuse(503))
    failed = await _ask(async_client, pool, family)
    assert failed.status_code == 503 and failed.json()["error"]["message"] == "refused", failed.text
    assert sources.order == [A] and await _log_rows() == [(pool.ids[0], "error")]
    await app_instance.state.proxy_service.drain_persistence_tasks(timeout_seconds=5)
    assert await _statuses(pool) == ["released"]


@pytest.mark.parametrize("family", FAMILIES)
async def test_a_client_leaving_during_the_release_ends_the_request(
    async_client: Any, make_pool: Any, monkeypatch: pytest.MonkeyPatch, family: str
) -> None:
    pool, sources = await _family_pool(async_client, make_pool)
    release = proxy_api._release_reservation
    releasing, resume = asyncio.Event(), asyncio.Event()

    async def slow_release(reservation: Any) -> None:
        releasing.set()
        await resume.wait()
        await release(reservation)

    monkeypatch.setattr(proxy_api, "_release_reservation", slow_release)
    sources.script[A].append(refuse(503))
    asking = asyncio.create_task(_ask(async_client, pool, family))
    await asyncio.wait_for(releasing.wait(), 5)
    asking.cancel()
    await asyncio.sleep(0)
    resume.set()
    with pytest.raises(asyncio.CancelledError):
        await asking
    assert sources.order == [A] and await _statuses(pool) == ["released"]
    assert await _log_rows() == [(pool.ids[0], "error")]


@pytest.mark.parametrize("family", FAMILIES)
async def test_a_cancelled_replacement_is_released_and_logged(
    async_client: Any, app_instance: Any, make_pool: Any, monkeypatch: pytest.MonkeyPatch, family: str
) -> None:
    pool, sources = await _family_pool(async_client, make_pool)
    release, releases, contacted = proxy_api._release_reservation, 0, asyncio.Event()

    async def fail_second(reservation: Any) -> None:
        nonlocal releases
        releases += 1
        if releases == 2:
            raise RuntimeError("database is unavailable")
        await release(reservation)

    async def contacted_then_hang(request: web.Request, sent: dict[str, Any]) -> web.StreamResponse:
        contacted.set()
        return await hang(request, sent)

    monkeypatch.setattr(proxy_api, "_release_reservation", fail_second)
    sources.script[A].append(refuse(503))
    sources.script[B].append(contacted_then_hang)
    asking = asyncio.create_task(_ask(async_client, pool, family))
    await asyncio.wait_for(contacted.wait(), 5)
    asking.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asking
    await app_instance.state.proxy_service.drain_persistence_tasks(timeout_seconds=5)
    assert sources.order == [A, B] and await _statuses(pool) == ["released", "released"]
    assert await _log_rows() == [(pool.ids[0], "error"), (pool.ids[1], "cancelled")]


@pytest.mark.parametrize("case", ["foreign ciphertext", "tool running on A", "tool only on B"])
async def test_changing_the_sources_of_a_key_mid_turn_keeps_the_safeguards(
    async_client: Any, app_instance: Any, make_pool: Any, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    monkeypatch.setattr(forwarding, "SOURCE_HEADER_DEADLINE_CAP_SECONDS", 0.5)
    pool, sources = await _pool(make_pool)
    await _declare_code_interpreter(async_client, pool, 1 if case == "tool only on B" else 0, timeout=30)

    async def assign(ids: list[str]) -> None:
        assigned = await async_client.patch(f"/api/api-keys/{pool.key_id}", json={"assignedSourceIds": ids})
        assert assigned.status_code == 200, assigned.text

    if case != "tool only on B":
        await assign(pool.ids[:1])

    async def reassign_then_fail(request: web.Request, sent: dict[str, Any]) -> web.StreamResponse:
        await assign(pool.ids if case == "tool running on A" else pool.ids[1:])
        return await (refuse(503) if case == "foreign ciphertext" else hang)(request, sent)

    sources.script[A] = [reassign_then_fail]
    if case == "tool only on B":
        await _mark_hung(pool.ids[1])
    # A single source accepts state that was created elsewhere; its replacement must not.
    turn = [reasoning(6), user("u1")] if case == "foreign ciphertext" else [user("u1")]
    tools: dict[str, Any] = {} if case == "foreign ciphertext" else {"tools": [CODE_INTERPRETER]}
    async with _connect(app_instance, pool) as ws:
        failed = await _turn(ws, *turn, **tools)
    assert failed["type"] == "error" and sources.order == [A], failed


@pytest.mark.parametrize("family", ["embeddings", "audio"])
async def test_a_client_leaving_during_the_settlement_does_not_undo_it(
    async_client: Any, make_pool: Any, monkeypatch: pytest.MonkeyPatch, family: str
) -> None:
    pool, sources = await _family_pool(async_client, make_pool)
    settle, settling, resume = proxy_api._settle_source_reservation, asyncio.Event(), asyncio.Event()

    async def slow_settle(*args: Any, **kwargs: Any) -> bool:
        settling.set()
        await resume.wait()
        return await settle(*args, **kwargs)

    monkeypatch.setattr(proxy_api, "_settle_source_reservation", slow_settle)
    sources.script[A].append(refuse(503))
    asking = asyncio.create_task(_ask(async_client, pool, family))
    await asyncio.wait_for(settling.wait(), 5)
    asking.cancel()
    await asyncio.sleep(0)
    resume.set()
    with pytest.raises(asyncio.CancelledError):
        await asking
    assert sources.order == [A, B] and await _statuses(pool) == ["finalized", "released"]
    assert await _log_rows() == [(pool.ids[0], "error"), (pool.ids[1], "success")]


@pytest.mark.parametrize("family", ["chat", "embeddings", "audio"])
@pytest.mark.parametrize("release_fails", [False, True])
async def test_a_result_without_usage_is_refused_once_and_released(
    async_client: Any,
    app_instance: Any,
    make_pool: Any,
    monkeypatch: pytest.MonkeyPatch,
    family: str,
    release_fails: bool,
) -> None:
    pool, sources = await _family_pool(async_client, make_pool)
    release, releases = proxy_api._release_reservation, 0

    async def fail_second(reservation: Any) -> None:
        nonlocal releases
        releases += 1
        if release_fails and releases == 2:
            raise RuntimeError("database is unavailable")
        await release(reservation)

    async def without_usage(_request: web.Request, _sent: dict[str, Any]) -> web.StreamResponse:
        return web.json_response({"text": "x", "data": [], "choices": []})

    monkeypatch.setattr(proxy_api, "_release_reservation", fail_second)
    sources.script[A].append(refuse(503))
    sources.script[B].append(without_usage)
    refused = await _ask(async_client, pool, family)
    assert refused.status_code == 502 and refused.json()["error"]["code"] == "usage_unavailable", refused.text
    await app_instance.state.proxy_service.drain_persistence_tasks(timeout_seconds=5)
    assert sources.order == [A, B] and await _statuses(pool) == ["released", "released"]
    assert await _log_rows() == [(pool.ids[0], "error"), (pool.ids[1], "error")]
