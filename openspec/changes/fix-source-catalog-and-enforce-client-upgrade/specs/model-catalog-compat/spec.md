## ADDED Requirements

### Requirement: Source models inherit missing Codex metadata from the registry

For each enabled `ModelSourceModel`, the catalog mapper SHALL look up a matching model in `get_model_registry()` by `upstream_model` or public `model` slug (exact match, then suffix after `/`). Matched entries MUST deep-copy missing Codex metadata fields (instructions, `model_messages`, `tool_mode`, `multi_agent_*`, tools, `use_responses_lite`, `auto_compact_token_limit`, reasoning, verbosity, `comp_hash`, `truncation_policy`, review flags) without leaking internal keys.

#### Scenario: Aliased source model inherits full GPT-6.2 Codex metadata by base slug

- **GIVEN** the model registry contains `gpt-6.2-astra` with full Codex metadata (`base_instructions`, `model_messages`, `tool_mode: "code_mode_only"`, `multi_agent_version: "v2"`, `multi_agent_reasoning_effort: "xhigh"`, `use_responses_lite: true`, `experimental_supported_tools`, `max_context_window: 872000`, `auto_compact_token_limit: 244800`, `default_reasoning_level: "low"`, `support_verbosity: true`, `default_verbosity: "low"`, `apply_patch_tool_type: "freeform"`, `web_search_tool_type: "text_and_image"`, `supports_search_tool: true`, `supports_image_detail_original: true`, `comp_hash: "3000"`, `node_repl_auto_review_required: true`)
- **AND** an enabled streaming Responses source exposes `hole2/gpt-6.2-astra` with `service_tiers` and `additional_speed_tiers` declared in `raw_metadata_json`
- **WHEN** a client fetches `GET /api/key-dashboard/models` or `GET /backend-api/codex/models`
- **THEN** the `hole2/gpt-6.2-astra` entry includes all inherited Codex metadata fields
- **AND** preserves its declared `service_tiers` and `additional_speed_tiers`
- **AND** does not leak `upstream_model`, `source_request_overrides`, `block_subagents`, `enabled_tool_types`, `disabled_tool_types`, or `inherit_tool_types`

#### Scenario: Explicit upstream_model matches registry metadata for renamed aliases

- **GIVEN** the model registry contains `gpt-6.2-sol`
- **AND** a source model `vip/fast-sol` sets `raw_metadata_json` with `"upstream_model": "provider/gpt-6.2-sol"` and no explicit `context_window`
- **WHEN** the Codex catalog is rendered
- **THEN** `vip/fast-sol` inherits `gpt-6.2-sol`'s `context_window`, `max_context_window`, `model_messages`, `tool_mode`, and `use_responses_lite`
- **AND** `upstream_model` does not appear in the output

### Requirement: Operator context limits, reasoning, and tier overrides take precedence

Explicit `ModelSourceModel` columns and `raw_metadata_json` keys MUST override inherited registry fields. Unset `context_window` MUST inherit limits (capped by any explicit positive `max_context_window`); lower clamps MUST cap windows and omit exceeding inherited `auto_compact_token_limit`. Explicit `"supports_reasoning": false`, `enabled_tool_types`, and `disabled_tool_types` MUST apply without leaking policy keys, and declared tiers MUST stay untouched.

#### Scenario: Operator overrides take precedence over inherited registry metadata

- **GIVEN** the model registry contains `gpt-6.2-sol` with `context_window: 500000`, `max_context_window: 872000`, `auto_compact_token_limit: 450000`, `default_reasoning_level: "low"`, and `support_verbosity: true`
- **AND** a source model `vip2/gpt-6.2-sol` explicitly sets `context_window: 272000` and `raw_metadata_json` overrides `default_reasoning_level: "high"` and `support_verbosity: false`
- **WHEN** the Codex catalog is rendered
- **THEN** `vip2/gpt-6.2-sol` reports `context_window: 272000`, `max_context_window: 272000`, `default_reasoning_level: "high"`, `support_verbosity: false`, and `default_verbosity: null`
- **AND** omits the inherited `auto_compact_token_limit` that exceeded the clamped window

#### Scenario: Explicit disabled_tool_types suppresses inherited tool catalog and forwarding

- **GIVEN** the model registry contains `gpt-6.2-astra` with `supports_search_tool: true`, `web_search_tool_type: "live"`, and `experimental_supported_tools: ["web_search", "view_image"]`
- **AND** a source model `vip/gpt-6.2-astra` stores `"disabled_tool_types": ["web_search"]` in `raw_metadata_json`
- **WHEN** the catalog is rendered and Responses requests are shaped for that source
- **THEN** `vip/gpt-6.2-astra` emits `supports_search_tool: false`, omits `web_search_tool_type` and `disabled_tool_types`, and strips `web_search` from `experimental_supported_tools`
- **AND** Responses request shaping drops `web_search` and `web_search_preview` tools while preserving unaffected tools

### Requirement: Source verbosity and WebSocket preferences reflect actual source metadata and capability

`_to_upstream_model` MUST NOT hardcode `support_verbosity`, `default_verbosity`, or `prefer_websockets` over explicit or inherited values. `prefer_websockets` MUST reflect the real WebSocket capability of the model source pool and global transport policy, MUST honor an explicit `"prefer_websockets": false` opt-out in `raw_metadata_json`, and MUST NEVER emit `prefer_websockets: true` when the source or pool cannot serve WebSocket turns.

#### Scenario: HTTP-only or opt-out source never advertises prefer_websockets true

- **GIVEN** the model registry entry for `gpt-6.2-astra` has `prefer_websockets: true`
- **AND** a source model `hole2/gpt-6.2-astra` either lacks streaming/Responses support, runs under `upstream_stream_transport = "http"`, or sets `"prefer_websockets": false` in `raw_metadata_json`
- **WHEN** the catalog is built
- **THEN** `hole2/gpt-6.2-astra` reports `prefer_websockets: false`
