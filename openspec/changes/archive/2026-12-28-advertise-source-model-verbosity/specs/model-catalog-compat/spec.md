## MODIFIED Requirements

### Requirement: Source-model Codex catalog entries are Codex-parseable

Codex catalog entries built for OpenAI-compatible source models MUST be
parseable by Codex clients without relying on bundled metadata. When the
source model has no configured context window, the entry MUST report a
context window of 128,000 tokens and a matching `max_context_window`. The
entry MUST include `shell_type` (`shell_command`), a `truncation_policy`,
and the client-capability fields `include_skills_usage_instructions`,
`supports_image_detail_original`, `supports_search_tool`,
`use_responses_lite`, and `experimental_supported_tools`, defaulting each to
its most conservative value. Operator-provided values for these keys in the
source model's `raw_metadata_json` MUST take precedence over the defaults.

Both the Codex catalog entry and the `/v1/models` entry metadata of a source
model MUST report `support_verbosity` as `true` only when the source model's
`raw_metadata_json` sets `support_verbosity` to the JSON boolean `true`, and as
`false` otherwise. They MUST report `default_verbosity` only when
`support_verbosity` is `true` and the declared value, trimmed of surrounding
whitespace, is exactly `low`, `medium`, or `high`; in every other case it MUST
be `null`. Source models are served over HTTP only, so both entries MUST report
`prefer_websockets` as `false`, even when `raw_metadata_json` sets it to `true`.

#### Scenario: Source model without a context window gets the default budget

- **GIVEN** an enabled Responses-capable source model with no `contextWindow` configured
- **WHEN** a client calls `GET /backend-api/codex/models`
- **THEN** the model's entry reports `context_window` of 128000
- **AND** `max_context_window` of 128000
- **AND** `shell_type` of `shell_command`
- **AND** conservative defaults for the client-capability fields (for example `supports_search_tool` is `false` and `use_responses_lite` is `false`)

#### Scenario: Operator capability opt-in overrides the defaults

- **GIVEN** a source model whose `raw_metadata_json` sets `"supports_search_tool": true`
- **WHEN** a client calls `GET /backend-api/codex/models`
- **THEN** the model's entry reports `supports_search_tool` as `true`

#### Scenario: Source verbosity is published only with a Codex-valid default

- **GIVEN** a Responses-capable source model whose `raw_metadata_json` sets `"support_verbosity": true` and `"default_verbosity": " medium "`
- **AND** another whose `raw_metadata_json` sets `"support_verbosity": true` and `"default_verbosity": "xhigh"`
- **WHEN** a client calls `GET /backend-api/codex/models` or `GET /v1/models`
- **THEN** both entries report `support_verbosity` as `true`
- **AND** the first reports `default_verbosity` as `medium`
- **AND** the second reports `default_verbosity` as `null`
- **AND** a source model that sets `"support_verbosity": 1` or `"true"` reports `support_verbosity` as `false`

#### Scenario: Source models never prefer websockets

- **GIVEN** a Responses-capable source model whose `raw_metadata_json` sets `"prefer_websockets": true`
- **WHEN** a client calls `GET /backend-api/codex/models` or `GET /v1/models`
- **THEN** the model's entry and its metadata report `prefer_websockets` as `false`
