## Why

Production clients installed via `GET /api/key-dashboard/install-script` write `/api/key-dashboard/models` into `~/.codex/codex-lb-models.json`. Because `_to_upstream_model` constructs source-model entries solely from DB columns and `raw_metadata_json` without inheriting upstream Codex metadata from `get_model_registry()`, aliased source models (`hole2/gpt-6.2-astra`, `vip2/gpt-6.2-sol`, `vip1/*`, etc.) lose `base_instructions`, `model_messages`, `tool_mode`, `use_responses_lite`, `multi_agent_*`, `experimental_supported_tools`, `auto_compact_token_limit`, `max_context_window`, `support_verbosity`, `default_verbosity`, and reasoning metadata. In production (`dong01` / `hole-d` v1.2.8), missing `use_responses_lite` and `tool_mode: "code_mode_only"` triggered repeated developer-instruction hoisting, byte-0 KV cache misses, `argpad` fallback, and ~25x higher 5h quota burn (`18.1%` vs `0.7%` per 100 requests).

Additionally, Windows PowerShell 5.1 catalog setup decodes charset-less `application/json` with ISO-8859-1 and hits the 2 MB `JavaScriptSerializer.MaxJsonLength` limit once large `model_messages` payloads are included. Finally, operators need a safe, controllable way to require outdated Codex clients to re-run the new install script before burning upstream quota with stale catalogs.

## What Changes

- **Part A (Catalog inheritance & capabilities):** `_to_upstream_model` inherits missing Codex metadata fields from `get_model_registry()` (`get_models_with_fallback()` / `get_models_for_metadata()`) matched by `upstream_model` or the base slug after `/`, while preserving explicit operator overrides, keeping internal keys (`source_request_overrides`, `upstream_model`, `block_subagents`) private, preserving configured `service_tiers`/`additional_speed_tiers`, removing hardcoded `support_verbosity`/`default_verbosity`/`prefer_websockets` overrides, and keeping `prefer_websockets` aligned with real source WebSocket capability (including explicit `"prefer_websockets": false` opt-outs).
- **Part B (Installers):** Preserve full nested JSON metadata with UTF-8 encoding and no 2 MB or artificial depth ceiling on Windows PowerShell 5.1 (`JavaScriptSerializer` with `MaxJsonLength = [int]::MaxValue`, `RecursionLimit = [int]::MaxValue`, and `RawContentStream` UTF-8 decoding), PowerShell 6.0+ (`Newtonsoft.Json.JsonTextReader` with `MaxDepth = $null`), and Unix Python 3; keep `supports_websockets` in `config.toml` synchronized with source WebSocket capability; preserve `.codex-lb-install-state.json` v1 baseline compatibility across upgrades and `keep_login` modes.
- **Part C (Mandatory client upgrade gate):** Stamp `x-codex-lb-install-version = "2"` into `[model_providers.codex-lb].http_headers` for all generated installers (Unix + Windows, both `keep_login` modes); strip `x-codex-lb-install-version` before forwarding to any upstream (account pool HTTP/WS/transcribe and model sources); add a dashboard-managed `min_client_install_version` runtime setting (default `0`, off) that rejects outdated Codex or installer-stamped clients before upstream dispatch on HTTP and WebSocket `/responses` routes with HTTP `400` (`invalid_request_error`, `code: "client_upgrade_required"`), while exempting non-Codex SDK/API clients and never blocking non-inference endpoints (`/api/key-dashboard/install-script`, `/api/key-dashboard/models`, etc.).

## Capabilities

### Modified Capabilities

- `model-catalog-compat`: source-model Codex metadata inheritance from the model registry, explicit override precedence, verbosity passthrough, and conservative WebSocket capability synchronization.
- `api-key-dashboard`: UTF-8 / large-JSON catalog preservation on Windows PowerShell 5.1 & Unix, synchronized `supports_websockets`, smooth reinstall upgrade over v1 installs, and `x-codex-lb-install-version` header stamping.
- `responses-api-compat`: stripping `x-codex-lb-install-version` before upstream egress and enforcing `min_client_install_version` on HTTP and WebSocket Responses routes with safe default-off rollout.

## Impact

- Backend: `app/modules/model_sources/catalog.py`, `app/modules/proxy/api.py`, `app/core/clients/proxy.py`, `app/modules/key_dashboard/install.py`, `app/modules/key_dashboard/install_catalog.py`, `app/db/models.py`, `app/db/alembic/versions/20261210_000000_add_min_client_install_version.py`, `app/modules/settings/*`.
- Tests: unit and integration suites for catalog inheritance, Unix/Windows installers, header stripping, settings & migration, and HTTP/WS upgrade enforcement.

## Non-goals

- Modifying request forwarding logic in `app/core/openai/requests.py` (developer hoisting), `app/modules/model_sources/forwarding.py` headers, or `/responses/compact` routing.
- Changing `.codex-lb-install-state.json` schema version `1` or breaking offline uninstall of v1 baselines.
- Enforcing wire-shape heuristics (`additional_tools` presence) that would false-positive on warmups, compactions, or delta continuations.
