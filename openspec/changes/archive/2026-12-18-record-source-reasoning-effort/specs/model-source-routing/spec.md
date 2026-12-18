## ADDED Requirements

### Requirement: Model-source request logs record reasoning effort

For source-routed requests on `/v1/responses`, `/backend-api/codex/responses` (HTTP and WebSocket, native and bridged, including compaction triggers) and `/v1/chat/completions` (streaming and non-streaming), the proxy MUST record the effective outbound `reasoning_effort` in `request_logs` so request-log views display it consistently with subscription-routed requests.

`reasoning_effort` MUST be extracted read-only from the final outbound source payload after request shaping, source overrides, API-key enforcement and reasoning sanitization, normalizing supported aliases (`reasoning.effort`, `reasoning_effort`, `reasoningEffort`, `thinking`, `enable_thinking`) to a stripped lowercase effort value. An explicit `null` canonical `reasoning.effort` MUST be treated as absent so a still-forwarded alias is recorded; a non-null canonical effort keeps precedence over aliases. An effort that cannot be stored as PostgreSQL text (contains NUL or a lone surrogate) MUST be recorded as `None` so the rest of the row is still written. When the final outbound payload carries no effort the value MUST be `None`; it MUST NOT be inferred from the model or from an earlier WebSocket turn. Extraction MUST NOT mutate the outbound wire payload or change settlement, token or cost fields. Every terminal request-log row of a Chat Completions source attempt MUST carry the same extracted value. Embeddings and audio transcription rows MUST keep `reasoning_effort` as `None`.

#### Scenario: Source Responses request records the outbound effort

- **GIVEN** an enabled model source whose model request override sets a reasoning effort different from the client's
- **WHEN** a client sends a Responses request over HTTP or WebSocket
- **THEN** the persisted `request_logs` row records the effort the provider received
- **AND** `GET /api/request-logs` returns it as `reasoningEffort`

#### Scenario: A WebSocket turn without effort is logged as absent

- **WHEN** a source WebSocket turn with effort `high` is followed by a turn without any effort
- **THEN** the first row records `high` and the second row records `None`

#### Scenario: Reasoning stripped by source capability is logged as absent

- **GIVEN** a model source whose model does not support reasoning
- **WHEN** a client sends a Chat Completions request containing `reasoning_effort`
- **THEN** sanitization strips the field before forwarding and the persisted row records `reasoning_effort` as `None`
- **AND** a provider alias such as `reasoningEffort` that is still forwarded is recorded as its normalized value

#### Scenario: Chat terminal rows keep the effort without changing billing fields

- **WHEN** a Chat Completions source attempt ends as success, error, `usage_settlement_failed` or a client disconnect, including before the stream body starts
- **THEN** exactly one row is written for the attempt and it records the extracted `reasoning_effort`
- **AND** its token, cost and reservation outcome are unchanged
