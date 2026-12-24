# Model Source Routing Specification

## Purpose

Define capability-based routing and accounting for OpenAI-compatible model sources, including field-preserving embeddings forwarding.

## Requirements

### Requirement: Model sources declare an embeddings capability

Each model source MUST carry a persisted `supports_embeddings` boolean
capability flag. The flag MUST default to disabled, so a source created or
migrated without an explicit value MUST NOT be treated as embeddings-capable.
The model-source create, read, and update contracts MUST expose the flag, and
the stored value MUST survive a round trip through those contracts.

#### Scenario: existing sources default to disabled

- **GIVEN** a model source row that predates the embeddings capability
- **WHEN** the schema migration runs
- **THEN** the source reports `supports_embeddings` as disabled
- **AND** its existing chat-completions, responses, and audio-transcription
  routing is unchanged

#### Scenario: capability round-trips through the API

- **WHEN** a client creates or updates a model source with the embeddings
  capability enabled
- **THEN** reading the source back reports the capability as enabled

#### Scenario: omitted capability parses as disabled

- **WHEN** a model-source payload omits `supports_embeddings`
- **THEN** it parses as disabled rather than failing validation

### Requirement: Embeddings route only to capable model sources

The system SHALL expose `POST /v1/embeddings` and MUST serve it only from an
enabled model source of kind `openai_compatible` that declares the embeddings
capability and has the requested model enabled. Embeddings requests MUST NOT
fall back to subscription-backed accounts. When the caller presents an API key
restricted to a set of sources, selection MUST stay inside that set. Beyond
the validated `model` and `input` fields, the request payload MUST be
forwarded to the source verbatim.

#### Scenario: capable source serves the request

- **GIVEN** an enabled model source declaring the embeddings capability with
  the requested model enabled
- **WHEN** a client posts to `/v1/embeddings`
- **THEN** the proxy forwards the payload to that source's `/embeddings`
  endpoint and returns the upstream JSON response

#### Scenario: no capable source is a model error

- **GIVEN** no enabled model source declares the embeddings capability for
  the requested model
- **WHEN** a client posts to `/v1/embeddings`
- **THEN** the proxy returns 404 with an OpenAI-format error envelope using
  code `model_not_found`
- **AND** the request is not routed to a subscription-backed account

#### Scenario: source-restricted API key cannot escape its set

- **GIVEN** an API key restricted to a set of model sources
- **WHEN** the only embeddings-capable source for the model is outside that
  set
- **THEN** the proxy returns `model_not_found`

### Requirement: Embeddings requests are accounted like other source routes

Embeddings responses MUST be inspected for prompt and total token usage. When
the caller's API key requires usage for settlement and the source response
reports none, the proxy MUST fail closed with `usage_unavailable` rather than
serving unmetered traffic. Every embeddings attempt that is dispatched to a
model source MUST produce a request-log entry, with `success` on a forwarded
response and `error` on a forwarding, usage, or settlement failure. That entry
MUST carry the upstream status code when a source returned an HTTP response,
and MUST record the upstream status as absent when the attempt failed before
any response was received. A request rejected before source selection succeeds
is not a dispatched attempt: it MUST NOT produce a request-log entry, because
no source was contacted and no reservation was consumed.

#### Scenario: missing usage fails closed for a limited key

- **GIVEN** an API key whose reservation requires reported usage
- **WHEN** the model source returns an embeddings response without a usage
  object
- **THEN** the proxy returns an error envelope using code `usage_unavailable`
- **AND** records an error request log

#### Scenario: forwarding error propagates the upstream status

- **WHEN** the model source returns an error status for an embeddings request
- **THEN** the proxy returns an OpenAI-format error envelope with that status
- **AND** records an error request log carrying the upstream status code

#### Scenario: transport failure records an attempt without an upstream status

- **WHEN** the request to the model source fails before any HTTP response is
  received
- **THEN** the proxy records an error request log for the attempt with no
  upstream status code

#### Scenario: unroutable model is not a logged attempt

- **GIVEN** no enabled model source declares the embeddings capability for
  the requested model
- **WHEN** a client posts to `/v1/embeddings`
- **THEN** the proxy returns the `model_not_found` envelope without writing a
  request-log entry
- **AND** no reservation is consumed for the rejected request

### Requirement: Embeddings source forwarding preserves field presence

For source-routed `POST /v1/embeddings` requests, the system MUST preserve both
the values and presence of fields beyond the validated `model` and `input`
fields. A field explicitly supplied as null MUST be forwarded as null, a field
omitted by the client MUST remain absent, and a non-null field MUST be forwarded
unchanged. This forwarding behavior MUST NOT change reservation settlement or
request-log metadata.

#### Scenario: explicit null extras remain present

- **WHEN** a client supplies `dimensions: null` and `user: null` in a
  source-routed embeddings request
- **THEN** the compatible source receives both keys with null values

#### Scenario: omitted extras remain absent

- **WHEN** a client omits `dimensions` and `user` from a source-routed
  embeddings request
- **THEN** the compatible source payload does not contain either key

#### Scenario: non-null extras and accounting remain unchanged

- **WHEN** a client supplies non-null embedding extras through a limited API
  key
- **THEN** the compatible source receives those values unchanged
- **AND** the reservation settles from reported usage
- **AND** the successful request log retains its model-source metadata and
  token counts

### Requirement: Owner-unavailable stream health preserves the recovery cause

The service SHALL use the original upstream error code for account-health
recovery when a Responses stream rewrites an upstream failure to
`previous_response_owner_unavailable`. The rewrite MUST NOT change
source-ownership selection, owner pinning, or stale-anchor matching.

#### Scenario: Owner-unavailable rewrite records original recovery code

- **WHEN** an upstream Responses failure with an account-recovery code is
  rewritten to `previous_response_owner_unavailable`
- **THEN** account health receives the original upstream code
- **AND** source ownership and stale-anchor classification remain unchanged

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

### Requirement: The source header deadline grows with the request body

For a streaming Responses request to a model source, the proxy MUST wait for the source's response headers at most 20 seconds plus one second for each whole MiB (1,048,576 bytes) of the serialized outbound body. That deadline MUST NOT exceed 80 seconds or the source's total budget. On expiry the proxy MUST answer `504` with code `model_source_timeout`, release the source connection, and report the applied deadline in both the error message and the warning log.

The outbound body MUST be serialized once, and the proxy MUST NOT keep its serialized copy while it waits for the first response frame. Chat completions streams MUST NOT be subject to this deadline.

#### Scenario: A small body keeps the 20 second deadline

- **GIVEN** an outbound body smaller than 1 MiB
- **WHEN** the source sends no response headers
- **THEN** the request fails with `504 model_source_timeout` at 20 seconds

#### Scenario: A large body that needs more than 20 seconds succeeds

- **GIVEN** an outbound body of 45,100,000 bytes
- **WHEN** the source sends its response headers after 20 seconds and before 63 seconds
- **THEN** the client receives the source's stream with status `200`
- **AND** the source received the same bytes and headers as before this change

#### Scenario: A large body to a hung source still fails

- **GIVEN** an outbound body of 45,100,000 bytes
- **WHEN** the source sends no response headers
- **THEN** the request fails with `504 model_source_timeout` at 63 seconds
- **AND** the message and the warning log report `63s`

#### Scenario: The deadline has a ceiling

- **GIVEN** an outbound body of 61 MiB
- **WHEN** the source sends no response headers
- **THEN** the request fails at 80 seconds

#### Scenario: The source's total budget is shorter

- **GIVEN** a source with a total budget of 40 seconds and an outbound body of 45,100,000 bytes
- **WHEN** the source sends no response headers
- **THEN** the request fails at 40 seconds and reports `40s`
