"""Integration tests for the OpenAI Images API compatibility surface.

These exercise ``POST /v1/images/generations`` and ``POST /v1/images/edits``
end-to-end with a fake upstream Responses stream. They mirror the patterns
from ``test_proxy_responses.py`` (account import + ``core_stream_responses``
monkeypatch) so we cover the full request -> account selection -> SSE
translation -> public response shape pipeline.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from collections.abc import AsyncIterator
from typing import Any, cast

import pytest
from httpx import ASGITransport, AsyncByteStream, AsyncClient
from sqlalchemy import select, update
from starlette.datastructures import UploadFile
from starlette.requests import Request
from starlette.responses import JSONResponse

import app.modules.proxy.api as proxy_api_module
import app.modules.proxy.service as proxy_module
from app.core.config.settings import Settings
from app.core.errors import OpenAIErrorEnvelope
from app.core.exceptions import ProxyModelNotAllowed, ProxyRateLimitError
from app.core.multipart import MultipartPolicy
from app.core.openai.images import SUPPORTED_IMAGE_MODELS
from app.core.openai.model_registry import get_model_registry
from app.db.models import Account, AccountStatus, ApiKeyUsageReservation, DashboardSettings, RequestLog
from app.db.session import SessionLocal
from app.modules.api_keys.repository import ApiKeysRepository
from app.modules.proxy.account_cache import get_account_selection_cache

pytestmark = pytest.mark.integration

# Models on the GPT Image 2.5 profile: the named 2.5/2.6 IDs plus a future
# name admitted only by pattern.
IMAGE_25_MODELS = [
    "gpt-image-2.5-sunburst",
    "gpt-image-2.5-flare",
    "gpt-image-2.6-sunburst",
    "gpt-image-2.6-flare",
    "gpt-image-3",
]


class _NeverReadStream(AsyncByteStream):
    def __init__(self) -> None:
        self.iterated = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        self.iterated = True
        raise AssertionError("request body must not be consumed")
        yield b""  # pragma: no cover


def _encode_jwt(payload: dict) -> str:
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    body = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    return f"header.{body}.sig"


def _make_auth_json(account_id: str, email: str, plan: str = "plus") -> dict:
    payload = {
        "email": email,
        "chatgpt_account_id": account_id,
        "https://api.openai.com/auth": {"chatgpt_plan_type": plan},
    }
    return {
        "tokens": {
            "idToken": _encode_jwt(payload),
            "accessToken": "access-token",
            "refreshToken": "refresh-token",
            "accountId": account_id,
        },
    }


async def _import_account(async_client, account_id: str, email: str, plan: str = "plus") -> None:
    auth_json = _make_auth_json(account_id, email, plan)
    files = {"auth_json": ("auth.json", json.dumps(auth_json), "application/json")}
    response = await async_client.post("/api/accounts/import", files=files)
    assert response.status_code == 200


async def _enable_api_key_auth(async_client) -> None:
    response = await async_client.put(
        "/api/settings",
        json={
            "stickyThreadsEnabled": False,
            "preferEarlierResetAccounts": False,
            "totpRequiredOnLogin": False,
            "apiKeyAuthEnabled": True,
        },
    )
    assert response.status_code == 200


def _sse(payload: dict[str, object]) -> str:
    return f"data: {json.dumps(payload)}\n\n"


@pytest.fixture(autouse=True)
def _disable_http_bridge(monkeypatch: pytest.MonkeyPatch) -> None:
    app_settings = Settings(
        http_responses_session_bridge_enabled=False,
        proxy_request_budget_seconds=75.0,
        compact_request_budget_seconds=75.0,
        transcription_request_budget_seconds=120.0,
        upstream_compact_timeout_seconds=None,
        stream_idle_timeout_seconds=300.0,
        proxy_token_refresh_limit=32,
        proxy_upstream_websocket_connect_limit=64,
        proxy_response_create_limit=64,
        proxy_compact_response_create_limit=16,
    )
    dashboard_settings = DashboardSettings(
        id=1,
        sticky_threads_enabled=False,
        upstream_stream_transport="auto",
        prefer_earlier_reset_accounts=False,
        routing_strategy="usage_weighted",
        openai_cache_affinity_max_age_seconds=300,
        import_without_overwrite=False,
        totp_required_on_login=False,
        api_key_auth_enabled=False,
        http_responses_session_bridge_prompt_cache_idle_ttl_seconds=3600,
        http_responses_session_bridge_gateway_safe_mode=False,
        sticky_reallocation_budget_threshold_pct=95.0,
    )

    class _SettingsCache:
        async def get(self) -> DashboardSettings:
            return dashboard_settings

    monkeypatch.setattr(proxy_module, "get_settings_cache", lambda: _SettingsCache())
    monkeypatch.setattr(proxy_module, "get_settings", lambda: app_settings)


# ---------------------------------------------------------------------------
# /v1/images/generations
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "model",
    ["dall-e-3", "gpt-image-2.5_unknown", "gpt-image-2.6-", "gpt-image-" + "a" * 55, "gpt-image-2\n"],
)
async def test_images_generations_unsupported_model_returns_400(async_client, caplog, model, monkeypatch):
    async def unexpected_upstream(*args, **kwargs):
        raise AssertionError("An unsupported model must not open an upstream request")
        yield ""  # pragma: no cover

    monkeypatch.setattr(proxy_module, "core_stream_responses", unexpected_upstream)
    with caplog.at_level(logging.INFO, logger="app.modules.proxy.api"):
        response = await async_client.post(
            "/v1/images/generations",
            json={"model": model, "prompt": "a red circle"},
        )
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["type"] == "invalid_request_error"
    assert body["error"]["param"] == "model"
    assert (
        "images_route_complete route=generations model=invalid stream=false status=400 outcome=invalid_request"
        in caplog.text
    )


@pytest.mark.asyncio
async def test_images_generations_model_policy_rejection_records_route_observability(
    async_client,
    monkeypatch,
    caplog,
):
    def reject_model_access(*args, **kwargs):
        del args, kwargs
        raise ProxyModelNotAllowed("This API key does not have access to model 'gpt-image-2'")

    monkeypatch.setattr(proxy_api_module, "validate_image_model_access", reject_model_access)

    with caplog.at_level(logging.WARNING, logger="app.modules.proxy.api"):
        response = await async_client.post(
            "/v1/images/generations",
            json={"model": "gpt-image-2", "prompt": "a red circle"},
        )
    assert response.status_code == 403
    body = response.json()
    assert body["error"]["type"] == "permission_error"
    assert (
        "images_route_complete route=generations model=gpt-image-2 stream=false status=403 outcome=model_not_allowed"
        in caplog.text
    )


@pytest.mark.asyncio
async def test_images_generations_quota_rejection_records_route_observability(async_client, monkeypatch, caplog):
    async def reject_request_limits(*args, **kwargs):
        del args, kwargs
        raise ProxyRateLimitError("API key quota exceeded")

    monkeypatch.setattr(proxy_api_module, "_enforce_request_limits", reject_request_limits)

    with caplog.at_level(logging.INFO, logger="app.modules.proxy.api"):
        response = await async_client.post(
            "/v1/images/generations",
            json={"model": "gpt-image-2", "prompt": "a red circle"},
        )

    assert response.status_code == 429
    assert (
        "images_route_complete route=generations model=gpt-image-2 stream=false status=429 outcome=rate_limited"
        in caplog.text
    )


@pytest.mark.asyncio
async def test_images_generations_auth_rejection_records_route_observability(async_client, caplog):
    await _enable_api_key_auth(async_client)

    with caplog.at_level(logging.WARNING, logger="app.modules.proxy.api"):
        response = await async_client.post(
            "/v1/images/generations",
            json={"model": "gpt-image-2", "prompt": "a red circle"},
        )

    assert response.status_code == 401
    message = "images_route_complete route=generations model=gpt-image-2 stream=false status=401 outcome=auth_error"
    assert message in caplog.text
    assert caplog.text.count(message) == 1


@pytest.mark.asyncio
async def test_backend_codex_images_generations_alias_uses_same_validation(async_client):
    response = await async_client.post(
        "/backend-api/codex/images/generations",
        json={"model": "dall-e-3", "prompt": "a red circle"},
    )
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["type"] == "invalid_request_error"
    assert body["error"]["param"] == "model"


@pytest.mark.asyncio
async def test_backend_codex_images_generations_alias_auth_rejection_records_route_observability(async_client, caplog):
    await _enable_api_key_auth(async_client)

    with caplog.at_level(logging.WARNING, logger="app.modules.proxy.api"):
        response = await async_client.post(
            "/backend-api/codex/images/generations",
            json={"model": "gpt-image-2", "prompt": "a red circle"},
        )

    assert response.status_code == 401
    message = "images_route_complete route=generations model=gpt-image-2 stream=false status=401 outcome=auth_error"
    assert message in caplog.text
    assert caplog.text.count(message) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["gpt-image-2", *IMAGE_25_MODELS])
async def test_images_generations_trailing_slash_parity_between_v1_and_codex_alias(async_client, model):
    # Codex joins `base_url` + "images/generations" without a trailing slash,
    # so only the exact paths are handled. The trailing-slash variants fall
    # through to the SPA catch-all route and must fail identically (405 with
    # the OpenAI error envelope) on the canonical and alias surfaces.
    payload = {"model": model, "prompt": "a red circle"}
    v1_response = await async_client.post("/v1/images/generations/", json=payload)
    alias_response = await async_client.post("/backend-api/codex/images/generations/", json=payload)
    assert v1_response.status_code == 405
    assert alias_response.status_code == 405
    assert v1_response.json()["error"]["type"] == "invalid_request_error"
    assert alias_response.json() == v1_response.json()


@pytest.mark.asyncio
async def test_images_generations_rejects_transparent_background(async_client):
    response = await async_client.post(
        "/v1/images/generations",
        json={
            "model": "gpt-image-2",
            "prompt": "a red circle",
            "background": "transparent",
        },
    )
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["param"] == "background"


@pytest.mark.asyncio
async def test_images_generations_rejects_invalid_size_for_gpt_image_2(async_client):
    # 1023x1024 is rejected because 1023 is not a multiple of 16.
    response = await async_client.post(
        "/v1/images/generations",
        json={
            "model": "gpt-image-2",
            "prompt": "a red circle",
            "size": "1023x1024",
        },
    )
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["param"] == "size"


@pytest.mark.asyncio
async def test_images_generations_legacy_size_rejected(async_client):
    response = await async_client.post(
        "/v1/images/generations",
        json={"model": "gpt-image-1", "prompt": "edit", "size": "2048x2048"},
    )
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["param"] == "size"


@pytest.mark.asyncio
async def test_images_generations_no_accounts_returns_5xx(async_client):
    response = await async_client.post(
        "/v1/images/generations",
        json={"model": "gpt-image-2", "prompt": "a red circle"},
    )
    assert response.status_code in (502, 503)
    body = response.json()
    assert body["error"]["type"] in {"server_error", "invalid_request_error"}


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["gpt-image-2", "gpt-image-2.5-sunburst", "gpt-image-2.5-flare"])
async def test_images_generations_returns_envelope_on_success(async_client, monkeypatch, caplog, model):
    await _import_account(async_client, "acc_images_basic", "img-basic@example.com")

    captured: dict[str, object] = {}

    async def fake_stream(payload, headers, access_token, account_id, base_url=None, raise_for_status=False, **kwargs):
        del headers, access_token, base_url, raise_for_status, kwargs
        captured["model"] = payload.model
        captured["tools"] = list(payload.tools)
        captured["instructions"] = payload.instructions
        captured["input"] = payload.input
        captured["account_id"] = account_id
        if payload.model == "gpt-5.5":
            yield _sse(
                {
                    "type": "response.failed",
                    "response": {
                        "status": "failed",
                        "error": {
                            "type": "invalid_request_error",
                            "code": "model_not_found",
                            "message": "The model gpt-5.5 does not exist or you do not have access to it.",
                        },
                    },
                }
            )
            return
        yield _sse(
            {
                "type": "response.output_item.done",
                "output_index": 0,
                "item": {
                    "type": "image_generation_call",
                    "id": "ig_basic",
                    "status": "completed",
                    "result": "b64-image-bytes",
                    "revised_prompt": "a clean red circle",
                    "size": "1024x1024",
                    "quality": "low",
                    "background": "auto",
                    "output_format": "png",
                },
            }
        )
        yield _sse(
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_images_basic",
                    "object": "response",
                    "status": "completed",
                    "tool_usage": {"image_gen": {"input_tokens": 7, "output_tokens": 13}},
                },
            }
        )

    async def fake_ensure_fresh(self, account, **kwargs):
        del self, kwargs
        return account

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh_with_budget", fake_ensure_fresh)

    with caplog.at_level(logging.INFO, logger="app.modules.proxy.api"):
        response = await async_client.post(
            "/v1/images/generations",
            json={
                "model": model,
                "prompt": "tiny red circle on white",
                "n": 1,
                "size": "1024x1024",
                "quality": "low",
            },
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert "created" in body
    assert body["data"] == [{"b64_json": "b64-image-bytes", "revised_prompt": "a clean red circle"}]
    assert body["usage"] == {"input_tokens": 7, "output_tokens": 13, "total_tokens": 20}

    # The host model is hidden from clients but appears in the upstream call.
    assert captured["model"] == "gpt-6-luna"
    tools = cast(list[Any], captured["tools"])
    image_tool = cast(dict[str, Any], tools[0])
    assert image_tool["type"] == "image_generation"
    assert image_tool["model"] == model
    assert image_tool["size"] == "1024x1024"
    assert image_tool["quality"] == "low"
    assert (
        f"images_route_complete route=generations model={model} stream=false status=200 outcome=success" in caplog.text
    )


async def _fake_ensure_fresh(self, account, **kwargs):
    del self, kwargs
    return account


def _image_done_event() -> str:
    return _sse(
        {
            "type": "response.output_item.done",
            "output_index": 0,
            "item": {"type": "image_generation_call", "id": "ig", "status": "completed", "result": "B64"},
        }
    )


def _image_completed_event(response_id: str) -> str:
    """Terminal event whose host usage differs from its image usage."""
    return _sse(
        {
            "type": "response.completed",
            "response": {
                "id": response_id,
                "object": "response",
                "status": "completed",
                "usage": {
                    "input_tokens": 1000,
                    "input_tokens_details": {"cached_tokens": 100},
                    "output_tokens": 200,
                    "output_tokens_details": {"reasoning_tokens": 50},
                    "total_tokens": 1200,
                },
                "tool_usage": {
                    "image_gen": {
                        "input_tokens": 7,
                        "input_tokens_details": {"cached_tokens": 2},
                        "output_tokens": 13,
                    }
                },
            },
        }
    )


async def _post_image_request(async_client, route: str, *, stream: bool = False, headers=None):
    fields = {"model": "gpt-image-2", "prompt": "x", "size": "1024x1024", "quality": "low"}
    if route == "generations":
        return await async_client.post("/v1/images/generations", headers=headers, json={**fields, "stream": stream})
    return await async_client.post(
        "/v1/images/edits",
        headers=headers,
        data={**fields, "stream": str(stream).lower()},
        files={"image": ("source.png", b"png-bytes", "image/png")},
    )


def _capture_image_accounts(monkeypatch) -> list[str]:
    used: list[str] = []

    async def fake_stream(payload, headers, access_token, account_id, base_url=None, raise_for_status=False, **kwargs):
        del payload, headers, access_token, base_url, raise_for_status, kwargs
        used.append(account_id)
        yield _image_done_event()
        yield _image_completed_event("resp_images_plan")

    async def skip_log_rewrite(self, *args, **kwargs):
        # A request rejected before upstream has no log row, and the rewrite polls 30 s for one at teardown.
        del self, args, kwargs

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh_with_budget", _fake_ensure_fresh)
    monkeypatch.setattr(proxy_module.ProxyService, "rewrite_request_log_model", skip_log_rewrite)
    return used


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["generations", "edits"])
async def test_images_skip_free_accounts(async_client, monkeypatch, route):
    for index in range(5):
        await _import_account(async_client, f"acc_img_free_{index}", f"a-free-{index}@example.com", "free")
    await _import_account(async_client, "acc_img_paid", "z-paid@example.com")
    used = _capture_image_accounts(monkeypatch)

    response = await _post_image_request(async_client, route)

    assert response.status_code == 200, response.text
    assert used == ["acc_img_paid"]


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("paid_status", [None, AccountStatus.PAUSED, AccountStatus.REAUTH_REQUIRED])
async def test_images_without_usable_paid_account_fail_before_upstream(async_client, monkeypatch, paid_status, stream):
    await _import_account(async_client, "acc_img_free", "only-free@example.com", "free")
    if paid_status is not None:
        await _import_account(async_client, "acc_img_paid", "paid@example.com")
        async with SessionLocal() as session:
            await session.execute(update(Account).where(Account.email == "paid@example.com").values(status=paid_status))
            await session.commit()
    used = _capture_image_accounts(monkeypatch)

    response = await _post_image_request(async_client, "generations", stream=stream)

    assert used == []
    if stream:
        assert response.status_code == 200, response.text
        error = json.loads(response.text.split("data: ", 1)[1].split("\n", 1)[0])["error"]
    else:
        assert response.status_code == 503, response.text
        error = response.json()["error"]
    assert error["code"] == "no_plan_support_for_model"
    assert "paid ChatGPT account" in error["message"]


@pytest.mark.asyncio
async def test_images_paid_restriction_stays_inside_api_key_account_scope(async_client, monkeypatch):
    await _import_account(async_client, "acc_img_free", "scoped-free@example.com", "free")
    await _import_account(async_client, "acc_img_paid", "outside-paid@example.com")
    accounts = (await async_client.get("/api/accounts")).json()["accounts"]
    free_id = next(account["accountId"] for account in accounts if account["email"] == "scoped-free@example.com")
    created = await async_client.post("/api/api-keys/", json={"name": "img-scope", "assignedAccountIds": [free_id]})
    assert created.status_code == 200, created.text
    await _enable_api_key_auth(async_client)
    used = _capture_image_accounts(monkeypatch)

    response = await _post_image_request(
        async_client, "generations", headers={"Authorization": f"Bearer {created.json()['key']}"}
    )

    assert used == []
    assert response.status_code == 503, response.text


@pytest.mark.asyncio
async def test_images_single_account_pinned_to_free_reports_paid_requirement(async_client, monkeypatch):
    await _import_account(async_client, "acc_img_free", "pinned-free@example.com", "free")
    await _import_account(async_client, "acc_img_paid", "unpinned-paid@example.com")
    async with SessionLocal() as session:
        free_id = (await session.execute(select(Account.id).where(Account.plan_type == "free"))).scalar_one()
    settings = await proxy_module.get_settings_cache().get()
    settings.routing_strategy, settings.single_account_id = "single_account", free_id
    used = _capture_image_accounts(monkeypatch)

    response = await _post_image_request(async_client, "generations")

    assert used == []
    assert response.status_code == 503, response.text
    assert response.json()["error"]["code"] == "no_plan_support_for_model"


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["generations", "edits"])
async def test_images_ignore_host_model_plan_policy(async_client, monkeypatch, route):
    await _import_account(async_client, "acc_img_free", "policy-free@example.com", "free")
    await _import_account(async_client, "acc_img_paid", "policy-paid@example.com")
    monkeypatch.setattr(get_account_selection_cache(), "_ttl_seconds", 60)
    host_model = "gpt-6-luna"
    saved = await async_client.put("/api/settings", json={"modelPlanRoutingPolicies": {host_model: ["free"]}})
    assert saved.status_code == 200, saved.text
    used = _capture_image_accounts(monkeypatch)
    chat = {"model": host_model, "instructions": "", "input": [{"role": "user", "content": "hi"}], "stream": True}

    for _ in range(2):
        assert (await async_client.post("/backend-api/codex/responses", json=chat)).status_code == 200
        response = await _post_image_request(async_client, route)
        assert response.status_code == 200, response.text

    assert used == ["acc_img_free", "acc_img_paid"] * 2


@pytest.mark.asyncio
async def test_images_do_not_reuse_policy_restricted_selection_cache(async_client, monkeypatch):
    # The key's scope equals the paid scope, so only the policy tells the two cache entries apart.
    await _import_account(async_client, "acc_img_paid", "cache-paid@example.com")
    paid_id = (await async_client.get("/api/accounts")).json()["accounts"][0]["accountId"]
    created = await async_client.post("/api/api-keys/", json={"name": "img-cache", "assignedAccountIds": [paid_id]})
    assert created.status_code == 200, created.text
    await _enable_api_key_auth(async_client)
    saved = await async_client.put("/api/settings", json={"modelPlanRoutingPolicies": {"gpt-6-luna": ["free"]}})
    assert saved.status_code == 200, saved.text
    monkeypatch.setattr(get_account_selection_cache(), "_ttl_seconds", 60)
    used = _capture_image_accounts(monkeypatch)
    headers = {"Authorization": f"Bearer {created.json()['key']}"}
    chat = {"model": "gpt-6-luna", "instructions": "", "input": [{"role": "user", "content": "hi"}]}

    for images_sent in (1, 2):
        await async_client.post("/backend-api/codex/responses", json=chat, headers=headers)
        assert len(used) == images_sent - 1
        response = await _post_image_request(async_client, "generations", headers=headers)
        assert response.status_code == 200, response.text
        assert used == ["acc_img_paid"] * images_sent


@pytest.mark.asyncio
async def test_responses_turn_offering_image_tool_still_uses_free_account(async_client, monkeypatch):
    await _import_account(async_client, "acc_img_free", "chat-free@example.com", "free")
    luna = get_model_registry().get_models_with_fallback()["gpt-5.6-luna"]
    await get_model_registry().update({"free": [luna]})
    used = _capture_image_accounts(monkeypatch)

    response = await async_client.post(
        "/backend-api/codex/responses",
        json={
            "model": "gpt-5.6-luna",
            "instructions": "",
            "input": [{"role": "user", "content": "hi"}],
            "tools": [{"type": "image_generation"}],
            "tool_choice": "auto",
            "stream": True,
        },
    )

    assert response.status_code == 200, response.text
    assert used == ["acc_img_free"]


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["generations", "edits"])
@pytest.mark.parametrize("stream", [False, True])
async def test_images_request_log_records_image_tokens_and_cost(async_client, monkeypatch, route, stream):
    await _import_account(async_client, "acc_images_log", "img-log@example.com")

    async def fake_stream(payload, headers, access_token, account_id, base_url=None, raise_for_status=False, **kwargs):
        del payload, headers, access_token, account_id, base_url, raise_for_status, kwargs
        yield _image_done_event()
        yield _image_completed_event("resp_images_log")

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh_with_budget", _fake_ensure_fresh)

    response = await _post_image_request(async_client, route, stream=stream)
    assert response.status_code == 200, response.text
    assert await async_client._transport.app.state.proxy_service.drain_persistence_tasks(timeout_seconds=5)

    async with SessionLocal() as session:
        row = (await session.execute(select(RequestLog).where(RequestLog.request_id == "resp_images_log"))).scalar_one()
    assert row.model == "gpt-image-2"
    assert (row.input_tokens, row.output_tokens, row.cached_input_tokens) == (7, 13, 2)
    assert row.reasoning_tokens is None
    # 5 uncached input at $5/M, 2 cached at $2/M, 13 output at $30/M.
    assert row.cost_usd == pytest.approx(0.000419)


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["generations", "edits"])
@pytest.mark.parametrize(
    ("captured", "failure", "expected_status", "expected_tokens"),
    [
        (False, asyncio.CancelledError("cancelled"), "released", 0),
        (False, RuntimeError("boom"), "released", 0),
        (True, asyncio.CancelledError("cancelled"), "finalized", 20),
        (True, RuntimeError("boom"), "finalized", 20),
        (True, proxy_module.ProxyResponseError(502, {"error": {"message": "late"}}), "finalized", 20),
    ],
    ids=["cancel-before", "error-before", "cancel-after", "error-after", "proxy-error-after"],
)
async def test_non_streaming_failure_settles_captured_usage(
    async_client, monkeypatch, route, captured, failure, expected_status, expected_tokens
):
    """Quota is charged once the image exists and returned otherwise."""
    await _enable_api_key_auth(async_client)
    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "images-failure",
            "limits": [{"limitType": "total_tokens", "limitWindow": "weekly", "maxValue": 1_000_000}],
        },
    )
    assert created.status_code == 200, created.text
    key = created.json()

    async def failing_stream(self, *args, **kwargs):
        del self, args, kwargs
        yield _image_done_event()
        if captured:
            # No response id: this stub writes no log row, and settlement must not need one.
            yield _image_completed_event("")
        raise failure

    monkeypatch.setattr(proxy_module.ProxyService, "stream_responses", failing_stream)

    request = _post_image_request(async_client, route, headers={"Authorization": f"Bearer {key['key']}"})
    if isinstance(failure, proxy_module.ProxyResponseError):
        assert (await request).status_code == 502
    else:
        with pytest.raises(type(failure)) as exc_info:
            await request
        assert exc_info.value is failure
    # The client's drain hook only runs on responses, so flush explicitly.
    assert await async_client._transport.app.state.proxy_service.drain_persistence_tasks(timeout_seconds=5)

    async with SessionLocal() as session:
        statuses = (
            await session.scalars(
                select(ApiKeyUsageReservation.status).where(ApiKeyUsageReservation.api_key_id == key["id"])
            )
        ).all()
        limits = await ApiKeysRepository(session).get_limits_by_key(key["id"])
    assert statuses == [expected_status]
    assert [limit.current_value for limit in limits] == [expected_tokens]


@pytest.mark.asyncio
async def test_prime_upstream_stream_unexpected_error_runs_cleanup():
    failure = RuntimeError("boom")
    cleanups: list[str] = []

    async def broken() -> AsyncIterator[str]:
        raise failure
        yield ""  # pragma: no cover - generator marker only

    async def on_error() -> None:
        cleanups.append("released")

    request = Request({"type": "http", "method": "POST", "path": "/v1/images/generations", "headers": []})
    with pytest.raises(RuntimeError) as exc_info:
        await proxy_api_module._prime_upstream_stream(request, broken(), {}, on_error=on_error)

    assert exc_info.value is failure
    assert cleanups == ["released"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("count", "expected_status"), [(16, 200), (17, 400)])
async def test_codex_images_edits_image_count(async_client, monkeypatch, count, expected_status):
    decoded: list[str] = []
    delegated: list[int] = []

    def spy_decode(url: str) -> tuple[bytes, str | None]:
        decoded.append(url)
        return b"png-bytes", "image/png"

    async def fake_edit(**kwargs) -> JSONResponse:
        delegated.append(len(kwargs["images"]))
        return JSONResponse({})

    monkeypatch.setattr(proxy_api_module.images_service_module, "decode_data_url", spy_decode)
    monkeypatch.setattr(proxy_api_module, "_proxy_images_edit_request", fake_edit)

    response = await async_client.post(
        "/backend-api/codex/images/edits",
        json={
            "model": "gpt-image-2",
            "prompt": "x",
            "images": [{"image_url": "data:image/png;base64,eA=="}] * count,
        },
    )

    assert response.status_code == expected_status, response.text
    if expected_status == 200:
        assert delegated == [16]
    else:
        assert response.json()["error"]["param"] == "images"
        assert decoded == [] and delegated == []


@pytest.mark.asyncio
async def test_images_generations_streaming_emits_canonical_events(async_client, monkeypatch):
    await _import_account(async_client, "acc_images_stream", "img-stream@example.com")

    async def fake_stream(payload, headers, access_token, account_id, base_url=None, raise_for_status=False, **kwargs):
        del payload, headers, access_token, account_id, base_url, raise_for_status, kwargs
        yield _sse({"type": "response.created", "response": {"id": "resp_x"}})
        yield _sse({"type": "response.in_progress"})
        yield _sse({"type": "response.image_generation_call.in_progress"})
        yield _sse(
            {
                "type": "response.image_generation_call.partial_image",
                "partial_image_b64": "PART_0",
                "partial_image_index": 0,
                "size": "1024x1024",
                "quality": "low",
                "background": "auto",
                "output_format": "png",
                "output_index": 1,
            }
        )
        yield _sse(
            {
                "type": "response.output_item.done",
                "output_index": 1,
                "item": {
                    "type": "image_generation_call",
                    "id": "ig_stream",
                    "status": "completed",
                    "result": "FINAL_B64",
                    "revised_prompt": "neat",
                    "size": "1024x1024",
                    "quality": "low",
                    "background": "auto",
                    "output_format": "png",
                },
            }
        )
        yield _sse(
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_x",
                    "tool_usage": {"image_gen": {"input_tokens": 1, "output_tokens": 2}},
                },
            }
        )

    async def fake_ensure_fresh(self, account, **kwargs):
        del self, kwargs
        return account

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh_with_budget", fake_ensure_fresh)

    async with async_client.stream(
        "POST",
        "/v1/images/generations",
        json={
            "model": "gpt-image-2",
            "prompt": "tiny red circle on white",
            "stream": True,
            "partial_images": 2,
            "size": "1024x1024",
            "quality": "low",
        },
    ) as resp:
        assert resp.status_code == 200
        body_lines = [line async for line in resp.aiter_lines()]

    payloads: list[dict[str, object]] = []
    last_done = False
    for line in body_lines:
        if not line:
            continue
        if line.strip() == "data: [DONE]":
            last_done = True
            continue
        if line.startswith("data: "):
            payloads.append(json.loads(line[len("data: ") :]))

    assert last_done is True
    types = [p["type"] for p in payloads]
    assert types == ["image_generation.partial_image", "image_generation.completed"]
    assert payloads[0]["b64_json"] == "PART_0"
    assert payloads[0]["partial_image_index"] == 0
    assert payloads[1]["b64_json"] == "FINAL_B64"
    assert payloads[1]["revised_prompt"] == "neat"


@pytest.mark.asyncio
async def test_images_generations_streaming_records_image_errors(async_client, monkeypatch, caplog):
    await _import_account(async_client, "acc_images_stream_error", "img-stream-error@example.com")

    async def fake_stream(payload, headers, access_token, account_id, base_url=None, raise_for_status=False, **kwargs):
        del payload, headers, access_token, account_id, base_url, raise_for_status, kwargs
        yield _sse({"type": "response.created", "response": {"id": "resp_stream_error"}})
        yield _sse(
            {
                "type": "response.failed",
                "response": {
                    "status": "failed",
                    "error": {
                        "code": "content_policy_violation",
                        "message": "blocked",
                        "type": "invalid_request_error",
                    },
                },
            }
        )

    async def fake_ensure_fresh(self, account, **kwargs):
        del self, kwargs
        return account

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh_with_budget", fake_ensure_fresh)

    with caplog.at_level(logging.INFO, logger="app.modules.proxy.api"):
        async with async_client.stream(
            "POST",
            "/v1/images/generations",
            json={
                "model": "gpt-image-2",
                "prompt": "blocked",
                "stream": True,
                "size": "1024x1024",
                "quality": "low",
            },
        ) as resp:
            assert resp.status_code == 200
            body = await resp.aread()

    assert b"content_policy_violation" in body
    assert (
        "images_route_complete route=generations model=gpt-image-2 stream=true status=200 outcome=image_error"
        in caplog.text
    )


@pytest.mark.asyncio
async def test_images_generations_streaming_records_post_prime_upstream_errors(async_client, monkeypatch, caplog):
    from app.core.clients.proxy import ProxyResponseError

    await _import_account(async_client, "acc_images_stream_late_error", "img-stream-late-error@example.com")

    async def fake_stream_responses(self, payload, headers, **kwargs):
        del self, payload, headers, kwargs
        yield _sse({"type": "response.created", "response": {"id": "resp_stream_late_error"}})
        raise ProxyResponseError(
            status_code=503,
            payload={"error": {"message": "late boom", "type": "server_error", "code": "upstream_error"}},
        )

    monkeypatch.setattr(proxy_module.ProxyService, "stream_responses", fake_stream_responses)

    with caplog.at_level(logging.INFO, logger="app.modules.proxy.api"):
        with pytest.raises(ProxyResponseError):
            async with async_client.stream(
                "POST",
                "/v1/images/generations",
                json={
                    "model": "gpt-image-2",
                    "prompt": "late failure",
                    "stream": True,
                    "size": "1024x1024",
                    "quality": "low",
                },
            ) as resp:
                assert resp.status_code == 200
                await resp.aread()

    assert (
        "images_route_complete route=generations model=gpt-image-2 stream=true status=200 outcome=upstream_error"
        in caplog.text
    )


@pytest.mark.asyncio
async def test_images_generations_failed_image_returns_5xx(async_client, monkeypatch, caplog):
    await _import_account(async_client, "acc_images_failed", "img-failed@example.com")

    async def fake_stream(payload, headers, access_token, account_id, base_url=None, raise_for_status=False, **kwargs):
        del payload, headers, access_token, account_id, base_url, raise_for_status, kwargs
        yield _sse(
            {
                "type": "response.output_item.done",
                "item": {
                    "type": "image_generation_call",
                    "status": "failed",
                    "error": {
                        "code": "content_policy_violation",
                        "message": "blocked",
                        "type": "invalid_request_error",
                    },
                },
            }
        )
        yield _sse({"type": "response.completed", "response": {}})

    async def fake_ensure_fresh(self, account, **kwargs):
        del self, kwargs
        return account

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh_with_budget", fake_ensure_fresh)

    with caplog.at_level(logging.WARNING, logger="app.modules.proxy.api"):
        response = await async_client.post(
            "/v1/images/generations",
            json={"model": "gpt-image-2", "prompt": "blocked"},
        )

    assert response.status_code in (400, 502)
    body = response.json()
    assert body["error"]["code"] in {"content_policy_violation", "image_generation_failed"}
    assert "images_route_complete route=generations model=gpt-image-2 stream=false" in caplog.text
    assert "outcome=image_error" in caplog.text


# ---------------------------------------------------------------------------
# /v1/images/edits
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "content_type",
    ["multipart/form-data; boundary=never-read", "application/json"],
    ids=["multipart", "wrong-json-content-type"],
)
async def test_v1_images_edits_auth_rejection_does_not_read_body_and_records_once(
    async_client,
    caplog,
    content_type: str,
) -> None:
    await _enable_api_key_auth(async_client)
    stream = _NeverReadStream()

    with caplog.at_level(logging.WARNING, logger="app.modules.proxy.api"):
        response = await async_client.post(
            "/v1/images/edits",
            content=stream,
            headers={"content-type": content_type},
        )

    assert response.status_code == 401
    assert stream.iterated is False
    message = "images_route_complete route=edits model=unknown stream=false status=401 outcome=auth_error"
    assert caplog.text.count(message) == 1


@pytest.mark.asyncio
async def test_v1_images_edits_compressed_rejection_does_not_read_body_and_records_once(
    async_client,
    caplog,
) -> None:
    stream = _NeverReadStream()

    with caplog.at_level(logging.WARNING, logger="app.modules.proxy.api"):
        response = await async_client.post(
            "/v1/images/edits",
            content=stream,
            headers={
                "content-type": "multipart/form-data; boundary=never-read",
                "content-encoding": "gzip",
            },
        )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_request_error"
    assert stream.iterated is False
    message = "images_route_complete route=edits model=unknown stream=false status=400 outcome=invalid_request"
    assert caplog.text.count(message) == 1


@pytest.mark.asyncio
async def test_v1_images_edits_missing_content_type_retains_openai_validation_and_records_once(
    async_client,
    caplog,
) -> None:
    with caplog.at_level(logging.WARNING, logger="app.modules.proxy.api"):
        response = await async_client.post("/v1/images/edits", content=b"not multipart")

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "invalid_request_error"
    assert error["type"] == "invalid_request_error"
    assert error["param"] == "prompt"
    message = "images_route_complete route=edits model=unknown stream=false status=400 outcome=invalid_request"
    assert caplog.text.count(message) == 1


@pytest.mark.asyncio
async def test_v1_images_edits_preserves_mixed_image_order_and_closes_spools_before_pipeline(
    async_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    closed_uploads: list[UploadFile] = []
    original_close = UploadFile.close
    captured: dict[str, object] = {}

    async def record_close(upload: UploadFile) -> None:
        await original_close(upload)
        closed_uploads.append(upload)

    async def fake_proxy_images_edit_request(**kwargs: object) -> JSONResponse:
        assert len(closed_uploads) == 3
        assert all(upload.file.closed for upload in closed_uploads)
        captured.update(kwargs)
        return JSONResponse({"ok": True})

    monkeypatch.setattr(UploadFile, "close", record_close)
    monkeypatch.setattr(proxy_api_module, "_proxy_images_edit_request", fake_proxy_images_edit_request)

    response = await async_client.post(
        "/v1/images/edits",
        files=[
            ("image[]", ("first.png", b"first", "image/png")),
            ("prompt", (None, "keep order")),
            ("image", ("second.webp", b"second", "image/webp")),
            ("mask", ("mask.png", b"mask", "image/png")),
        ],
    )

    assert response.status_code == 200
    assert captured["images"] == [(b"first", "image/png"), (b"second", "image/webp")]
    assert captured["mask"] == (b"mask", "image/png")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("files", "expected_param"),
    [
        (
            [("image", (f"{index}.png", b"x", "image/png")) for index in range(17)]
            + [("prompt", (None, "too many images"))],
            "image",
        ),
        (
            [
                ("image", ("image.png", b"x", "image/png")),
                ("mask", ("first-mask.png", b"x", "image/png")),
                ("mask", ("second-mask.png", b"x", "image/png")),
                ("prompt", (None, "too many masks")),
            ],
            "mask",
        ),
        (
            [
                ("image", ("image.png", b"x", "image/png")),
                ("attachment", ("unknown.bin", b"x", "application/octet-stream")),
                ("prompt", (None, "unknown file")),
            ],
            "attachment",
        ),
    ],
    ids=["combined-image-count", "mask-count", "unknown-file-field"],
)
async def test_v1_images_edits_rejects_invalid_file_shapes_before_pipeline(
    async_client,
    monkeypatch: pytest.MonkeyPatch,
    files: list[tuple[str, tuple[str | None, bytes | str, str] | tuple[None, str]]],
    expected_param: str,
) -> None:
    async def fail_proxy_images_edit_request(**_kwargs: object) -> JSONResponse:
        raise AssertionError("invalid file shape must not reach image pipeline")

    monkeypatch.setattr(proxy_api_module, "_proxy_images_edit_request", fail_proxy_images_edit_request)

    response = await async_client.post("/v1/images/edits", files=files)

    assert response.status_code == 400
    assert response.json()["error"]["param"] == expected_param


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("image", "mask", "expected_param"),
    [
        (b"12345", None, "image"),
        (b"1234", b"123", "mask"),
    ],
    ids=["per-file", "aggregate"],
)
async def test_v1_images_edits_binary_limits_return_one_413_without_pipeline_work(
    async_client,
    monkeypatch: pytest.MonkeyPatch,
    caplog,
    image: bytes,
    mask: bytes | None,
    expected_param: str,
) -> None:
    monkeypatch.setattr(
        proxy_api_module,
        "IMAGE_EDITS_MULTIPART_POLICY",
        MultipartPolicy(
            max_body_bytes=4096,
            max_file_bytes=4,
            max_aggregate_file_bytes=6,
            max_files=17,
            max_fields=32,
            max_text_part_bytes=32,
        ),
    )

    async def fail_proxy_images_edit_request(**_kwargs: object) -> JSONResponse:
        raise AssertionError("oversized upload must not reach image pipeline")

    monkeypatch.setattr(proxy_api_module, "_proxy_images_edit_request", fail_proxy_images_edit_request)
    files: list[tuple[str, tuple[str | None, bytes | str, str] | tuple[None, str]]] = [
        ("image", ("image.png", image, "image/png")),
        ("prompt", (None, "bounded")),
    ]
    if mask is not None:
        files.append(("mask", ("mask.png", mask, "image/png")))

    with caplog.at_level(logging.WARNING, logger="app.modules.proxy.api"):
        response = await async_client.post("/v1/images/edits", files=files)

    assert response.status_code == 413
    body = response.json()
    assert body["error"]["code"] == "payload_too_large"
    assert body["error"]["param"] == expected_param
    message = "images_route_complete route=edits model=unknown stream=false status=413 outcome=invalid_request"
    assert caplog.text.count(message) == 1


@pytest.mark.asyncio
async def test_v1_images_edits_allows_exact_small_binary_policy_boundary(
    async_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        proxy_api_module,
        "IMAGE_EDITS_MULTIPART_POLICY",
        MultipartPolicy(
            max_body_bytes=4096,
            max_file_bytes=4,
            max_aggregate_file_bytes=6,
            max_files=17,
            max_fields=32,
            max_text_part_bytes=32,
        ),
    )
    captured: dict[str, object] = {}

    async def fake_proxy_images_edit_request(**kwargs: object) -> JSONResponse:
        captured.update(kwargs)
        return JSONResponse({"ok": True})

    monkeypatch.setattr(proxy_api_module, "_proxy_images_edit_request", fake_proxy_images_edit_request)

    response = await async_client.post(
        "/v1/images/edits",
        files=[
            ("image", ("image.png", b"1234", "image/png")),
            ("mask", ("mask.png", b"12", "image/png")),
            ("prompt", (None, "bounded")),
        ],
    )

    assert response.status_code == 200
    assert captured["images"] == [(b"1234", "image/png")]
    assert captured["mask"] == (b"12", "image/png")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("policy", "prompt"),
    [
        (
            MultipartPolicy(
                max_body_bytes=64,
                max_file_bytes=16,
                max_aggregate_file_bytes=16,
                max_files=17,
                max_fields=32,
                max_text_part_bytes=32,
            ),
            "body",
        ),
        (
            MultipartPolicy(
                max_body_bytes=4096,
                max_file_bytes=16,
                max_aggregate_file_bytes=16,
                max_files=17,
                max_fields=32,
                max_text_part_bytes=4,
            ),
            "12345",
        ),
    ],
    ids=["body", "text-part"],
)
async def test_v1_images_edits_body_and_text_limits_reject_before_pipeline(
    async_client,
    monkeypatch: pytest.MonkeyPatch,
    policy: MultipartPolicy,
    prompt: str,
) -> None:
    monkeypatch.setattr(proxy_api_module, "IMAGE_EDITS_MULTIPART_POLICY", policy)

    async def fail_proxy_images_edit_request(**_kwargs: object) -> JSONResponse:
        raise AssertionError("oversized multipart input must not reach image pipeline")

    monkeypatch.setattr(proxy_api_module, "_proxy_images_edit_request", fail_proxy_images_edit_request)

    response = await async_client.post(
        "/v1/images/edits",
        files=[
            ("image", ("image.png", b"1234", "image/png")),
            ("prompt", (None, prompt)),
        ],
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("image", "mask", "expected_param"),
    [(b"", None, "image"), (b"image", b"", "mask")],
    ids=["empty-image", "empty-mask"],
)
async def test_v1_images_edits_rejects_empty_binary_parts_before_pipeline(
    async_client,
    monkeypatch: pytest.MonkeyPatch,
    image: bytes,
    mask: bytes | None,
    expected_param: str,
) -> None:
    async def fail_proxy_images_edit_request(**_kwargs: object) -> JSONResponse:
        raise AssertionError("empty multipart input must not reach image pipeline")

    monkeypatch.setattr(proxy_api_module, "_proxy_images_edit_request", fail_proxy_images_edit_request)
    files: list[tuple[str, tuple[str | None, bytes | str, str] | tuple[None, str]]] = [
        ("image", ("image.png", image, "image/png")),
        ("prompt", (None, "empty part")),
    ]
    if mask is not None:
        files.append(("mask", ("mask.png", mask, "image/png")))

    response = await async_client.post("/v1/images/edits", files=files)

    assert response.status_code == 400
    assert response.json()["error"]["param"] == expected_param


@pytest.mark.asyncio
async def test_v1_images_edits_malformed_multipart_records_one_invalid_request(
    async_client,
    caplog,
) -> None:
    with caplog.at_level(logging.WARNING, logger="app.modules.proxy.api"):
        response = await async_client.post(
            "/v1/images/edits",
            content=b"not multipart",
            headers={"content-type": "multipart/form-data; boundary=broken"},
        )

    assert response.status_code == 400
    message = "images_route_complete route=edits model=unknown stream=false status=400 outcome=invalid_request"
    assert caplog.text.count(message) == 1


@pytest.mark.asyncio
async def test_backend_codex_images_edits_requires_native_image_data_urls(async_client, caplog):
    with caplog.at_level(logging.WARNING, logger="app.modules.proxy.api"):
        response = await async_client.post(
            "/backend-api/codex/images/edits",
            json={"model": "gpt-image-2", "prompt": "make it green", "images": []},
        )
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["type"] == "invalid_request_error"
    assert body["error"]["param"] == "images"
    assert (
        "images_route_complete route=edits model=gpt-image-2 stream=false status=400 outcome=invalid_request"
        in caplog.text
    )


@pytest.mark.asyncio
async def test_backend_codex_images_edits_alias_auth_rejection_records_route_observability(async_client, caplog):
    await _enable_api_key_auth(async_client)

    with caplog.at_level(logging.WARNING, logger="app.modules.proxy.api"):
        response = await async_client.post(
            "/backend-api/codex/images/edits",
            json={
                "model": "gpt-image-2",
                "prompt": "make it green",
                "images": [{"image_url": "data:image/png;base64,aGVsbG8="}],
            },
        )

    assert response.status_code == 401
    message = "images_route_complete route=edits model=gpt-image-2 stream=false status=401 outcome=auth_error"
    assert message in caplog.text
    assert caplog.text.count(message) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["gpt-image-2", *IMAGE_25_MODELS])
async def test_images_edits_trailing_slash_parity_between_v1_and_codex_alias(async_client, model):
    # Codex joins `base_url` + "images/edits" without a trailing slash, so
    # only the exact paths are handled. The trailing-slash variants fall
    # through to the SPA catch-all route and must fail identically (405 with
    # the OpenAI error envelope) on the canonical and alias surfaces.
    payload = {"model": model, "prompt": "make it green", "images": []}
    v1_response = await async_client.post("/v1/images/edits/", json=payload)
    alias_response = await async_client.post("/backend-api/codex/images/edits/", json=payload)
    assert v1_response.status_code == 405
    assert alias_response.status_code == 405
    assert v1_response.json()["error"]["type"] == "invalid_request_error"
    assert alias_response.json() == v1_response.json()


@pytest.mark.asyncio
async def test_backend_codex_images_edits_invalid_utf8_returns_400(async_client, caplog):
    with caplog.at_level(logging.WARNING, logger="app.modules.proxy.api"):
        response = await async_client.post(
            "/backend-api/codex/images/edits",
            content=b"\xff",
            headers={"content-type": "application/json"},
        )

    assert response.status_code == 400
    body = response.json()
    assert body["error"]["type"] == "invalid_request_error"
    assert body["error"]["param"] == "prompt"
    assert (
        "images_route_complete route=edits model=unknown stream=false status=400 outcome=invalid_request" in caplog.text
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["gpt-image-1", "gpt-image-2.5-sunburst", "gpt-image-2.5-flare"])
async def test_images_edits_basic_round_trip(async_client, monkeypatch, model):
    await _import_account(async_client, "acc_images_edit", "img-edit@example.com")

    captured: dict[str, object] = {}

    async def fake_stream(payload, headers, access_token, account_id, base_url=None, raise_for_status=False, **kwargs):
        del headers, access_token, base_url, raise_for_status, kwargs
        captured["model"] = payload.model
        captured["input"] = payload.input
        captured["tools"] = list(payload.tools)
        captured["account_id"] = account_id
        yield _sse(
            {
                "type": "response.output_item.done",
                "item": {
                    "type": "image_generation_call",
                    "id": "ig_edit",
                    "status": "completed",
                    "result": "EDITED_B64",
                    "revised_prompt": "edited",
                    "size": "1024x1024",
                    "quality": "low",
                    "background": "auto",
                    "output_format": "png",
                },
            }
        )
        yield _sse({"type": "response.completed", "response": {}})

    async def fake_ensure_fresh(self, account, **kwargs):
        del self, kwargs
        return account

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh_with_budget", fake_ensure_fresh)

    image_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
    response = await async_client.post(
        "/v1/images/edits",
        data={
            "model": model,
            "prompt": "make it green",
            "size": "1024x1024",
            "quality": "low",
        },
        files={
            "image": ("source.png", image_bytes, "image/png"),
        },
    )

    assert captured["model"] == "gpt-6-luna"
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["data"] == [{"b64_json": "EDITED_B64", "revised_prompt": "edited"}]

    # Verify the upstream payload contained the image as an input_image data
    # URL alongside the prompt text.
    input_value = cast(list[Any], captured["input"])
    assert input_value
    first_message = cast(dict[str, Any], input_value[0])
    content = cast(list[Any], first_message["content"])
    text_part = cast(dict[str, Any], content[0])
    assert text_part["type"] == "input_text"
    assert text_part["text"] == "make it green"
    image_parts: list[dict[str, Any]] = [
        cast(dict[str, Any], p) for p in content if isinstance(p, dict) and p.get("type") == "input_image"
    ]
    assert len(image_parts) == 1
    image_url_value = cast(str, image_parts[0]["image_url"])
    assert image_url_value.startswith("data:image/png;base64,")

    tools = cast(list[dict[str, object]], captured["tools"])
    assert tools[0]["model"] == model
    assert tools[0]["action"] == "edit"


@pytest.mark.asyncio
async def test_backend_codex_images_edits_json_data_urls_round_trip(async_client, monkeypatch):
    await _import_account(async_client, "acc_images_edit_codex", "img-edit-codex@example.com")

    captured: dict[str, object] = {}

    async def fake_stream(payload, headers, access_token, account_id, base_url=None, raise_for_status=False, **kwargs):
        del headers, access_token, base_url, raise_for_status, kwargs
        captured["input"] = payload.input
        captured["tools"] = list(payload.tools)
        captured["account_id"] = account_id
        yield _sse(
            {
                "type": "response.output_item.done",
                "item": {
                    "type": "image_generation_call",
                    "id": "ig_edit_codex",
                    "status": "completed",
                    "result": "EDITED_B64",
                    "revised_prompt": "edited",
                    "size": "1024x1024",
                    "quality": "auto",
                    "background": "auto",
                    "output_format": "png",
                },
            }
        )
        yield _sse({"type": "response.completed", "response": {}})

    async def fake_ensure_fresh(self, account, **kwargs):
        del self, kwargs
        return account

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh_with_budget", fake_ensure_fresh)

    image_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
    image_url = f"data:image/png;base64,{base64.b64encode(image_bytes).decode('ascii')}"
    response = await async_client.post(
        "/backend-api/codex/images/edits",
        json={
            "model": "gpt-image-2",
            "prompt": "make it green",
            "images": [{"image_url": image_url}],
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["data"] == [{"b64_json": "EDITED_B64", "revised_prompt": "edited"}]
    input_items = cast(list[dict[str, Any]], captured["input"])
    content = cast(list[dict[str, Any]], input_items[0]["content"])
    assert content[1]["type"] == "input_image"

    # Verify the upstream payload contained the image as an input_image data
    # URL alongside the prompt text.
    input_value = cast(list[Any], captured["input"])
    assert input_value
    first_message = cast(dict[str, Any], input_value[0])
    content = cast(list[Any], first_message["content"])
    text_part = cast(dict[str, Any], content[0])
    assert text_part["type"] == "input_text"
    assert text_part["text"] == "make it green"
    image_parts: list[dict[str, Any]] = [
        cast(dict[str, Any], p) for p in content if isinstance(p, dict) and p.get("type") == "input_image"
    ]
    assert len(image_parts) == 1
    image_url_value = cast(str, image_parts[0]["image_url"])
    assert image_url_value.startswith("data:image/png;base64,")


@pytest.mark.asyncio
async def test_images_edits_passes_outer_started_at_after_file_reads(async_client, monkeypatch):
    captured: dict[str, Any] = {}

    async def fake_proxy_images_edit_request(**kwargs):
        captured.update(kwargs)
        return JSONResponse({"ok": True})

    monkeypatch.setattr(proxy_api_module.time, "perf_counter", lambda: 123.456)
    monkeypatch.setattr(proxy_api_module, "_proxy_images_edit_request", fake_proxy_images_edit_request)

    image_bytes = b"\x89PNG\r\n\x1a\n"
    response = await async_client.post(
        "/v1/images/edits",
        data={
            "model": "gpt-image-2",
            "prompt": "hi",
        },
        files={"image": ("source.png", image_bytes, "image/png")},
    )

    assert response.status_code == 200
    assert captured["started_at"] == 123.456
    assert captured["images"] == [(image_bytes, "image/png")]


@pytest.mark.asyncio
async def test_images_edits_input_fidelity_rejected_on_gpt_image_2(async_client):
    image_bytes = b"\x89PNG\r\n\x1a\n"
    response = await async_client.post(
        "/v1/images/edits",
        data={
            "model": "gpt-image-2",
            "prompt": "hi",
            "input_fidelity": "high",
        },
        files={"image": ("source.png", image_bytes, "image/png")},
    )
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["param"] == "input_fidelity"


@pytest.mark.asyncio
async def test_images_edits_unsupported_model(async_client, caplog):
    image_bytes = b"\x89PNG\r\n\x1a\n"
    with caplog.at_level(logging.WARNING, logger="app.modules.proxy.api"):
        response = await async_client.post(
            "/v1/images/edits",
            data={
                "model": "bad-model-for-observability-cardinality",
                "prompt": "hi",
            },
            files={"image": ("source.png", image_bytes, "image/png")},
        )
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["type"] == "invalid_request_error"
    assert (
        "images_route_complete route=edits model=invalid stream=false status=400 outcome=invalid_request" in caplog.text
    )


@pytest.mark.asyncio
async def test_images_edits_missing_image_records_route_observability(async_client, caplog):
    with caplog.at_level(logging.WARNING, logger="app.modules.proxy.api"):
        response = await async_client.post(
            "/v1/images/edits",
            files=[
                ("model", (None, "gpt-image-2")),
                ("prompt", (None, "hi")),
            ],
        )
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["param"] == "image"
    assert (
        "images_route_complete route=edits model=gpt-image-2 stream=false status=400 outcome=invalid_request"
        in caplog.text
    )


@pytest.mark.asyncio
async def test_images_edits_validation_error_records_supplied_model(async_client, caplog):
    image_bytes = b"\x89PNG\r\n\x1a\n"
    with caplog.at_level(logging.WARNING, logger="app.modules.proxy.api"):
        response = await async_client.post(
            "/v1/images/edits",
            data={"model": "gpt-image-2"},
            files={"image": ("source.png", image_bytes, "image/png")},
        )

    assert response.status_code == 400
    assert (
        "images_route_complete route=edits model=gpt-image-2 stream=false status=400 outcome=invalid_request"
        in caplog.text
    )


@pytest.mark.asyncio
async def test_images_edits_quota_rejection_records_route_observability(async_client, monkeypatch, caplog):
    async def reject_request_limits(*args, **kwargs):
        del args, kwargs
        raise ProxyRateLimitError("API key quota exceeded")

    monkeypatch.setattr(proxy_api_module, "_enforce_request_limits", reject_request_limits)

    image_bytes = b"\x89PNG\r\n\x1a\n"
    with caplog.at_level(logging.WARNING, logger="app.modules.proxy.api"):
        response = await async_client.post(
            "/v1/images/edits",
            data={
                "model": "gpt-image-2",
                "prompt": "hi",
            },
            files={"image": ("source.png", image_bytes, "image/png")},
        )

    assert response.status_code == 429
    assert (
        "images_route_complete route=edits model=gpt-image-2 stream=false status=429 outcome=rate_limited"
        in caplog.text
    )


# ---------------------------------------------------------------------------
# /v1/images/variations is explicitly not supported.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_images_variations_returns_404(async_client):
    response = await async_client.post(
        "/v1/images/variations",
        json={"model": "gpt-image-2", "prompt": "no"},
    )
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "not_found_error"


# ---------------------------------------------------------------------------
# Defaults, n>1 rejection, and stream priming.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_images_generations_falls_back_to_default_model_when_omitted(async_client, monkeypatch):
    """Omitting ``model`` should fall back to ``settings.images_default_model``."""
    await _import_account(async_client, "acc_images_default", "img-default@example.com")

    captured: dict[str, Any] = {}

    async def fake_stream(payload, headers, access_token, account_id, base_url=None, raise_for_status=False, **kwargs):
        del headers, access_token, account_id, base_url, raise_for_status, kwargs
        captured["tools"] = list(payload.tools)
        yield _sse(
            {
                "type": "response.output_item.done",
                "output_index": 0,
                "item": {
                    "type": "image_generation_call",
                    "id": "ig_default",
                    "status": "completed",
                    "result": "AAAA",
                },
            }
        )
        yield _sse({"type": "response.completed", "response": {"id": "resp_default"}})

    async def fake_ensure_fresh(self, account, **kwargs):
        del self, kwargs
        return account

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh_with_budget", fake_ensure_fresh)

    response = await async_client.post(
        "/v1/images/generations",
        json={"prompt": "no model given", "size": "1024x1024", "quality": "low"},
    )
    assert response.status_code == 200, response.text
    image_tool = cast(dict[str, Any], cast(list[Any], captured["tools"])[0])
    # Default falls back to images_default_model = "gpt-image-2".
    assert image_tool["model"] == "gpt-image-2"


@pytest.mark.asyncio
async def test_images_generations_rejects_n_greater_than_one(async_client):
    response = await async_client.post(
        "/v1/images/generations",
        json={"model": "gpt-image-2", "prompt": "x", "n": 2},
    )
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["param"] == "n"
    assert body["error"]["code"] == "invalid_request_error"


@pytest.mark.asyncio
async def test_images_generations_propagates_upstream_error_before_first_chunk(async_client, monkeypatch):
    """When the upstream stream raises before any chunk is emitted, we
    surface a structured OpenAI error envelope instead of a broken SSE
    body. This guards against the prime-before-StreamingResponse path in
    the route handler.
    """
    from app.core.clients.proxy import ProxyResponseError

    await _import_account(async_client, "acc_images_prime", "img-prime@example.com")

    async def fake_stream(payload, headers, access_token, account_id, base_url=None, raise_for_status=False, **kwargs):
        del payload, headers, access_token, account_id, base_url, raise_for_status, kwargs
        if False:  # pragma: no cover - generator marker only
            yield ""
        raise ProxyResponseError(
            status_code=503,
            payload={"error": {"message": "boom", "type": "server_error", "code": "upstream_error"}},
        )

    async def fake_ensure_fresh(self, account, **kwargs):
        del self, kwargs
        return account

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh_with_budget", fake_ensure_fresh)

    response = await async_client.post(
        "/v1/images/generations",
        json={"model": "gpt-image-2", "prompt": "x", "size": "1024x1024", "quality": "low"},
    )
    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "upstream_error"


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["generations", "edits"])
@pytest.mark.parametrize("model", ["gpt-image-2", *IMAGE_25_MODELS])
async def test_image_routes_cancel_before_first_upstream_frame_release_reservation(
    async_client,
    model,
    monkeypatch,
    route,
):
    await _enable_api_key_auth(async_client)
    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": f"images-{route}-cancel-before-first-frame",
            "limits": [
                {
                    "limitType": "total_tokens",
                    "limitWindow": "weekly",
                    "maxValue": 1_000_000,
                },
            ],
        },
    )
    assert created.status_code == 200, created.text
    key_payload = created.json()
    api_key = key_payload["key"]
    api_key_id = key_payload["id"]

    await _import_account(
        async_client,
        f"acc_images_{route}_cancel_prime",
        f"img-{route}-cancel-prime@example.com",
    )

    upstream_entered = asyncio.Event()
    upstream_closed = asyncio.Event()

    async def fake_stream(
        payload,
        headers,
        access_token,
        account_id,
        base_url=None,
        raise_for_status=False,
        **kwargs,
    ):
        del payload, headers, access_token, account_id, base_url, raise_for_status, kwargs
        upstream_entered.set()
        try:
            if False:  # pragma: no cover - generator marker only
                yield ""
            await asyncio.Event().wait()
        finally:
            upstream_closed.set()

    async def fake_ensure_fresh(self, account, **kwargs):
        del self, kwargs
        return account

    from app.modules.api_keys.service import ApiKeysService

    release_calls: list[str] = []
    release_started = asyncio.Event()
    release_allowed = asyncio.Event()
    release_completed = asyncio.Event()
    original_release = ApiKeysService.release_usage_reservation

    async def tracked_release(self, reservation_id):
        release_calls.append(reservation_id)
        release_started.set()
        await release_allowed.wait()
        await original_release(self, reservation_id)
        release_completed.set()

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh_with_budget", fake_ensure_fresh)
    monkeypatch.setattr(ApiKeysService, "release_usage_reservation", tracked_release)

    headers = {"Authorization": f"Bearer {api_key}"}
    if route == "generations":
        request = async_client.post(
            "/v1/images/generations",
            headers=headers,
            json={
                "model": model,
                "prompt": "cancel before first frame",
                "size": "1024x1024",
                "quality": "low",
            },
        )
    else:
        request = async_client.post(
            "/v1/images/edits",
            headers=headers,
            data={
                "model": model,
                "prompt": "cancel before first frame",
                "size": "1024x1024",
                "quality": "low",
            },
            files={
                "image": (
                    "source.png",
                    b"\x89PNG\r\n\x1a\n" + b"\x00" * 16,
                    "image/png",
                ),
            },
        )

    request_task = asyncio.create_task(request)
    await asyncio.wait_for(upstream_entered.wait(), timeout=1.0)
    request_task.cancel()

    await asyncio.wait_for(release_started.wait(), timeout=1.0)
    assert upstream_closed.is_set()
    assert not request_task.done()

    request_task.cancel()
    await asyncio.sleep(0)
    assert not request_task.done()

    release_allowed.set()
    with pytest.raises(asyncio.CancelledError):
        await request_task
    assert release_completed.is_set()

    async with SessionLocal() as session:
        reservations = (
            (
                await session.execute(
                    select(ApiKeyUsageReservation).where(ApiKeyUsageReservation.api_key_id == api_key_id)
                )
            )
            .scalars()
            .all()
        )
        assert len(reservations) == 1
        reservation = reservations[0]
        assert release_calls == [reservation.id]
        assert reservation.status == "released"

        limits = await ApiKeysRepository(session).get_limits_by_key(api_key_id)
        assert len(limits) == 1
        assert limits[0].current_value == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("failure", "expected_log"),
    [
        ("close", "Failed to close Images upstream stream after first-frame termination"),
        ("release", "Failed to run Images first-frame termination cleanup"),
    ],
)
async def test_prime_upstream_stream_cleanup_failure_preserves_original_cancellation(
    caplog,
    failure,
    expected_log,
):
    cancellation = asyncio.CancelledError("upstream cancelled")
    close_calls = 0
    release_calls = 0

    class _CancelledIterator:
        def __aiter__(self) -> _CancelledIterator:
            return self

        async def __anext__(self) -> str:
            raise cancellation

        async def aclose(self) -> None:
            nonlocal close_calls
            close_calls += 1
            if failure == "close":
                raise RuntimeError("simulated close failure")

    async def on_error() -> None:
        nonlocal release_calls
        release_calls += 1
        if failure == "release":
            raise RuntimeError("simulated release failure")

    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/v1/images/generations",
            "headers": [],
        }
    )
    iterator = _CancelledIterator()

    with caplog.at_level(logging.WARNING, logger="app.modules.proxy.api"):
        with pytest.raises(asyncio.CancelledError) as exc_info:
            await proxy_api_module._prime_upstream_stream(
                request,
                iterator,
                {},
                on_error=on_error,
            )

    assert exc_info.value is cancellation
    assert close_calls == 1
    assert release_calls == 1
    assert expected_log in caplog.text


@pytest.mark.asyncio
async def test_images_edits_falls_back_to_default_model_when_omitted(async_client, monkeypatch):
    """Omitting ``model`` on multipart edits should fall back to
    ``settings.images_default_model`` instead of being rejected by the
    FastAPI form parser with a 422.
    """
    await _import_account(async_client, "acc_images_edit_default", "img-edit-default@example.com")

    captured: dict[str, Any] = {}

    async def fake_stream(payload, headers, access_token, account_id, base_url=None, raise_for_status=False, **kwargs):
        del headers, access_token, account_id, base_url, raise_for_status, kwargs
        captured["tools"] = list(payload.tools)
        yield _sse(
            {
                "type": "response.output_item.done",
                "item": {
                    "type": "image_generation_call",
                    "id": "ig_edit_default",
                    "status": "completed",
                    "result": "DEFAULT_EDITED_B64",
                },
            }
        )
        yield _sse({"type": "response.completed", "response": {"id": "resp_edit_default"}})

    async def fake_ensure_fresh(self, account, **kwargs):
        del self, kwargs
        return account

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh_with_budget", fake_ensure_fresh)

    image_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
    response = await async_client.post(
        "/v1/images/edits",
        data={
            "prompt": "no model on edits",
            "size": "1024x1024",
            "quality": "low",
        },
        files={"image": ("source.png", image_bytes, "image/png")},
    )
    assert response.status_code == 200, response.text
    image_tool = cast(dict[str, Any], cast(list[Any], captured["tools"])[0])
    assert image_tool["model"] == "gpt-image-2"


@pytest.mark.asyncio
async def test_images_edits_invalid_n_returns_openai_error(async_client):
    """A bad ``n`` form value must come back as an OpenAI-shaped 400, not
    a FastAPI 422 with the framework's default error envelope.
    """
    image_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
    response = await async_client.post(
        "/v1/images/edits",
        data={
            "model": "gpt-image-2",
            "prompt": "x",
            "n": "abc",  # not a valid integer
        },
        files={"image": ("source.png", image_bytes, "image/png")},
    )
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["type"] == "invalid_request_error"


@pytest.mark.asyncio
async def test_images_edits_invalid_stream_returns_openai_error(async_client):
    image_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
    response = await async_client.post(
        "/v1/images/edits",
        data={
            "model": "gpt-image-2",
            "prompt": "x",
            "stream": "yesplz",  # not a valid bool
        },
        files={"image": ("source.png", image_bytes, "image/png")},
    )
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["type"] == "invalid_request_error"


@pytest.mark.asyncio
async def test_images_generations_maps_content_policy_to_400(async_client, monkeypatch):
    """An upstream content policy violation must surface as HTTP 400, not
    the previous hard-coded 502, so clients get the canonical OpenAI
    status for client-originated failures.
    """
    await _import_account(async_client, "acc_images_cp", "img-cp@example.com")

    async def fake_stream(payload, headers, access_token, account_id, base_url=None, raise_for_status=False, **kwargs):
        del payload, headers, access_token, account_id, base_url, raise_for_status, kwargs
        yield _sse(
            {
                "type": "response.output_item.done",
                "output_index": 0,
                "item": {
                    "type": "image_generation_call",
                    "id": "ig_cp",
                    "status": "failed",
                    "error": {
                        "code": "content_policy_violation",
                        "message": "policy violation",
                        "type": "invalid_request_error",
                    },
                },
            }
        )
        yield _sse({"type": "response.completed", "response": {"id": "resp_cp"}})

    async def fake_ensure_fresh(self, account, **kwargs):
        del self, kwargs
        return account

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh_with_budget", fake_ensure_fresh)

    response = await async_client.post(
        "/v1/images/generations",
        json={"model": "gpt-image-2", "prompt": "x", "size": "1024x1024", "quality": "low"},
    )
    assert response.status_code == 400, response.text
    body = response.json()
    assert body["error"]["code"] == "content_policy_violation"


@pytest.mark.asyncio
async def test_images_generations_rejects_input_fidelity(async_client):
    """``input_fidelity`` is an edit-only parameter; generations requests
    must reject it deterministically at the API boundary instead of
    silently dropping it via ``extra=ignore``.
    """
    response = await async_client.post(
        "/v1/images/generations",
        json={
            "model": "gpt-image-1.5",
            "prompt": "x",
            "size": "1024x1024",
            "input_fidelity": "high",
        },
    )
    assert response.status_code == 400, response.text
    body = response.json()
    assert body["error"]["param"] == "input_fidelity"
    assert body["error"]["type"] == "invalid_request_error"


@pytest.mark.asyncio
async def test_images_edits_accepts_image_brackets_form_key(async_client, monkeypatch):
    """OpenAI SDKs/HTTP clients commonly send multiple files under
    ``image[]`` instead of ``image``. Both keys must work for drop-in
    compatibility.
    """
    await _import_account(async_client, "acc_images_brackets", "img-brackets@example.com")

    captured: dict[str, Any] = {}

    async def fake_stream(payload, headers, access_token, account_id, base_url=None, raise_for_status=False, **kwargs):
        del headers, access_token, account_id, base_url, raise_for_status, kwargs
        captured["input"] = payload.input
        yield _sse(
            {
                "type": "response.output_item.done",
                "output_index": 0,
                "item": {
                    "type": "image_generation_call",
                    "id": "ig_brackets",
                    "status": "completed",
                    "result": "B64_BRACKETS",
                },
            }
        )
        yield _sse({"type": "response.completed", "response": {"id": "resp_brackets"}})

    async def fake_ensure_fresh(self, account, **kwargs):
        del self, kwargs
        return account

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh_with_budget", fake_ensure_fresh)

    image_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
    response = await async_client.post(
        "/v1/images/edits",
        data={
            "model": "gpt-image-2",
            "prompt": "image[] form key test",
        },
        files={
            "image[]": ("source.png", image_bytes, "image/png"),
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    # ``exclude_none=True`` drops missing revised_prompt from the public envelope.
    assert body["data"] == [{"b64_json": "B64_BRACKETS"}]
    # Confirm the file was actually picked up and forwarded to upstream.
    input_value = cast(list[Any], captured["input"])
    first_message = cast(dict[str, Any], input_value[0])
    content = cast(list[Any], first_message["content"])
    image_parts = [cast(dict[str, Any], p) for p in content if isinstance(p, dict) and p.get("type") == "input_image"]
    assert len(image_parts) == 1


@pytest.mark.asyncio
async def test_images_generations_finalize_failure_tracks_release_recovery(
    async_client,
    monkeypatch,
):
    """A successful image keeps tracked ownership after finalization fails."""
    await _enable_api_key_auth(async_client)
    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "images-finalize-release-recovery",
            "limits": [
                {
                    "limitType": "total_tokens",
                    "limitWindow": "weekly",
                    "maxValue": 1_000_000,
                },
            ],
        },
    )
    assert created.status_code == 200, created.text
    key_payload = created.json()
    api_key = key_payload["key"]
    api_key_id = key_payload["id"]

    await _import_account(async_client, "acc_images_finalize_fail", "img-fin-fail@example.com")

    async def fake_stream(payload, headers, access_token, account_id, base_url=None, raise_for_status=False, **kwargs):
        del payload, headers, access_token, account_id, base_url, raise_for_status, kwargs
        yield _sse(
            {
                "type": "response.output_item.done",
                "output_index": 0,
                "item": {
                    "type": "image_generation_call",
                    "id": "ig_finfail",
                    "status": "completed",
                    "result": "B64_FINFAIL",
                },
            }
        )
        yield _sse(
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_finfail",
                    "tool_usage": {"image_gen": {"input_tokens": 4, "output_tokens": 5}},
                },
            }
        )

    async def fake_ensure_fresh(self, account, **kwargs):
        del self, kwargs
        return account

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh_with_budget", fake_ensure_fresh)

    # Patch finalize to blow up so we can confirm the route still 200s.
    from app.modules.api_keys.service import ApiKeysService

    release_completed = asyncio.Event()
    original_release = ApiKeysService.release_usage_reservation

    async def fake_finalize(self, *args, **kwargs):
        del self, args, kwargs
        raise RuntimeError("simulated DB failure during finalize")

    async def tracked_release(self, reservation_id):
        await original_release(self, reservation_id)
        release_completed.set()

    monkeypatch.setattr(ApiKeysService, "finalize_usage_reservation", fake_finalize)
    monkeypatch.setattr(ApiKeysService, "release_usage_reservation", tracked_release)

    response = await async_client.post(
        "/v1/images/generations",
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "model": "gpt-image-2",
            "prompt": "x",
            "size": "1024x1024",
            "quality": "low",
        },
    )
    # Even though finalize raised, the client still sees a 200 with the image.
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["data"] == [{"b64_json": "B64_FINFAIL"}]
    await asyncio.wait_for(release_completed.wait(), timeout=1.0)

    async with SessionLocal() as session:
        reservations = (
            (
                await session.execute(
                    select(ApiKeyUsageReservation).where(ApiKeyUsageReservation.api_key_id == api_key_id)
                )
            )
            .scalars()
            .all()
        )
        assert [reservation.status for reservation in reservations] == ["released"]

        limits = await ApiKeysRepository(session).get_limits_by_key(api_key_id)
        assert len(limits) == 1
        assert limits[0].current_value == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("route", "stream"),
    [
        ("generations", False),
        ("generations", True),
        ("edits", False),
        ("edits", True),
    ],
)
@pytest.mark.parametrize("model", ["gpt-image-2", *IMAGE_25_MODELS])
async def test_image_routes_handoff_captured_usage_exactly_once(
    async_client,
    model,
    monkeypatch,
    route,
    stream,
):
    await _enable_api_key_auth(async_client)
    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": f"images-{route}-{'stream' if stream else 'json'}-handoff",
            "limits": [
                {
                    "limitType": "total_tokens",
                    "limitWindow": "weekly",
                    "maxValue": 1_000_000,
                },
            ],
        },
    )
    assert created.status_code == 200, created.text
    api_key = created.json()["key"]

    await _import_account(
        async_client,
        f"acc_images_{route}_{stream}",
        f"img-{route}-{stream}@example.com",
    )

    async def fake_stream(
        payload,
        headers,
        access_token,
        account_id,
        base_url=None,
        raise_for_status=False,
        **kwargs,
    ):
        del payload, headers, access_token, account_id, base_url, raise_for_status, kwargs
        yield _sse(
            {
                "type": "response.output_item.done",
                "output_index": 0,
                "item": {
                    "type": "image_generation_call",
                    "id": f"ig_{route}_{stream}",
                    "status": "completed",
                    "result": "B64_HANDOFF",
                },
            }
        )
        yield _sse(
            {
                "type": "response.completed",
                "response": {
                    "id": f"resp_{route}_{stream}",
                    "tool_usage": {
                        "image_gen": {
                            "input_tokens": 3,
                            "output_tokens": 4,
                        }
                    },
                },
            }
        )

    async def fake_ensure_fresh(self, account, **kwargs):
        del self, kwargs
        return account

    internal_reservations: list[object] = []
    original_stream_responses = proxy_module.ProxyService.stream_responses

    async def tracked_stream_responses(self, *args, **kwargs):
        internal_reservations.append(kwargs.get("api_key_reservation"))
        async for chunk in original_stream_responses(self, *args, **kwargs):
            yield chunk

    handoffs: list[dict[str, object]] = []
    original_settle_image = proxy_module.ProxyService.settle_image_api_key_usage

    async def tracked_settle_image(
        self,
        api_key_arg,
        reservation_arg,
        **kwargs,
    ):
        handoffs.append(
            {
                "api_key": api_key_arg,
                "reservation": reservation_arg,
                **kwargs,
            }
        )
        return await original_settle_image(
            self,
            api_key_arg,
            reservation_arg,
            **kwargs,
        )

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh_with_budget", fake_ensure_fresh)
    monkeypatch.setattr(proxy_module.ProxyService, "stream_responses", tracked_stream_responses)
    monkeypatch.setattr(
        proxy_module.ProxyService,
        "settle_image_api_key_usage",
        tracked_settle_image,
    )

    headers = {"Authorization": f"Bearer {api_key}"}
    if route == "generations":
        response = await async_client.post(
            "/v1/images/generations",
            headers=headers,
            json={
                "model": model,
                "prompt": "handoff",
                "stream": stream,
                "size": "1024x1024",
                "quality": "low",
            },
        )
    else:
        response = await async_client.post(
            "/v1/images/edits",
            headers=headers,
            data={
                "model": model,
                "prompt": "handoff",
                "stream": str(stream).lower(),
                "size": "1024x1024",
                "quality": "low",
            },
            files={
                "image": (
                    "source.png",
                    b"\x89PNG\r\n\x1a\n" + b"\x00" * 16,
                    "image/png",
                ),
            },
        )

    assert response.status_code == 200, response.text
    assert internal_reservations == [None]
    if stream:
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: {")]
        assert events
        assert all(not {"quality", "size", "background", "output_format"}.intersection(event) for event in events)
    assert len(handoffs) == 1
    handoff = handoffs[0]
    assert handoff["api_key"] is not None
    assert handoff["reservation"] is not None
    assert handoff["model"] == model
    assert handoff["input_tokens"] == 3
    assert handoff["output_tokens"] == 4
    assert handoff["cached_input_tokens"] is None


@pytest.fixture
def image25_upstream(monkeypatch):
    state: dict[str, Any] = {"payloads": [], "failure": None, "usage": True}

    async def fake_stream(payload, headers, access_token, account_id, **kwargs):
        from app.core.clients.proxy import ProxyResponseError

        state["payloads"].append(payload)
        error: OpenAIErrorEnvelope = {
            "error": {
                "code": "invalid_request_error",
                "type": "invalid_request_error",
                "param": "model" if "sunburst" in payload.tools[0]["model"] else "quality",
                "message": "image option rejected upstream",
            }
        }
        if state["failure"] == "before":
            raise ProxyResponseError(400, error)
        yield _sse({"type": "response.created", "response": {"id": "resp_image25"}})
        if state["failure"] == "after":
            yield _sse({"type": "response.failed", "response": {"id": "resp_image25", **error}})
            return
        tool = payload.tools[0]
        metadata = {key: tool[key] for key in ("quality", "size", "background", "output_format")}
        yield _sse(
            {
                "type": "response.image_generation_call.partial_image",
                "partial_image_b64": "PARTIAL_25",
                "partial_image_index": 0,
                **metadata,
            }
        )
        yield _sse(
            {
                "type": "response.output_item.done",
                "item": {
                    "type": "image_generation_call",
                    "id": "ig_image25",
                    "status": "completed",
                    "result": "IMAGE_25",
                    **metadata,
                },
            }
        )
        response = {
            "id": "resp_image25",
            "status": "completed",
            "usage": {"input_tokens": 9000, "output_tokens": 8000, "total_tokens": 17000},
        }
        if state["usage"]:
            response["tool_usage"] = {
                "image_gen": {
                    "input_tokens": 1000,
                    "output_tokens": 100,
                    "input_tokens_details": {"cached_tokens": 200},
                }
            }
        yield _sse({"type": "response.completed", "response": response})

    async def fresh(self, account, **kwargs):
        return account

    monkeypatch.setattr(proxy_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_module.ProxyService, "_ensure_fresh_with_budget", fresh)
    return state


async def _post_image25(client, route, model, *, stream=False, headers=None, quality="max", **options):
    fields = {
        "prompt": "private test prompt",
        "quality": quality,
        "size": "1536x864",
        "background": "transparent",
        "stream": stream,
        **options,
    }
    if model is not None:
        fields["model"] = model
    if route.endswith("edits") and "/backend-api/" not in route:
        data = {key: str(value).lower() if isinstance(value, bool) else str(value) for key, value in fields.items()}
        return await client.post(
            route,
            data=data,
            headers=headers,
            files={
                "image": ("input.png", b"source-image", "image/png"),
                "mask": ("mask.png", b"mask-image", "image/png"),
            },
        )
    if route.endswith("edits"):
        fields["images"] = [{"image_url": "data:image/png;base64,c291cmNlLWltYWdl"}]
    return await client.post(route, json=fields, headers=headers)


@pytest.mark.asyncio
@pytest.mark.parametrize("model", IMAGE_25_MODELS)
@pytest.mark.parametrize(
    "route",
    [
        "/v1/images/generations",
        "/v1/images/edits",
        "/backend-api/codex/images/generations",
        "/backend-api/codex/images/edits",
    ],
)
@pytest.mark.parametrize("stream", [False, True])
async def test_image25_routes_preserve_options(
    async_client, image25_upstream, model, route, stream, caplog, monkeypatch
):
    from app.modules.proxy import images_observability

    observations = []

    class Metric:
        def labels(self, **labels):
            observations.append(labels)
            return self

        def inc(self):
            pass

        def observe(self, value):
            assert value >= 0

    monkeypatch.setattr(images_observability, "PROMETHEUS_AVAILABLE", True)
    monkeypatch.setattr(images_observability, "image_requests_total", Metric())
    monkeypatch.setattr(images_observability, "image_request_duration_seconds", Metric())
    await _import_account(async_client, "acc_image25", "image25@example.com")
    quality = "xhigh" if "sunburst" in model else "max"
    with caplog.at_level(logging.INFO, logger="app.modules.proxy.api"):
        response = await _post_image25(async_client, route, model, stream=stream, quality=quality, partial_images=1)
    assert response.status_code == 200, response.text
    assert len(image25_upstream["payloads"]) == 1
    payload = image25_upstream["payloads"][0]
    assert payload.model == "gpt-6-luna"
    tool = payload.tools[0]
    assert tool["model"] == model
    assert tool["quality"] == quality
    assert tool["size"] == "1536x864"
    assert tool["background"] == "transparent"
    assert tool["output_format"] == "png"
    assert payload.tool_choice == {"type": "image_generation"}
    assert ("partial_images" in tool) is stream
    assert "n" not in tool
    if route.endswith("edits"):
        assert tool["action"] == "edit"
        parts = payload.input[0]["content"]
        assert parts[1]["image_url"] == "data:image/png;base64,c291cmNlLWltYWdl"
        if route.startswith("/v1"):
            assert parts[2]["image_url"] == "data:image/png;base64,bWFzay1pbWFnZQ=="
    if stream:
        events = [
            json.loads(line[6:])
            for line in response.text.splitlines()
            if line.startswith("data: ") and line != "data: [DONE]"
        ]
        prefix = "image_edit" if route.endswith("edits") else "image_generation"
        assert [event["type"] for event in events] == [f"{prefix}.partial_image", f"{prefix}.completed"]
        assert all(event["quality"] == quality and event["size"] == "1536x864" for event in events)
        assert all(event["background"] == "transparent" and event["output_format"] == "png" for event in events)
        assert events[-1]["usage"]["output_tokens"] == 100
    else:
        assert set(response.json()) == {"created", "data", "usage"}
        assert response.json()["data"] == [{"b64_json": "IMAGE_25"}]
    label = model if model in SUPPORTED_IMAGE_MODELS else "other"
    assert observations and all(obs["model"] == label for obs in observations)
    assert f"model={label} " in caplog.text
    assert "private test prompt" not in caplog.text
    assert "IMAGE_25" not in caplog.text


@pytest.mark.asyncio
async def test_image_route_labels_stay_bounded_for_pattern_names(async_client, image25_upstream, caplog, monkeypatch):
    from app.modules.proxy import images_observability

    observations = []

    class Metric:
        def labels(self, **labels):
            observations.append(labels["model"])
            return self

        def inc(self):
            pass

        def observe(self, value):
            pass

    monkeypatch.setattr(images_observability, "PROMETHEUS_AVAILABLE", True)
    monkeypatch.setattr(images_observability, "image_requests_total", Metric())
    monkeypatch.setattr(images_observability, "image_request_duration_seconds", Metric())
    await _import_account(async_client, "acc_labels", "labels@example.com")
    models = ["gpt-image-3", "gpt-image-latest", "gpt-image-2.6-flare", "dall-e-3"]
    with caplog.at_level(logging.INFO, logger="app.modules.proxy.api"):
        for model in models:
            response = await async_client.post(
                "/v1/images/generations", json={"model": model, "prompt": "c", "quality": "low"}
            )
            assert response.status_code == (400 if model == "dall-e-3" else 200), response.text
    # Each request feeds the counter and the histogram once.
    assert observations == [label for label in ["other", "other", "gpt-image-2.6-flare", "invalid"] for _ in range(2)]
    for label in ("other", "gpt-image-2.6-flare", "invalid"):
        assert f"images_route_complete route=generations model={label} " in caplog.text
    assert "model=gpt-image-3 " not in caplog.text
    assert "model=gpt-image-latest " not in caplog.text
    assert [p.tools[0]["model"] for p in image25_upstream["payloads"]] == models[:3]


@pytest.mark.asyncio
@pytest.mark.parametrize("model", IMAGE_25_MODELS)
@pytest.mark.parametrize("route", ["generations", "edits"])
@pytest.mark.parametrize(
    ("options", "param"),
    [
        ({"output_format": "jpeg"}, "output_format"),
        ({"size": "3840x2176"}, "size"),
        ({"input_fidelity": "high"}, "input_fidelity"),
    ],
)
async def test_image25_route_parameter_rejections(async_client, image25_upstream, model, route, options, param):
    response = await _post_image25(async_client, f"/v1/images/{route}", model, **options)
    assert response.status_code == 400
    assert response.json()["error"]["param"] == param
    assert response.json()["error"]["type"] == "invalid_request_error"
    assert not image25_upstream["payloads"]


@pytest.mark.asyncio
@pytest.mark.parametrize("model", IMAGE_25_MODELS)
@pytest.mark.parametrize("route", ["generations", "edits"])
@pytest.mark.parametrize(
    ("enforced", "requested", "quality", "status", "param"),
    [
        (None, None, "max", 200, None),
        (None, "variant", "max", 200, None),
        (None, "other_variant", "max", 403, None),
        (None, "gpt-image-1", "low", 403, None),
        ("gpt-image-2", "variant", "max", 400, "quality"),
        ("variant", "gpt-image-2", "max", 200, None),
        ("variant", "other_variant", "max", 200, None),
        ("variant", None, "max", 200, None),
        ("gpt-5.5", "variant", "low", 200, None),
    ],
)
async def test_image25_effective_policy(
    async_client, image25_upstream, monkeypatch, model, route, enforced, requested, quality, status, param
):
    from app.modules.proxy import images_service

    enforced = model if enforced == "variant" else enforced
    requested = model if requested == "variant" else requested
    if requested == "other_variant":
        requested = next(variant for variant in IMAGE_25_MODELS if variant != model)
    monkeypatch.setenv("CODEX_LB_IMAGES_DEFAULT_MODEL", model)
    settings = Settings()
    monkeypatch.setattr(proxy_api_module.proxy_service_module, "get_settings", lambda: settings)
    monkeypatch.setattr(images_service, "get_settings", lambda: settings)
    await _enable_api_key_auth(async_client)
    key = await async_client.post(
        "/api/api-keys/", json={"name": "policy", "allowedModels": [enforced or model], "enforcedModel": enforced}
    )
    assert key.status_code == 200, key.text
    await _import_account(async_client, "acc_policy25", "policy25@example.com")
    response = await _post_image25(
        async_client,
        f"/v1/images/{route}",
        requested,
        quality=quality,
        background="auto",
        size="1024x1024",
        headers={"Authorization": f"Bearer {key.json()['key']}"},
    )
    assert response.status_code == status, response.text
    if status == 200:
        assert image25_upstream["payloads"][0].tools[0]["model"] == model
        assert image25_upstream["payloads"][0].model == "gpt-6-luna"
    else:
        assert not image25_upstream["payloads"]
        if param:
            assert response.json()["error"]["param"] == param
        else:
            assert response.json()["error"]["code"] == "model_not_allowed"


@pytest.mark.asyncio
@pytest.mark.parametrize("model", IMAGE_25_MODELS)
@pytest.mark.parametrize("route", ["generations", "edits"])
@pytest.mark.parametrize("outcome", ["success", "missing_usage", "before", "after", "exhausted"])
async def test_image25_scoped_settlement(async_client, image25_upstream, model, route, outcome):
    await _enable_api_key_auth(async_client)
    max_value = 1 if outcome == "exhausted" else 100_000_000
    key = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "limited image25",
            "allowedModels": [model],
            "enforcedModel": model,
            "limits": [{"limitType": "cost_usd", "limitWindow": "weekly", "maxValue": max_value, "modelFilter": model}],
        },
    )
    assert key.status_code == 200, key.text
    key_id = key.json()["id"]
    if outcome == "exhausted":
        async with SessionLocal() as session:
            limits = await ApiKeysRepository(session).get_limits_by_key(key_id)
            limits[0].current_value = max_value
            await session.commit()
    await _import_account(async_client, "acc_settle25", "settle25@example.com")
    image25_upstream["failure"] = outcome if outcome in {"before", "after"} else None
    image25_upstream["usage"] = outcome != "missing_usage"
    response = await _post_image25(
        async_client,
        f"/v1/images/{route}",
        next(variant for variant in IMAGE_25_MODELS if variant != model),
        stream=outcome == "after",
        headers={"Authorization": f"Bearer {key.json()['key']}"},
    )
    expected = 429 if outcome == "exhausted" else 400 if outcome == "before" else 200
    assert response.status_code == expected, response.text
    if outcome == "before":
        assert response.json()["error"] == {
            "code": "invalid_request_error",
            "type": "invalid_request_error",
            "param": "model" if "sunburst" in model else "quality",
            "message": "image option rejected upstream",
        }
    if outcome == "after":
        assert '"type":"error"' in response.text.replace(" ", "")
    if outcome == "exhausted":
        assert not image25_upstream["payloads"]
    else:
        assert image25_upstream["payloads"]
        assert all(
            p.tools[0]["model"] == model and p.tools[0]["quality"] == "max" for p in image25_upstream["payloads"]
        )
    async with SessionLocal() as session:
        reservations = (
            await session.scalars(select(ApiKeyUsageReservation).where(ApiKeyUsageReservation.api_key_id == key_id))
        ).all()
        limits = await ApiKeysRepository(session).get_limits_by_key(key_id)
        assert limits[0].current_value == (7400 if outcome == "success" else 1 if outcome == "exhausted" else 0)
        if outcome == "exhausted":
            assert not reservations
        else:
            assert len(reservations) == 1
            reservation = reservations[0]
            assert reservation.model == model
            assert reservation.status == ("finalized" if outcome == "success" else "released")
            if outcome == "success":
                assert (reservation.input_tokens, reservation.cached_input_tokens, reservation.output_tokens) == (
                    1000,
                    200,
                    100,
                )
                assert reservation.cost_microdollars == 7400
                logs = (await session.scalars(select(RequestLog).where(RequestLog.api_key_id == key_id))).all()
                assert logs and all(log.model == model for log in logs)


@pytest.mark.asyncio
@pytest.mark.parametrize("model", IMAGE_25_MODELS)
@pytest.mark.parametrize("route", ["/v1/images/generations", "/backend-api/codex/images/edits"])
async def test_image25_routes_under_root_path(app_instance, image25_upstream, model, route):
    async with app_instance.router.lifespan_context(app_instance):
        transport = ASGITransport(app=app_instance, root_path="/gateway")
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            await _import_account(client, "acc_mount25", "mount25@example.com")
            response = await _post_image25(client, route, model)
            assert response.status_code == 200, response.text
            assert response.json()["data"][0]["b64_json"] == "IMAGE_25"
            assert image25_upstream["payloads"][0].tools[0]["model"] == model
            await app_instance.state.proxy_service.drain_persistence_tasks(timeout_seconds=5)


async def _create_limited_image_key(async_client) -> dict[str, Any]:
    await _enable_api_key_auth(async_client)
    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "images-slow",
            "limits": [{"limitType": "total_tokens", "limitWindow": "weekly", "maxValue": 1_000_000}],
        },
    )
    assert created.status_code == 200, created.text
    return created.json()


async def _image_reservation_statuses(async_client, key_id: str) -> list[str]:
    assert await async_client._transport.app.state.proxy_service.drain_persistence_tasks(timeout_seconds=5)
    async with SessionLocal() as session:
        statuses = await session.scalars(
            select(ApiKeyUsageReservation.status).where(ApiKeyUsageReservation.api_key_id == key_id)
        )
        return list(statuses.all())


def _set_image_keepalive(monkeypatch, *, interval: float, budget: float = 0.05) -> None:
    monkeypatch.setattr(proxy_api_module, "_IMAGE_SILENT_WAIT_SECONDS", budget)
    settings = proxy_api_module.get_settings().model_copy(update={"sse_keepalive_interval_seconds": interval})
    monkeypatch.setattr(proxy_api_module, "get_settings", lambda: settings)


def _slow_image_stream(*, delay: float = 0.3, failure: BaseException | None = None):
    async def stream(self, *args, **kwargs):
        del self, args, kwargs
        await asyncio.sleep(delay)
        if failure is not None:
            raise failure
        yield _image_done_event()
        yield _image_completed_event("")

    return stream


@pytest.mark.parametrize(("elapsed", "remaining"), [(89.0, 1.0), (90.0, 0.0), (91.0, 0.0)])
def test_image_wait_budget(monkeypatch, elapsed, remaining):
    monkeypatch.setattr(proxy_api_module, "image_route_elapsed_seconds", lambda started_at: elapsed)
    assert proxy_api_module._image_silent_wait_remaining(0.0) == remaining


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["generations", "edits"])
async def test_slow_image_sends_whitespace(async_client, monkeypatch, route):
    key = await _create_limited_image_key(async_client)
    _set_image_keepalive(monkeypatch, interval=0.01)
    monkeypatch.setattr(proxy_module.ProxyService, "stream_responses", _slow_image_stream())

    async def rate_limit_headers(*args, **kwargs):
        del args, kwargs
        return {"x-test-rate-limit": "7"}

    monkeypatch.setattr(proxy_api_module, "_rate_limit_headers_for_request", rate_limit_headers)

    response = await _post_image_request(async_client, route, headers={"Authorization": f"Bearer {key['key']}"})

    assert response.status_code == 200
    assert response.content.startswith(b"  ")
    assert response.json()["data"][0]["b64_json"] == "B64"
    assert "content-length" not in response.headers
    assert response.headers["content-type"] == "application/json"
    assert response.headers["x-test-rate-limit"] == "7"
    assert await _image_reservation_statuses(async_client, key["id"]) == ["finalized"]


@pytest.mark.asyncio
async def test_slow_image_zero_interval_sends_one_space(async_client, monkeypatch):
    _set_image_keepalive(monkeypatch, interval=0)
    monkeypatch.setattr(proxy_module.ProxyService, "stream_responses", _slow_image_stream())

    response = await _post_image_request(async_client, "generations")

    assert response.content.startswith(b" {")


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/v1/images/generations", "/backend-api/codex/v1/images/generations"])
async def test_slow_image_budget_starts_at_ingress(async_client, monkeypatch, path):
    """Time spent before the handler counts, so even an immediate result is sent as a slow one."""
    _set_image_keepalive(monkeypatch, interval=0.01, budget=0.1)
    monkeypatch.setattr(proxy_module.ProxyService, "stream_responses", _slow_image_stream(delay=0))

    async def slow_body():
        await asyncio.sleep(0.2)
        yield json.dumps({"model": "gpt-image-2", "prompt": "x"}).encode()

    response = await async_client.post(path, content=slow_body(), headers={"content-type": "application/json"})

    assert response.status_code == 200
    assert response.content.startswith(b" ")
    assert response.json()["data"][0]["b64_json"] == "B64"


@pytest.mark.asyncio
async def test_slow_image_unserializable_result_records_one_outcome(async_client, monkeypatch, caplog):
    _set_image_keepalive(monkeypatch, interval=0.01, budget=0)

    async def stream(self, *args, **kwargs):
        del self, args, kwargs
        yield _sse(
            {
                "type": "response.output_item.done",
                "output_index": 0,
                "item": {
                    "type": "image_generation_call",
                    "id": "ig",
                    "status": "completed",
                    "result": "B64",
                    "revised_prompt": "\ud83d",
                },
            }
        )
        yield _image_completed_event("")

    monkeypatch.setattr(proxy_module.ProxyService, "stream_responses", stream)

    with caplog.at_level(logging.INFO):
        response = await _post_image_request(async_client, "generations")

    assert response.json()["error"]["code"] == "server_error"
    completions = [r.getMessage() for r in caplog.records if "images_route_complete" in r.getMessage()]
    assert len(completions) == 1
    assert "status=500 " in completions[0]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("failure", "status", "code"),
    [
        (
            proxy_module.ProxyResponseError(429, {"error": {"code": "usage_limit_reached", "message": "limit"}}),
            429,
            "usage_limit_reached",
        ),
        (RuntimeError("secret detail"), 500, "server_error"),
        # Upstream work can end cancelled while the client is still connected.
        (asyncio.CancelledError(), 500, "server_error"),
    ],
)
async def test_slow_image_late_error_uses_envelope(async_client, monkeypatch, caplog, failure, status, code):
    key = await _create_limited_image_key(async_client)
    _set_image_keepalive(monkeypatch, interval=0.01)
    monkeypatch.setattr(proxy_module.ProxyService, "stream_responses", _slow_image_stream(failure=failure))

    with caplog.at_level(logging.INFO):
        response = await _post_image_request(
            async_client, "generations", headers={"Authorization": f"Bearer {key['key']}"}
        )

    assert response.status_code == 200
    assert response.content.startswith(b" ")
    assert response.json()["error"]["code"] == code
    assert "secret detail" not in response.text
    completions = [r.getMessage() for r in caplog.records if "images_route_complete" in r.getMessage()]
    assert len(completions) == 1
    assert f"status={status} " in completions[0]
    assert await _image_reservation_statuses(async_client, key["id"]) == ["released"]


async def _run_image_asgi(async_client, key: str, *, receive, send) -> None:
    """Drive one generation request through the ASGI app with a caller-controlled transport."""
    body = json.dumps({"model": "gpt-image-2", "prompt": "x"}).encode()
    pending = [{"type": "http.request", "body": body, "more_body": False}]

    async def receive_body():
        return pending.pop() if pending else await receive()

    await async_client._transport.app(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/v1/images/generations",
            "raw_path": b"/v1/images/generations",
            "query_string": b"",
            "root_path": "",
            "headers": [
                (b"host", b"testserver"),
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"authorization", f"Bearer {key}".encode()),
            ],
            "client": ("127.0.0.1", 1234),
            "server": ("testserver", 80),
        },
        receive_body,
        send,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("departure", ["before_body", "during_body", "write_error"])
async def test_slow_image_disconnect_finishes_and_settles(async_client, monkeypatch, departure):
    key = await _create_limited_image_key(async_client)
    _set_image_keepalive(monkeypatch, interval=0.01)
    monkeypatch.setattr(proxy_module.ProxyService, "stream_responses", _slow_image_stream())
    gone = asyncio.Event()

    async def receive():
        await gone.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        if departure == "before_body":
            gone.set()
            await asyncio.Event().wait()
        if message["type"] == "http.response.body":
            if departure == "write_error":
                raise OSError("connection lost")
            gone.set()

    run = _run_image_asgi(async_client, key["key"], receive=receive, send=send)
    if departure == "write_error":
        with pytest.raises(OSError):
            await asyncio.wait_for(run, timeout=5)
    else:
        await asyncio.wait_for(run, timeout=5)

    assert await _image_reservation_statuses(async_client, key["id"]) == ["finalized"]


@pytest.mark.asyncio
async def test_slow_image_forced_cancel_drains_worker(async_client, monkeypatch):
    key = await _create_limited_image_key(async_client)
    _set_image_keepalive(monkeypatch, interval=0.01)
    closing = asyncio.Event()
    may_close = asyncio.Event()
    closed = asyncio.Event()

    async def hanging_stream(self, *args, **kwargs):
        del self, args, kwargs
        try:
            await asyncio.Event().wait()
            yield ""
        finally:
            closing.set()
            await may_close.wait()
            closed.set()

    monkeypatch.setattr(proxy_module.ProxyService, "stream_responses", hanging_stream)
    body_sent = asyncio.Event()

    async def receive():
        await asyncio.Event().wait()

    async def send(message):
        if message["type"] == "http.response.body":
            body_sent.set()

    request = asyncio.create_task(_run_image_asgi(async_client, key["key"], receive=receive, send=send))
    await asyncio.wait_for(body_sent.wait(), timeout=5)
    request.cancel()
    await asyncio.wait_for(closing.wait(), timeout=5)
    request.cancel()
    await asyncio.sleep(0.01)
    assert not request.done()

    may_close.set()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(request, timeout=5)
    assert closed.is_set()
    assert await _image_reservation_statuses(async_client, key["id"]) == ["released"]


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["generations", "edits"])
async def test_image_stream_keepalive(async_client, monkeypatch, route):
    _set_image_keepalive(monkeypatch, interval=0.01)

    async def quiet_stream(self, *args, **kwargs):
        del self, args, kwargs
        yield _sse({"type": "response.created", "response": {}})
        await asyncio.sleep(0.05)
        yield _image_done_event()
        yield _image_completed_event("")

    monkeypatch.setattr(proxy_module.ProxyService, "stream_responses", quiet_stream)

    response = await _post_image_request(async_client, route, stream=True)

    assert response.text.startswith(": keepalive\n\n")
    prefix = "image_edit" if route == "edits" else "image_generation"
    assert [line for line in response.text.splitlines() if line.startswith("event:")] == [f"event: {prefix}.completed"]
    assert response.text.rstrip().endswith("data: [DONE]")
