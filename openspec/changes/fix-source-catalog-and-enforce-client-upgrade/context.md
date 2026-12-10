# Context: Source Catalog Metadata Inheritance and Client Upgrade Enforcement

## Purpose & Scope

See normative requirements in:
- `specs/model-catalog-compat/spec.md`
- `specs/api-key-dashboard/spec.md`
- `specs/responses-api-compat/spec.md`

This change fixes two coupled production failures observed on `dong01` / `hole-d`:
1. Aliased model-source entries (`hole2/gpt-6.2-astra`, `vip2/gpt-6.2-sol`, `vip1/*`, etc.) exported into `~/.codex/codex-lb-models.json` lost upstream Codex metadata (`model_messages`, `base_instructions`, `tool_mode`, `use_responses_lite`, `multi_agent_version`, `multi_agent_reasoning_effort`, `experimental_supported_tools`, `auto_compact_token_limit`, `max_context_window`, `support_verbosity`, `default_verbosity`, reasoning metadata, and tool flags).
2. Existing users still holding old `codex-lb-models.json` files continue sending degraded traffic until they re-run the updated install script and restart Codex.

## Key Design Decisions

### 1. Registry inheritance & explicit operator precedence
- Matching order for a `ModelSourceModel`: explicit `raw_metadata_json["upstream_model"]` (exact, then suffix after last `/`), then public `source_model.model` (exact, then suffix after last `/`), looked up against the merged live snapshot + retained metadata registry (`get_models_with_fallback()` / `get_models_for_metadata()`).
- Inherited Codex raw fields are allowlisted and deep-copied so shared registry entries are never mutated and subscription-only fields (`available_in_plans`, `availability_nux`, `upgrade`, `visibility: "hide"`, or undeclared `service_tiers`/`additional_speed_tiers`) never bleed into source entries.
- Explicit operator columns and `raw_metadata_json` keys always take precedence. If an operator leaves `context_window` unset (`None`), `context_window`, `max_context_window`, and `auto_compact_token_limit` inherit from the matched registry model (capped by any explicit positive `max_context_window`, and preserving `auto_compact_token_limit` when unclamped even if it exceeds the default `context_window` while remaining within `max_context_window`). If the operator sets `context_window` equal to or above the matched model's default `context_window`, `max_context_window` still inherits the higher ceiling (e.g., `272k` / `872k` for `gpt-6.2-astra`). If the operator explicitly clamps `context_window` strictly below the matched model's `context_window` (or clamps `max_context_window` lower), the window stays capped and an inherited `auto_compact_token_limit` exceeding the capped window is omitted unless `raw_metadata_json` overrides it explicitly.
- Explicit operator tool/reasoning overrides are preserved separately from untouched inheritance: `"supports_reasoning": false` suppresses inherited reasoning, internal `"enabled_tool_types"` adds per-tool grants without replacing unrelated inherited `experimental_supported_tools`, internal `"disabled_tool_types"` suppresses both catalog inheritance and Responses tool forwarding (across both top-level `tools` and Responses-Lite `input[].additional_tools` bundles, preserving bundle ownership `id`s), and internal `"inherit_tool_types"` restores per-tool registry inheritance on legacy list-backed rows without discarding unrelated list entries. All three internal tool-policy keys are stripped from client-visible catalogs alongside `upstream_model`, `source_request_overrides`, and `block_subagents`. Effective `supports_search_tool: true` permits `tool_search` as well as `web_search`/`web_search_preview` so inherited Codex metadata does not drop deferred MCP tools.
- `service_tiers` / `additional_speed_tiers` / `default_service_tier` explicitly configured on the source model (via the per-model Fast switch or `raw_metadata_json`) are preserved verbatim and never stripped.

### 2. WebSocket capability alignment
- `prefer_websockets` is never blindly inherited as `true` from the registry onto an HTTP-only or non-streaming source.
- Both `source_websocket_models` (which drives `source_websocket_capabilities` and `source_only_key_supports_websockets`) and `source_models_to_upstream_models` honor `supports_responses`, `supports_streaming`, global `upstream_stream_transport != "http"`, and explicit `"prefer_websockets": false` opt-out in `raw_metadata_json`.

### 3. Windows PowerShell 5.1 JSON & UTF-8 preservation
- FastAPI's `JSONResponse` emits `Content-Type: application/json` without a charset parameter. Windows PowerShell 5.1's `Invoke-WebRequest` `.Content` decodes charset-less `application/json` as ISO-8859-1, corrupting UTF-8 metadata (`·`, Vietnamese text, emoji).
- Windows PowerShell 5.1's `ConvertFrom-Json` uses `JavaScriptSerializer` with a 2 MB `MaxJsonLength` cap, which overflows when ~30+ catalog models include full ~65 KB `model_messages` templates.
- `WINDOWS_CATALOG_SETUP` decodes raw response bytes from `RawContentStream` as UTF-8, uses `JavaScriptSerializer` with `MaxJsonLength = [int]::MaxValue` and `RecursionLimit = [int]::MaxValue` (indexed via `IDictionary<string, object>` `.ContainsKey` without pipeline array unwrapping) on PowerShell < 6, and uses `Newtonsoft.Json.JsonTextReader` (`MaxDepth = $null`, `DateParseHandling = None`) + `JToken.ReadFrom` + `JObject.ToString` on PowerShell 6.0+ (covering 6.0/6.1 without requiring `ConvertFrom-Json -Depth` and preserving arbitrary nesting depth).

### 4. Client upgrade gate: why HTTP `400` + header check (and not `426` or wire heuristics)
- **Empirical test against `codex-cli 0.174.0`:**
  - `WS 426` triggers automatic silent fallback to HTTP; `HTTP 426` triggers a 5-attempt reconnect backoff loop (7 total requests) before surfacing the error.
  - `HTTP 403` and `WS 403` trigger 6–13 retry/fallback attempts before failing.
  - `HTTP 400` and `WS 400` with `{"error": {"type": "invalid_request_error", "code": "client_upgrade_required", "message": "..."}}` fail immediately with zero reconnect storm and print the upgrade instruction directly to the user.
- **Why header version gate rather than wire-signal blocking:**
  - `x-codex-lb-install-version = "2"` is written atomically in `[model_providers.codex-lb].http_headers` during the same installer run that writes the refreshed `codex-lb-models.json`.
  - Wire heuristics (such as rejecting requests lacking `additional_tools` when `use_responses_lite: true`) risk false positives on warmups (`generate: false`), compactions (`compaction_trigger`), WebSocket delta continuations (`previous_response_id`), and cannot run during WebSocket handshake before `accept()`.
- **Non-Codex SDK/API exemption:**
  - Clients without `x-codex-lb-install-version` are rejected only when identified as a native Codex client (`_is_native_codex_request(headers)`) or an earlier `keep_login` codex-lb installer (`x-codex-lb-api-key` header present). Generic OpenAI SDK / API callers (`OpenAI/Python`, `x-stainless-*`, `curl`) are exempt unless they explicitly present an outdated or malformed `x-codex-lb-install-version` header.
- **Upstream privacy:** `x-codex-lb-install-version` is added to `IGNORE_INBOUND_HEADERS` and also filtered in `_build_upstream_transcribe_headers` so it never leaks to subscription accounts or external model sources.

### 5. Safe Rollout Strategy (`min_client_install_version`)
- Stored in `dashboard_settings.min_client_install_version` (integer, default `0` = enforcement disabled), satisfying `PRINCIPLES.md` P1 (defaults-off) and P6 (dashboard runtime setting, zero env-var budget increase).
- **Operator rollout steps:**
  1. Deploy the updated `codex-lb` server (`minClientInstallVersion` defaults to `0`).
  2. Verify `/api/key-dashboard/models` returns full Codex metadata and `/api/key-dashboard/install-script` stamps `x-codex-lb-install-version = "2"`.
  3. Optionally announce upgrade; early users run the new installer and seamlessly send version `2`.
  4. Enable enforcement fleet-wide without restart via `PUT /api/settings` with `{"minClientInstallVersion": 2}` (instant rollback to `0` if needed).

## Concrete Example

An operator configures source model `hole2/gpt-6.2-astra` with `context_window=None` and `raw_metadata_json='{"service_tiers": [{"id": "priority", "name": "Fast", "description": "Priority processing"}], "additional_speed_tiers": ["fast"]}'` while the registry holds live `gpt-6.2-astra` metadata (`use_responses_lite: true`, `tool_mode: "code_mode_only"`, `model_messages: {...}`, `base_instructions: "..."`, `max_context_window: 872000`, `default_reasoning_level: "low"`):
- `GET /api/key-dashboard/models` emits `hole2/gpt-6.2-astra` with all inherited Codex metadata, `service_tiers`/`additional_speed_tiers` preserved, and `prefer_websockets` matching actual source WS capability.
- Re-running the v2 install script updates `config.toml` with `http_headers = { "x-codex-lb-install-version" = "2" }` and writes the complete `codex-lb-models.json`, preserving the original `.codex-lb-install-state.json` baseline.
- Once `minClientInstallVersion` is set to `2`, an un-upgraded Codex client (missing header or version `1`) hitting `POST /backend-api/codex/responses` or `WS /backend-api/codex/responses` receives HTTP `400` `client_upgrade_required` with zero upstream calls, while still able to fetch `/api/key-dashboard/install-script` and `/api/key-dashboard/models`.
