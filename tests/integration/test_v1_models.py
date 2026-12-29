from __future__ import annotations

import json
from dataclasses import replace

import pytest

from app.core.openai.images import SUPPORTED_IMAGE_MODELS
from app.core.openai.model_registry import ModelRegistryExport, ReasoningLevel, UpstreamModel, get_model_registry
from app.core.types import JsonValue
from app.modules.proxy import api as proxy_api

pytestmark = pytest.mark.integration

BOOTSTRAP_MODEL_SLUGS = {
    "gpt-5.6-sol",
    "gpt-5.6-terra",
    "gpt-5.6-luna",
    "gpt-6-luna",
    "gpt-5.5",
    "gpt-5.4",
    "gpt-5.4-mini",
    "gpt-5.3-codex",
    "gpt-5.3-codex-spark",
    "gpt-5.2",
    "codex-auto-review",
}

IMAGE_MODEL_SLUGS = {
    "gpt-image-2",
    "gpt-image-1.5",
    "gpt-image-1",
    "gpt-image-1-mini",
    "gpt-image-2.5-sunburst",
    "gpt-image-2.5-flare",
    "gpt-image-2.6-sunburst",
    "gpt-image-2.6-flare",
}

EXPECTED_CORE_MODEL_PLANS = {
    "plus",
    "pro",
    "prolite",
    "team",
    "business",
    "enterprise",
    "edu",
    "education",
    "go",
    "hc",
    "finserv",
    "quorum",
    "self_serve_business_usage_based",
    "enterprise_cbp_usage_based",
}

EXPECTED_BOOTSTRAP_MINIMAL_CLIENT_VERSIONS = {
    "gpt-5.6-sol": "0.144.0",
    "gpt-5.6-terra": "0.144.0",
    "gpt-5.6-luna": "0.144.0",
    "gpt-6-luna": "0.155.0",
    "gpt-5.5": "0.124.0",
    "gpt-5.4": "0.98.0",
    "gpt-5.4-mini": "0.98.0",
    "gpt-5.3-codex": "0.98.0",
    "gpt-5.3-codex-spark": "0.100.0",
    "gpt-5.2": "0.0.1",
    "codex-auto-review": "0.98.0",
}


def _make_upstream_model(
    slug: str,
    *,
    supported_in_api: bool = True,
    base_instructions: str = "",
    raw: dict[str, JsonValue] | None = None,
) -> UpstreamModel:
    default_raw: dict[str, JsonValue] = {
        "shell_type": "shell_command",
        "visibility": "list",
        "availability_nux": None,
    }
    return UpstreamModel(
        slug=slug,
        display_name=slug,
        description=f"Test model {slug}",
        context_window=272000,
        input_modalities=("text", "image"),
        supported_reasoning_levels=(ReasoningLevel(effort="medium", description="default"),),
        default_reasoning_level="medium",
        supports_reasoning_summaries=True,
        support_verbosity=False,
        default_verbosity=None,
        prefer_websockets=False,
        supports_parallel_tool_calls=True,
        supported_in_api=supported_in_api,
        minimal_client_version=None,
        priority=0,
        available_in_plans=frozenset({"plus", "pro"}),
        base_instructions=base_instructions,
        raw=raw or default_raw,
    )


async def _populate_test_registry() -> None:
    registry = get_model_registry()
    models = [
        _make_upstream_model("gpt-5.2"),
        _make_upstream_model("gpt-5.3-codex"),
    ]
    await registry.update({"plus": models, "pro": models})


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/v1/models", "/backend-api/codex/models"])
async def test_models_routes_release_reservation_when_catalog_read_fails(async_client, monkeypatch, path):
    """Both public model routes settle their reservation on a catalog failure."""
    released: list[str] = []

    async def enforce(*args, **kwargs):
        del args, kwargs
        return type("Reservation", (), {"reservation_id": "models-route-failure"})()

    async def release(reservation):
        released.append(reservation.reservation_id)

    async def boom(*args, **kwargs):
        del args, kwargs
        raise RuntimeError("model_sources catalog read failed")

    monkeypatch.setattr(proxy_api, "_enforce_request_limits", enforce)
    monkeypatch.setattr(proxy_api, "_release_reservation_deferring_cancellation", release)
    monkeypatch.setattr(proxy_api, "_list_enabled_source_catalog_models", boom)

    with pytest.raises(RuntimeError, match="catalog read failed"):
        await async_client.get(path)

    assert released == ["models-route-failure"]


async def _create_model_source(
    async_client,
    *,
    name: str,
    model: str,
    supports_responses: bool = False,
    supports_streaming: bool = True,
    context_window: int | None = 8192,
    raw_metadata_json: str | None = None,
) -> str:
    model_payload: dict[str, object] = {
        "model": model,
        "displayName": model,
        "maxOutputTokens": 1024,
        "supportsStreaming": supports_streaming,
        "supportsTools": True,
        "supportsVision": False,
    }
    if context_window is not None:
        model_payload["contextWindow"] = context_window
    if raw_metadata_json is not None:
        model_payload["rawMetadataJson"] = raw_metadata_json
    response = await async_client.post(
        "/api/model-sources/",
        json={
            "name": name,
            "baseUrl": f"https://{name}.example.invalid/v1",
            "apiKey": f"token-{name}",
            "supportsChatCompletions": True,
            "supportsResponses": supports_responses,
            "models": [model_payload],
        },
    )
    assert response.status_code == 200
    return response.json()["id"]


@pytest.mark.asyncio
async def test_v1_models_list(async_client):
    await _populate_test_registry()
    resp = await async_client.get("/v1/models")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["object"] == "list"
    data = payload["data"]
    assert isinstance(data, list)
    ids = {item["id"] for item in data}
    assert "gpt-5.2" in ids
    assert "gpt-5.3-codex" in ids
    custom_items = [item for item in data if item["id"] in {"gpt-5.2", "gpt-5.3-codex"}]
    for item in custom_items:
        assert item["object"] == "model"
        assert item["owned_by"] == "codex-lb"
        assert "metadata" in item
        assert item["api_types"] == ["chat_completions"]
        assert item["capabilities"]["context_length"] == item["metadata"]["input_context_window"]
        assert item["capabilities"]["supports_tool_use"] is True
        assert item["capabilities"]["supports_streaming"] is True
        assert item["capabilities"]["output_modalities"] == ["text"]
        assert item["contextLength"] == item["metadata"]["input_context_window"]
        assert item["context_length"] == item["metadata"]["input_context_window"]
        assert item["supportsReasoning"] is True
        assert item["supports_reasoning"] is True
        assert item["supportsImages"] is True
        assert item["supports_images"] is True
        assert item["supportsVision"] is True
        assert item["supports_vision"] is True


@pytest.mark.asyncio
async def test_v1_models_with_client_version_returns_codex_catalog(async_client):
    """Codex clients configured via `openai_base_url` fetch `<base>/models` with a
    `client_version` query parameter and can only parse the Codex catalog shape;
    the OpenAI-compatible list shape makes them silently fall back to bundled
    model metadata."""
    await _populate_test_registry()
    resp = await async_client.get("/v1/models", params={"client_version": "0.144.1"})
    assert resp.status_code == 200
    payload = resp.json()
    assert "models" in payload
    slugs = {entry["slug"] for entry in payload["models"]}
    assert "gpt-5.2" in slugs
    codex_resp = await async_client.get("/backend-api/codex/models")
    assert codex_resp.status_code == 200
    assert payload == codex_resp.json()


@pytest.mark.asyncio
async def test_v1_models_with_client_version_includes_model_messages(async_client):
    """The Codex model picker needs `model_messages` from the live catalog to
    display models absent from its bundled metadata; the catalog served on the
    `client_version` path must preserve the field verbatim."""
    registry = get_model_registry()
    model_messages: dict[str, JsonValue] = {
        "instructions_template": "You are a coding assistant.",
        "instructions_variables": {"personality_default": ""},
        "approvals": None,
    }
    models = [
        _make_upstream_model(
            "gpt-5.3-codex",
            raw={
                "shell_type": "shell_command",
                "visibility": "list",
                "model_messages": model_messages,
            },
        ),
    ]
    await registry.update({"plus": models, "pro": models})

    resp = await async_client.get("/v1/models", params={"client_version": "0.144.1"})
    assert resp.status_code == 200
    entries = {entry["slug"]: entry for entry in resp.json()["models"]}
    assert entries["gpt-5.3-codex"]["model_messages"] == model_messages


@pytest.mark.asyncio
async def test_v1_models_with_empty_client_version_keeps_openai_shape(async_client):
    await _populate_test_registry()
    resp = await async_client.get("/v1/models?client_version=")
    assert resp.status_code == 200
    assert resp.json()["object"] == "list"


@pytest.mark.asyncio
async def test_v1_models_uses_bootstrap_models_when_registry_not_populated(async_client):
    registry = get_model_registry()
    registry._snapshot = None
    resp = await async_client.get("/v1/models")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["object"] == "list"
    ids = {item["id"] for item in payload["data"]}
    assert ids == BOOTSTRAP_MODEL_SLUGS
    assert "gpt-5.5-pro" not in ids

    # The raised GPT-5.6 ceiling is a Codex-native field. /v1 input budgets
    # stay on ``context_window`` so OpenAI-compatible clients keep packing to
    # the 272k default instead of the 872k ``max_context_window`` ceiling.
    entries = {item["id"]: item for item in payload["data"]}
    for slug in ("gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna", "gpt-6-luna"):
        entry = entries[slug]
        assert entry["metadata"]["context_window"] == 272_000
        assert entry["metadata"]["input_context_window"] == 272_000
        assert entry["capabilities"]["context_length"] == 272_000
        assert entry["context_length"] == 272_000
        assert entry["contextLength"] == 272_000

    gpt6_luna_metadata = entries["gpt-6-luna"]["metadata"]
    assert gpt6_luna_metadata["minimal_client_version"] == "0.155.0"
    assert gpt6_luna_metadata["prefer_websockets"] is True
    assert gpt6_luna_metadata["default_reasoning_level"] == "medium"
    assert "default_service_tier" not in gpt6_luna_metadata
    assert gpt6_luna_metadata["service_tiers"] == [{"id": "priority", "name": "Fast", "description": "1.5x speed"}]
    assert gpt6_luna_metadata["additional_speed_tiers"] == ["fast"]


@pytest.mark.parametrize("path", ["/backend-api/codex/models", "/v1/models?client_version=0.155.0"])
@pytest.mark.asyncio
async def test_backend_codex_models_uses_bootstrap_upstream_metadata(async_client, path: str):
    registry = get_model_registry()
    registry._snapshot = None

    resp = await async_client.get(path)
    assert resp.status_code == 200
    entries = {entry["slug"]: entry for entry in resp.json()["models"]}

    assert set(entries) == set(EXPECTED_BOOTSTRAP_MINIMAL_CLIENT_VERSIONS)
    for slug, expected_version in EXPECTED_BOOTSTRAP_MINIMAL_CLIENT_VERSIONS.items():
        assert entries[slug]["minimal_client_version"] == expected_version
        assert entries[slug]["shell_type"] == "shell_command"
        assert isinstance(entries[slug]["experimental_supported_tools"], list)
        assert entries[slug]["truncation_policy"]["mode"] in {"bytes", "tokens"}
        assert isinstance(entries[slug]["truncation_policy"]["limit"], int)

    sol = entries["gpt-5.6-sol"]
    assert sol["display_name"] == "GPT-5.6-Sol"
    assert sol["context_window"] == 272_000
    assert sol["default_reasoning_level"] == "low"
    assert {level["effort"] for level in sol["supported_reasoning_levels"]} == {
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
        "ultra",
    }
    assert sol["additional_speed_tiers"] == ["fast"]

    terra = entries["gpt-5.6-terra"]
    assert terra["default_reasoning_level"] == "medium"
    assert {level["effort"] for level in terra["supported_reasoning_levels"]} == {
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
        "ultra",
    }

    luna = entries["gpt-5.6-luna"]
    assert luna["default_reasoning_level"] == "medium"
    assert {level["effort"] for level in luna["supported_reasoning_levels"]} == {
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
    }

    gpt6_luna = entries["gpt-6-luna"]
    assert gpt6_luna["display_name"] == "GPT-6-Luna"
    assert gpt6_luna["description"] == "Fast and affordable model for easier tasks."
    assert gpt6_luna["context_window"] == 272_000
    assert gpt6_luna["max_context_window"] == 872_000
    assert gpt6_luna["default_reasoning_level"] == "medium"
    assert {level["effort"] for level in gpt6_luna["supported_reasoning_levels"]} == {
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
    }
    assert {"free", "edu_plus", "edu_pro", "enterprise_cbp_automation", "enterprise_cbp_trial", "sci"} <= set(
        gpt6_luna["available_in_plans"]
    )
    assert gpt6_luna["prefer_websockets"] is True
    assert gpt6_luna["use_responses_lite"] is True
    assert gpt6_luna["tool_mode"] == "code_mode_only"
    assert gpt6_luna["default_service_tier"] is None
    assert gpt6_luna["additional_speed_tiers"] == ["fast"]
    assert gpt6_luna["multi_agent_version"] == "v2"
    assert gpt6_luna["service_tiers"] == [{"id": "priority", "name": "Fast", "description": "1.5x speed"}]

    # Reproducible upstream catalog evidence:
    # codex-rs/models-manager/models.json at rust-v0.145.0, except
    # ``max_context_window``: raised to 872000 in openai/codex commit
    # 2eee483e49f88b868f67364134a658b3298e6c14 (openai/codex#39102), which no
    # rust-v* release tag carries yet.
    for gpt56 in (sol, terra, luna):
        assert gpt56["minimal_client_version"] == "0.144.0"
        assert gpt56["context_window"] == 272_000
        assert gpt56["tool_mode"] == "code_mode_only"
        assert gpt56["use_responses_lite"] is True
        assert gpt56["apply_patch_tool_type"] == "freeform"
        assert gpt56["web_search_tool_type"] == "text_and_image"
        assert gpt56["truncation_policy"] == {"mode": "tokens", "limit": 10_000}
        assert gpt56["default_reasoning_summary"] == "none"
        assert gpt56["reasoning_summary_format"] == "experimental"
        assert gpt56["comp_hash"] == "3000"
        assert gpt56["experimental_supported_tools"] == []
        assert gpt56["max_context_window"] == 872_000
        assert gpt56["max_context_window"] > gpt56["context_window"]
        assert gpt56["service_tiers"] == [
            {"id": "priority", "name": "Fast", "description": "1.5x speed, increased usage"}
        ]
        assert {"edu_plus", "edu_pro", "enterprise_cbp_automation", "sci"} <= set(gpt56["available_in_plans"])
    assert sol["multi_agent_version"] == "v2"
    assert terra["multi_agent_version"] == "v2"
    assert luna["multi_agent_version"] == "v1"
    assert "most capable model yet" in sol["availability_nux"]["message"]
    assert terra["availability_nux"] is None
    assert luna["availability_nux"] is None

    gpt54 = entries["gpt-5.4"]
    assert gpt54["minimal_client_version"] == "0.98.0"
    assert gpt54["max_context_window"] == 1_000_000
    assert set(gpt54["available_in_plans"]) == EXPECTED_CORE_MODEL_PLANS

    mini = entries["gpt-5.4-mini"]
    assert mini["prefer_websockets"] is True
    assert mini["default_verbosity"] == "medium"
    assert mini["minimal_client_version"] == "0.98.0"
    assert {level["effort"] for level in mini["supported_reasoning_levels"]} == {"low", "medium", "high", "xhigh"}

    spark = entries["gpt-5.3-codex-spark"]
    assert spark["context_window"] == 128_000
    assert spark["minimal_client_version"] == "0.100.0"
    assert spark["supported_in_api"] is True

    auto_review = entries["codex-auto-review"]
    assert auto_review["visibility"] == "hide"
    assert auto_review["shell_type"] == "shell_command"
    assert auto_review["max_context_window"] == 1_000_000
    assert auto_review["minimal_client_version"] == "0.98.0"
    assert set(auto_review["available_in_plans"]) == EXPECTED_CORE_MODEL_PLANS
    assert set(entries["gpt-5.3-codex"]["available_in_plans"]) == EXPECTED_CORE_MODEL_PLANS


@pytest.mark.asyncio
async def test_v1_models_excludes_supported_in_api_false_models(async_client):
    registry = get_model_registry()
    models = [
        _make_upstream_model("gpt-5.2"),
        _make_upstream_model("gpt-5.3-codex"),
        _make_upstream_model("gpt-hidden", supported_in_api=False),
    ]
    await registry.update({"plus": models, "pro": models})

    resp = await async_client.get("/v1/models")
    assert resp.status_code == 200
    ids = {item["id"] for item in resp.json()["data"]}
    assert "gpt-5.2" in ids
    assert "gpt-5.3-codex" in ids
    assert "gpt-hidden" not in ids


@pytest.mark.asyncio
async def test_v1_models_includes_supported_model_and_excludes_unsupported_spark_alias(async_client):
    registry = get_model_registry()
    models = [
        _make_upstream_model("gpt-5.3-codex", supported_in_api=False),
        _make_upstream_model("gpt-5.3-codex-spark", supported_in_api=True),
    ]
    await registry.update({"plus": models, "pro": models})

    resp = await async_client.get("/v1/models")
    assert resp.status_code == 200
    ids = {item["id"] for item in resp.json()["data"]}
    assert "gpt-5.3-codex" not in ids
    assert "gpt-5.3-codex-spark" in ids


@pytest.mark.asyncio
async def test_v1_models_filters_openai_compatible_sources_by_api_key_assignment(async_client):
    first_source_id = await _create_model_source(async_client, name="vllm-first", model="vllm-visible")
    await _create_model_source(async_client, name="vllm-second", model="vllm-hidden")

    settings = await async_client.put(
        "/api/settings",
        json={
            "stickyThreadsEnabled": False,
            "preferEarlierResetAccounts": False,
            "totpRequiredOnLogin": False,
            "apiKeyAuthEnabled": True,
        },
    )
    assert settings.status_code == 200

    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "source-scoped-key",
            "assignedSourceIds": [first_source_id],
        },
    )
    assert created.status_code == 200
    assert created.json()["sourceAssignmentScopeEnabled"] is True
    assert created.json()["assignedSourceIds"] == [first_source_id]

    response = await async_client.get(
        "/v1/models",
        headers={"Authorization": f"Bearer {created.json()['key']}"},
    )
    assert response.status_code == 200
    ids = {item["id"] for item in response.json()["data"]}

    assert "vllm-visible" in ids
    assert "vllm-hidden" not in ids

    deleted = await async_client.delete(f"/api/model-sources/{first_source_id}")
    assert deleted.status_code == 204

    listed_keys = await async_client.get("/api/api-keys/")
    assert listed_keys.status_code == 200
    listed_key = next(row for row in listed_keys.json() if row["id"] == created.json()["id"])
    assert listed_key["sourceAssignmentScopeEnabled"] is True
    assert listed_key["assignedSourceIds"] == []

    after_delete = await async_client.get(
        "/v1/models",
        headers={"Authorization": f"Bearer {created.json()['key']}"},
    )
    assert after_delete.status_code == 200
    ids_after_delete = {item["id"] for item in after_delete.json()["data"]}
    assert "vllm-hidden" not in ids_after_delete


@pytest.mark.asyncio
async def test_v1_models_filters_source_models_by_exact_allowlist(async_client):
    await _create_model_source(async_client, name="alias-source", model="gpt-5-high")
    await _create_model_source(async_client, name="plain-source", model="plain-source-model")

    settings = await async_client.put(
        "/api/settings",
        json={
            "stickyThreadsEnabled": False,
            "preferEarlierResetAccounts": False,
            "totpRequiredOnLogin": False,
            "apiKeyAuthEnabled": True,
        },
    )
    assert settings.status_code == 200

    alias_key = await async_client.post(
        "/api/api-keys/",
        json={"name": "exact source alias key", "allowedModels": ["gpt-5-high"]},
    )
    assert alias_key.status_code == 200
    alias_response = await async_client.get(
        "/v1/models",
        headers={"Authorization": f"Bearer {alias_key.json()['key']}"},
    )
    assert alias_response.status_code == 200
    alias_ids = {item["id"] for item in alias_response.json()["data"]}
    assert "gpt-5-high" in alias_ids
    assert "plain-source-model" not in alias_ids

    canonical_key = await async_client.post(
        "/api/api-keys/",
        json={"name": "canonical source alias key", "allowedModels": ["gpt-5"]},
    )
    assert canonical_key.status_code == 200
    canonical_response = await async_client.get(
        "/v1/models",
        headers={"Authorization": f"Bearer {canonical_key.json()['key']}"},
    )
    assert canonical_response.status_code == 200
    canonical_ids = {item["id"] for item in canonical_response.json()["data"]}
    assert "gpt-5-high" not in canonical_ids


@pytest.mark.asyncio
async def test_backend_codex_models_filters_source_models_by_exact_allowlist(async_client):
    await _create_model_source(
        async_client,
        name="codex-alias-source",
        model="gpt-5-high",
        supports_responses=True,
    )
    await _create_model_source(
        async_client,
        name="codex-plain-source",
        model="plain-source-model",
        supports_responses=True,
    )

    settings = await async_client.put(
        "/api/settings",
        json={
            "stickyThreadsEnabled": False,
            "preferEarlierResetAccounts": False,
            "totpRequiredOnLogin": False,
            "apiKeyAuthEnabled": True,
        },
    )
    assert settings.status_code == 200

    alias_key = await async_client.post(
        "/api/api-keys/",
        json={"name": "codex exact source alias key", "allowedModels": ["gpt-5-high"]},
    )
    assert alias_key.status_code == 200
    alias_response = await async_client.get(
        "/backend-api/codex/models",
        headers={"Authorization": f"Bearer {alias_key.json()['key']}"},
    )
    assert alias_response.status_code == 200
    alias_slugs = {item["slug"] for item in alias_response.json()["models"]}
    alias_data_ids = {item["id"] for item in alias_response.json()["data"]}
    assert "gpt-5-high" in alias_slugs
    assert "gpt-5-high" in alias_data_ids
    assert "plain-source-model" not in alias_slugs
    assert "plain-source-model" not in alias_data_ids

    canonical_key = await async_client.post(
        "/api/api-keys/",
        json={"name": "codex canonical source alias key", "allowedModels": ["gpt-5"]},
    )
    assert canonical_key.status_code == 200
    canonical_response = await async_client.get(
        "/backend-api/codex/models",
        headers={"Authorization": f"Bearer {canonical_key.json()['key']}"},
    )
    assert canonical_response.status_code == 200
    canonical_slugs = {item["slug"] for item in canonical_response.json()["models"]}
    canonical_data_ids = {item["id"] for item in canonical_response.json()["data"]}
    assert "gpt-5-high" not in canonical_slugs
    assert "gpt-5-high" not in canonical_data_ids


@pytest.mark.asyncio
async def test_backend_codex_models_includes_only_responses_capable_source_models(async_client):
    await _create_model_source(
        async_client,
        name="codex-source-responses",
        model="external-responses-model",
        supports_responses=True,
    )
    await _create_model_source(
        async_client,
        name="codex-source-chat",
        model="external-chat-only-model",
        supports_responses=False,
    )
    await _create_model_source(
        async_client,
        name="codex-source-non-streaming",
        model="external-non-streaming-responses-model",
        supports_responses=True,
        supports_streaming=False,
    )

    response = await async_client.get("/backend-api/codex/models")
    assert response.status_code == 200
    payload = response.json()
    slugs = {item["slug"] for item in payload["models"]}
    data_ids = {item["id"] for item in payload["data"]}

    assert "external-responses-model" in slugs
    assert "external-responses-model" in data_ids
    assert "external-chat-only-model" not in slugs
    assert "external-chat-only-model" not in data_ids
    assert "external-non-streaming-responses-model" not in slugs
    assert "external-non-streaming-responses-model" not in data_ids

    source_entry = next(item for item in payload["models"] if item["slug"] == "external-responses-model")
    assert "source_id" not in source_entry
    assert "source_kind" not in source_entry


@pytest.mark.asyncio
async def test_backend_codex_models_defaults_source_model_context_window(async_client):
    await _create_model_source(
        async_client,
        name="codex-source-default-context",
        model="external-default-context-model",
        supports_responses=True,
        context_window=None,
    )

    response = await async_client.get("/backend-api/codex/models")

    assert response.status_code == 200
    source_entry = next(item for item in response.json()["models"] if item["slug"] == "external-default-context-model")
    assert source_entry["context_window"] == 128_000
    assert source_entry["shell_type"] == "shell_command"
    assert source_entry["max_context_window"] == 128_000
    assert source_entry["truncation_policy"] == {"mode": "tokens", "limit": 10_000}
    assert source_entry["include_skills_usage_instructions"] is False
    assert source_entry["supports_image_detail_original"] is False
    assert source_entry["supports_search_tool"] is False
    assert source_entry["use_responses_lite"] is False
    assert source_entry["experimental_supported_tools"] == []
    # A streaming Responses source is bridged over HTTP when it lacks native WS.
    assert source_entry["prefer_websockets"] is True


@pytest.mark.parametrize(
    "path",
    [
        "/backend-api/codex/models",
        "/v1/models?client_version=0.156.1",
    ],
)
@pytest.mark.parametrize(
    ("instructions_metadata", "expected"),
    [
        pytest.param(
            {"base_instructions": "Follow the source coding policy.\n  Keep 日本語 comments.\n"},
            "Follow the source coding policy.\n  Keep 日本語 comments.\n",
            id="string",
        ),
        pytest.param({"base_instructions": ""}, "", id="empty"),
        pytest.param({}, "", id="missing"),
        pytest.param({"base_instructions": None}, "", id="null"),
        pytest.param({"base_instructions": {"text": "instructions"}}, "", id="non-string"),
    ],
)
@pytest.mark.asyncio
async def test_codex_catalog_preserves_source_base_instructions(
    async_client,
    path: str,
    instructions_metadata: dict[str, JsonValue],
    expected: str,
):
    model = "external-source-instructions"
    metadata: dict[str, JsonValue] = {
        "tool_mode": "code_mode_only",
        "multi_agent_version": "v2",
        "use_responses_lite": False,
        "experimental_supported_tools": ["custom"],
        **instructions_metadata,
    }
    await _create_model_source(
        async_client,
        name="codex-source-instructions",
        model=model,
        supports_responses=True,
        raw_metadata_json=json.dumps(metadata),
    )

    response = await async_client.get(path)

    assert response.status_code == 200
    entry = next(item for item in response.json()["models"] if item["slug"] == model)
    assert entry["base_instructions"] == expected
    for key in ("tool_mode", "multi_agent_version", "use_responses_lite", "experimental_supported_tools"):
        assert entry[key] == metadata[key]


@pytest.mark.parametrize(
    ("case", "raw_tools", "expected_tools"),
    [
        ("mixed", ["custom", 42, {"type": "bad"}], ["custom"]),
        ("non-list", "custom", []),
    ],
)
@pytest.mark.asyncio
async def test_codex_catalog_sanitizes_invalid_source_tool_metadata(
    async_client,
    case: str,
    raw_tools: JsonValue,
    expected_tools: list[str],
):
    model = f"external-{case}-tool-metadata"
    await _create_model_source(
        async_client,
        name=f"codex-source-{case}-tool-metadata",
        model=model,
        supports_responses=True,
        raw_metadata_json=json.dumps({"experimental_supported_tools": raw_tools}),
    )

    response = await async_client.get("/backend-api/codex/models")

    assert response.status_code == 200
    entry = next(item for item in response.json()["models"] if item["slug"] == model)
    assert entry["experimental_supported_tools"] == expected_tools

    alias_response = await async_client.get(
        "/v1/models",
        params={"client_version": "0.144.3"},
    )
    assert alias_response.status_code == 200
    alias_entry = next(item for item in alias_response.json()["models"] if item["slug"] == model)
    assert alias_entry["experimental_supported_tools"] == expected_tools


@pytest.mark.asyncio
async def test_codex_catalog_preserves_source_multi_agent_metadata(async_client):
    model = "external-multi-agent-model"
    metadata = {
        "base_instructions": "Use the source's coding policy.",
        "tool_mode": "code_mode_only",
        "multi_agent_version": "v2",
        "multi_agent_reasoning_effort": "xhigh",
        "supports_experimental_context": False,
        "supports_reasoning_effort_updates": True,
        "use_responses_lite": True,
        "experimental_supported_tools": ["custom"],
    }
    await _create_model_source(
        async_client,
        name="codex-source-multi-agent-metadata",
        model=model,
        supports_responses=True,
        raw_metadata_json=json.dumps(metadata),
    )

    for path in ("/backend-api/codex/models", "/v1/models?client_version=0.156.1"):
        response = await async_client.get(path)
        assert response.status_code == 200
        entry = next(item for item in response.json()["models"] if item["slug"] == model)
        for key, value in metadata.items():
            assert entry[key] == value


@pytest.mark.parametrize(
    ("case", "raw_policy"),
    [
        ("null", None),
        ("non-object", "tokens"),
        ("missing-limit", {"mode": "tokens"}),
        ("invalid-mode", {"mode": "characters", "limit": 1_234}),
        ("string-limit", {"mode": "tokens", "limit": "4096"}),
        ("limit-overflow", {"mode": "tokens", "limit": 2**63}),
    ],
)
@pytest.mark.asyncio
async def test_codex_catalog_defaults_invalid_source_truncation_policy(
    async_client,
    case: str,
    raw_policy: JsonValue,
):
    model = f"external-{case}-truncation-policy"
    await _create_model_source(
        async_client,
        name=f"codex-source-{case}-truncation-policy",
        model=model,
        supports_responses=True,
        raw_metadata_json=json.dumps({"truncation_policy": raw_policy}),
    )

    response = await async_client.get("/backend-api/codex/models")

    assert response.status_code == 200
    entry = next(item for item in response.json()["models"] if item["slug"] == model)
    assert entry["truncation_policy"] == {"mode": "tokens", "limit": 10_000}

    alias_response = await async_client.get(
        "/v1/models",
        params={"client_version": "0.144.3"},
    )
    assert alias_response.status_code == 200
    alias_entry = next(item for item in alias_response.json()["models"] if item["slug"] == model)
    assert alias_entry["truncation_policy"] == {"mode": "tokens", "limit": 10_000}


@pytest.mark.asyncio
async def test_backend_codex_models_never_exposes_source_request_overrides(async_client):
    await _create_model_source(
        async_client,
        name="codex-source-overrides",
        model="external-overrides-model",
        supports_responses=True,
        raw_metadata_json=json.dumps(
            {
                "source_request_overrides": {"options": {"num_ctx": 32768}, "temperature": 0.2},
                "supports_search_tool": True,
            }
        ),
    )

    response = await async_client.get("/backend-api/codex/models")

    assert response.status_code == 200
    payload = response.json()
    source_entry = next(item for item in payload["models"] if item["slug"] == "external-overrides-model")
    assert "source_request_overrides" not in source_entry
    # Capability metadata still flows through to the client-visible entry.
    assert source_entry["supports_search_tool"] is True
    # The operator override config must not leak anywhere in the catalog payload.
    assert "source_request_overrides" not in response.text


@pytest.mark.asyncio
async def test_backend_codex_models_returns_format1(async_client):
    registry = get_model_registry()
    models = [
        _make_upstream_model(
            "gpt-5.3-codex",
            raw={
                "shell_type": "shell_command",
                "visibility": "list",
                "availability_nux": None,
                "upgrade": {"model": "gpt-5.4", "migration_markdown": "Upgrade!"},
            },
        ),
        _make_upstream_model(
            "gpt-5.2",
            raw={
                "shell_type": "shell_command",
                "visibility": "list",
            },
        ),
    ]
    await registry.update({"plus": models, "pro": models})

    resp = await async_client.get("/backend-api/codex/models")
    assert resp.status_code == 200
    payload = resp.json()
    assert "models" in payload
    assert isinstance(payload["models"], list)
    slugs = {m["slug"] for m in payload["models"]}
    assert {"gpt-5.2", "gpt-5.3-codex"}.issubset(slugs)
    assert payload["object"] == "list"
    data_ids = {m["id"] for m in payload["data"]}
    assert {"gpt-5.2", "gpt-5.3-codex"}.issubset(data_ids)


@pytest.mark.asyncio
async def test_backend_codex_models_unions_service_tiers_across_accounts(async_client):
    # Issue #1100: one account/plan without Fast entitlement must not strip Fast
    # from the shared /backend-api/codex/models catalog.
    registry = get_model_registry()
    fast = _make_upstream_model(
        "gpt-5.5",
        raw={
            "shell_type": "shell_command",
            "visibility": "list",
            "service_tiers": [{"slug": "default"}, {"slug": "fast"}],
            "additional_speed_tiers": ["fast"],
        },
    )
    no_fast = _make_upstream_model(
        "gpt-5.5",
        raw={
            "shell_type": "shell_command",
            "visibility": "list",
            "service_tiers": [{"slug": "default"}],
            "additional_speed_tiers": [],
        },
    )
    # no-Fast plan iterated last; last-writer-wins would drop Fast from the catalog.
    await registry.update({"pro": [fast], "plus": [no_fast]})

    resp = await async_client.get("/backend-api/codex/models")
    assert resp.status_code == 200
    model = next(m for m in resp.json()["models"] if m["slug"] == "gpt-5.5")
    tier_slugs = {t.get("slug") for t in (model.get("service_tiers") or [])}
    assert "fast" in tier_slugs
    assert "fast" in (model.get("additional_speed_tiers") or [])


@pytest.mark.asyncio
async def test_backend_codex_models_filters_unknown_reasoning_efforts(async_client):
    registry = get_model_registry()
    model = replace(
        _make_upstream_model(
            "source-gpt",
            raw={
                "shell_type": "shell_command",
                "visibility": "list",
            },
        ),
        supported_reasoning_levels=tuple(
            ReasoningLevel(effort=effort, description=effort)
            for effort in ("none", "high", "provider-specific", "ultra")
        ),
        default_reasoning_level="provider-specific",
    )
    await registry.update({"plus": [model], "pro": [model]})

    resp = await async_client.get("/backend-api/codex/models")

    assert resp.status_code == 200
    entry = next(m for m in resp.json()["models"] if m["slug"] == "source-gpt")
    assert [level["effort"] for level in entry["supported_reasoning_levels"]] == [
        "none",
        "high",
        "ultra",
    ]
    assert entry["default_reasoning_level"] is None


@pytest.mark.asyncio
async def test_backend_codex_models_advertises_upstream_persistent_effort(async_client):
    # Upstream (2026-12) advertises Persistent for gpt-6.3-astra only; Codex
    # selects it client-side and sends ``reasoning.effort: "disabled"``.
    efforts = ("low", "medium", "high", "xhigh", "max", "ultra", "persistent")
    model_messages: dict[str, JsonValue] = {
        "persistent_instructions": "You are now in persistent mode.",
        "persistent_turn_budget": {"budget_seconds": 86400, "instructions": "Be extremely persistent."},
    }
    astra = replace(
        _make_upstream_model(
            "gpt-6.3-astra",
            raw={"shell_type": "shell_command", "visibility": "list", "model_messages": model_messages},
        ),
        supported_reasoning_levels=tuple(
            ReasoningLevel(effort=effort, description=f"{effort} desc") for effort in efforts
        ),
        default_reasoning_level="low",
    )
    other = _make_upstream_model("gpt-5.5")
    await get_model_registry().update({"plus": [astra, other], "pro": [astra, other]})

    for path in ("/backend-api/codex/models", "/v1/models?client_version=0.179.0"):
        resp = await async_client.get(path)
        assert resp.status_code == 200
        entries = {m["slug"]: m for m in resp.json()["models"]}
        entry = entries["gpt-6.3-astra"]
        assert entry["supported_reasoning_levels"] == [
            {"effort": effort, "description": f"{effort} desc"} for effort in efforts
        ]
        assert entry["default_reasoning_level"] == "low"
        assert entry["model_messages"] == model_messages
        assert [level["effort"] for level in entries["gpt-5.5"]["supported_reasoning_levels"]] == ["medium"]


@pytest.mark.asyncio
async def test_backend_codex_models_does_not_reunion_stale_global_service_tiers(async_client):
    registry = get_model_registry()
    fast = _make_upstream_model(
        "gpt-5.5",
        raw={
            "shell_type": "shell_command",
            "visibility": "list",
            "service_tiers": [{"slug": "default"}, {"slug": "fast"}],
            "additional_speed_tiers": ["fast"],
        },
    )
    no_fast = _make_upstream_model(
        "gpt-5.5",
        raw={
            "shell_type": "shell_command",
            "visibility": "list",
            "service_tiers": [{"slug": "default"}],
            "additional_speed_tiers": [],
        },
    )

    await registry.update({"pro": [fast], "plus": [no_fast]})
    await registry.update({"plus": [no_fast]})

    resp = await async_client.get("/backend-api/codex/models")
    assert resp.status_code == 200
    model = next(m for m in resp.json()["models"] if m["slug"] == "gpt-5.5")
    tier_slugs = {t.get("slug") for t in (model.get("service_tiers") or [])}
    assert "fast" not in tier_slugs
    assert "fast" not in (model.get("additional_speed_tiers") or [])


@pytest.mark.asyncio
async def test_backend_codex_models_data_keeps_only_list_visible_models(async_client):
    registry = get_model_registry()
    models = [
        _make_upstream_model(
            "gpt-visible",
            raw={
                "shell_type": "shell_command",
                "visibility": "list",
            },
        ),
        _make_upstream_model(
            "gpt-hidden",
            raw={
                "shell_type": "shell_command",
                "visibility": "hide",
            },
        ),
    ]
    await registry.update({"plus": models, "pro": models})

    resp = await async_client.get("/backend-api/codex/models")
    assert resp.status_code == 200
    payload = resp.json()
    assert {"gpt-visible", "gpt-hidden"}.issubset({m["slug"] for m in payload["models"]})
    data = {m["id"]: m for m in payload["data"]}
    assert "gpt-visible" in data
    assert "gpt-hidden" not in data
    assert data["gpt-visible"]["object"] == "model"
    assert data["gpt-visible"]["owned_by"] == "codex-lb"


@pytest.mark.asyncio
async def test_backend_codex_models_lists_codex_shell_models_not_supported_in_v1(async_client):
    registry = get_model_registry()
    models = [
        _make_upstream_model(
            "gpt-5.3-codex-spark",
            supported_in_api=False,
            raw={
                "shell_type": "shell_command",
                "visibility": "list",
            },
        ),
    ]
    await registry.update({"pro": models})

    resp = await async_client.get("/backend-api/codex/models")
    assert resp.status_code == 200
    payload = resp.json()
    entries = {m["slug"]: m for m in payload["models"]}

    assert entries["gpt-5.3-codex-spark"]["supported_in_api"] is False
    assert entries["gpt-5.3-codex-spark"]["visibility"] == "list"
    assert "gpt-5.3-codex-spark" not in {m["id"] for m in payload["data"]}


@pytest.mark.asyncio
async def test_backend_codex_models_excludes_unsupported_non_shell_models(async_client):
    registry = get_model_registry()
    models = [
        _make_upstream_model(
            "gpt-internal",
            supported_in_api=False,
            raw={
                "shell_type": "internal",
                "visibility": "list",
            },
        ),
    ]
    await registry.update({"pro": models})

    resp = await async_client.get("/backend-api/codex/models")
    assert resp.status_code == 200
    payload = resp.json()
    assert "gpt-internal" not in {m["slug"] for m in payload["models"]}
    assert "gpt-internal" not in {m["id"] for m in payload["data"]}


@pytest.mark.asyncio
async def test_backend_codex_models_entry_has_upstream_fields(async_client):
    registry = get_model_registry()
    models = [
        _make_upstream_model(
            "gpt-5.3-codex",
            raw={
                "shell_type": "shell_command",
                "visibility": "list",
                "availability_nux": None,
                "upgrade": {"model": "gpt-5.4", "migration_markdown": "Upgrade!"},
                "model_messages": {
                    "instructions_template": "You are a coding assistant.",
                    "instructions_variables": {"personality_default": ""},
                    "approvals": None,
                },
            },
            base_instructions="You are a helpful coding assistant.",
        ),
    ]
    await registry.update({"plus": models, "pro": models})

    resp = await async_client.get("/backend-api/codex/models")
    assert resp.status_code == 200
    entries = resp.json()["models"]
    entry = next(m for m in entries if m["slug"] == "gpt-5.3-codex")

    assert entry["display_name"] == "gpt-5.3-codex"
    assert entry["description"] == "Test model gpt-5.3-codex"
    assert entry["base_instructions"] == "You are a helpful coding assistant."
    assert entry["context_window"] == 272000
    assert entry["supported_in_api"] is True
    assert entry["shell_type"] == "shell_command"
    assert entry["visibility"] == "list"
    assert entry["availability_nux"] is None
    assert entry["upgrade"] == {"model": "gpt-5.4", "migration_markdown": "Upgrade!"}
    assert entry["model_messages"] == {
        "instructions_template": "You are a coding assistant.",
        "instructions_variables": {"personality_default": ""},
        "approvals": None,
    }


@pytest.mark.asyncio
async def test_backend_codex_models_preserves_upstream_visibility(async_client):
    registry = get_model_registry()
    models = [
        _make_upstream_model(
            "gpt-5.3-codex",
            raw={
                "shell_type": "shell_command",
                "visibility": "hide",
            },
        ),
    ]
    await registry.update({"plus": models, "pro": models})

    resp = await async_client.get("/backend-api/codex/models")
    assert resp.status_code == 200
    entries = resp.json()["models"]
    entry = next(m for m in entries if m["slug"] == "gpt-5.3-codex")
    assert entry["visibility"] == "hide"


@pytest.mark.asyncio
async def test_backend_codex_models_filters_disallowed_models(async_client):
    registry = get_model_registry()
    models = [
        _make_upstream_model("gpt-5.2", base_instructions="allowed"),
        _make_upstream_model("gpt-5.3-codex", base_instructions="blocked"),
    ]
    await registry.update({"plus": models, "pro": models})

    enable = await async_client.put(
        "/api/settings",
        json={
            "stickyThreadsEnabled": False,
            "preferEarlierResetAccounts": False,
            "totpRequiredOnLogin": False,
            "apiKeyAuthEnabled": True,
        },
    )
    assert enable.status_code == 200

    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "codex-restricted",
            "allowedModels": ["gpt-5.2"],
        },
    )
    assert created.status_code == 200
    key = created.json()["key"]

    resp = await async_client.get("/backend-api/codex/models", headers={"Authorization": f"Bearer {key}"})
    assert resp.status_code == 200
    entries = resp.json()["models"]
    assert [entry["slug"] for entry in entries] == ["gpt-5.2"]
    assert entries[0]["base_instructions"] == "allowed"


@pytest.mark.asyncio
async def test_backend_codex_models_rewrites_visibility_when_opted_in(async_client):
    registry = get_model_registry()
    models = [
        _make_upstream_model(
            "gpt-5.2",
            raw={
                "shell_type": "shell_command",
                "visibility": "hide",
            },
        ),
        _make_upstream_model(
            "gpt-5.3-codex",
            raw={
                "shell_type": "shell_command",
                "visibility": "list",
            },
        ),
        _make_upstream_model(
            "gpt-hidden",
            supported_in_api=False,
            raw={
                "shell_type": "internal",
                "visibility": "list",
            },
        ),
    ]
    await registry.update({"plus": models, "pro": models})

    enable = await async_client.put(
        "/api/settings",
        json={
            "stickyThreadsEnabled": False,
            "preferEarlierResetAccounts": False,
            "totpRequiredOnLogin": False,
            "apiKeyAuthEnabled": True,
        },
    )
    assert enable.status_code == 200

    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "codex-visibility",
            "allowedModels": ["gpt-5.2", "gpt-hidden"],
            "applyToCodexModel": True,
        },
    )
    assert created.status_code == 200
    key = created.json()["key"]

    resp = await async_client.get("/backend-api/codex/models", headers={"Authorization": f"Bearer {key}"})
    assert resp.status_code == 200

    entries = {entry["slug"]: entry for entry in resp.json()["models"]}
    assert {"gpt-5.2", "gpt-5.3-codex"}.issubset(entries)
    assert "gpt-hidden" not in entries
    assert entries["gpt-5.2"]["visibility"] == "list"
    assert entries["gpt-5.3-codex"]["visibility"] == "hide"


@pytest.mark.asyncio
async def test_backend_codex_models_visibility_allowlist_respects_enforced_model(async_client):
    registry = get_model_registry()
    models = [
        _make_upstream_model(
            "gpt-5.2",
            raw={
                "shell_type": "shell_command",
                "visibility": "list",
            },
        ),
        _make_upstream_model(
            "gpt-5.3-codex",
            raw={
                "shell_type": "shell_command",
                "visibility": "hide",
            },
        ),
    ]
    await registry.update({"plus": models, "pro": models})

    enable = await async_client.put(
        "/api/settings",
        json={
            "stickyThreadsEnabled": False,
            "preferEarlierResetAccounts": False,
            "totpRequiredOnLogin": False,
            "apiKeyAuthEnabled": True,
        },
    )
    assert enable.status_code == 200

    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "codex-visibility-enforced",
            "allowedModels": ["gpt-5.2", "gpt-5.3-codex"],
            "applyToCodexModel": True,
            "enforcedModel": "gpt-5.3-codex",
        },
    )
    assert created.status_code == 200
    key = created.json()["key"]

    resp = await async_client.get("/backend-api/codex/models", headers={"Authorization": f"Bearer {key}"})
    assert resp.status_code == 200

    entries = {entry["slug"]: entry for entry in resp.json()["models"]}
    assert {"gpt-5.2", "gpt-5.3-codex"}.issubset(entries)
    assert entries["gpt-5.2"]["visibility"] == "hide"
    assert entries["gpt-5.3-codex"]["visibility"] == "list"


@pytest.mark.asyncio
async def test_model_catalogs_canonicalize_enforced_model_alias(async_client):
    registry = get_model_registry()
    models = [
        _make_upstream_model(
            "gpt-5.2",
            raw={
                "shell_type": "shell_command",
                "visibility": "list",
            },
        ),
        _make_upstream_model(
            "gpt-5.4-mini",
            raw={
                "shell_type": "shell_command",
                "visibility": "hide",
            },
        ),
    ]
    await registry.update({"plus": models, "pro": models})

    enable = await async_client.put(
        "/api/settings",
        json={
            "stickyThreadsEnabled": False,
            "preferEarlierResetAccounts": False,
            "totpRequiredOnLogin": False,
            "apiKeyAuthEnabled": True,
        },
    )
    assert enable.status_code == 200

    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "catalog-enforced-alias",
            "allowedModels": ["gpt-5.4-mini-high"],
            "applyToCodexModel": True,
            "enforcedModel": "gpt-5.4-mini-high",
        },
    )
    assert created.status_code == 200
    key = created.json()["key"]

    v1_resp = await async_client.get("/v1/models", headers={"Authorization": f"Bearer {key}"})
    assert v1_resp.status_code == 200
    assert [entry["id"] for entry in v1_resp.json()["data"]] == ["gpt-5.4-mini"]

    codex_resp = await async_client.get("/backend-api/codex/models", headers={"Authorization": f"Bearer {key}"})
    assert codex_resp.status_code == 200
    entries = {entry["slug"]: entry for entry in codex_resp.json()["models"]}
    assert {"gpt-5.2", "gpt-5.4-mini"}.issubset(entries)
    assert entries["gpt-5.2"]["visibility"] == "hide"
    assert entries["gpt-5.4-mini"]["visibility"] == "list"


@pytest.mark.asyncio
async def test_backend_codex_models_preserves_original_flow_without_allowlist(async_client):
    registry = get_model_registry()
    models = [
        _make_upstream_model(
            "gpt-5.2",
            raw={
                "shell_type": "shell_command",
                "visibility": "hide",
            },
        ),
        _make_upstream_model(
            "gpt-5.3-codex",
            raw={
                "shell_type": "shell_command",
                "visibility": "list",
            },
        ),
    ]
    await registry.update({"plus": models, "pro": models})

    enable = await async_client.put(
        "/api/settings",
        json={
            "stickyThreadsEnabled": False,
            "preferEarlierResetAccounts": False,
            "totpRequiredOnLogin": False,
            "apiKeyAuthEnabled": True,
        },
    )
    assert enable.status_code == 200

    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "codex-visibility-no-allowlist",
            "applyToCodexModel": True,
        },
    )
    assert created.status_code == 200
    key = created.json()["key"]

    resp = await async_client.get("/backend-api/codex/models", headers={"Authorization": f"Bearer {key}"})
    assert resp.status_code == 200

    entries = {entry["slug"]: entry for entry in resp.json()["models"]}
    assert {"gpt-5.2", "gpt-5.3-codex"}.issubset(entries)
    assert entries["gpt-5.2"]["visibility"] == "hide"
    assert entries["gpt-5.3-codex"]["visibility"] == "list"


@pytest.mark.asyncio
async def test_backend_codex_models_keeps_supported_in_api_false_entries_out_of_data(async_client):
    registry = get_model_registry()
    models = [
        _make_upstream_model("gpt-5.2"),
        _make_upstream_model("gpt-5.3-codex"),
        _make_upstream_model(
            "gpt-5.3-codex-spark",
            supported_in_api=False,
            raw={
                "shell_type": "shell_command",
                "visibility": "list",
            },
        ),
    ]
    await registry.update({"plus": models, "pro": models})

    resp = await async_client.get("/backend-api/codex/models")
    assert resp.status_code == 200
    slugs = {m["slug"] for m in resp.json()["models"]}
    assert "gpt-5.2" in slugs
    assert "gpt-5.3-codex" in slugs
    assert "gpt-5.3-codex-spark" in slugs
    assert "gpt-5.3-codex-spark" not in {m["id"] for m in resp.json()["data"]}


@pytest.mark.asyncio
async def test_backend_codex_models_uses_bootstrap_models_when_registry_not_populated(async_client):
    registry = get_model_registry()
    registry._snapshot = None
    resp = await async_client.get("/backend-api/codex/models")
    assert resp.status_code == 200
    payload = resp.json()
    slugs = {item["slug"] for item in payload["models"]}
    assert slugs == BOOTSTRAP_MODEL_SLUGS
    data_ids = {item["id"] for item in payload["data"]}
    assert data_ids.issubset(BOOTSTRAP_MODEL_SLUGS)
    assert data_ids
    assert "gpt-5.5-pro" not in slugs
    assert all(not slug.startswith("gpt-image-") for slug in slugs)


@pytest.mark.asyncio
async def test_source_models_are_listed_after_subscription_models_in_slug_order(async_client):
    registry = get_model_registry()
    # Upstream priority order is the reverse of the alphabetical order.
    subscriptions = [
        replace(_make_upstream_model("gpt-6.1-sol"), priority=1),
        replace(_make_upstream_model("gpt-6-astra"), priority=2),
    ]
    await registry.update({"plus": subscriptions, "pro": subscriptions})
    for name, model in (("src-vip", "vip/b"), ("src-zeta", "Zeta/z"), ("src-hole", "Hole/a"), ("src-http", "http/c")):
        await _create_model_source(async_client, name=name, model=model, supports_responses=True)
    expected_order = ["gpt-6-astra", "gpt-6.1-sol", "Hole/a", "http/c", "vip/b", "Zeta/z"]

    codex = await async_client.get("/backend-api/codex/models")
    v1 = await async_client.get("/v1/models")
    dashboard = await async_client.get("/api/models")
    assert codex.status_code == 200
    assert v1.status_code == 200
    assert dashboard.status_code == 200

    visible = [item for item in codex.json()["models"] if item["visibility"] == "list"]
    by_priority = sorted(visible, key=lambda item: item["priority"])
    assert [item["slug"] for item in by_priority] == expected_order
    assert [item["priority"] for item in by_priority[:2]] == [1, 2]
    for listed in (
        [item["slug"] for item in visible],
        [item["id"] for item in v1.json()["data"]],
    ):
        assert listed == expected_order
    # The dashboard also lists the image adapter models, which belong to the codex-lb group.
    images = sorted(SUPPORTED_IMAGE_MODELS)
    assert [item["id"] for item in dashboard.json()["models"]] == expected_order[:2] + images + expected_order[2:]
    assert registry.get_models_with_fallback()["gpt-6-astra"].priority == 2


@pytest.mark.asyncio
async def test_model_sets_are_consistent_across_api_endpoints(async_client):
    registry = get_model_registry()
    models = [
        _make_upstream_model("gpt-5.2"),
        _make_upstream_model("gpt-5.3-codex"),
        _make_upstream_model(
            "gpt-hidden",
            supported_in_api=False,
            raw={
                "shell_type": "internal",
                "visibility": "list",
            },
        ),
    ]
    await registry.update({"plus": models, "pro": models})

    dashboard = await async_client.get("/api/models")
    v1 = await async_client.get("/v1/models")
    codex = await async_client.get("/backend-api/codex/models")

    assert dashboard.status_code == 200
    assert v1.status_code == 200
    assert codex.status_code == 200

    dashboard_ids = {item["id"] for item in dashboard.json()["models"]}
    v1_ids = {item["id"] for item in v1.json()["data"]}
    codex_slugs = {item["slug"] for item in codex.json()["models"]}
    assert "gpt-hidden" not in dashboard_ids
    assert "gpt-hidden" not in v1_ids
    assert "gpt-hidden" not in codex_slugs
    assert dashboard_ids == v1_ids | IMAGE_MODEL_SLUGS
    assert v1_ids.issubset(codex_slugs)
    assert IMAGE_MODEL_SLUGS.isdisjoint(v1_ids | codex_slugs)


@pytest.mark.asyncio
@pytest.mark.parametrize("catalog_state", ["bootstrap", "refreshed", "empty"])
async def test_dashboard_models_includes_images_independently_of_registry(async_client, monkeypatch, catalog_state):
    registry = get_model_registry()
    if catalog_state == "bootstrap":
        registry._snapshot = None
    elif catalog_state == "refreshed":
        await registry.update({"plus": [_make_upstream_model("gpt-5.2")]})
    else:
        monkeypatch.setattr(registry, "get_models_with_fallback", lambda: {})

    response = await async_client.get("/api/models")

    assert response.status_code == 200
    models = response.json()["models"]
    ids = [entry["id"] for entry in models]
    assert IMAGE_MODEL_SLUGS.issubset(ids)
    for model_id in IMAGE_MODEL_SLUGS:
        assert ids.count(model_id) == 1
        assert next(entry for entry in models if entry["id"] == model_id) == {
            "id": model_id,
            "name": model_id,
            "sourceOnly": False,
            "imageOnly": True,
            "supportedReasoningEfforts": [],
            "defaultReasoningEffort": None,
        }
    if catalog_state == "bootstrap":
        assert "gpt-5.6-sol" in ids
    elif catalog_state == "refreshed":
        assert "gpt-5.2" in ids


@pytest.mark.asyncio
@pytest.mark.parametrize("supported_in_api", [True, False])
@pytest.mark.parametrize(
    "model_id", ["gpt-image-2", "gpt-image-2.5-sunburst", "gpt-image-2.5-flare", "gpt-image-2.6-sunburst"]
)
async def test_dashboard_image_models_deduplicate_registry_and_sources(async_client, supported_in_api, model_id):
    registry = get_model_registry()
    model = replace(
        _make_upstream_model(model_id, supported_in_api=supported_in_api),
        display_name="Catalog image model",
    )
    await registry.update({"plus": [model]})
    await _create_model_source(async_client, name="duplicate-image-source", model=model_id)
    await _create_model_source(async_client, name="adapter-image-source", model="gpt-image-1")
    await _create_model_source(async_client, name="other-source", model="custom-source-model")

    response = await async_client.get("/api/models")

    assert response.status_code == 200
    models = response.json()["models"]
    ids = [entry["id"] for entry in models]
    assert len(ids) == len(set(ids))
    assert IMAGE_MODEL_SLUGS.issubset(ids)
    image_model = next(entry for entry in models if entry["id"] == model_id)
    assert image_model["sourceOnly"] is False
    assert image_model.get("imageOnly", False) is not supported_in_api
    assert image_model["name"] == ("Catalog image model" if supported_in_api else model_id)
    assert image_model["supportedReasoningEfforts"] == (["medium"] if supported_in_api else [])
    assert image_model["defaultReasoningEffort"] == ("medium" if supported_in_api else None)
    assert next(entry for entry in models if entry["id"] == "gpt-image-1")["sourceOnly"] is False
    assert next(entry for entry in models if entry["id"] == "custom-source-model")["sourceOnly"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("initial_model", "updated_model"),
    [("gpt-image-2", "gpt-image-1-mini"), ("gpt-image-2.5-sunburst", "gpt-image-2.5-flare")],
)
async def test_dashboard_image_model_allowlist_persists_on_create_and_edit(async_client, initial_model, updated_model):
    models = await async_client.get("/api/models")
    assert models.status_code == 200
    assert IMAGE_MODEL_SLUGS.issubset(entry["id"] for entry in models.json()["models"])

    created = await async_client.post("/api/api-keys/", json={"name": "Images only", "allowedModels": [initial_model]})
    assert created.status_code == 200
    key_id = created.json()["id"]
    assert created.json()["allowedModels"] == [initial_model]

    updated = await async_client.patch(f"/api/api-keys/{key_id}", json={"allowedModels": [updated_model]})
    assert updated.status_code == 200
    assert updated.json()["allowedModels"] == [updated_model]
    listed = await async_client.get("/api/api-keys/")
    assert listed.status_code == 200
    key = next(entry for entry in listed.json() if entry["id"] == key_id)
    assert key["allowedModels"] == [updated_model]


@pytest.mark.asyncio
async def test_dashboard_models_exposes_extended_reasoning_efforts(async_client):
    registry = get_model_registry()
    models = [
        _make_upstream_model(
            "gpt-5.6-sol",
            raw={
                "shell_type": "shell_command",
                "visibility": "list",
            },
        )
    ]
    models[0] = replace(
        models[0],
        supported_reasoning_levels=tuple(
            ReasoningLevel(effort=effort, description=effort)
            for effort in ("low", "medium", "high", "xhigh", "max", "ultra")
        ),
        default_reasoning_level="low",
    )
    await registry.update({"plus": models, "pro": models})

    response = await async_client.get("/api/models")

    assert response.status_code == 200
    model = next(item for item in response.json()["models"] if item["id"] == "gpt-5.6-sol")
    assert model["supportedReasoningEfforts"] == ["low", "medium", "high", "xhigh", "max", "ultra"]
    assert model["defaultReasoningEffort"] == "low"


@pytest.mark.asyncio
async def test_model_context_window_override(async_client, monkeypatch):
    registry = get_model_registry()
    models = [_make_upstream_model("gpt-5.4")]
    await registry.update({"pro": models})

    from app.core.config.settings import get_settings
    from app.modules.proxy import api as proxy_api_module

    original_settings = get_settings()
    patched = original_settings.model_copy(update={"model_context_window_overrides": {"gpt-5.4": 515000}})
    monkeypatch.setattr(proxy_api_module, "get_settings", lambda: patched)

    # /backend-api/codex/models
    resp = await async_client.get("/backend-api/codex/models")
    assert resp.status_code == 200
    entry = next(m for m in resp.json()["models"] if m["slug"] == "gpt-5.4")
    assert entry["context_window"] == 515000

    # /v1/models
    resp_v1 = await async_client.get("/v1/models")
    assert resp_v1.status_code == 200
    v1_entry = next(m for m in resp_v1.json()["data"] if m["id"] == "gpt-5.4")
    metadata = v1_entry["metadata"]
    assert metadata["context_window"] == 515000
    # An explicit operator override is the reported input budget too: generic
    # OpenAI-compatible clients read `context_length`/`contextLength` and would
    # otherwise cap themselves at the un-overridden upstream window.
    assert metadata["input_context_window"] == 515000
    assert v1_entry["capabilities"]["context_length"] == 515000
    assert v1_entry["contextLength"] == 515000
    assert v1_entry["context_length"] == 515000


@pytest.mark.asyncio
async def test_model_context_window_override_clamped_to_max_context_window(async_client, monkeypatch):
    registry = get_model_registry()
    models = [_make_upstream_model("gpt-5.4", raw=_raw_with_max_context_window(872_000))]
    await registry.update({"pro": models})

    from app.core.config.settings import get_settings
    from app.modules.proxy import api as proxy_api_module

    patched = get_settings().model_copy(update={"model_context_window_overrides": {"gpt-5.4": 1_000_000}})
    monkeypatch.setattr(proxy_api_module, "get_settings", lambda: patched)

    resp_v1 = await async_client.get("/v1/models")
    assert resp_v1.status_code == 200
    v1_entry = next(m for m in resp_v1.json()["data"] if m["id"] == "gpt-5.4")

    # The reported input budget never exceeds the upstream-declared ceiling, and
    # `metadata.context_window` reports the same clamped value: the override is
    # resolved once, so the clamp cannot reintroduce a dual-budget split.
    assert v1_entry["metadata"]["context_window"] == 872_000
    assert v1_entry["metadata"]["input_context_window"] == 872_000
    assert v1_entry["capabilities"]["context_length"] == 872_000
    assert v1_entry["contextLength"] == 872_000
    assert v1_entry["context_length"] == 872_000

    # The Codex-native catalog shares the same single resolution.
    resp_codex = await async_client.get("/backend-api/codex/models")
    assert resp_codex.status_code == 200
    native_entry = next(m for m in resp_codex.json()["models"] if m["slug"] == "gpt-5.4")
    assert native_entry["context_window"] == 872_000
    assert native_entry["max_context_window"] == 872_000


@pytest.mark.asyncio
async def test_model_context_window_override_applies_to_codex_models_data_alias(async_client, monkeypatch):
    registry = get_model_registry()
    models = [_make_upstream_model("gpt-5.4")]
    await registry.update({"pro": models})

    from app.core.config.settings import get_settings
    from app.modules.proxy import api as proxy_api_module

    patched = get_settings().model_copy(update={"model_context_window_overrides": {"gpt-5.4": 515_000}})
    monkeypatch.setattr(proxy_api_module, "get_settings", lambda: patched)

    # The OpenAI-compatible `data` alias on /backend-api/codex/models is built
    # from the same list-item shape as /v1/models, so the override reaches its
    # context_length-family fields too (pinned: both views advertise one budget).
    resp = await async_client.get("/backend-api/codex/models")
    assert resp.status_code == 200
    payload = resp.json()
    native_entry = next(m for m in payload["models"] if m["slug"] == "gpt-5.4")
    assert native_entry["context_window"] == 515_000
    alias_item = next(m for m in payload["data"] if m["id"] == "gpt-5.4")
    assert alias_item["metadata"]["context_window"] == 515_000
    assert alias_item["metadata"]["input_context_window"] == 515_000
    assert alias_item["capabilities"]["context_length"] == 515_000
    assert alias_item["contextLength"] == 515_000
    assert alias_item["context_length"] == 515_000


@pytest.mark.asyncio
async def test_model_context_window_no_override(async_client):
    registry = get_model_registry()
    models = [_make_upstream_model("gpt-5.4")]
    await registry.update({"pro": models})

    resp = await async_client.get("/backend-api/codex/models")
    assert resp.status_code == 200
    entry = next(m for m in resp.json()["models"] if m["slug"] == "gpt-5.4")
    assert entry["context_window"] == 272000


def _raw_with_max_context_window(max_context_window: int) -> dict[str, JsonValue]:
    return {
        "shell_type": "shell_command",
        "visibility": "list",
        "max_context_window": max_context_window,
        "auto_compact_token_limit": None,
    }


@pytest.mark.asyncio
async def test_v1_models_reports_backend_context_window(async_client):
    registry = get_model_registry()
    models = [
        _make_upstream_model("gpt-6-astra", raw=_raw_with_max_context_window(872_000)),
        _make_upstream_model("gpt-6-sol", raw=_raw_with_max_context_window(872_000)),
        _make_upstream_model("gpt-6-luna", raw=_raw_with_max_context_window(872_000)),
        _make_upstream_model("gpt-6.1-sol", raw=_raw_with_max_context_window(872_000)),
        _make_upstream_model("gpt-5.4", raw=_raw_with_max_context_window(1_000_000)),
        _make_upstream_model("gpt-5.5", raw=_raw_with_max_context_window(272_000)),
        _make_upstream_model("gpt-5.4-mini", raw=_raw_with_max_context_window(272_000)),
        _make_upstream_model("gpt-5.3-codex", raw=_raw_with_max_context_window(272_000)),
    ]
    await registry.update({"pro": models})

    resp_v1 = await async_client.get("/v1/models")
    assert resp_v1.status_code == 200
    metadata_by_id = {item["id"]: item["metadata"] for item in resp_v1.json()["data"]}

    for slug in (
        "gpt-6-astra",
        "gpt-6-sol",
        "gpt-6-luna",
        "gpt-6.1-sol",
        "gpt-5.4",
        "gpt-5.5",
        "gpt-5.4-mini",
        "gpt-5.3-codex",
    ):
        metadata = metadata_by_id[slug]
        assert metadata["context_window"] == 272_000
        assert metadata["input_context_window"] == 272_000
        assert metadata["max_output_tokens"] == 128_000
        entry = next(item for item in resp_v1.json()["data"] if item["id"] == slug)
        assert entry["api_types"] == ["chat_completions"]
        assert entry["capabilities"]["context_length"] == 272_000
        assert entry["capabilities"]["max_output_tokens"] == 128_000
        assert entry["capabilities"]["supports_reasoning"] is True
        assert entry["capabilities"]["supportsImages"] is True
        assert entry["capabilities"]["supports_images"] is True
        assert entry["capabilities"]["supports_vision"] is True
        assert entry["capabilities"]["supports_tool_use"] is True
        assert entry["capabilities"]["supports_streaming"] is True
        assert entry["capabilities"]["output_modalities"] == ["text"]
        assert entry["contextLength"] == 272_000
        assert entry["context_length"] == 272_000
        assert entry["maxOutputTokens"] == 128_000
        assert entry["max_output_tokens"] == 128_000

    resp_codex = await async_client.get("/backend-api/codex/models")
    assert resp_codex.status_code == 200
    codex_by_slug = {item["slug"]: item for item in resp_codex.json()["models"]}
    assert codex_by_slug["gpt-5.4"]["context_window"] == 272_000
    assert codex_by_slug["gpt-5.4"]["max_context_window"] == 1_000_000
    assert codex_by_slug["gpt-5.5"]["context_window"] == 272_000
    assert codex_by_slug["gpt-5.5"]["max_context_window"] == 272_000


@pytest.mark.asyncio
async def test_v1_models_prefers_raw_max_output_tokens_over_slug_fallback(async_client):
    registry = get_model_registry()
    raw = _raw_with_max_context_window(872_000)
    raw["max_output_tokens"] = 96_000
    models = [_make_upstream_model("gpt-6-sol", raw=raw)]
    await registry.update({"pro": models})

    resp = await async_client.get("/v1/models")
    assert resp.status_code == 200
    entry = next(item for item in resp.json()["data"] if item["id"] == "gpt-6-sol")
    assert entry["metadata"]["max_output_tokens"] == 96_000
    assert entry["capabilities"]["max_output_tokens"] == 96_000
    assert entry["maxOutputTokens"] == 96_000
    assert entry["max_output_tokens"] == 96_000


@pytest.mark.asyncio
async def test_v1_models_exposes_speed_tier_metadata(async_client):
    registry = get_model_registry()
    models = [
        _make_upstream_model(
            "gpt-5.5",
            raw={
                "additional_speed_tiers": ["fast"],
                "default_service_tier": "priority",
                "service_tiers": [
                    {
                        "id": "priority",
                        "name": "Fast",
                        "description": "1.5x speed, increased usage",
                    }
                ],
            },
        )
    ]
    await registry.update({"pro": models})

    resp = await async_client.get("/v1/models")
    assert resp.status_code == 200
    entry = next(item for item in resp.json()["data"] if item["id"] == "gpt-5.5")
    metadata = entry["metadata"]

    assert metadata["additional_speed_tiers"] == ["fast"]
    assert metadata["default_service_tier"] == "priority"
    assert metadata["service_tiers"] == [
        {
            "id": "priority",
            "name": "Fast",
            "description": "1.5x speed, increased usage",
        }
    ]


@pytest.mark.asyncio
async def test_v1_models_omits_speed_tier_metadata_when_upstream_omits_it(async_client):
    registry = get_model_registry()
    models = [_make_upstream_model("gpt-5.5")]
    await registry.update({"pro": models})

    resp = await async_client.get("/v1/models")
    assert resp.status_code == 200
    entry = next(item for item in resp.json()["data"] if item["id"] == "gpt-5.5")
    metadata = entry["metadata"]

    assert "additional_speed_tiers" not in metadata
    assert "default_service_tier" not in metadata
    assert "service_tiers" not in metadata


@pytest.mark.asyncio
async def test_v1_models_does_not_promote_raw_max_context_window(async_client):
    registry = get_model_registry()
    models = [_make_upstream_model("gpt-custom", raw=_raw_with_max_context_window(900_000))]
    await registry.update({"pro": models})

    resp = await async_client.get("/v1/models")
    assert resp.status_code == 200
    entry = next(item for item in resp.json()["data"] if item["id"] == "gpt-custom")

    assert entry["metadata"]["context_window"] == 272_000
    assert entry["metadata"]["input_context_window"] == 272_000
    assert entry["metadata"].get("max_output_tokens") is None


@pytest.mark.asyncio
async def test_codex_catalog_hides_last_known_metadata_omitted_by_live_refresh(async_client):
    registry = get_model_registry()
    sol = _make_upstream_model(
        "gpt-5.6-sol",
        base_instructions="full live sol instructions",
        raw={
            "shell_type": "shell_command",
            "visibility": "list",
            "use_responses_lite": True,
        },
    )
    terra = _make_upstream_model("gpt-5.6-terra")
    await registry.update({"plus": [sol, terra]})
    await registry.update({"plus": [terra]})

    codex_resp = await async_client.get(
        "/backend-api/codex/models",
        params={"client_version": "0.144.1"},
    )
    assert codex_resp.status_code == 200
    entries = {item["slug"]: item for item in codex_resp.json()["models"]}
    assert entries["gpt-5.6-sol"]["visibility"] == "hide"
    assert entries["gpt-5.6-sol"]["base_instructions"] == "full live sol instructions"
    assert entries["gpt-5.6-sol"]["use_responses_lite"] is True
    assert entries["gpt-5.6-terra"]["visibility"] == "list"

    v1_resp = await async_client.get("/v1/models")
    assert v1_resp.status_code == 200
    assert "gpt-5.6-sol" not in {item["id"] for item in v1_resp.json()["data"]}


@pytest.mark.asyncio
async def test_codex_catalog_completes_required_fields_for_hidden_bootstrap_metadata(async_client):
    registry = get_model_registry()
    live_sol = _make_upstream_model(
        "gpt-5.6-sol",
        raw={
            "shell_type": "shell_command",
            "visibility": "list",
            "truncation_policy": {"mode": "tokens", "limit": 4_096, "future_setting": "preserved"},
            "experimental_supported_tools": ["live-tool"],
        },
    )
    await registry.update({"pro": [live_sol]})
    registry_state = await registry.export_state()
    legacy_metadata = dict(registry_state.metadata_models or {})
    legacy_raw: dict[str, JsonValue] = {
        "shell_type": "shell_command",
        "visibility": "list",
        "availability_nux": None,
    }
    legacy_metadata["gpt-5.2"] = _make_upstream_model("gpt-5.2", raw=legacy_raw)
    legacy_metadata["gpt-5.3-codex"] = _make_upstream_model("gpt-5.3-codex", raw=legacy_raw)
    await registry.import_state(
        ModelRegistryExport(snapshot=registry_state.snapshot, metadata_models=legacy_metadata),
        content_hash="legacy-metadata-without-required-fields",
    )

    response = await async_client.get(
        "/backend-api/codex/models",
        params={"client_version": "0.144.3"},
    )

    assert response.status_code == 200
    entries = {entry["slug"]: entry for entry in response.json()["models"]}
    assert entries["gpt-5.2"]["visibility"] == "hide"
    assert entries["gpt-5.2"]["truncation_policy"] == {"mode": "bytes", "limit": 10_000}
    assert entries["gpt-5.2"]["experimental_supported_tools"] == []
    assert entries["gpt-5.3-codex"]["visibility"] == "hide"
    assert entries["gpt-5.3-codex"]["truncation_policy"] == {"mode": "tokens", "limit": 10_000}
    assert entries["gpt-5.3-codex"]["experimental_supported_tools"] == []
    assert entries["gpt-5.6-sol"]["truncation_policy"] == {
        "mode": "tokens",
        "limit": 4_096,
        "future_setting": "preserved",
    }
    assert entries["gpt-5.6-sol"]["experimental_supported_tools"] == ["live-tool"]

    alias_response = await async_client.get(
        "/v1/models",
        params={"client_version": "0.144.3"},
    )
    assert alias_response.status_code == 200
    assert alias_response.json() == response.json()


@pytest.mark.asyncio
async def test_source_model_shadows_retained_metadata_with_the_same_slug(async_client):
    registry = get_model_registry()
    sol = _make_upstream_model("gpt-5.6-sol", base_instructions="retained subscription metadata")
    terra = _make_upstream_model("gpt-5.6-terra")
    await registry.update({"plus": [sol, terra]})
    await registry.update({"plus": [terra]})
    await _create_model_source(
        async_client,
        name="live-sol-source",
        model="gpt-5.6-sol",
        supports_responses=True,
    )

    settings = await async_client.put(
        "/api/settings",
        json={
            "stickyThreadsEnabled": False,
            "preferEarlierResetAccounts": False,
            "totpRequiredOnLogin": False,
            "apiKeyAuthEnabled": True,
        },
    )
    assert settings.status_code == 200
    created = await async_client.post(
        "/api/api-keys/",
        json={"name": "exact live sol source", "allowedModels": ["gpt-5.6-sol"]},
    )
    assert created.status_code == 200

    response = await async_client.get(
        "/backend-api/codex/models",
        headers={"Authorization": f"Bearer {created.json()['key']}"},
    )
    assert response.status_code == 200
    entries = [item for item in response.json()["models"] if item["slug"] == "gpt-5.6-sol"]
    assert len(entries) == 1
    assert entries[0]["visibility"] == "list"
    assert "gpt-5.6-sol" in {item["id"] for item in response.json()["data"]}


@pytest.mark.asyncio
async def test_filtered_same_slug_source_does_not_hide_allowed_retained_metadata(async_client):
    registry = get_model_registry()
    sol = _make_upstream_model("gpt-5.6-sol", base_instructions="retained subscription metadata")
    terra = _make_upstream_model("gpt-5.6-terra")
    await registry.update({"plus": [sol, terra]})
    await registry.update({"plus": [terra]})
    await _create_model_source(
        async_client,
        name="filtered-live-sol-source",
        model="gpt-5.6-sol",
        supports_responses=True,
    )

    settings = await async_client.put(
        "/api/settings",
        json={
            "stickyThreadsEnabled": False,
            "preferEarlierResetAccounts": False,
            "totpRequiredOnLogin": False,
            "apiKeyAuthEnabled": True,
        },
    )
    assert settings.status_code == 200
    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "canonical retained sol alias",
            "allowedModels": ["gpt-5.6-sol-extra-high-fast"],
        },
    )
    assert created.status_code == 200

    response = await async_client.get(
        "/backend-api/codex/models",
        headers={"Authorization": f"Bearer {created.json()['key']}"},
    )
    assert response.status_code == 200
    entries = [item for item in response.json()["models"] if item["slug"] == "gpt-5.6-sol"]
    assert len(entries) == 1
    assert entries[0]["visibility"] == "hide"
    assert entries[0]["base_instructions"] == "retained subscription metadata"
    assert "gpt-5.6-sol" not in {item["id"] for item in response.json()["data"]}


@pytest.mark.asyncio
async def test_raw_hidden_same_slug_source_does_not_shadow_retained_metadata(async_client):
    registry = get_model_registry()
    sol = _make_upstream_model(
        "gpt-5.6-sol",
        base_instructions="retained sol metadata",
        raw={"use_responses_lite": True},
    )
    terra = _make_upstream_model("gpt-5.6-terra")
    await registry.update({"plus": [sol, terra]})
    await registry.update({"plus": [terra]})
    await _create_model_source(
        async_client,
        name="raw-hidden-same-slug-sol-source",
        model="gpt-5.6-sol",
        supports_responses=True,
        raw_metadata_json=json.dumps({"visibility": "hide", "use_responses_lite": False}),
    )
    enable = await async_client.put(
        "/api/settings",
        json={
            "stickyThreadsEnabled": False,
            "preferEarlierResetAccounts": False,
            "totpRequiredOnLogin": False,
            "apiKeyAuthEnabled": True,
        },
    )
    assert enable.status_code == 200
    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "raw-hidden-source-codex-visibility",
            "allowedModels": ["gpt-5.6-sol"],
            "applyToCodexModel": True,
        },
    )
    assert created.status_code == 200

    response = await async_client.get(
        "/backend-api/codex/models",
        headers={"Authorization": f"Bearer {created.json()['key']}"},
    )

    assert response.status_code == 200
    entries = {item["slug"]: item for item in response.json()["models"]}
    assert entries["gpt-5.6-sol"]["visibility"] == "hide"
    assert entries["gpt-5.6-sol"]["base_instructions"] == "retained sol metadata"
    assert entries["gpt-5.6-sol"]["use_responses_lite"] is True
    assert "gpt-5.6-sol" not in {item["id"] for item in response.json()["data"]}


@pytest.mark.asyncio
async def test_list_visible_same_slug_source_wins_over_earlier_hidden_source(async_client):
    registry = get_model_registry()
    sol = _make_upstream_model("gpt-5.6-sol", base_instructions="retained sol metadata")
    terra = _make_upstream_model("gpt-5.6-terra")
    await registry.update({"plus": [sol, terra]})
    await registry.update({"plus": [terra]})
    await _create_model_source(
        async_client,
        name="first-hidden-same-slug-source",
        model="gpt-5.6-sol",
        supports_responses=True,
        raw_metadata_json=json.dumps({"visibility": "hide", "use_responses_lite": False}),
    )
    await _create_model_source(
        async_client,
        name="second-visible-same-slug-source",
        model="gpt-5.6-sol",
        supports_responses=True,
        raw_metadata_json=json.dumps({"visibility": "list", "use_responses_lite": True}),
    )
    enable = await async_client.put(
        "/api/settings",
        json={
            "stickyThreadsEnabled": False,
            "preferEarlierResetAccounts": False,
            "totpRequiredOnLogin": False,
            "apiKeyAuthEnabled": True,
        },
    )
    assert enable.status_code == 200
    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "visible-source-precedence",
            "allowedModels": ["gpt-5.6-sol"],
            "applyToCodexModel": True,
        },
    )
    assert created.status_code == 200

    response = await async_client.get(
        "/backend-api/codex/models",
        headers={"Authorization": f"Bearer {created.json()['key']}"},
    )

    assert response.status_code == 200
    entries = [item for item in response.json()["models"] if item["slug"] == "gpt-5.6-sol"]
    assert len(entries) == 1
    assert entries[0]["visibility"] == "list"
    assert entries[0]["use_responses_lite"] is True
    assert "gpt-5.6-sol" in {item["id"] for item in response.json()["data"]}


@pytest.mark.asyncio
async def test_first_partial_refresh_serves_hidden_bootstrap_metadata(async_client):
    registry = get_model_registry()
    await registry.update({"plus": [_make_upstream_model("gpt-5.6-terra")]})

    codex_resp = await async_client.get("/backend-api/codex/models")
    entries = {item["slug"]: item for item in codex_resp.json()["models"]}
    assert entries["gpt-5.6-sol"]["visibility"] == "hide"
    assert entries["gpt-5.6-sol"]["use_responses_lite"] is True

    v1_resp = await async_client.get("/v1/models")
    assert "gpt-5.6-sol" not in {item["id"] for item in v1_resp.json()["data"]}


@pytest.mark.asyncio
async def test_codex_visibility_allowlist_keeps_retained_metadata_hidden(async_client):
    registry = get_model_registry()
    sol = _make_upstream_model("gpt-5.6-sol", base_instructions="retained sol")
    terra = _make_upstream_model("gpt-5.6-terra")
    await registry.update({"plus": [sol, terra]})
    await registry.update({"plus": [terra]})

    enable = await async_client.put(
        "/api/settings",
        json={
            "stickyThreadsEnabled": False,
            "preferEarlierResetAccounts": False,
            "totpRequiredOnLogin": False,
            "apiKeyAuthEnabled": True,
        },
    )
    assert enable.status_code == 200
    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "retained-codex-visibility",
            "allowedModels": ["gpt-5.6-terra"],
            "applyToCodexModel": True,
        },
    )
    assert created.status_code == 200

    resp = await async_client.get(
        "/backend-api/codex/models",
        headers={"Authorization": f"Bearer {created.json()['key']}"},
    )
    entries = {item["slug"]: item for item in resp.json()["models"]}
    assert entries["gpt-5.6-terra"]["visibility"] == "list"
    assert entries["gpt-5.6-sol"]["visibility"] == "hide"
    assert entries["gpt-5.6-sol"]["base_instructions"] == "retained sol"


@pytest.mark.asyncio
async def test_hidden_same_slug_source_does_not_shadow_retained_metadata_for_codex_visibility_allowlist(
    async_client,
):
    registry = get_model_registry()
    sol = _make_upstream_model(
        "gpt-5.6-sol",
        base_instructions="retained sol metadata",
        raw={"use_responses_lite": True},
    )
    terra = _make_upstream_model("gpt-5.6-terra")
    await registry.update({"plus": [sol, terra]})
    await registry.update({"plus": [terra]})
    await _create_model_source(
        async_client,
        name="hidden-same-slug-sol-source",
        model="gpt-5.6-sol",
        supports_responses=True,
    )

    enable = await async_client.put(
        "/api/settings",
        json={
            "stickyThreadsEnabled": False,
            "preferEarlierResetAccounts": False,
            "totpRequiredOnLogin": False,
            "apiKeyAuthEnabled": True,
        },
    )
    assert enable.status_code == 200
    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "retained-codex-visibility-alias",
            "allowedModels": ["gpt-5.6-sol-extra-high-fast"],
            "applyToCodexModel": True,
        },
    )
    assert created.status_code == 200

    resp = await async_client.get(
        "/backend-api/codex/models",
        headers={"Authorization": f"Bearer {created.json()['key']}"},
    )

    assert resp.status_code == 200
    entries = {item["slug"]: item for item in resp.json()["models"]}
    assert entries["gpt-5.6-sol"]["visibility"] == "hide"
    assert entries["gpt-5.6-sol"]["base_instructions"] == "retained sol metadata"
    assert entries["gpt-5.6-sol"]["use_responses_lite"] is True
    assert "gpt-5.6-sol" not in {item["id"] for item in resp.json()["data"]}


@pytest.mark.asyncio
async def test_codex_and_key_dashboard_models_inherit_gpt62_metadata_preserve_fast_tiers_and_validate_schema(
    async_client,
):
    from app.modules.proxy.schemas import CodexModelEntry

    registry = get_model_registry()
    astra = UpstreamModel(
        slug="gpt-6.2-astra",
        display_name="gpt-6.2-astra",
        description="GPT-6.2 Astra",
        context_window=272_000,
        input_modalities=("text", "image"),
        supported_reasoning_levels=(
            ReasoningLevel(effort="low", description="Low"),
            ReasoningLevel(effort="high", description="High"),
            ReasoningLevel(effort="xhigh", description="XHigh"),
        ),
        default_reasoning_level="low",
        supports_reasoning_summaries=True,
        support_verbosity=True,
        default_verbosity="low",
        prefer_websockets=True,
        supports_parallel_tool_calls=True,
        supported_in_api=True,
        minimal_client_version=None,
        priority=1,
        available_in_plans=frozenset({"plus"}),
        base_instructions="Original GPT-6.2 Astra instructions",
        raw={
            "base_instructions": "Original GPT-6.2 Astra instructions",
            "model_messages": {
                "instructions_template": "Use code mode {{tools}}",
                "nested": {"mode": "code_mode_only"},
            },
            "tool_mode": "code_mode_only",
            "multi_agent_version": "v2",
            "multi_agent_reasoning_effort": "xhigh",
            "experimental_supported_tools": ["namespace", "code_mode"],
            "use_responses_lite": True,
            "max_context_window": 872_000,
            "auto_compact_token_limit": 244_800,
            "default_reasoning_summary": "concise",
            "apply_patch_tool_type": "freeform",
            "web_search_tool_type": "text_and_image",
            "supports_search_tool": True,
            "supports_image_detail_original": True,
            "supports_reasoning_effort_updates": True,
            "supports_reasoning_summary_parameter": True,
            "comp_hash": "3000",
            "truncation_policy": {"mode": "tokens", "limit": 20_000},
            "node_repl_auto_review_required": True,
        },
    )
    sol = UpstreamModel(
        slug="gpt-6.2-sol",
        display_name="gpt-6.2-sol",
        description="GPT-6.2 Sol",
        context_window=500_000,
        input_modalities=("text", "image"),
        supported_reasoning_levels=(ReasoningLevel(effort="low", description="Low"),),
        default_reasoning_level="low",
        supports_reasoning_summaries=True,
        support_verbosity=True,
        default_verbosity="low",
        prefer_websockets=True,
        supports_parallel_tool_calls=True,
        supported_in_api=True,
        minimal_client_version=None,
        priority=2,
        available_in_plans=frozenset({"plus"}),
        base_instructions="Original GPT-6.2 Sol instructions",
        raw={
            "base_instructions": "Original GPT-6.2 Sol instructions",
            "model_messages": {"instructions_template": "Sol template"},
            "tool_mode": "code_mode_only",
            "multi_agent_version": "v2",
            "multi_agent_reasoning_effort": "xhigh",
            "use_responses_lite": True,
            "max_context_window": 872_000,
            "auto_compact_token_limit": 450_000,
            "comp_hash": "3001",
        },
    )
    await registry.update({"plus": [astra, sol]})

    source_astra = await _create_model_source(
        async_client,
        name="hole2-gpt62",
        model="hole2/gpt-6.2-astra",
        supports_responses=True,
        context_window=None,
        raw_metadata_json=json.dumps(
            {
                "service_tiers": ["default", "priority"],
                "additional_speed_tiers": ["fast"],
                "source_request_overrides": {"temperature": 0.1},
                "block_subagents": True,
            }
        ),
    )
    source_sol = await _create_model_source(
        async_client,
        name="vip2-gpt62",
        model="vip2/gpt-6.2-sol",
        supports_responses=True,
        context_window=None,
        raw_metadata_json=json.dumps(
            {
                "upstream_model": "provider/gpt-6.2-sol",
                "prefer_websockets": False,
            }
        ),
    )
    assert (await async_client.put("/api/settings", json={"apiKeyAuthEnabled": True})).status_code == 200
    created_key = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "gpt62-catalog-key",
            "assignedSourceIds": [source_astra, source_sol],
            "limits": [],
        },
    )
    assert created_key.status_code == 200, created_key.text
    key_headers = {"Authorization": f"Bearer {created_key.json()['key']}"}

    for path, headers in (
        ("/api/key-dashboard/models", key_headers),
        ("/backend-api/codex/models", key_headers),
    ):
        response = await async_client.get(path, headers=headers)
        assert response.status_code == 200, response.text
        models_list = response.json()["models"]
        # Every emitted entry must validate cleanly against CodexModelEntry.
        for item in models_list:
            CodexModelEntry.model_validate(item)

        by_slug = {item["slug"]: item for item in models_list}
        astra_entry = by_slug["hole2/gpt-6.2-astra"]
        assert astra_entry["base_instructions"] == "Original GPT-6.2 Astra instructions"
        assert astra_entry["model_messages"] == {
            "instructions_template": "Use code mode {{tools}}",
            "nested": {"mode": "code_mode_only"},
        }
        assert astra_entry["tool_mode"] == "code_mode_only"
        assert astra_entry["multi_agent_version"] == "v2"
        assert astra_entry["multi_agent_reasoning_effort"] == "xhigh"
        assert astra_entry["use_responses_lite"] is True
        assert astra_entry["experimental_supported_tools"] == ["namespace", "code_mode"]
        assert astra_entry["context_window"] == 272_000
        assert astra_entry["max_context_window"] == 872_000
        assert astra_entry["auto_compact_token_limit"] == 244_800
        assert astra_entry["default_reasoning_level"] == "low"
        assert astra_entry["support_verbosity"] is True
        assert astra_entry["default_verbosity"] == "low"
        assert astra_entry["apply_patch_tool_type"] == "freeform"
        assert astra_entry["web_search_tool_type"] == "text_and_image"
        assert astra_entry["supports_search_tool"] is True
        assert astra_entry["supports_image_detail_original"] is True
        assert astra_entry["comp_hash"] == "3000"
        assert astra_entry["node_repl_auto_review_required"] is True
        assert astra_entry["service_tiers"] == ["default", "priority"]
        assert astra_entry["additional_speed_tiers"] == ["fast"]
        for forbidden in ("source_request_overrides", "upstream_model", "block_subagents"):
            assert forbidden not in astra_entry

        sol_entry = by_slug["vip2/gpt-6.2-sol"]
        assert sol_entry["context_window"] == 500_000
        assert sol_entry["max_context_window"] == 872_000
        assert sol_entry["auto_compact_token_limit"] == 450_000
        assert sol_entry["tool_mode"] == "code_mode_only"
        assert sol_entry["use_responses_lite"] is True
        assert sol_entry["prefer_websockets"] is False
        assert "upstream_model" not in sol_entry
        # Source-only key with one opted-out sibling disables WS handshake for the key,
        # so both models must advertise prefer_websockets=False to stay synced.
        assert astra_entry["prefer_websockets"] is False


@pytest.mark.asyncio
async def test_source_scoped_key_same_slug_overrides_subscription_catalog_and_runtime_cw_clamps_inherited_compaction(
    async_client, monkeypatch
):
    from app.core.config.settings import get_settings
    from app.core.openai.requests import ResponsesRequest
    from app.db.session import SessionLocal
    from app.modules.model_sources.repository import ModelSourcesRepository
    from app.modules.proxy import api as proxy_api

    registry = get_model_registry()
    live_54 = UpstreamModel(
        slug="gpt-5.4",
        display_name="GPT-5.4",
        description="Subscription GPT-5.4",
        context_window=272_000,
        input_modalities=("text", "image"),
        supported_reasoning_levels=(
            ReasoningLevel(effort="low", description="Low"),
            ReasoningLevel(effort="xhigh", description="XHigh"),
        ),
        default_reasoning_level="low",
        supports_reasoning_summaries=True,
        support_verbosity=True,
        default_verbosity="low",
        prefer_websockets=True,
        supports_parallel_tool_calls=True,
        supported_in_api=True,
        minimal_client_version=None,
        priority=1,
        available_in_plans=frozenset({"plus"}),
        base_instructions="Subscription GPT-5.4 instructions",
        raw={
            "max_context_window": 872_000,
            "auto_compact_token_limit": 244_800,
            "supports_search_tool": True,
            "apply_patch_tool_type": "freeform",
            "tool_mode": "code_mode_only",
            "multi_agent_version": "v2",
        },
    )
    await registry.update({"plus": [live_54]})

    created_source = await async_client.post(
        "/api/model-sources/",
        json={
            "name": "same-slug-54",
            "baseUrl": "https://same-slug.invalid/v1",
            "apiKey": "test-source-token",
            "supportsResponses": True,
            "models": [
                {
                    "model": "gpt-5.4",
                    "rawMetadataJson": json.dumps(
                        {
                            "prefer_websockets": False,
                            "base_instructions": "Operator source 5.4 instructions",
                            "service_tiers": [{"id": "priority", "name": "Fast"}],
                            "additional_speed_tiers": ["fast"],
                        }
                    ),
                },
                {
                    "model": "vip/gpt-5.4",
                    "rawMetadataJson": json.dumps({"block_subagents": True}),
                },
                {
                    "model": "vip/gpt-5.4-explicit-compact",
                    "rawMetadataJson": json.dumps(
                        {
                            "upstream_model": "gpt-5.4",
                            "auto_compact_token_limit": 200_000,
                        }
                    ),
                },
            ],
        },
    )
    assert created_source.status_code == 200, created_source.text
    source_id = created_source.json()["id"]

    assert (await async_client.put("/api/settings", json={"apiKeyAuthEnabled": True})).status_code == 200
    scoped_key = await async_client.post(
        "/api/api-keys/",
        json={"name": "scoped-54", "assignedSourceIds": [source_id], "limits": []},
    )
    assert scoped_key.status_code == 200
    scoped_headers = {"Authorization": f"Bearer {scoped_key.json()['key']}"}

    unscoped_key = await async_client.post(
        "/api/api-keys/",
        json={"name": "unscoped-54", "limits": []},
    )
    assert unscoped_key.status_code == 200
    unscoped_headers = {"Authorization": f"Bearer {unscoped_key.json()['key']}"}

    # Source-scoped key receives its source entry for same-slug gpt-5.4 across all catalog routes.
    for path in ("/api/key-dashboard/models", "/backend-api/codex/models"):
        scoped_resp = await async_client.get(path, headers=scoped_headers)
        assert scoped_resp.status_code == 200
        by_slug = {item["slug"]: item for item in scoped_resp.json()["models"]}
        assert by_slug["gpt-5.4"]["prefer_websockets"] is False
        assert by_slug["gpt-5.4"]["base_instructions"] == "Operator source 5.4 instructions"
        assert by_slug["gpt-5.4"]["service_tiers"] == [{"id": "priority", "name": "Fast"}]
        assert by_slug["gpt-5.4"]["additional_speed_tiers"] == ["fast"]
        # Sibling vip/gpt-5.4 also has prefer_websockets=False because source-only key handshake is disabled.
        assert by_slug["vip/gpt-5.4"]["prefer_websockets"] is False

    # Unscoped key still routes gpt-5.4 to subscriptions, so it keeps the subscription entry.
    unscoped_resp = await async_client.get("/backend-api/codex/models", headers=unscoped_headers)
    assert unscoped_resp.status_code == 200
    unscoped_54 = next(item for item in unscoped_resp.json()["models"] if item["slug"] == "gpt-5.4")
    assert unscoped_54["base_instructions"] == "Subscription GPT-5.4 instructions"
    assert unscoped_54["prefer_websockets"] is True

    # /v1/models also prefers the source entry for a source-scoped key.
    scoped_v1 = await async_client.get("/v1/models", headers=scoped_headers)
    assert scoped_v1.status_code == 200
    scoped_v1_54 = next(item for item in scoped_v1.json()["data"] if item["id"] == "gpt-5.4")
    assert scoped_v1_54["metadata"]["service_tiers"] == [{"id": "priority", "name": "Fast"}]
    assert scoped_v1_54["metadata"]["additional_speed_tiers"] == ["fast"]

    # Catalog-to-forwarding round-trip: inherited tools survive _shape_source_responses_payload
    # while block_subagents still strips subagent namespaces.
    async with SessionLocal() as session:
        source_row = await ModelSourcesRepository(session).get_by_id(source_id)
        assert source_row is not None
        req = ResponsesRequest.model_validate(
            {
                "model": "vip/gpt-5.4",
                "instructions": "",
                "input": [],
                "stream": True,
                "tools": [
                    {"type": "web_search"},
                    {"type": "custom", "name": "apply_patch"},
                    {
                        "type": "namespace",
                        "name": "collaboration",
                        "tools": [{"type": "function", "name": "spawn_agent", "parameters": {"type": "object"}}],
                    },
                    {
                        "type": "namespace",
                        "name": "mcp__demo",
                        "tools": [{"type": "function", "name": "lookup", "parameters": {"type": "object"}}],
                    },
                ],
            }
        )
        shaped = proxy_api._shape_source_responses_payload(req, source_row, api_key=None)
        tool_types = [tool["type"] for tool in shaped["tools"]]
        assert "web_search" in tool_types
        assert "custom" in tool_types
        assert "namespace" in tool_types
        namespace_names = [tool["name"] for tool in shaped["tools"] if tool["type"] == "namespace"]
        assert namespace_names == ["mcp__demo"]

    # Runtime model_context_window_overrides clamp drops exceeding inherited auto_compact_token_limit
    # while preserving an explicitly configured operator auto_compact_token_limit.
    patched = get_settings().model_copy(
        update={
            "model_context_window_overrides": {
                "vip/gpt-5.4": 128_000,
                "vip/gpt-5.4-explicit-compact": 128_000,
            }
        }
    )
    monkeypatch.setattr(proxy_api, "get_settings", lambda: patched)
    clamped_resp = await async_client.get("/api/key-dashboard/models", headers=scoped_headers)
    assert clamped_resp.status_code == 200
    clamped_by_slug = {item["slug"]: item for item in clamped_resp.json()["models"]}
    assert clamped_by_slug["vip/gpt-5.4"]["context_window"] == 128_000
    assert clamped_by_slug["vip/gpt-5.4"]["max_context_window"] == 128_000
    assert "auto_compact_token_limit" not in clamped_by_slug["vip/gpt-5.4"]
    assert clamped_by_slug["vip/gpt-5.4-explicit-compact"]["context_window"] == 128_000
    assert clamped_by_slug["vip/gpt-5.4-explicit-compact"]["max_context_window"] == 128_000
    assert clamped_by_slug["vip/gpt-5.4-explicit-compact"]["auto_compact_token_limit"] == 200_000


@pytest.mark.asyncio
async def test_assigned_hidden_same_slug_source_does_not_shadow_retained_metadata(
    async_client,
):
    registry = get_model_registry()
    sol = _make_upstream_model(
        "gpt-5.6-sol",
        base_instructions="retained sol metadata",
        raw={"use_responses_lite": True},
    )
    terra = _make_upstream_model("gpt-5.6-terra")
    await registry.update({"plus": [sol, terra]})
    await registry.update({"plus": [terra]})

    raw_hidden_source = await async_client.post(
        "/api/model-sources/",
        json={
            "name": "assigned-raw-hidden-sol",
            "baseUrl": "https://raw-hidden.invalid/v1",
            "apiKey": "sk-raw-hidden",
            "supportsResponses": True,
            "models": [
                {
                    "model": "gpt-5.6-sol",
                    "supportsStreaming": True,
                    "rawMetadataJson": json.dumps(
                        {
                            "visibility": "hide",
                            "base_instructions": "hidden source metadata",
                            "use_responses_lite": False,
                        }
                    ),
                }
            ],
        },
    )
    assert raw_hidden_source.status_code == 200, raw_hidden_source.text
    raw_hidden_source_id = raw_hidden_source.json()["id"]

    allowlist_hidden_source = await async_client.post(
        "/api/model-sources/",
        json={
            "name": "assigned-allowlist-hidden-sol",
            "baseUrl": "https://allowlist-hidden.invalid/v1",
            "apiKey": "sk-allowlist-hidden",
            "supportsResponses": True,
            "models": [
                {
                    "model": "gpt-5.6-sol",
                    "supportsStreaming": True,
                    "rawMetadataJson": json.dumps(
                        {
                            "base_instructions": "allowlist hidden source metadata",
                            "use_responses_lite": False,
                        }
                    ),
                }
            ],
        },
    )
    assert allowlist_hidden_source.status_code == 200, allowlist_hidden_source.text
    allowlist_hidden_source_id = allowlist_hidden_source.json()["id"]

    assert (await async_client.put("/api/settings", json={"apiKeyAuthEnabled": True})).status_code == 200

    # Variant 1: source assigned to key, hidden by raw visibility="hide".
    raw_hidden_key = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "assigned-raw-hidden-key",
            "assignedSourceIds": [raw_hidden_source_id],
            "limits": [],
        },
    )
    assert raw_hidden_key.status_code == 200
    resp1 = await async_client.get(
        "/backend-api/codex/models",
        headers={"Authorization": f"Bearer {raw_hidden_key.json()['key']}"},
    )
    assert resp1.status_code == 200
    entries1 = {item["slug"]: item for item in resp1.json()["models"]}
    assert entries1["gpt-5.6-sol"]["visibility"] == "hide"
    assert entries1["gpt-5.6-sol"]["base_instructions"] == "retained sol metadata"
    assert entries1["gpt-5.6-sol"]["use_responses_lite"] is True

    # Variant 2: source assigned to key, hidden by exact Codex visibility allowlist.
    allowlist_key = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "assigned-allowlist-hidden-key",
            "assignedSourceIds": [allowlist_hidden_source_id],
            "allowedModels": ["gpt-5.6-sol-extra-high-fast"],
            "applyToCodexModel": True,
            "limits": [],
        },
    )
    assert allowlist_key.status_code == 200
    resp2 = await async_client.get(
        "/backend-api/codex/models",
        headers={"Authorization": f"Bearer {allowlist_key.json()['key']}"},
    )
    assert resp2.status_code == 200
    entries2 = {item["slug"]: item for item in resp2.json()["models"]}
    assert entries2["gpt-5.6-sol"]["visibility"] == "hide"
    assert entries2["gpt-5.6-sol"]["base_instructions"] == "retained sol metadata"
    assert entries2["gpt-5.6-sol"]["use_responses_lite"] is True
    assert "gpt-5.6-sol" not in {item["id"] for item in resp2.json()["data"]}


@pytest.mark.asyncio
async def test_editor_disabled_tool_types_payload_drops_disabled_tools_in_forwarding_and_catalog(
    async_client,
):
    from app.core.openai.requests import ResponsesRequest
    from app.db.session import SessionLocal
    from app.modules.model_sources.repository import ModelSourcesRepository
    from app.modules.proxy import api as proxy_api

    registry = get_model_registry()
    astra = _make_upstream_model(
        "gpt-6.2-astra",
        base_instructions="Astra instructions",
        raw={
            "tool_mode": "code_mode_only",
            "apply_patch_tool_type": "freeform",
            "multi_agent_version": "v2",
            "supports_search_tool": True,
            "web_search_tool_type": "live",
            "experimental_supported_tools": ["web_search", "view_image"],
        },
    )
    await registry.update({"plus": [astra]})

    created_source = await async_client.post(
        "/api/model-sources/",
        json={
            "name": "editor-disabled-web-search",
            "baseUrl": "https://editor-disabled.invalid/v1",
            "apiKey": "sk-editor-disabled",
            "supportsResponses": True,
            "models": [
                {
                    "model": "vip/gpt-6.2-astra",
                    "supportsStreaming": True,
                    # Exact rawMetadataJson produced by the frontend editor when unchecking Web search.
                    "rawMetadataJson": json.dumps({"disabled_tool_types": ["web_search"]}),
                }
            ],
        },
    )
    assert created_source.status_code == 200, created_source.text
    source_id = created_source.json()["id"]

    resp = await async_client.get("/backend-api/codex/models")
    assert resp.status_code == 200
    entry = next(item for item in resp.json()["models"] if item["slug"] == "vip/gpt-6.2-astra")
    assert "disabled_tool_types" not in entry
    assert entry["supports_search_tool"] is False
    assert "web_search_tool_type" not in entry
    assert entry["experimental_supported_tools"] == ["view_image"]

    async with SessionLocal() as session:
        source_row = await ModelSourcesRepository(session).get_by_id(source_id)
        assert source_row is not None
        req = ResponsesRequest.model_validate(
            {
                "model": "vip/gpt-6.2-astra",
                "instructions": "",
                "input": [],
                "stream": True,
                "tools": [
                    {"type": "web_search"},
                    {"type": "web_search_preview"},
                    {"type": "custom", "name": "apply_patch"},
                    {
                        "type": "namespace",
                        "name": "mcp__demo",
                        "tools": [{"type": "function", "name": "lookup", "parameters": {"type": "object"}}],
                    },
                ],
            }
        )
        shaped = proxy_api._shape_source_responses_payload(req, source_row, api_key=None)
        tool_types = [tool["type"] for tool in shaped["tools"]]
        assert "web_search" not in tool_types
        assert "web_search_preview" not in tool_types
        assert "tool_search" not in tool_types
        assert "custom" in tool_types
        assert "namespace" in tool_types


@pytest.mark.asyncio
async def test_lite_bundle_tool_policy_tool_search_and_explicit_max_window_end_to_end(
    async_client,
    monkeypatch,
):
    from pathlib import Path

    from app.core.config.settings import get_settings
    from app.core.openai.requests import ResponsesRequest
    from app.db.session import SessionLocal
    from app.modules.model_sources.repository import ModelSourcesRepository
    from app.modules.proxy import api as proxy_api

    registry = get_model_registry()
    luna = _make_upstream_model(
        "gpt-6-luna",
        base_instructions="Luna instructions",
        raw={
            "max_context_window": 872_000,
            "auto_compact_token_limit": 244_800,
            "use_responses_lite": True,
            "tool_mode": "code_mode_only",
            "apply_patch_tool_type": "freeform",
            "multi_agent_version": "v2",
            "supports_search_tool": True,
            "web_search_tool_type": "live",
            "experimental_supported_tools": ["send_user_message_async", "clock"],
        },
    )
    await registry.update({"plus": [luna]})

    created_source = await async_client.post(
        "/api/model-sources/",
        json={
            "name": "luna-policy-source",
            "baseUrl": "https://luna-policy.invalid/v1",
            "apiKey": "sk-luna-policy",
            "supportsResponses": True,
            "models": [
                {
                    "model": "vip/gpt-6-luna-inherited",
                    "supportsStreaming": True,
                    "rawMetadataJson": json.dumps({"upstream_model": "gpt-6-luna"}),
                },
                {
                    "model": "vip/gpt-6-luna-no-ns",
                    "supportsStreaming": True,
                    "rawMetadataJson": json.dumps(
                        {
                            "upstream_model": "gpt-6-luna",
                            "disabled_tool_types": ["namespace"],
                        }
                    ),
                },
                {
                    "model": "vip/gpt-6-luna-no-search",
                    "supportsStreaming": True,
                    "rawMetadataJson": json.dumps(
                        {
                            "upstream_model": "gpt-6-luna",
                            "supports_search_tool": False,
                        }
                    ),
                },
                {
                    "model": "vip/gpt-6-luna-block-subagents",
                    "supportsStreaming": True,
                    "rawMetadataJson": json.dumps(
                        {
                            "upstream_model": "gpt-6-luna",
                            "block_subagents": True,
                        }
                    ),
                },
                {
                    "model": "vip/gpt-6-luna-max-128k",
                    "supportsStreaming": True,
                    "rawMetadataJson": json.dumps(
                        {
                            "upstream_model": "gpt-6-luna",
                            "max_context_window": 128_000,
                        }
                    ),
                },
                {
                    "model": "vip/gpt-6-luna-max-300k",
                    "supportsStreaming": True,
                    "rawMetadataJson": json.dumps(
                        {
                            "upstream_model": "gpt-6-luna",
                            "max_context_window": 300_000,
                        }
                    ),
                },
                {
                    "model": "vip/gpt-6-luna-web-exp-only",
                    "supportsStreaming": True,
                    "rawMetadataJson": json.dumps(
                        {
                            "upstream_model": "gpt-6-luna",
                            "supports_search_tool": False,
                            "experimental_supported_tools": ["web_search"],
                        }
                    ),
                },
                {
                    "model": "vip/gpt-6-luna-web-preview-only",
                    "supportsStreaming": True,
                    "rawMetadataJson": json.dumps(
                        {
                            "upstream_model": "gpt-6-luna",
                            "supports_search_tool": False,
                            "experimental_supported_tools": ["web_search_preview"],
                        }
                    ),
                },
                {
                    "model": "vip/gpt-6-luna-override-preview-choice",
                    "supportsStreaming": True,
                    "rawMetadataJson": json.dumps(
                        {
                            "upstream_model": "gpt-6-luna",
                            "supports_search_tool": True,
                            "source_request_overrides": {
                                "tools": [
                                    {"type": "web_search_preview"},
                                    {"type": "file_search"},
                                ],
                                "tool_choice": {"type": "web_search_preview"},
                            },
                        }
                    ),
                },
            ],
        },
    )
    assert created_source.status_code == 200, created_source.text
    source_id = created_source.json()["id"]

    # 1. Explicit max_context_window < registry default caps BOTH native and /v1/models representations.
    codex_resp = await async_client.get("/backend-api/codex/models")
    assert codex_resp.status_code == 200
    codex_by_slug = {item["slug"]: item for item in codex_resp.json()["models"]}
    assert codex_by_slug["vip/gpt-6-luna-max-128k"]["context_window"] == 128_000
    assert codex_by_slug["vip/gpt-6-luna-max-128k"]["max_context_window"] == 128_000
    assert "auto_compact_token_limit" not in codex_by_slug["vip/gpt-6-luna-max-128k"]
    assert codex_by_slug["vip/gpt-6-luna-inherited"]["supports_search_tool"] is True
    assert codex_by_slug["vip/gpt-6-luna-no-ns"]["use_responses_lite"] is True

    v1_resp = await async_client.get("/v1/models")
    assert v1_resp.status_code == 200
    v1_by_id = {item["id"]: item for item in v1_resp.json()["data"]}
    assert v1_by_id["vip/gpt-6-luna-max-128k"]["context_length"] == 128_000
    assert v1_by_id["vip/gpt-6-luna-max-128k"]["metadata"]["input_context_window"] == 128_000

    # 2. Wire-level tool_search & Responses-Lite bundle shaping.
    fixture_path = Path(__file__).resolve().parents[1] / "fixtures" / "codex_bodies" / "gpt56_lite_bundle.json"
    lite_body = json.loads(fixture_path.read_text(encoding="utf-8"))

    async with SessionLocal() as session:
        source_row = await ModelSourcesRepository(session).get_by_id(source_id)
        assert source_row is not None

        # 2a. Inherited supports_search_tool forwards wire-level tool_search; explicit false drops it.
        search_req = ResponsesRequest.model_validate(
            {
                "model": "vip/gpt-6-luna-inherited",
                "instructions": "",
                "input": [],
                "stream": True,
                "tools": [
                    {"type": "function", "name": "ping", "parameters": {"type": "object"}},
                    {"type": "tool_search", "description": "Search deferred tools"},
                ],
            }
        )
        shaped_inherited = proxy_api._shape_source_responses_payload(search_req, source_row, api_key=None)
        assert [tool["type"] for tool in shaped_inherited["tools"]] == ["function", "tool_search"]

        no_search_req = ResponsesRequest.model_validate(
            {
                "model": "vip/gpt-6-luna-no-search",
                "instructions": "",
                "input": [],
                "stream": True,
                "tools": [
                    {"type": "function", "name": "ping", "parameters": {"type": "object"}},
                    {"type": "tool_search", "description": "Search deferred tools"},
                ],
            }
        )
        shaped_no_search = proxy_api._shape_source_responses_payload(no_search_req, source_row, api_key=None)
        assert [tool["type"] for tool in shaped_no_search["tools"]] == ["function"]

        # 2b. Lite bundle from gpt56_lite_bundle.json: disabled_tool_types=["namespace"] drops
        # all three namespaces (functions, web, image_gen) while preserving the bundle ownership id
        # and unrelated non-namespace declarations & messages.
        lite_with_func = json.loads(json.dumps(lite_body))
        lite_with_func["model"] = "vip/gpt-6-luna-no-ns"
        lite_with_func["input"][0]["tools"].append(
            {"type": "function", "name": "local_ping", "parameters": {"type": "object"}}
        )
        lite_req = ResponsesRequest.model_validate(lite_with_func)
        shaped_lite = proxy_api._shape_source_responses_payload(lite_req, source_row, api_key=None)
        bundle = shaped_lite["input"][0]
        assert bundle["type"] == "additional_tools"
        assert bundle["id"] == "at_019a6b2d3e4f5a6b7c8d9e0f1a2b3c4d"
        assert [tool["type"] for tool in bundle["tools"]] == ["function"]
        assert bundle["tools"][0]["name"] == "local_ping"
        assert len(shaped_lite["input"]) == len(lite_body["input"])

        # 2c. Pure gpt56_lite_bundle.json (only namespaces) with tool_choice="required" and
        # parallel_tool_calls=True leaves tools=[], preserves bundle id, AND drops tool_choice + parallel_tool_calls.
        pure_lite = json.loads(json.dumps(lite_body))
        pure_lite["model"] = "vip/gpt-6-luna-no-ns"
        pure_lite["tool_choice"] = "required"
        pure_lite["parallel_tool_calls"] = True
        shaped_pure = proxy_api._shape_source_responses_payload(
            ResponsesRequest.model_validate(pure_lite), source_row, api_key=None
        )
        assert shaped_pure["input"][0]["id"] == "at_019a6b2d3e4f5a6b7c8d9e0f1a2b3c4d"
        assert shaped_pure["input"][0]["tools"] == []
        assert "tool_choice" not in shaped_pure
        assert "parallel_tool_calls" not in shaped_pure

        # 2d. block_subagents strips collaboration/multi_agent_v1 inside Lite bundles while keeping other namespaces,
        # and drops tool_choice + parallel_tool_calls when collaboration was the only surviving tool.
        subagent_lite = json.loads(json.dumps(lite_body))
        subagent_lite["model"] = "vip/gpt-6-luna-block-subagents"
        subagent_lite["input"][0]["tools"].append(
            {"type": "namespace", "name": "collaboration", "description": "Subagents", "tools": []}
        )
        shaped_sub = proxy_api._shape_source_responses_payload(
            ResponsesRequest.model_validate(subagent_lite), source_row, api_key=None
        )
        assert shaped_sub["input"][0]["id"] == "at_019a6b2d3e4f5a6b7c8d9e0f1a2b3c4d"
        assert [tool["name"] for tool in shaped_sub["input"][0]["tools"]] == ["functions", "web", "image_gen"]

        only_collab_lite = json.loads(json.dumps(lite_body))
        only_collab_lite["model"] = "vip/gpt-6-luna-block-subagents"
        only_collab_lite["tool_choice"] = "required"
        only_collab_lite["parallel_tool_calls"] = True
        only_collab_lite["input"][0]["tools"] = [
            {"type": "namespace", "name": "collaboration", "description": "Subagents", "tools": []}
        ]
        shaped_only_collab = proxy_api._shape_source_responses_payload(
            ResponsesRequest.model_validate(only_collab_lite), source_row, api_key=None
        )
        assert shaped_only_collab["input"][0]["id"] == "at_019a6b2d3e4f5a6b7c8d9e0f1a2b3c4d"
        assert shaped_only_collab["input"][0]["tools"] == []
        assert "tool_choice" not in shaped_only_collab
        assert "parallel_tool_calls" not in shaped_only_collab

        # 2e. Both stored spellings (web_search & web_search_preview) preserve both wire spellings
        # (web_search & web_search_preview) in top-level tools AND Lite bundles, canonicalized to web_search.
        for model_slug in ("vip/gpt-6-luna-web-exp-only", "vip/gpt-6-luna-web-preview-only"):
            for wire_type in ("web_search", "web_search_preview"):
                top_req = ResponsesRequest.model_validate(
                    {
                        "model": model_slug,
                        "instructions": "",
                        "input": [],
                        "stream": True,
                        "tools": [{"type": wire_type, "search_context_size": "high"}],
                    }
                )
                shaped_top = proxy_api._shape_source_responses_payload(top_req, source_row, api_key=None)
                assert shaped_top["tools"] == [{"type": "web_search", "search_context_size": "high"}]

                preview_lite = json.loads(json.dumps(lite_body))
                preview_lite["model"] = model_slug
                preview_lite["input"][0]["tools"] = [
                    {"type": wire_type, "search_context_size": "high"},
                ]
                shaped_preview = proxy_api._shape_source_responses_payload(
                    ResponsesRequest.model_validate(preview_lite), source_row, api_key=None
                )
                assert shaped_preview["input"][0]["id"] == "at_019a6b2d3e4f5a6b7c8d9e0f1a2b3c4d"
                assert shaped_preview["input"][0]["tools"] == [{"type": "web_search", "search_context_size": "high"}]

        # 2f. Source request overrides supplying web_search_preview + matching direct forced tool_choice
        # preserve the canonicalized forced choice even when an unrelated unsupported tool (file_search) is dropped.
        override_req = ResponsesRequest.model_validate(
            {
                "model": "vip/gpt-6-luna-override-preview-choice",
                "instructions": "",
                "input": [],
                "stream": True,
            }
        )
        shaped_override = proxy_api._shape_source_responses_payload(override_req, source_row, api_key=None)
        assert shaped_override["tools"] == [{"type": "web_search"}]
        assert shaped_override["tool_choice"] == {"type": "web_search"}

    # 3. Runtime model_context_window_overrides clamp monotonically against explicit source max_context_window
    # (even when explicit max_context_window <= default context_window made them equal).
    patched_settings = get_settings().model_copy(
        update={
            "model_context_window_overrides": {
                "vip/gpt-6-luna-max-300k": 515_000,
                "vip/gpt-6-luna-max-128k": 515_000,
            }
        }
    )
    monkeypatch.setattr(proxy_api, "get_settings", lambda: patched_settings)
    codex_overridden = await async_client.get("/backend-api/codex/models")
    assert codex_overridden.status_code == 200
    overridden_codex = {item["slug"]: item for item in codex_overridden.json()["models"]}
    assert overridden_codex["vip/gpt-6-luna-max-300k"]["context_window"] == 300_000
    assert overridden_codex["vip/gpt-6-luna-max-300k"]["max_context_window"] == 300_000
    assert overridden_codex["vip/gpt-6-luna-max-128k"]["context_window"] == 128_000
    assert overridden_codex["vip/gpt-6-luna-max-128k"]["max_context_window"] == 128_000

    v1_overridden = await async_client.get("/v1/models")
    assert v1_overridden.status_code == 200
    overridden_v1 = {item["id"]: item for item in v1_overridden.json()["data"]}
    assert overridden_v1["vip/gpt-6-luna-max-300k"]["context_length"] == 300_000
    assert overridden_v1["vip/gpt-6-luna-max-128k"]["context_length"] == 128_000
    assert overridden_v1["vip/gpt-6-luna-max-128k"]["metadata"]["input_context_window"] == 128_000


@pytest.mark.asyncio
async def test_source_model_catalogs_publish_only_codex_valid_operator_verbosity(async_client):
    valid = "external/verbosity-valid"
    invalid = "external/verbosity-invalid"
    for name, model, default_verbosity in (
        ("verbosity-valid", valid, "low"),
        ("verbosity-invalid", invalid, "xhigh"),
    ):
        await _create_model_source(
            async_client,
            name=name,
            model=model,
            supports_responses=True,
            raw_metadata_json=json.dumps({"support_verbosity": True, "default_verbosity": default_verbosity}),
        )
    expected = {
        valid: {"support_verbosity": True, "default_verbosity": "low"},
        invalid: {"support_verbosity": True, "default_verbosity": None},
    }

    def fields(item: dict[str, JsonValue]) -> dict[str, JsonValue]:
        return {key: item[key] for key in ("support_verbosity", "default_verbosity")}

    for path, params in (("/backend-api/codex/models", None), ("/v1/models", {"client_version": "0.144.1"})):
        response = await async_client.get(path, params=params)
        assert response.status_code == 200
        payload = response.json()
        for slug, want in expected.items():
            assert fields(next(item for item in payload["models"] if item["slug"] == slug)) == want
            assert fields(next(item for item in payload["data"] if item["id"] == slug)["metadata"]) == want

    response = await async_client.get("/v1/models")
    assert response.status_code == 200
    for slug, want in expected.items():
        assert fields(next(item for item in response.json()["data"] if item["id"] == slug)["metadata"]) == want
