from __future__ import annotations

import asyncio
import json
import os
import shutil
import tomllib
from pathlib import Path

import pytest
from aiohttp import web
from sqlalchemy import func, select, update

from app.core.utils.time import utcnow
from app.db.models import Account, ApiKeyLimit, ApiKeyUsageReservation
from app.db.session import SessionLocal
from tests.integration.model_source_helpers import _create_model_source, _enable_api_key_auth, stub_source_upstreams

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
@pytest.mark.parametrize("allowed", [["cd/gpt-6-astra"], ["cd/linxaq"], ["cd/gpt-6-astra", "cd/linxaq"]])
async def test_admin_picker_offers_both_declared_names_while_key_catalog_filters_them(async_client, allowed):
    await _enable_api_key_auth(async_client)
    public, original = "cd/gpt-6-astra", "cd/linxaq"
    source = await async_client.post(
        "/api/model-sources/",
        json={
            "name": "alias-and-original",
            "baseUrl": "https://upstream.invalid/v1",
            "apiKey": "test-source-token",
            "supportsResponses": True,
            "models": [
                {"model": public, "rawMetadataJson": json.dumps({"upstream_model": original})},
                {"model": original},
            ],
        },
    )
    assert source.status_code == 200, source.text
    picker = await async_client.get("/api/models")
    assert picker.status_code == 200
    assert {public, original} <= {entry["id"] for entry in picker.json()["models"]}
    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "two-names-key",
            "assignedSourceIds": [source.json()["id"]],
            "allowedModels": allowed,
            "applyToCodexModel": True,
            "limits": [],
        },
    )
    assert created.status_code == 200, created.text
    headers = {"Authorization": f"Bearer {created.json()['key']}"}
    native = await async_client.get("/api/key-dashboard/models", headers=headers)
    assert native.status_code == 200
    assert {entry["slug"] for entry in native.json()["models"] if entry["visibility"] == "list"} == set(allowed)
    generic = await async_client.get("/v1/models", headers=headers)
    assert generic.status_code == 200
    assert {entry["id"] for entry in generic.json()["data"]} == set(allowed)


@pytest.mark.asyncio
@pytest.mark.parametrize("proxy_auth", [False, True])
async def test_exported_installer_downloads_scoped_aliases_and_preserves_agent_metadata(
    async_client, tmp_path: Path, proxy_auth: bool
):
    if proxy_auth:
        await _enable_api_key_auth(async_client)
    public = "cd/gpt-6-astra"
    source = await _create_model_source(
        async_client,
        name="installer-alias",
        model=public,
        base_url="https://upstream.invalid/v1",
        supports_responses=True,
        raw_metadata_json=json.dumps(
            {
                "upstream_model": "ch/linxaq",
                "base_instructions": "Use collaboration tools. Tiếng Việt 😀",
                "multi_agent_version": "v2",
                "model_messages": {"instructions_template": "Keep {{tools}} metadata"},
            }
        ),
    )
    assigned = [source]
    allowed = [public]
    for kind in ("unassigned", "disallowed", "non-streaming", "chat-only", "disabled"):
        slug = f"custom/{kind}"
        source_id = await _create_model_source(
            async_client,
            name=kind,
            model=slug,
            base_url="https://upstream.invalid/v1",
            supports_responses=kind != "chat-only",
            supports_streaming=kind != "non-streaming",
        )
        if kind != "unassigned":
            assigned.append(source_id)
        if kind != "disallowed":
            allowed.append(slug)
        if kind == "disabled":
            response = await async_client.patch(f"/api/model-sources/{source_id}", json={"isEnabled": False})
            assert response.status_code == 200
    response = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "installer-key",
            "assignedSourceIds": assigned,
            "allowedModels": allowed,
            "applyToCodexModel": True,
            "limits": [],
        },
    )
    assert response.status_code == 200, response.text
    key = response.json()["key"]
    requests: list[str] = []

    async def bridge(request: web.Request) -> web.Response:
        assert request.headers["Authorization"] == f"Bearer {key}"
        if request.headers.get("User-Agent") != "codex-lb-installer/1.0":
            return web.json_response({"error": "browser_signature_banned"}, status=403)
        assert request.headers["Accept"] == "application/json"
        requests.append(request.path)
        response = await async_client.get(request.path, headers={"Authorization": request.headers["Authorization"]})
        return web.Response(status=response.status_code, body=response.content, content_type="application/json")

    async with stub_source_upstreams() as start:
        origin = (await start(bridge)).removesuffix("/v1")
        exported = await async_client.get(
            origin + "/api/key-dashboard/install-script?platform=linux", headers={"Authorization": f"Bearer {key}"}
        )
        assert exported.status_code == 200
        process = await asyncio.create_subprocess_exec(
            "bash",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env={**os.environ, "CODEX_HOME": str(tmp_path)},
        )
        stdout, stderr = await asyncio.wait_for(process.communicate(exported.content), timeout=15)
        assert process.returncode == 0, stderr.decode()
        assert key.encode() not in stdout + stderr

    assert requests == ["/api/key-dashboard/models"]
    config = tomllib.loads((tmp_path / "config.toml").read_text())
    assert config["model"] == public
    assert config["openai_base_url"] == origin + "/backend-api/codex"
    assert "model_catalog_json" not in config
    assert (
        config["model_providers"]["codex-lb"]["model_catalog_url"]
        == origin + "/backend-api/codex/models?tool_mode=direct"
    )
    assert config["model_providers"]["codex-lb"]["supports_websockets"] is False
    catalog_text = (tmp_path / "codex-lb-models.json").read_text()
    models = json.loads(catalog_text)["models"]
    assert [model["slug"] for model in models] == [public]
    assert models[0]["multi_agent_version"] == "v2"
    assert models[0]["base_instructions"] == "Use collaboration tools. Tiếng Việt 😀"
    assert models[0]["model_messages"]["instructions_template"] == "Keep {{tools}} metadata"
    assert models[0]["supports_parallel_tool_calls"] is True
    for private in (source, "ch/linxaq", "upstream_model", "token-installer-alias", "upstream.invalid", key):
        assert private not in catalog_text
    assert json.loads((tmp_path / "auth.json").read_text()) == {"OPENAI_API_KEY": key}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("assign_account", "assign_source", "source_model", "allowed_models", "expected_websockets"),
    [
        (False, True, "custom/install", None, True),
        (False, True, "custom/install", ["custom/install"], True),
        (False, True, "gpt-5.4", ["gpt-5.4"], True),
        (True, True, "custom/install", None, True),
        (True, True, "custom/install", ["custom/install"], True),
        (True, False, "custom/install", None, True),
        (False, False, "custom/install", ["custom/install"], True),
        (False, False, "custom/install", None, True),
    ],
)
async def test_exported_installer_websockets_follow_key_assignments(
    async_client, tmp_path: Path, assign_account, assign_source, source_model, allowed_models, expected_websockets
):
    # A source-only assignment follows its own pool, never an available global
    # account: these streaming source models are bridged, so WebSocket is on.
    account_id = "installer-account"
    async with SessionLocal() as session:
        session.add(
            Account(
                id=account_id,
                email="installer@example.com",
                plan_type="plus",
                access_token_encrypted=b"test-access",
                refresh_token_encrypted=b"test-refresh",
                id_token_encrypted=b"test-id",
                last_refresh=utcnow(),
            )
        )
        await session.commit()
    source_id = await _create_model_source(
        async_client,
        name="installer-transport",
        model=source_model,
        base_url="https://upstream.invalid/v1",
        supports_responses=True,
    )
    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "installer-transport",
            "assignedAccountIds": [account_id] if assign_account else [],
            "assignedSourceIds": [source_id] if assign_source else [],
            "allowedModels": allowed_models,
            "applyToCodexModel": True,
            "limits": [],
        },
    )
    assert created.status_code == 200, created.text
    headers = {"Authorization": f"Bearer {created.json()['key']}"}
    catalog = await async_client.get("/api/key-dashboard/models", headers=headers)
    assert catalog.status_code == 200
    expected_models = [
        model for model in catalog.json()["models"] if model["visibility"] == "list" and model["supported_in_api"]
    ]

    async def bridge(request: web.Request) -> web.Response:
        assert request.headers["Authorization"] == headers["Authorization"]
        response = await async_client.get(request.path, headers=headers)
        return web.Response(status=response.status_code, body=response.content, content_type="application/json")

    async with stub_source_upstreams() as start:
        origin = (await start(bridge)).removesuffix("/v1")
        exported = await async_client.get(origin + "/api/key-dashboard/install-script?platform=linux", headers=headers)
        assert exported.status_code == 200
        assert account_id not in exported.text
        assert source_id not in exported.text
        process = await asyncio.create_subprocess_exec(
            "bash",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env={**os.environ, "CODEX_HOME": str(tmp_path)},
        )
        _, stderr = await asyncio.wait_for(process.communicate(exported.content), timeout=15)
        assert process.returncode == 0, stderr.decode()

    config = tomllib.loads((tmp_path / "config.toml").read_text())
    assert config["model_providers"]["codex-lb"]["supports_websockets"] is expected_websockets
    assert json.loads((tmp_path / "codex-lb-models.json").read_text())["models"] == expected_models


@pytest.mark.asyncio
async def test_direct_tool_mode_catalog_is_opt_in(async_client):
    for model, metadata in (("custom/code", {"tool_mode": "code_mode_only"}), ("custom/plain", {})):
        await _create_model_source(
            async_client,
            name=model,
            model=model,
            base_url="https://upstream.invalid/v1",
            supports_responses=True,
            raw_metadata_json=json.dumps(metadata),
        )

    async def catalog(query: str) -> dict:
        response = await async_client.get("/backend-api/codex/models" + query)
        assert response.status_code == 200, response.text
        return response.json()

    default = await catalog("")
    modes = {entry["slug"]: entry.get("tool_mode") for entry in default["models"]}
    assert modes["custom/code"] == "code_mode_only"
    assert modes["custom/plain"] is None

    direct = await catalog("?tool_mode=direct&client_version=0.179.0")
    assert direct == {**default, "models": [{**entry, "tool_mode": "direct"} for entry in default["models"]]}
    assert await catalog("?tool_mode=other") == default
    assert await catalog("") == default


@pytest.mark.asyncio
async def test_installer_catalog_authentication_and_cache_headers(async_client):
    path = "/api/key-dashboard/models"
    for headers in ({}, {"Authorization": "Bearer invalid"}):
        response = await async_client.get(path, headers=headers)
        assert response.status_code == 401
    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "catalog-key",
            "limits": [{"limitType": "total_tokens", "limitWindow": "weekly", "maxValue": 1}],
        },
    )
    assert created.status_code == 200
    async with SessionLocal() as session:
        await session.execute(
            update(ApiKeyLimit).where(ApiKeyLimit.api_key_id == created.json()["id"]).values(current_value=1)
        )
        await session.commit()
    response = await async_client.get(path, headers={"Authorization": f"Bearer {created.json()['key']}"})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert "Authorization" in response.headers["vary"].split(", ")
    assert isinstance(response.json()["models"], list)
    async with SessionLocal() as session:
        assert await session.scalar(select(func.count()).select_from(ApiKeyUsageReservation)) == 0
        assert await session.scalar(select(ApiKeyLimit.current_value)) == 1


@pytest.mark.asyncio
@pytest.mark.skipif(shutil.which("codex") is None, reason="Codex CLI is not installed")
async def test_codex_resumes_old_chat_with_new_endpoint_key_and_offline_restore(async_client, tmp_path: Path):
    model = "custom/resume-test"
    await _create_model_source(
        async_client, name="resume-test", model=model, base_url="https://unused.invalid/v1", supports_responses=True
    )
    created = await async_client.post(
        "/api/api-keys/", json={"name": "resume-test", "allowedModels": [model], "limits": []}
    )
    assert created.status_code == 200
    key = created.json()["key"]
    headers = {"Authorization": f"Bearer {key}"}
    native = await async_client.get("/api/key-dashboard/models", headers=headers)
    assert native.status_code == 200
    home = tmp_path / "codex"
    home.mkdir()
    project_config = tmp_path / ".codex" / "config.toml"
    project_config.parent.mkdir()
    project_config.write_text('openai_base_url = "http://project.invalid"\n')
    old_catalog = home / "original-models.json"
    old_catalog.write_bytes(native.content)
    requests: list[tuple[str, str | None, str]] = []

    async def bridge(request: web.Request) -> web.Response:
        if request.method == "GET":
            return web.Response(body=native.content, content_type="application/json")
        body = await request.text()
        requests.append((request.path, request.headers.get("Authorization"), body))
        message = {
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "status": "completed",
            "content": [{"type": "output_text", "text": "Test reply", "annotations": []}],
        }
        events = [
            {"type": "response.output_item.done", "output_index": 0, "item": message},
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_test",
                    "status": "completed",
                    "output": [message],
                    "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
                },
            },
        ]
        return web.Response(
            text="".join("data: " + json.dumps(event) + "\n\n" for event in events), content_type="text/event-stream"
        )

    async with stub_source_upstreams() as start:
        origin = (await start(bridge)).removesuffix("/v1")
        old_config = (
            f'openai_base_url = "{origin}/old"\nmodel = "{model}"\nmodel_provider = "openai"\n'
            f'model_catalog_json = {json.dumps(str(old_catalog))}\ncli_auth_credentials_store = "file"\n'
        )
        (home / "config.toml").write_text(old_config)
        (home / "auth.json").write_text('{"OPENAI_API_KEY":"old-test-key"}')
        env = {
            **os.environ,
            "CODEX_HOME": str(home),
            "HOME": str(tmp_path),
            "OPENAI_BASE_URL": origin + "/stale-env",
            "OPENAI_API_KEY": "stale-env-key",
        }

        async def run(*args: str, stdin: bytes | None = None) -> str:
            process = await asyncio.create_subprocess_exec(
                *args,
                cwd=tmp_path,
                env=env,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout, stderr = await asyncio.wait_for(process.communicate(stdin), timeout=45)
            except BaseException:
                if process.returncode is None:
                    process.kill()
                await process.wait()
                raise
            assert process.returncode == 0, stderr.decode()
            return stdout.decode()

        first = await run("codex", "exec", "--skip-git-repo-check", "--json", "Remember resume-sentinel-8129")
        thread = next(
            json.loads(line)["thread_id"] for line in first.splitlines() if json.loads(line)["type"] == "thread.started"
        )
        assert requests[-1][:2] == ("/old/responses", "Bearer old-test-key")
        session_files = list((home / "sessions").rglob("*.jsonl"))
        assert session_files
        exported = await async_client.get(origin + "/api/key-dashboard/install-script?platform=linux", headers=headers)
        assert exported.status_code == 200
        await run("bash", stdin=exported.content)
        installed = tomllib.loads((home / "config.toml").read_text())
        assert "model_catalog_json" not in installed
        assert (
            installed["model_providers"]["codex-lb"]["model_catalog_url"]
            == origin + "/backend-api/codex/models?tool_mode=direct"
        )
        assert project_config.read_text() == 'openai_base_url = "http://project.invalid"\n'
        for provider in ([], ["-c", 'model_provider="openai"']):
            requests.clear()
            resumed = await run(
                "codex", "exec", "resume", "--skip-git-repo-check", "--json", *provider, thread, "Continue"
            )
            assert '"type":"turn.completed"' in resumed
            assert requests and all(
                path == "/backend-api/codex/responses" and auth == f"Bearer {key}" for path, auth, _ in requests
            )
            assert "resume-sentinel-8129" in requests[-1][2]
        await run("bash", str(home / "codex-lb-uninstall.sh"))
        assert (home / "config.toml").read_text() == old_config
        assert all(path.exists() for path in session_files)
        assert project_config.read_text() == 'openai_base_url = "http://project.invalid"\n'
        requests.clear()
        await run("codex", "exec", "resume", "--skip-git-repo-check", "--json", thread, "Continue after restore")
        assert requests[-1][:2] == ("/old/responses", "Bearer old-test-key")


@pytest.mark.asyncio
async def test_exported_installer_syncs_websockets_for_prefer_websockets_opt_out_and_global_http(
    async_client, tmp_path: Path
):
    from app.core.openai.model_registry import UpstreamModel, get_model_registry
    from app.modules.proxy.schemas import CodexModelEntry

    registry = get_model_registry()
    await registry.update(
        {
            "plus": [
                UpstreamModel(
                    slug="gpt-6.2-astra",
                    display_name="gpt-6.2-astra",
                    description="GPT-6.2 Astra",
                    context_window=272_000,
                    input_modalities=("text", "image"),
                    supported_reasoning_levels=(),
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
                    base_instructions="Inherited Astra instructions",
                    raw={
                        "model_messages": {"instructions_template": "Keep {{tools}}"},
                        "tool_mode": "code_mode_only",
                        "multi_agent_version": "v2",
                        "use_responses_lite": True,
                        "max_context_window": 872_000,
                        "auto_compact_token_limit": 244_800,
                    },
                )
            ]
        }
    )

    opt_out_created = await async_client.post(
        "/api/model-sources/",
        json={
            "name": "opt-out-ws-source",
            "baseUrl": "https://upstream.invalid/v1",
            "apiKey": "test-source-token",
            "supportsResponses": True,
            "models": [
                {
                    "model": "hole2/gpt-6.2-astra",
                    "rawMetadataJson": json.dumps({"prefer_websockets": False}),
                }
            ],
        },
    )
    assert opt_out_created.status_code == 200, opt_out_created.text
    opt_out_source = opt_out_created.json()["id"]
    created = await async_client.post(
        "/api/api-keys/",
        json={
            "name": "opt-out-ws-key",
            "assignedSourceIds": [opt_out_source],
            "allowedModels": ["hole2/gpt-6.2-astra"],
            "applyToCodexModel": True,
            "limits": [],
        },
    )
    assert created.status_code == 200, created.text
    headers = {"Authorization": f"Bearer {created.json()['key']}"}

    async def bridge(request: web.Request) -> web.Response:
        response = await async_client.get(request.path, headers=headers)
        return web.Response(status=response.status_code, body=response.content, content_type="application/json")

    async with stub_source_upstreams() as start:
        origin = (await start(bridge)).removesuffix("/v1")
        exported = await async_client.get(origin + "/api/key-dashboard/install-script?platform=linux", headers=headers)
        assert exported.status_code == 200
        process = await asyncio.create_subprocess_exec(
            "bash",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env={**os.environ, "CODEX_HOME": str(tmp_path)},
        )
        _, stderr = await asyncio.wait_for(process.communicate(exported.content), timeout=15)
        assert process.returncode == 0, stderr.decode()

    config = tomllib.loads((tmp_path / "config.toml").read_text())
    provider = config["model_providers"]["codex-lb"]
    assert provider["supports_websockets"] is False
    assert provider["http_headers"] == {"x-codex-lb-install-version": "2"}
    catalog = json.loads((tmp_path / "codex-lb-models.json").read_text())
    assert len(catalog["models"]) == 1
    entry = catalog["models"][0]
    CodexModelEntry.model_validate(entry)
    assert entry["slug"] == "hole2/gpt-6.2-astra"
    assert entry["prefer_websockets"] is False
    assert entry["tool_mode"] == "code_mode_only"
    assert entry["use_responses_lite"] is True
    assert entry["max_context_window"] == 872_000
    assert entry["base_instructions"] == "Inherited Astra instructions"

    # Global upstreamStreamTransport="http" must also disable supports_websockets on unscoped keys.
    unscoped = await async_client.post("/api/api-keys/", json={"name": "unscoped-http-key", "limits": []})
    assert unscoped.status_code == 200
    assert (await async_client.put("/api/settings", json={"upstreamStreamTransport": "http"})).status_code == 200
    script = await async_client.get(
        "/api/key-dashboard/install-script?platform=linux",
        headers={"Authorization": f"Bearer {unscoped.json()['key']}"},
    )
    assert script.status_code == 200
    assert "supports_websockets = false" in script.text
