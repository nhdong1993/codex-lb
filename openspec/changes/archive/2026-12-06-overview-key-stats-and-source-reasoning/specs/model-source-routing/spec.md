## ADDED Requirements

### Requirement: Model-source request logs record reasoning effort and reported reasoning tokens

For source-routed requests on `/v1/responses`, `/backend-api/codex/responses`, and `/v1/chat/completions` (both streaming and non-streaming), the proxy MUST record the effective outbound `reasoning_effort` and the provider-reported `reasoning_tokens` in `request_logs` so request-log views and usage reporting display reasoning metadata consistently with subscription-routed requests.

`reasoning_effort` MUST be extracted read-only from the final outbound source payload after request shaping, source overrides, and reasoning sanitization, normalizing supported aliases (`reasoning.effort`, `reasoning_effort`, `reasoningEffort`, `thinking`, `enable_thinking`) to a stripped lowercase effort value or `None` without mutating the outbound wire payload.

`reasoning_tokens` MUST be parsed from `output_tokens_details.reasoning_tokens` on Responses JSON and SSE usage payloads and from `completion_tokens_details.reasoning_tokens` on Chat Completions JSON and SSE usage payloads. A reported `0` MUST be preserved as `0`. Missing, boolean, non-integer, negative, or values exceeding `output_tokens` MUST clear only `reasoning_tokens` to `None` without discarding valid `input_tokens` or `output_tokens`. The proxy MUST NOT fabricate reasoning tokens from effort or double-count them into output tokens, cost, or API-key quota settlement.

When a Chat Completions terminal error log omits `usage` to preserve existing token/cost persistence (such as `usage_settlement_failed` after upstream usage was already received), the log entry MUST still preserve the extracted `reasoning_effort` and the upstream-reported `reasoning_tokens` without altering `input_tokens`, `output_tokens`, `cost_usd`, or reservation release behavior. Callers that do not carry reasoning metadata (such as embeddings and audio transcriptions) MUST keep `reasoning_effort` and `reasoning_tokens` as `None`.

#### Scenario: Source Responses and Chat requests persist reasoning effort and reported tokens

- **GIVEN** an enabled OpenAI-compatible model source that supports reasoning and returns `output_tokens_details.reasoning_tokens` (Responses) or `completion_tokens_details.reasoning_tokens` (Chat Completions)
- **WHEN** a client sends a streaming or non-streaming request with a reasoning effort (or alias such as `thinking` / `enable_thinking` or a source model request override)
- **THEN** the persisted `request_logs` row records the normalized outbound `reasoning_effort` and exact provider-reported `reasoning_tokens`
- **AND** `GET /api/request-logs` returns both fields for that row without altering outbound wire bytes or settlement totals

#### Scenario: Reasoning stripped by source capability is logged as absent

- **GIVEN** an OpenAI-compatible model source whose model does not support reasoning (`allow_reasoning=False`)
- **WHEN** a client sends a Chat Completions request containing `reasoning_effort`
- **THEN** sanitization strips reasoning fields before forwarding
- **AND** the persisted `request_logs` row records `reasoning_effort` as `None`

#### Scenario: Reported zero is preserved and invalid reasoning counts fail safely

- **WHEN** a model source returns `reasoning_tokens: 0` inside valid usage details
- **THEN** `SourceUsage.reasoning_tokens` and the persisted `request_logs` row record `0`
- **AND** when a model source returns a boolean, negative, non-integer, or `reasoning_tokens > output_tokens` value, `SourceUsage` preserves `input_tokens` and `output_tokens` while recording `reasoning_tokens` as `None`

#### Scenario: Chat settlement failure after usage preserves reported reasoning without altering billing fields

- **GIVEN** a limited API key sends a non-streaming or buffered streaming `/v1/chat/completions` request to a model source that returns usage including `completion_tokens_details.reasoning_tokens`
- **WHEN** API-key usage settlement fails and the reservation is released
- **THEN** exactly one `error` request-log row is written with `error_code="usage_settlement_failed"`
- **AND** the row preserves the extracted `reasoning_effort` and provider-reported `reasoning_tokens` while keeping `input_tokens` and `output_tokens` as `None` and `cost_usd` at the existing persisted `0.0` baseline

#### Scenario: Error or disconnect before upstream usage leaves reasoning tokens absent

- **WHEN** a model-source request fails or is cancelled before any upstream usage object is received
- **THEN** the persisted `request_logs` row records the extracted `reasoning_effort` and `reasoning_tokens` as `None`
