## 1. Specification

- [x] 1.1 Author `proposal.md`, `context.md`, `tasks.md`, and delta specs (`model-catalog-compat`, `api-key-dashboard`, `responses-api-compat`) under `openspec/changes/fix-source-catalog-and-enforce-client-upgrade/`.
- [x] 1.2 Validate the change and main specs with `openspec validate`.

## 2. Part A — Source Catalog Metadata Inheritance & Capabilities

- [x] 2.1 Implement registry metadata lookup and deep-copy inheritance in `app/modules/model_sources/catalog.py` (`_to_upstream_model`, `source_models_to_upstream_models`) matching `upstream_model` or base slug after `/`, preserving explicit operator overrides, internal-key stripping, and configured `service_tiers`/`additional_speed_tiers`.
- [x] 2.2 Remove hardcoded `support_verbosity`, `default_verbosity`, and `prefer_websockets` overrides in `_to_upstream_model`; ensure `source_websocket_models` and `source_models_to_upstream_models` honor `prefer_websockets: false` opt-outs and never advertise `prefer_websockets: true` for HTTP-only/non-streaming/incapable sources.

## 3. Part B — Unix & Windows Installers

- [x] 3.1 Harden `UNIX_CATALOG_SETUP` (explicit UTF-8 decode) and `WINDOWS_CATALOG_SETUP` (UTF-8 decode from `RawContentStream`, PS 5.1 `JavaScriptSerializer` with `MaxJsonLength = [int]::MaxValue` and `RecursionLimit = [int]::MaxValue` using `IDictionary[string, object]` `.ContainsKey`, and PS 6.0+ `Newtonsoft.Json.JsonTextReader` with `MaxDepth = $null` without pipeline array unwrapping) in `app/modules/key_dashboard/install_catalog.py`.
- [x] 3.2 Update `app/modules/key_dashboard/install.py` to emit `x-codex-lb-install-version = "2"` in `[model_providers.codex-lb].http_headers` for Unix and Windows across both `keep_login=false` and `keep_login=true`, while keeping `supports_websockets` synchronized and preserving smooth v1 -> v2 upgrades.

## 4. Part C — Header Stripping, Runtime Setting & Proxy Upgrade Gate

- [x] 4.1 Add `CODEX_LB_INSTALL_VERSION_HEADER` to `app/core/clients/proxy.py`, strip it in `IGNORE_INBOUND_HEADERS` and `_build_upstream_transcribe_headers`, and verify model-source egress never forwards it.
- [x] 4.2 Add `min_client_install_version` (default `0`) to `DashboardSettings`, Alembic migration `20261210_000000_add_min_client_install_version.py`, settings repository/service/schemas/API/audit, and update migration head pins.
- [x] 4.3 Enforce `min_client_install_version` on HTTP and WebSocket `/responses` routes (`router` and `v1_router`, including trailing slashes) in `app/modules/proxy/api.py`, rejecting outdated Codex / installer-stamped clients with HTTP `400` `invalid_request_error` / `client_upgrade_required` before quota reservation or upstream dispatch while exempting non-Codex SDK clients and non-inference routes.

## 5. Verification

- [x] 5.1 Add unit and integration tests for Parts A, B, and C (catalog inheritance, `/api/key-dashboard/models`, `/backend-api/codex/models`, Unix & Windows installers, v1 -> v2 upgrade, HTTP + WS version gate, bypass of install/catalog endpoints, upgraded client pass-through, header stripping, migration).
- [x] 5.2 Run `pytest`, `ruff check`, `scripts/check_settings_tiers.py`, `codex-lb-db` migration check, `CodexModelEntry` schema validation, and `openspec validate --specs`.
