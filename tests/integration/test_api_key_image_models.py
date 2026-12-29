"""An API key's image-model policy is separate from its regular allowed models.

Requests go through the real routes, stored key and dashboard overlay; only the
upstream is faked. ``test_proxy_images.py`` replaces the settings facade, so it
cannot stand in for these cases.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError

import app.modules.proxy.service as proxy_service_module
from app.core.auth.api_key_cache import get_api_key_cache
from app.db.session import SessionLocal
from app.modules.api_keys.repository import ApiKeysRepository
from app.modules.api_keys.service import ApiKeysService, ApiKeyUpdateData, ApiKeyValidationError
from tests.integration.test_images_default_model_setting import _auth_json, _sse

pytestmark = pytest.mark.integration

A, B = "gpt-image-2", "gpt-image-2.6-flare"
ROUTES = ("/v1/images/generations", "/v1/images/edits", "/backend-api/codex/images/generations")


@pytest.fixture
def upstream(monkeypatch) -> list[Any]:
    payloads: list[Any] = []

    async def fake_stream(payload, headers, access_token, account_id, **kwargs):
        payloads.append(payload)
        yield _sse({"type": "response.created", "response": {"id": "resp_policy"}})
        yield _sse(
            {
                "type": "response.output_item.done",
                "item": {"type": "image_generation_call", "id": "ig_policy", "status": "completed", "result": "IMG"},
            }
        )
        yield _sse({"type": "response.completed", "response": {"id": "resp_policy", "status": "completed"}})

    async def fresh(self, account, **kwargs):
        return account

    monkeypatch.setattr(proxy_service_module, "core_stream_responses", fake_stream)
    monkeypatch.setattr(proxy_service_module.ProxyService, "_ensure_fresh_with_budget", fresh)
    return payloads


@pytest.fixture
async def client(async_client, upstream):
    files = {"auth_json": ("auth.json", json.dumps(_auth_json("acc_policy", "p@example.com")), "application/json")}
    assert (await async_client.post("/api/accounts/import", files=files)).status_code == 200
    assert (await async_client.put("/api/settings", json={"apiKeyAuthEnabled": True})).status_code == 200
    return async_client


async def _create(client, **payload) -> dict[str, Any]:
    response = await client.post("/api/api-keys/", json={"name": "policy", **payload})
    assert response.status_code == 200, response.text
    return response.json()


async def _patch(client, key: dict[str, Any], **payload) -> dict[str, Any]:
    response = await client.patch(f"/api/api-keys/{key['id']}", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


async def _stored(key_id: str) -> tuple[str | None, str | None]:
    async with SessionLocal() as session:
        row = await session.execute(
            text("SELECT allowed_models, allowed_image_models FROM api_keys WHERE id = :id"), {"id": key_id}
        )
        return tuple(row.one())  # type: ignore[return-value]


async def _write_directly(key_id: str, **columns: str | None) -> None:
    """Write like DShop does: plain SQL, no cache bump (the test drops the cache itself)."""
    async with SessionLocal() as session:
        for column, value in columns.items():
            await session.execute(text(f"UPDATE api_keys SET {column} = :v WHERE id = :id"), {"v": value, "id": key_id})
        await session.commit()
    get_api_key_cache().clear()


async def _image_status(client, key: dict[str, Any], model: str | None, route: str = ROUTES[0]) -> int:
    headers = {"Authorization": f"Bearer {key['key']}"}
    body = {"prompt": "circle", **({"model": model} if model else {})}
    if route.endswith("edits"):
        response = await client.post(
            route, data=body, files={"image": ("in.png", b"source", "image/png")}, headers=headers
        )
    else:
        response = await client.post(route, json=body, headers=headers)
    if response.status_code == 403:
        assert response.json()["error"]["code"] == "model_not_allowed"
    return response.status_code


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ROUTES)
async def test_image_policy_decides_on_every_images_route(client, upstream, route):
    text_only = await _create(client, allowedModels=["gpt-5.6-luna"])
    assert text_only["allowedModels"] == ["gpt-5.6-luna"]
    assert text_only["allowedImageModels"] is None
    assert [await _image_status(client, text_only, model, route) for model in (A, B, None)] == [200, 200, 200]

    legacy = await _create(client, allowedModels=["gpt-5.6-luna", A])
    assert legacy["allowedModels"] == ["gpt-5.6-luna"]
    assert legacy["allowedImageModels"] == [A]
    assert [await _image_status(client, legacy, model, route) for model in (A, B)] == [200, 403]

    off = await _create(client, allowedImageModels=[])
    assert off["allowedImageModels"] == []
    upstream.clear()
    assert [await _image_status(client, off, model, route) for model in (A, B, None)] == [403, 403, 403]
    assert not upstream


@pytest.mark.asyncio
async def test_explicit_image_policy_wins_over_legacy_names(client):
    key = await _create(client, allowedModels=["gpt-5.6-luna", A])
    listed = await _patch(client, key, allowedImageModels=[B, B])
    assert listed["allowedImageModels"] == [B]
    assert [await _image_status(client, key, model) for model in (A, B)] == [403, 200]

    # A DShop renewal rewrites allowed_models; the explicit policy stays in force.
    await _write_directly(key["id"], allowed_models=json.dumps(["gpt-6-luna", A]))
    assert [await _image_status(client, key, model) for model in (A, B)] == [403, 200]

    # Explicit "all" is not the same as "not configured".
    assert (await _patch(client, key, allowedImageModels=None))["allowedImageModels"] is None
    assert [await _image_status(client, key, model) for model in (A, B)] == [200, 200]

    for broken in ("{", "{}", '"all"', json.dumps([None, A]), json.dumps([A, "not-an-image"])):
        await _write_directly(key["id"], allowed_image_models=broken)
        assert await _image_status(client, key, A) == 403
        profile = await client.get("/api/key-dashboard/profile", headers={"Authorization": f"Bearer {key['key']}"})
        assert profile.json()["allowedImageModels"] == []


@pytest.mark.asyncio
async def test_policy_round_trips_through_every_key_response(client):
    key = await _create(client, allowedModels=["gpt-5.6-luna"], allowedImageModels=[B])
    listed = next(row for row in (await client.get("/api/api-keys/")).json() if row["id"] == key["id"])
    regenerated = (await client.post(f"/api/api-keys/{key['id']}/regenerate")).json()
    headers = {"Authorization": f"Bearer {regenerated['key']}"}
    profile = (await client.get("/api/key-dashboard/profile", headers=headers)).json()
    for payload in (key, listed, regenerated, profile):
        assert payload["allowedModels"] == ["gpt-5.6-luna"]
        assert payload["allowedImageModels"] == [B]
    explicit_all = await _create(client, allowedModels=["gpt-5.6-luna", A], allowedImageModels=None)
    assert explicit_all["allowedImageModels"] is None


@pytest.mark.asyncio
async def test_a_regular_edit_keeps_the_latest_inherited_image_names(client):
    key = await _create(client, allowedModels=[A, B])
    await _write_directly(key["id"], allowed_models=json.dumps([B]))
    updated = await _patch(client, key, allowedModels=["gpt-5.6-luna"])
    assert (updated["allowedModels"], updated["allowedImageModels"]) == (["gpt-5.6-luna"], [B])


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["gpt-5.6-luna", "dall-e-3", "gpt-image-2.6_flare", ""])
async def test_only_admitted_image_names_can_be_saved(client, name):
    created = await client.post("/api/api-keys/", json={"name": "bad", "allowedImageModels": [name]})
    assert created.status_code == 400
    key = await _create(client)
    patched = await client.patch(f"/api/api-keys/{key['id']}", json={"allowedImageModels": [name]})
    assert patched.status_code == 400
    assert (await _stored(key["id"]))[1] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [[None], [A, 1], A])
async def test_an_image_policy_that_is_not_a_list_of_strings_is_refused(client, value):
    assert (await client.post("/api/api-keys/", json={"name": "bad", "allowedImageModels": value})).status_code == 422
    key = await _create(client, allowedImageModels=[A])
    patched = await client.patch(f"/api/api-keys/{key['id']}", json={"allowedImageModels": value})
    assert patched.status_code == 422
    assert await _image_status(client, key, A) == 200
    assert await _image_status(client, key, B) == 403


@pytest.mark.asyncio
async def test_each_list_is_edited_without_touching_the_other(client):
    key = await _create(client, allowedModels=["gpt-5.6-luna", A])

    # Regular models change: the inherited image names stay.
    changed = await _patch(client, key, allowedModels=["gpt-6-luna"])
    assert (changed["allowedModels"], changed["allowedImageModels"]) == (["gpt-6-luna"], [A])
    assert await _stored(key["id"]) == (json.dumps(["gpt-6-luna", A]), None)

    # An API client that lists image names in allowedModels still replaces them.
    replaced = await _patch(client, key, allowedModels=["gpt-6-luna", B])
    assert replaced["allowedImageModels"] == [B]

    # Images change: allowed_models keeps its exact stored value, which DShop compares.
    before = (await _stored(key["id"]))[0]
    assert (await _patch(client, key, allowedImageModels=[A]))["allowedImageModels"] == [A]
    assert (await _stored(key["id"]))[0] == before


@pytest.mark.asyncio
@pytest.mark.parametrize("cleared", [None, []])
async def test_clearing_regular_models_keeps_inherited_image_limits(client, cleared):
    key = await _create(client, allowedModels=["gpt-5.6-luna", A])
    updated = await _patch(client, key, allowedModels=cleared)
    assert not updated["allowedModels"]
    assert updated["allowedImageModels"] == [A]
    assert [await _image_status(client, key, model) for model in (A, B)] == [200, 403]


@pytest.mark.asyncio
async def test_image_only_list_does_not_open_regular_models(client):
    key = await _create(client, allowedModels=[A])
    assert (key["allowedModels"], key["allowedImageModels"]) == ([A], [A])
    refused = await client.post(
        "/v1/responses",
        json={"model": "gpt-5.6-luna", "input": "hi"},
        headers={"Authorization": f"Bearer {key['key']}"},
    )
    assert refused.status_code == 403
    assert await _image_status(client, key, A) == 200


@pytest.mark.asyncio
async def test_enforced_model_applies_to_its_own_kind(client, upstream):
    text_pin = await _create(client, allowedModels=["gpt-5.6-luna"], enforcedModel="gpt-5.6-luna")
    upstream.clear()
    assert await _image_status(client, text_pin, B) == 200
    assert upstream[0].tools[0]["model"] == B

    image_pin = await _create(client, allowedModels=["gpt-5.6-luna", A], enforcedModel=A)
    upstream.clear()
    assert await _image_status(client, image_pin, B) == 200
    assert upstream[0].tools[0]["model"] == A

    for policy in ([B], []):
        refused = await client.patch(f"/api/api-keys/{image_pin['id']}", json={"allowedImageModels": policy})
        assert refused.status_code == 400


async def _update(key_id: str, **fields) -> None:
    async with SessionLocal() as session:
        update = ApiKeyUpdateData(**fields, **{f"{name}_set": True for name in fields})
        await ApiKeysService(ApiKeysRepository(session)).update_key(key_id, update)


@pytest.fixture
def interleave(monkeypatch):
    """Run ``first`` up to its write, start ``second``, then let ``first`` finish.

    The database runs writes to one row one after the other, so ``second`` is safe exactly when its first
    statement on the key is a write. That is checked on the statement itself, not on how long it takes.
    """
    update = ApiKeysRepository.update

    async def run(first, second) -> list[BaseException | None]:
        reached, release, dispatched = asyncio.Event(), asyncio.Event(), asyncio.Event()
        is_update: list[bool] = []

        def observe(_conn, _cursor, statement, _parameters, context, _many) -> None:
            if reached.is_set() and not release.is_set() and "api_keys" in statement:
                is_update.append(context.isupdate)
                dispatched.set()

        async def paused(self, *args, **kwargs):
            if not reached.is_set():
                reached.set()
                await release.wait()
            return await update(self, *args, **kwargs)

        async def until(checkpoint: asyncio.Event) -> None:
            waiter = asyncio.create_task(checkpoint.wait())
            await asyncio.wait({waiter, *writers}, return_when=asyncio.FIRST_COMPLETED)
            waiter.cancel()
            for writer in writers:
                if writer.done():
                    await writer
            assert checkpoint.is_set(), "a writer finished before its checkpoint"

        monkeypatch.setattr(ApiKeysRepository, "update", paused)
        event.listen(Engine, "before_cursor_execute", observe)
        writers = [asyncio.create_task(first)]
        try:
            await until(reached)
            writers.append(asyncio.create_task(second))
            await until(dispatched)
            assert is_update[0], "the second writer read the key before locking it"
        finally:
            release.set()
            results = await asyncio.gather(*writers, return_exceptions=True)
            second.close()
            event.remove(Engine, "before_cursor_execute", observe)
        return list(results)

    return run


@pytest.mark.asyncio
async def test_concurrent_disable_survives_clearing_regular_models(client, interleave):
    key = await _create(client, allowedModels=["gpt-5.6-luna", A])
    results = await interleave(
        _update(key["id"], allowed_models=None),
        _update(key["id"], allowed_image_models=[]),
    )
    assert results == [None, None]
    assert (await _stored(key["id"]))[1] == "[]"


@pytest.mark.asyncio
@pytest.mark.parametrize("pin_first", [True, False])
async def test_concurrent_pin_and_restriction_cannot_both_win(client, interleave, pin_first):
    key = await _create(client)
    pin = _update(key["id"], enforced_model=A)
    restrict = _update(key["id"], allowed_image_models=[B])
    results = await interleave(*((pin, restrict) if pin_first else (restrict, pin)))
    assert results[0] is None
    assert isinstance(results[1], ApiKeyValidationError)


@pytest.mark.asyncio
async def test_busy_lock_retries_the_whole_update(client, monkeypatch):
    key = await _create(client, allowedModels=["gpt-5.6-luna", A])
    original, calls = ApiKeysRepository.lock, []

    async def busy_once(self, key_id):
        calls.append(key_id)
        if len(calls) == 1:
            raise OperationalError("UPDATE api_keys", {}, Exception("database is locked"))
        await original(self, key_id)

    monkeypatch.setattr(ApiKeysRepository, "lock", busy_once)
    updated = await _patch(client, key, allowedModels=["gpt-6-luna"])
    assert len(calls) == 2
    assert (updated["allowedModels"], updated["allowedImageModels"]) == (["gpt-6-luna"], [A])
