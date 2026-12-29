"""The dashboard image default reaches the Images routes through the real overlay.

Kept apart from ``test_proxy_images.py``: its autouse fixture replaces the
proxy ``get_settings`` facade and settings cache, which would bypass the
dashboard overlay this module exercises. Only the upstream is faked.
"""

from __future__ import annotations

import base64
import json
from typing import Any

import pytest

import app.modules.proxy.service as proxy_service_module

pytestmark = pytest.mark.integration

ENV_DEFAULT = "gpt-image-2.5-sunburst"


def _sse(payload: dict[str, object]) -> str:
    return f"data: {json.dumps(payload)}\n\n"


def _auth_json(account_id: str, email: str) -> dict[str, object]:
    claims = {
        "email": email,
        "chatgpt_account_id": account_id,
        "https://api.openai.com/auth": {"chatgpt_plan_type": "plus"},
    }
    body = base64.urlsafe_b64encode(json.dumps(claims, separators=(",", ":")).encode()).rstrip(b"=").decode()
    tokens = {
        "idToken": f"header.{body}.sig",
        "accessToken": "access",
        "refreshToken": "refresh",
        "accountId": account_id,
    }
    return {"tokens": tokens}


@pytest.fixture
def upstream(monkeypatch) -> list[Any]:
    payloads: list[Any] = []

    async def fake_stream(payload, headers, access_token, account_id, **kwargs):
        payloads.append(payload)
        yield _sse({"type": "response.created", "response": {"id": "resp_default"}})
        yield _sse(
            {
                "type": "response.output_item.done",
                "item": {"type": "image_generation_call", "id": "ig_default", "status": "completed", "result": "IMG"},
            }
        )
        yield _sse({"type": "response.completed", "response": {"id": "resp_default", "status": "completed"}})

    async def fresh(self, account, **kwargs):
        return account

    environment = proxy_service_module.get_environment_settings().model_copy(
        update={"images_default_model": ENV_DEFAULT, "http_responses_session_bridge_enabled": False}
    )
    monkeypatch.setattr(proxy_service_module, "get_environment_settings", lambda: environment)
    monkeypatch.setattr(proxy_service_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_service_module.ProxyService, "_ensure_fresh_with_budget", fresh)
    return payloads


async def _generate_and_edit(client, headers: dict[str, str] | None = None) -> None:
    generated = await client.post("/v1/images/generations", json={"prompt": "circle"}, headers=headers)
    assert generated.status_code == 200, generated.text
    edited = await client.post(
        "/v1/images/edits",
        data={"prompt": "circle"},
        files={"image": ("in.png", b"source", "image/png")},
        headers=headers,
    )
    assert edited.status_code == 200, edited.text


@pytest.mark.asyncio
async def test_dashboard_image_default_applies_to_routes_until_reset(async_client, upstream):
    files = {"auth_json": ("auth.json", json.dumps(_auth_json("acc_default", "d@example.com")), "application/json")}
    assert (await async_client.post("/api/accounts/import", files=files)).status_code == 200

    # Column NULL: the environment value applies.
    await _generate_and_edit(async_client)
    assert [p.tools[0]["model"] for p in upstream] == [ENV_DEFAULT, ENV_DEFAULT]

    saved = await async_client.put("/api/settings", json={"imagesDefaultModel": "gpt-image-2.6-flare"})
    assert saved.status_code == 200, saved.text
    upstream.clear()
    await _generate_and_edit(async_client)
    assert [p.tools[0]["model"] for p in upstream] == ["gpt-image-2.6-flare", "gpt-image-2.6-flare"]

    # An enforced model still wins over the dashboard default.
    keys_on = await async_client.put("/api/settings", json={"apiKeyAuthEnabled": True})
    assert keys_on.status_code == 200
    key = await async_client.post("/api/api-keys/", json={"name": "pinned", "enforcedModel": "gpt-image-2"})
    assert key.status_code == 200, key.text
    upstream.clear()
    await _generate_and_edit(async_client, headers={"Authorization": f"Bearer {key.json()['key']}"})
    assert [p.tools[0]["model"] for p in upstream] == ["gpt-image-2", "gpt-image-2"]

    cleared = await async_client.put("/api/settings", json={"imagesDefaultModel": None, "apiKeyAuthEnabled": False})
    assert cleared.status_code == 200
    upstream.clear()
    await _generate_and_edit(async_client)
    assert [p.tools[0]["model"] for p in upstream] == [ENV_DEFAULT, ENV_DEFAULT]
