## ADDED Requirements

### Requirement: Internal client install version header never leaks to upstream providers

The proxy MUST strip `x-codex-lb-install-version` from inbound request headers before forwarding any request to upstream subscription accounts (HTTP Responses, WebSocket Responses, compact, transcribe, file ops, control endpoints, and internal bridge forwards) or to external OpenAI-compatible model sources (HTTP and WebSocket).

#### Scenario: Install version header is stripped before upstream egress

- **WHEN** a client sends a request carrying `x-codex-lb-install-version: 2`
- **THEN** neither an upstream ChatGPT/Codex subscription endpoint nor an external model source receives `x-codex-lb-install-version`

### Requirement: Runtime minimum client install version setting defaults to disabled

The system SHALL persist a dashboard-managed integer setting `min_client_install_version` (default `0`, non-negative), exposed as `minClientInstallVersion` on `GET /api/settings` and `PUT /api/settings` and cached across replicas via `SettingsCache`. When `min_client_install_version` is `0`, the upgrade gate MUST NOT block any request.

#### Scenario: Enforcement disabled by default

- **GIVEN** `min_client_install_version` is `0` (default)
- **WHEN** a native Codex client sends HTTP or WebSocket `/responses` without `x-codex-lb-install-version`
- **THEN** the request is not rejected by the install version gate

### Requirement: Outdated Codex clients are rejected before upstream dispatch on Responses routes

When `min_client_install_version > 0`, HTTP and WebSocket `/responses` routes MUST validate `x-codex-lb-install-version` after auth and before reservation or upstream dispatch. Any malformed or lower version, or a missing header on a native Codex or `x-codex-lb-api-key` request, MUST return HTTP `400` (`invalid_request_error`, `code: "client_upgrade_required"`) directing reinstall from Key Dashboard and client restart. Non-Codex SDK clients without the header MUST remain exempt.

#### Scenario: Outdated or headerless Codex client is rejected before upstream on HTTP and WebSocket

- **GIVEN** `min_client_install_version` is `2`
- **WHEN** a native Codex client sends HTTP `POST /backend-api/codex/responses`, `POST /v1/responses`, or a WebSocket upgrade to either path without `x-codex-lb-install-version` or with `x-codex-lb-install-version: 1`
- **THEN** the proxy rejects the request with HTTP `400`, `error.type = "invalid_request_error"`, `error.code = "client_upgrade_required"`, and an actionable Key Dashboard reinstall message
- **AND** no upstream request is made and no API-key usage reservation is created

#### Scenario: Non-Codex SDK client is exempt when header is absent

- **GIVEN** `min_client_install_version` is `2`
- **WHEN** an OpenAI Python SDK client (`User-Agent: OpenAI/Python`, `x-stainless-lang: python`) calls `POST /v1/responses` without `x-codex-lb-install-version`
- **THEN** the install version gate does not block the request

#### Scenario: Upgraded client passes normally

- **GIVEN** `min_client_install_version` is `2`
- **WHEN** a Codex client configured by the v2 installer sends `x-codex-lb-install-version: 2` to HTTP or WebSocket `/responses`
- **THEN** the request passes the version gate and proceeds normally without forwarding `x-codex-lb-install-version` upstream

### Requirement: Non-inference install and catalog endpoints bypass the client upgrade gate

Non-inference endpoints — including `GET /api/key-dashboard/install-script`, `GET /api/key-dashboard/models`, other `/api/key-dashboard/*` routes, `GET /backend-api/codex/models`, `GET /v1/models`, and `GET /v1/usage` — MUST NEVER be blocked by `min_client_install_version`, ensuring users can always download and re-run the latest install script.

#### Scenario: Install script and catalog endpoints remain accessible while enforcement is active

- **GIVEN** `min_client_install_version` is `2`
- **WHEN** an authenticated user without `x-codex-lb-install-version` calls `GET /api/key-dashboard/install-script` or `GET /api/key-dashboard/models`
- **THEN** both requests succeed with HTTP `200`

### Requirement: Source Responses tool filtering aligns with inherited search and Lite bundles

Source tool filtering MUST treat effective `supports_search_tool: true` (inherited or explicit) as permitting `tool_search` alongside `web_search` and `web_search_preview`, and MUST apply the same tool allowlist and `block_subagents` policy to Responses-Lite `input[].additional_tools` declarations while preserving each bundle item, its ownership `id`, and unrelated tool entries.

#### Scenario: Inherited supports_search_tool forwards tool_search and Lite bundles enforce disabled_tool_types

- **GIVEN** a source model inherits `supports_search_tool: true` and `use_responses_lite: true` from a matched registry model
- **WHEN** a client sends a top-level `tool_search` tool or a Responses-Lite `input[].additional_tools` bundle
- **THEN** `tool_search` is forwarded unless the operator explicitly disables it
- **AND** when `disabled_tool_types` disables `namespace`, namespace declarations inside `input[].additional_tools` are stripped while keeping the bundle `id` and unrelated declarations intact
