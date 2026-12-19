## MODIFIED Requirements

### Requirement: OpenAI-compatible image edit endpoint

The system SHALL expose `POST /v1/images/edits` and accept the OpenAI Images Edits multipart shape (`image` repeatable file part, optional `mask`, plus `model`, `prompt`, `n`, `size`, `quality`, `background`, `output_format`, `output_compression`, `partial_images`, `stream`, `user`). The endpoint MUST apply the same model gating and parameter rules as `/v1/images/generations`. The endpoint MUST forward `image[]` and `mask` parts as `input_image` content (base64 data URLs) inside the internal Responses request. When a `mask` is present, the internal prompt MUST state that it applies to the first source image and that only its fully transparent regions (alpha = 0) are to be edited, matching OpenAI mask semantics.

#### Scenario: Compatible image edit request returns a JSON envelope

- **WHEN** a client sends multipart `POST /v1/images/edits` with at least one `image` file part, `model=gpt-image-2`, and a non-empty `prompt`
- **THEN** the service returns 200 with a JSON body of shape `{created, data: [{b64_json, revised_prompt}], usage}`

#### Scenario: Mask marks the transparent regions for editing

- **WHEN** an edit request includes a `mask` part
- **THEN** the internal prompt tells the host model to edit only the fully transparent regions of the first source image and to preserve all other regions
- **AND** an edit request without a `mask` forwards the client prompt unchanged

#### Scenario: Unsupported variations endpoint is rejected

- **WHEN** a client sends `POST /v1/images/variations`
- **THEN** the service returns 404 with OpenAI `not_found_error` and a message indicating that variations are not supported

### Requirement: Image generation streaming uses canonical OpenAI Images events

When a client requests `stream=true` on `/v1/images/generations` or `/v1/images/edits`, the system SHALL translate upstream Responses SSE events into the OpenAI Images streaming format. Event names MUST use the `image_generation.` prefix on generation routes and the `image_edit.` prefix on edit routes. The system MUST emit a `partial_image` event for each upstream `response.image_generation_call.partial_image` and a `completed` event for *every* `image_generation_call` ResponseItem the upstream surfaces, in arrival order, when the trailing `response.completed` arrives. The `usage` field MUST be attached only to the final `completed` event so multi-image responses match the OpenAI Images streaming shape. The system MUST NOT forward Responses-specific events (`response.created`, `response.in_progress`, `response.image_generation_call.in_progress`, `response.image_generation_call.generating`, reasoning/content events) to the client. The system MUST also surface upstream errors that occur before the first SSE chunk as a structured OpenAI error envelope rather than a broken/truncated stream body.

#### Scenario: Partial images are forwarded with stable field names

- **WHEN** the upstream stream emits `response.image_generation_call.partial_image` with `partial_image_b64` and `partial_image_index`
- **THEN** the client receives `image_generation.partial_image` (`image_edit.partial_image` on edit routes) with `b64_json` set to `partial_image_b64`, the same `partial_image_index`, and the upstream `size`, `quality`, `background`, and `output_format`

#### Scenario: Final image completes the stream

- **WHEN** the upstream stream emits `response.output_item.done` with `item.type == "image_generation_call"` and a non-empty `result`
- **THEN** the client receives `image_generation.completed` (`image_edit.completed` on edit routes) with `b64_json`, `revised_prompt`, `size`, `quality`, `background`, and `output_format`, followed by a terminating `[DONE]`-equivalent event

#### Scenario: Upstream image generation failure becomes a single error event

- **WHEN** the upstream stream surfaces `response.failed` or an `image_generation_call` with `status == "failed"`
- **THEN** the client receives a single `error` event using an OpenAI error envelope and the SSE stream is closed cleanly

### Requirement: Image routes participate in usage accounting and policy

The system SHALL apply API-key allowed-model policy and model-scoped usage
limits to `/v1/images/*` using the publicly-requested `gpt-image-*` value as the
effective model. The system SHALL record the publicly-requested `gpt-image-*`
value (not the internal host model) in the request log's `model` column once the
upstream response id becomes known. When upstream reports image input or output
tokens, the same log row SHALL carry those image tokens (a missing count is
zero) instead of the host model's `response.usage`, and its cost SHALL be
computed from them; otherwise the host usage is kept. A successful image generation or edit that
owns a limited API-key reservation SHALL transfer that reservation exactly once
to persistence-drained settlement using captured `tool_usage.image_gen` tokens,
while the internal Responses stream SHALL NOT receive a second settlement
owner. When a non-streaming request is cancelled or fails while the upstream
stream is being collected, the reservation SHALL be settled with the image
tokens already captured, or released when none were captured, and the original
failure SHALL propagate. An unexpected failure before the first upstream frame
SHALL release the reservation. Failed or cancelled finalization SHALL preserve the completed public
image response and transfer ownership to the tracked retrying release fallback.

#### Scenario: API key allowed-model policy blocks gpt-image-2

- **WHEN** an API key's `allowed_models` list does not include `gpt-image-2`
- **THEN** requests to `/v1/images/generations` or `/v1/images/edits` with `model=gpt-image-2` return 403 `model_not_allowed`

#### Scenario: Request log surfaces the publicly requested image model

- **WHEN** an `/v1/images/*` request completes successfully against an internal host Responses model (for example `gpt-5.5`)
- **THEN** the resulting `request_logs` row has `model` equal to the publicly requested value (for example `gpt-image-2`) so dashboards and usage views surface the user-visible model rather than the internal host model

#### Scenario: Request log cost uses image tokens

- **WHEN** an `/v1/images/*` request completes with host `response.usage` that differs from `tool_usage.image_gen`
- **THEN** the `request_logs` row stores the `tool_usage.image_gen` input, output, and cached tokens, no reasoning tokens, and the cost of those tokens at the public image model's price

#### Scenario: Non-streaming request fails after the image was produced

- **GIVEN** upstream has sent `response.completed` with image tokens
- **WHEN** the request is cancelled or fails before the response is returned
- **THEN** the API-key reservation is finalized with those image tokens

#### Scenario: Non-streaming request fails before image tokens are known

- **WHEN** the request is cancelled or fails before upstream reports image tokens
- **THEN** the API-key reservation is released and the reserved quota is restored

#### Scenario: Failed image-token settlement retains tracked release ownership

- **GIVEN** a limited API key owns a reservation for a successful image generation or edit request
- **AND** the internal Responses stream receives no API-key reservation
- **AND** the image adapter captures authoritative `tool_usage.image_gen` tokens
- **WHEN** tracked finalization fails or is cancelled while the reservation remains `reserved`
- **THEN** the completed public Images JSON response or SSE completion remains available
- **AND** settlement ownership transfers to a persistence-drained fallback release task
- **AND** transient release failures keep that task tracked and retrying until release succeeds or graceful persistence drain reports timeout
- **AND** a successful fallback restores pre-reserved quota exactly once without recording `response.usage` or starting a second image settlement

### Requirement: Codex-base Images API aliases

The system SHALL expose `POST /backend-api/codex/images/generations` and
`POST /backend-api/codex/images/edits` as Codex-base equivalents of the
existing `/v1/images/generations` and `/v1/images/edits` handlers. The edit
route MUST accept Codex's JSON `images` array, whose entries contain base64
`image_url` data URLs, and decode those entries before it delegates to the
existing edit pipeline. The edit alias MUST reject more than 16 entries before
decoding any of them, matching the `/v1/images/edits` source-image limit. The
aliases MUST apply the same authentication,
validation, account-routing, observability, response-shape, and error-envelope
behavior as their `/v1` counterparts. The aliases MUST NOT be included in the
OpenAPI schema because `/v1/images/*` remains the canonical OpenAI-compatible
surface.

#### Scenario: Codex-base image generation uses the existing handler

- **WHEN** a Codex client sends `POST /backend-api/codex/images/generations`
  with an invalid image model
- **THEN** the service returns the same 400 OpenAI `invalid_request_error` with
  `param: model` as `POST /v1/images/generations`

#### Scenario: Codex-base image editing uses the existing handler

- **WHEN** a Codex client sends JSON `POST /backend-api/codex/images/edits`
  without a non-empty `images[].image_url` data URL
- **THEN** the service returns a 400 OpenAI `invalid_request_error` with
  `param: images`, rather than `405 Method Not Allowed` or a missing-prompt error

#### Scenario: Codex-base image editing limits the image count

- **WHEN** a Codex client sends more than 16 `images` entries
- **THEN** the service returns a 400 OpenAI `invalid_request_error` with `param: images` without decoding an image, reserving usage, or selecting an account

#### Scenario: Codex-base alias failures before the handler record route observability

- **WHEN** a request to `POST /backend-api/codex/images/generations` or
  `POST /backend-api/codex/images/edits` fails before the route handler runs
  (for example API-key authentication or request-body validation handled by
  the shared exception layer)
- **THEN** the service records the `images_route_complete` observability entry
  (log and metrics) with the same `generations`/`edits` route label as the
  `/v1` counterpart, exactly once

### Requirement: Internal host selection
Images generation and edit routes MUST select the first candidate with nonempty registry plan visibility and no suppression, ordered as `gpt-6-luna`, `gpt-5.6-luna`, `gpt-5.5`. If none qualifies, they MUST use `gpt-6-luna`. Public image model IDs MUST remain unchanged.

#### Scenario: Preferred host is visible
- **WHEN** every candidate has registry plan visibility without suppression
- **THEN** the internal model is `gpt-6-luna`

#### Scenario: Cold registry uses the newest bootstrap host
- **WHEN** the registry uses the bootstrap catalog, which does not list `gpt-6-luna`
- **THEN** the internal model is `gpt-5.6-luna`

#### Scenario: Preferred models unavailable in registry
- **WHEN** only `gpt-5.5` has registry plan visibility without suppression
- **THEN** the internal model is `gpt-5.5`

#### Scenario: No candidate qualifies
- **WHEN** no candidate has plan visibility without suppression
- **THEN** the selected host is `gpt-6-luna` and existing downstream error handling applies
