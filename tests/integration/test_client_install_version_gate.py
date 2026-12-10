"""Integration coverage for the mandatory client install version upgrade gate."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import tomllib
from pathlib import Path

import pytest
from aiohttp import WSMsgType, web
from sqlalchemy import func, select

import app.modules.proxy.service as proxy_service_module
from app.db.models import ApiKeyUsageReservation
from app.db.session import SessionLocal
from tests.integration.model_source_helpers import _create_model_source, _enable_api_key_auth, stub_source_upstreams
from tests.integration.test_model_source_websocket import complete as complete_ws_turn
from tests.integration.test_model_source_websocket import create_source as create_ws_source
from tests.integration.test_model_source_websocket import websocket_client

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

CODEX_UA = "codex_cli_rs/0.174.0 (Mac OS 26.5.0; arm64) iTerm.app/3.6.10"
SDK_HEADERS = {
    "User-Agent": "OpenAI/Python 2.24.0",
    "x-stainless-lang": "python",
}


def _encode_jwt(payload: dict[str, object]) -> str:
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    body = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    return f"header.{body}.sig"


def _make_auth_json(account_id: str, email: str) -> dict[str, object]:
    return {
        "tokens": {
            "idToken": _encode_jwt(
                {
                    "email": email,
                    "chatgpt_account_id": account_id,
                    "https://api.openai.com/auth": {"chatgpt_plan_type": "plus"},
                }
            ),
            "accessToken": "access-token",
            "refreshToken": "refresh-token",
            "accountId": account_id,
        }
    }


async def _websocket_handshake_denial(
    app,
    path: str,
    *,
    headers: list[tuple[bytes, bytes]],
) -> tuple[int, dict[str, object]]:
    incoming: asyncio.Queue[dict[str, object]] = asyncio.Queue()
    outgoing: asyncio.Queue[dict[str, object]] = asyncio.Queue()
    scope = {
        "type": "websocket",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [(b"host", b"localhost"), *headers],
        "scheme": "ws",
        "server": ("127.0.0.1", 80),
        "client": ("127.0.0.1", 1234),
        "subprotocols": [],
        "extensions": {"websocket.http.response": {}},
    }
    task = asyncio.create_task(app(scope, incoming.get, outgoing.put))
    try:
        await incoming.put({"type": "websocket.connect"})
        start = await asyncio.wait_for(outgoing.get(), 5)
        assert start["type"] == "websocket.http.response.start", start
        body_chunks: list[bytes] = []
        while True:
            event = await asyncio.wait_for(outgoing.get(), 5)
            assert event["type"] == "websocket.http.response.body", event
            chunk = event.get("body", b"")
            assert isinstance(chunk, bytes)
            body_chunks.append(chunk)
            if not event.get("more_body", False):
                break
        await asyncio.wait_for(task, 5)
        return int(start["status"]), json.loads(b"".join(body_chunks).decode("utf-8"))
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


async def _reservation_count() -> int:
    async with SessionLocal() as session:
        return int((await session.execute(select(func.count()).select_from(ApiKeyUsageReservation))).scalar_one())


async def _create_api_key(async_client, *, name: str, assigned_source_ids: list[str] | None = None) -> str:
    response = await async_client.post(
        "/api/api-keys/",
        json={
            "name": name,
            "assignedSourceIds": assigned_source_ids or [],
            "limits": [{"limitType": "total_tokens", "limitWindow": "weekly", "maxValue": 100_000}],
        },
    )
    assert response.status_code == 200, response.text
    return str(response.json()["key"])


async def test_min_client_install_version_setting_defaults_disabled_and_validates(async_client) -> None:
    initial = await async_client.get("/api/settings")
    assert initial.status_code == 200
    assert initial.json()["minClientInstallVersion"] == 0

    invalid = await async_client.put("/api/settings", json={"minClientInstallVersion": -1})
    assert invalid.status_code == 422

    overflow_32 = await async_client.put("/api/settings", json={"minClientInstallVersion": 2**31})
    assert overflow_32.status_code == 422

    overflow_64 = await async_client.put("/api/settings", json={"minClientInstallVersion": 2**63})
    assert overflow_64.status_code == 422

    max_valid = await async_client.put("/api/settings", json={"minClientInstallVersion": 2_147_483_647})
    assert max_valid.status_code == 200
    assert max_valid.json()["minClientInstallVersion"] == 2_147_483_647

    updated = await async_client.put("/api/settings", json={"minClientInstallVersion": 2})
    assert updated.status_code == 200
    assert updated.json()["minClientInstallVersion"] == 2

    fetched = await async_client.get("/api/settings")
    assert fetched.status_code == 200
    assert fetched.json()["minClientInstallVersion"] == 2


async def test_default_disabled_gate_allows_codex_requests_without_install_version_header(
    async_client, app_instance
) -> None:
    calls: list[dict[str, str]] = []

    async def upstream(request: web.Request) -> web.StreamResponse:
        calls.append({k.lower(): v for k, v in request.headers.items()})
        if request.headers.get("Upgrade", "").lower() == "websocket":
            ws = web.WebSocketResponse()
            await ws.prepare(request)
            msg = await ws.receive()
            assert msg.type == WSMsgType.TEXT
            await complete_ws_turn(ws, response_id="resp_ws_default")
            await ws.close()
            return ws
        return web.Response(
            status=200,
            content_type="text/event-stream",
            text=(
                'data: {"type":"response.completed","response":{"id":"resp_http_default",'
                '"object":"response","model":"source-ws-model","status":"completed","output":[]}}\n\n'
            ),
        )

    async with stub_source_upstreams() as start:
        url = await start(upstream)
        source_id = await create_ws_source(async_client, url, enabled=True)
        await _enable_api_key_auth(async_client)
        key = await _create_api_key(async_client, name="default-off-key", assigned_source_ids=[source_id])

        response = await async_client.post(
            "/backend-api/codex/responses",
            headers={"Authorization": f"Bearer {key}", "User-Agent": CODEX_UA},
            json={"model": "source-ws-model", "instructions": "", "input": [], "stream": True},
        )
        assert response.status_code == 200, response.text

        async with websocket_client(
            app_instance,
            "/backend-api/codex/responses",
            key,
            extra_headers=[(b"user-agent", CODEX_UA.encode())],
        ) as client:
            await client.send({"type": "response.create", "model": "source-ws-model", "input": []})
            events = []
            while True:
                event = await client.receive()
                events.append(event)
                if event["type"] == "response.completed":
                    break
            assert events[-1]["response"]["id"] == "resp_ws_default"

    assert len(calls) == 2


@pytest.mark.parametrize(
    "path",
    [
        "/backend-api/codex/responses",
        "/backend-api/codex/responses/",
        "/v1/responses",
        "/v1/responses/",
    ],
)
@pytest.mark.parametrize(
    "case_headers",
    [
        pytest.param([("User-Agent", CODEX_UA)], id="native-ua-missing-header"),
        pytest.param([("originator", "codex_cli_rs")], id="native-originator-missing-header"),
        pytest.param([("User-Agent", CODEX_UA), ("x-codex-lb-install-version", "1")], id="version-too-low"),
        pytest.param([("User-Agent", CODEX_UA), ("x-codex-lb-install-version", "0")], id="version-zero"),
        pytest.param([("User-Agent", CODEX_UA), ("x-codex-lb-install-version", "abc")], id="malformed-alpha"),
        pytest.param([("User-Agent", CODEX_UA), ("x-codex-lb-install-version", "")], id="malformed-blank"),
        pytest.param([("User-Agent", CODEX_UA), ("x-codex-lb-install-version", "-2")], id="malformed-negative"),
        pytest.param([("User-Agent", CODEX_UA), ("x-codex-lb-install-version", "2.0")], id="malformed-float"),
        pytest.param(
            [("User-Agent", CODEX_UA), ("x-codex-lb-install-version", "9" * 5000)],
            id="malformed-exceeds-int-str-limit",
        ),
        pytest.param(
            [("User-Agent", CODEX_UA), ("x-codex-lb-install-version", str(2**31))],
            id="malformed-overflow-int32",
        ),
        pytest.param(
            [
                ("User-Agent", CODEX_UA),
                ("x-codex-lb-install-version", "2"),
                ("x-codex-lb-install-version", "1"),
            ],
            id="duplicate-conflicting-header",
        ),
    ],
)
async def test_outdated_codex_clients_rejected_before_upstream_on_http_and_ws(
    async_client,
    app_instance,
    path: str,
    case_headers: list[tuple[str, str]],
) -> None:
    upstream_hits = 0

    async def upstream(request: web.Request) -> web.Response:
        nonlocal upstream_hits
        upstream_hits += 1
        return web.json_response({"unexpected": True}, status=500)

    async with stub_source_upstreams() as start:
        url = await start(upstream)
        source_id = await create_ws_source(async_client, url, enabled=True)
        await _enable_api_key_auth(async_client)
        key = await _create_api_key(async_client, name="enforced-v2-key", assigned_source_ids=[source_id])
        assert (await async_client.put("/api/settings", json={"minClientInstallVersion": 2})).status_code == 200

        http_headers: list[tuple[str, str]] = [("Authorization", f"Bearer {key}"), *case_headers]
        http_resp = await async_client.post(
            path,
            headers=http_headers,
            json={"model": "source-ws-model", "instructions": "", "input": [], "stream": True},
        )
        assert http_resp.status_code == 400, http_resp.text
        http_body = http_resp.json()
        assert http_body["error"]["type"] == "invalid_request_error"
        assert http_body["error"]["code"] == "client_upgrade_required"
        assert "Key Dashboard" in http_body["error"]["message"]
        assert "restart" in http_body["error"]["message"].lower()

        ws_headers: list[tuple[bytes, bytes]] = [
            (b"authorization", f"Bearer {key}".encode()),
            *[(name.lower().encode("utf-8"), value.encode("utf-8")) for name, value in case_headers],
        ]
        ws_status, ws_body = await _websocket_handshake_denial(app_instance, path, headers=ws_headers)
        assert ws_status == 400
        assert ws_body["error"]["type"] == "invalid_request_error"
        assert ws_body["error"]["code"] == "client_upgrade_required"
        assert "Key Dashboard" in ws_body["error"]["message"]

    assert upstream_hits == 0
    assert await _reservation_count() == 0


async def test_keep_login_v1_header_is_rejected_and_auth_runs_before_upgrade_gate(async_client, app_instance) -> None:
    await _enable_api_key_auth(async_client)
    key = await _create_api_key(async_client, name="keep-login-v1-key")
    assert (await async_client.put("/api/settings", json={"minClientInstallVersion": 2})).status_code == 200

    # Auth must still run before the version gate so invalid/missing keys get 401.
    unauth_http = await async_client.post(
        "/backend-api/codex/responses",
        headers={"User-Agent": CODEX_UA},
        json={"model": "gpt-5.4", "instructions": "", "input": [], "stream": True},
    )
    assert unauth_http.status_code == 401

    unauth_ws_status, _ = await _websocket_handshake_denial(
        app_instance,
        "/backend-api/codex/responses",
        headers=[(b"user-agent", CODEX_UA.encode())],
    )
    assert unauth_ws_status == 401

    # keep_login v1 client sends x-codex-lb-api-key without x-codex-lb-install-version (even with generic UA).
    keep_login_http = await async_client.post(
        "/backend-api/codex/responses",
        headers={"User-Agent": "custom-client/1.0", "x-codex-lb-api-key": key},
        json={"model": "gpt-5.4", "instructions": "", "input": [], "stream": True},
    )
    assert keep_login_http.status_code == 400
    assert keep_login_http.json()["error"]["code"] == "client_upgrade_required"

    ws_status, ws_body = await _websocket_handshake_denial(
        app_instance,
        "/backend-api/codex/responses",
        headers=[(b"user-agent", b"custom-client/1.0"), (b"x-codex-lb-api-key", key.encode())],
    )
    assert ws_status == 400
    assert ws_body["error"]["code"] == "client_upgrade_required"


async def test_non_codex_sdk_exempt_and_install_catalog_endpoints_never_blocked(async_client) -> None:
    upstream_calls = 0

    async def upstream(request: web.Request) -> web.Response:
        nonlocal upstream_calls
        upstream_calls += 1
        return web.json_response(
            {
                "id": "resp_sdk_ok",
                "object": "response",
                "model": "source-sdk-model",
                "status": "completed",
                "output": [],
                "usage": {"input_tokens": 5, "output_tokens": 2, "total_tokens": 7},
            }
        )

    async with stub_source_upstreams() as start:
        url = await start(upstream)
        source_id = await _create_model_source(
            async_client,
            name="sdk-source",
            model="source-sdk-model",
            base_url=url,
            supports_responses=True,
        )
        await _enable_api_key_auth(async_client)
        key = await _create_api_key(async_client, name="sdk-and-upgrade-key", assigned_source_ids=[source_id])
        assert (await async_client.put("/api/settings", json={"minClientInstallVersion": 2})).status_code == 200

        # Non-Codex SDK client without x-codex-lb-install-version remains exempt.
        sdk_resp = await async_client.post(
            "/v1/responses",
            headers={"Authorization": f"Bearer {key}", **SDK_HEADERS},
            json={"model": "source-sdk-model", "input": "hi", "stream": False},
        )
        assert sdk_resp.status_code == 200, sdk_resp.text
        assert upstream_calls == 1

        # Non-inference endpoints must NEVER be blocked even for native Codex UA without the version header.
        for endpoint in (
            "/api/key-dashboard/install-script?platform=linux",
            "/api/key-dashboard/install-script?platform=windows",
            "/api/key-dashboard/models",
            "/api/key-dashboard/profile",
            "/backend-api/codex/models",
            "/v1/models",
            "/api/codex/usage",
        ):
            resp = await async_client.get(
                endpoint,
                headers={"Authorization": f"Bearer {key}", "User-Agent": CODEX_UA},
            )
            assert resp.status_code == 200, f"{endpoint} failed: {resp.status_code} {resp.text}"


async def test_upgraded_v2_installer_passes_http_and_ws_and_never_leaks_header_upstream(
    async_client, app_instance, tmp_path: Path, monkeypatch
) -> None:
    source_seen_headers: list[dict[str, str]] = []
    subscription_seen_headers: list[dict[str, str]] = []

    async def source_upstream(request: web.Request) -> web.StreamResponse:
        source_seen_headers.append({k.lower(): v for k, v in request.headers.items()})
        if request.headers.get("Upgrade", "").lower() == "websocket":
            ws = web.WebSocketResponse()
            await ws.prepare(request)
            msg = await ws.receive()
            assert msg.type == WSMsgType.TEXT
            await complete_ws_turn(ws, response_id="resp_v2_source_ws")
            await ws.close()
            return ws
        return web.Response(
            status=200,
            content_type="text/event-stream",
            text=(
                'data: {"type":"response.completed","response":{"id":"resp_v2_source_http",'
                '"object":"response","model":"source-ws-model","status":"completed","output":[]}}\n\n'
            ),
        )

    async def fake_subscription_stream(
        payload, headers, access_token, account_id, base_url=None, raise_for_status=False, **kwargs
    ):
        del payload, access_token, account_id, base_url, raise_for_status, kwargs
        subscription_seen_headers.append({k.lower(): v for k, v in headers.items()})
        yield (
            'data: {"type":"response.completed","response":{"id":"resp_v2_sub_http",'
            '"object":"response","model":"gpt-5.4","status":"completed","output":[]}}\n\n'
        )

    monkeypatch.setattr(proxy_service_module, "core_stream_responses", fake_subscription_stream)

    # Import one subscription account AND create one native-WS model source.
    auth_json = _make_auth_json("acc_v2_upgrade", "v2-upgrade@example.com")
    imported = await async_client.post(
        "/api/accounts/import",
        files={"auth_json": ("auth.json", json.dumps(auth_json), "application/json")},
    )
    assert imported.status_code == 200

    async with stub_source_upstreams() as start:
        source_url = await start(source_upstream)
        await create_ws_source(async_client, source_url, enabled=True)
        await _enable_api_key_auth(async_client)
        key = await _create_api_key(async_client, name="upgraded-v2-key")
        assert (await async_client.put("/api/settings", json={"minClientInstallVersion": 2})).status_code == 200

        # Run the real exported v2 Bash installer to generate config.toml and read its http_headers.
        async def catalog_bridge(request: web.Request) -> web.Response:
            resp = await async_client.get(request.path, headers={"Authorization": f"Bearer {key}"})
            return web.Response(status=resp.status_code, body=resp.content, content_type="application/json")

        origin = (await start(catalog_bridge)).removesuffix("/v1")
        exported = await async_client.get(
            origin + "/api/key-dashboard/install-script?platform=linux",
            headers={"Authorization": f"Bearer {key}"},
        )
        assert exported.status_code == 200
        proc = await asyncio.create_subprocess_exec(
            "bash",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env={**os.environ, "CODEX_HOME": str(tmp_path)},
        )
        _, stderr = await asyncio.wait_for(proc.communicate(exported.content), timeout=15)
        assert proc.returncode == 0, stderr.decode()

        config = tomllib.loads((tmp_path / "config.toml").read_text())
        installed_headers = config["model_providers"]["codex-lb"]["http_headers"]
        assert installed_headers == {"x-codex-lb-install-version": "2"}

        client_headers = {
            "Authorization": f"Bearer {key}",
            "User-Agent": CODEX_UA,
            **installed_headers,
        }

        # 1. Source HTTP Responses passes and never leaks x-codex-lb-install-version.
        src_http = await async_client.post(
            "/backend-api/codex/responses",
            headers=client_headers,
            json={"model": "source-ws-model", "instructions": "", "input": [], "stream": True},
        )
        assert src_http.status_code == 200, src_http.text

        # 2. Source WebSocket Responses passes and never leaks x-codex-lb-install-version.
        ws_extra = [(b"user-agent", CODEX_UA.encode())] + [
            (k.encode(), v.encode()) for k, v in installed_headers.items()
        ]
        async with websocket_client(
            app_instance, "/backend-api/codex/responses", key, extra_headers=ws_extra
        ) as client:
            await client.send({"type": "response.create", "model": "source-ws-model", "input": []})
            while True:
                event = await client.receive()
                if event["type"] == "response.completed":
                    assert event["response"]["id"] == "resp_v2_source_ws"
                    break

        # 3. Subscription HTTP Responses passes and never leaks x-codex-lb-install-version.
        sub_http = await async_client.post(
            "/backend-api/codex/responses",
            headers=client_headers,
            json={"model": "gpt-5.4", "instructions": "", "input": [], "stream": True},
        )
        assert sub_http.status_code == 200, sub_http.text

    assert len(source_seen_headers) == 2
    assert all("x-codex-lb-install-version" not in seen for seen in source_seen_headers)
    assert len(subscription_seen_headers) == 1
    assert "x-codex-lb-install-version" not in subscription_seen_headers[0]


async def test_parse_client_install_version_edge_cases() -> None:
    from starlette.datastructures import Headers

    from app.modules.proxy.api import _parse_client_install_version

    assert _parse_client_install_version({}) == (False, None)
    assert _parse_client_install_version({"X-Codex-LB-Install-Version": " 2 "}) == (True, 2)
    assert _parse_client_install_version({"x-codex-lb-install-version": "٢"}) == (True, None)
    assert _parse_client_install_version({"x-codex-lb-install-version": "9" * 5000}) == (True, None)
    assert _parse_client_install_version({"x-codex-lb-install-version": str(2**31)}) == (True, None)
    assert _parse_client_install_version({"x-codex-lb-install-version": "2147483647"}) == (True, 2_147_483_647)
    assert _parse_client_install_version({"x-codex-lb-install-version": "0" * 32 + "2"}) == (True, 2)
    assert _parse_client_install_version({"x-codex-lb-install-version": "0" * 5000}) == (True, 0)
    assert _parse_client_install_version(
        Headers(raw=[(b"x-codex-lb-install-version", b"0002"), (b"x-codex-lb-install-version", b"2")])
    ) == (True, 2)
    assert _parse_client_install_version(
        Headers(raw=[(b"x-codex-lb-install-version", b"2"), (b"x-codex-lb-install-version", b"2")])
    ) == (True, 2)
    assert _parse_client_install_version(
        Headers(raw=[(b"x-codex-lb-install-version", b"2"), (b"x-codex-lb-install-version", b"1")])
    ) == (True, None)
