# images-api-compat Specification

## Purpose
Define the OpenAI-compatible Images API adapter that exposes public `gpt-image-*`
requests while routing through the existing Responses `image_generation` tool
pipeline.

## Requirements

### Requirement: OpenAI-compatible image generation endpoint

The system SHALL expose `POST /v1/images/generations` and accept the OpenAI Images API request shape (`model`, `prompt`, `n`, `size`, `quality`, `background`, `output_format`, `output_compression`, `moderation`, `partial_images`, `stream`, `user`). The endpoint MUST require `model` to be an admitted image model name (see "Image model names are admitted by pattern"). When `model` is omitted, the effective model MUST resolve as the API key's `enforced_model` when it is an image model, otherwise the effective `images_default_model` (dashboard value, else `CODEX_LB_IMAGES_DEFAULT_MODEL`, else `gpt-image-2`). The endpoint MUST NOT expose the internal "host" Responses model used to invoke the built-in `image_generation` tool.

#### Scenario: Compatible image generation request returns a JSON envelope

- **WHEN** a client sends `POST /v1/images/generations` with `model=gpt-image-2`, a non-empty `prompt`, and no `stream`
- **THEN** the service returns 200 with a JSON body of shape `{created, data: [{b64_json, revised_prompt}], usage}` containing exactly one entry

#### Scenario: Unsupported model is rejected

- **WHEN** a client sends `POST /v1/images/generations` with `model` that is not an admitted image model name (for example `dall-e-3` or `gpt-image-2.6_flare`)
- **THEN** the service returns 400 with OpenAI `invalid_request_error` and `param: model`

#### Scenario: Per-model parameter rules are enforced for gpt-image-2

- **WHEN** a client sends `gpt-image-2` with `background=transparent` or `input_fidelity=low|high`, or with `size` violating the gpt-image-2 size constraints (max edge ≤ 3840 px, both edges multiples of 16, ratio ≤ 3:1, total pixels in [655_360, 8_294_400])
- **THEN** the service returns 400 with OpenAI `invalid_request_error` describing the rejected parameter

#### Scenario: Per-model parameter rules are enforced for legacy gpt-image models

- **WHEN** a client sends `gpt-image-1.5`, `gpt-image-1`, or `gpt-image-1-mini` with `size` outside `{1024x1024, 1536x1024, 1024x1536, auto}`
- **THEN** the service returns 400 with OpenAI `invalid_request_error` and `param: size`

#### Scenario: Multi-image requests are rejected until upstream support arrives

- **WHEN** a client sends `/v1/images/generations` or `/v1/images/edits` with `n > 1`
- **THEN** the service returns 400 with OpenAI `invalid_request_error` and `param: n`, with a message that explains the upstream `image_generation` tool does not yet support multi-image responses
- **AND** no settings override SHALL raise the accepted request `n` above 1 until codex-lb implements client-side fan-out or upstream exposes first-class multi-image support

#### Scenario: Missing model defaults to images_default_model

- **GIVEN** the API key has no enforced model
- **WHEN** a client sends `/v1/images/generations` or `/v1/images/edits` without `model`
- **THEN** the service uses the effective `images_default_model` (dashboard value, else environment, else `gpt-image-2`) as the publicly-effective model for validation, request log accounting, and the internal `image_generation` tool config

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

### Requirement: Image generation is implemented as a Responses tool adapter

The system SHALL implement `/v1/images/generations` and `/v1/images/edits` by issuing an internal `/v1/responses` request whose `tools` array includes `{"type": "image_generation", ...}` and whose `input` is constructed to deterministically force a single `image_generation` tool call. The system MUST route that internal request through the existing proxy account-selection, sticky session, retry, and authentication pipeline. The system MUST NOT introduce a new `chatgpt-token → openai-api-key` token-exchange path solely to support these endpoints.

#### Scenario: Internal Responses call uses existing routing

- **WHEN** any `/v1/images/*` request is processed
- **THEN** account selection, sticky-session affinity, API-key validation, and request budgeting use the same code paths as `/v1/responses`

#### Scenario: Multipart edits become input_image content

- **WHEN** an edit request includes `image` and optional `mask` multipart parts
- **THEN** each binary part is encoded as a `data:` URL and inserted as `input_image` content in the internal Responses input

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

The system SHALL apply the API key's image-model policy and model-scoped usage
limits to `/v1/images/*` using the effective public image model: the API key's
`enforced_model` when it is an image model, otherwise the requested model or configured image
default. The system SHALL record that effective public image value in the
request log's `model` column once the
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

- **GIVEN** an API key has no enforced image model
- **WHEN** its image policy does not include `gpt-image-2`, or allows no image model
- **THEN** requests to `/v1/images/generations` or `/v1/images/edits` with `model=gpt-image-2` return 403 `model_not_allowed`

#### Scenario: Request log surfaces the publicly requested image model

- **WHEN** an `/v1/images/*` request completes successfully against an internal host Responses model (for example `gpt-5.5`)
- **THEN** the resulting `request_logs` row has `model` equal to the effective public image value after API-key enforcement (for example `gpt-image-2`) so dashboards and usage views surface the user-visible model rather than the internal host model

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

#### Scenario: Regular model restrictions do not block images

- **GIVEN** an API key that allows or enforces only regular models and has no image policy
- **WHEN** it sends a valid image generation or edit request with an admitted image model
- **THEN** the request is authorized with that image model

### Requirement: Image routes expose bounded operational observability

The system SHALL emit structured route-completion logs and Prometheus metrics for `/v1/images/generations` and `/v1/images/edits`. Observability labels MUST be bounded to route, model label, stream flag, HTTP status and outcome. They MUST NOT include prompts, image bytes, file names, access tokens or raw upstream payloads.

The model label MUST be:
- the effective public model when it is a known supported ID;
- `other` for any other admitted name;
- `invalid` for a rejected name;
- `unknown` when no model is available.

The duration start time MUST be captured at HTTP ingress, before authentication, body admission or handler execution, by a pure ASGI middleware that stores it in the request scope state. Pre-handler rejections MUST measure duration from that ingress start time.

#### Scenario: Successful image request records completion telemetry

- **WHEN** an `/v1/images/generations` or `/v1/images/edits` request completes successfully
- **THEN** the service emits an `images_route_complete` log line with the public image route, model label, stream flag, status, outcome and duration
- **AND** increments `codex_lb_image_requests_total` and observes `codex_lb_image_request_duration_seconds` with the same bounded labels

#### Scenario: Admitted unknown names share one label

- **WHEN** requests use `gpt-image-3` and `gpt-image-latest`
- **THEN** both the metrics and the `images_route_complete` log record model label `other`
- **AND** a request using `gpt-image-2.6-flare` records `gpt-image-2.6-flare`, and a rejected `dall-e-3` records `invalid`

#### Scenario: Failed image request records completion telemetry

- **WHEN** an image request is rejected by validation or mapped from an upstream/image-generation error
- **THEN** the service emits the same bounded `images_route_complete` fields with a non-success outcome
- **AND** increments the image request counter and duration histogram without logging prompt or binary image content

#### Scenario: Pre-handler rejection measures duration from ingress

- **WHEN** an image route request is rejected before its handler runs (for example an oversized multipart upload or a missing API key)
- **THEN** the recorded duration uses the start time stamped into the request scope state at HTTP ingress
- **AND** non-image HTTP paths and WebSocket scopes receive no such stamp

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

### Requirement: Image edit multipart uploads are authorized and bounded

`POST /v1/images/edits` MUST complete its existing proxy authorization dependencies before reading multipart body bytes. It MUST accept at most 16 source-image file parts across `image` and `image[]`, at most one `mask`, no unknown file-part names, no more than 32 text fields of at most 256 KiB each, every individual file smaller than 50,000,000 bytes, fewer than 50,000,000 bytes across all source images and the mask, and a complete multipart body no greater than 64 MiB (67,108,864 bytes).

The service MUST enforce the body limit against both a usable declared `Content-Length` and actual streamed bytes. It MUST enforce file, aggregate-binary, and text limits before retaining crossing bytes, close multipart spools before usage reservation, account selection, base64 conversion, or internal Responses forwarding, and add no new runtime setting.

This route-owned policy MUST take precedence over the generic raw HTTP body budget for `POST /v1/images/edits`. Its exact-path content-encoding gate MUST run outside the generic raw and decompression guards regardless of the declared media type. Requests handled by that gate, and unencoded requests declared as multipart, MUST NOT be rejected by the generic guards before proxy authorization or the dedicated parser applies this capability's body limit. An unencoded request that does not declare multipart remains under generic admission and MAY be rejected there before authorization. This exception MUST NOT change generic ingress behavior for any other operation.

Byte-limit failures MUST return HTTP 413 with OpenAI error `code = payload_too_large` and `type = invalid_request_error`; a known file-part failure MUST set `param = image` or `param = mask`. Multipart syntax, count, and required-field failures MUST retain OpenAI-compatible invalid-request behavior. Every parser rejection MUST emit exactly one bounded image-route observation with HTTP status and `outcome = invalid_request`.

#### Scenario: Unauthorized image edit does not consume the body

- **WHEN** an image-edit request fails the existing proxy API-key authorization
- **THEN** the authentication response is returned before the ASGI request body is consumed
- **AND** no multipart temporary file is created
- **AND** exactly one auth-error route observation is recorded without parsing the multipart body, using bounded pre-parse labels

#### Scenario: Bounded image edit remains compatible

- **WHEN** an authorized image-edit request supplies at least one source image, an optional mask, required text fields, and all parts are within their limits
- **THEN** the service preserves the ordered `image` and `image[]` bytes, content types, mask, and validated form fields through the existing image-edit pipeline

#### Scenario: Source image count combines canonical and bracketed keys

- **WHEN** the combined number of `image` and `image[]` file parts exceeds 16, the request contains more than one `mask`, or an unknown file-part name is present
- **THEN** the service returns an OpenAI-compatible HTTP 400 invalid-request response
- **AND** no image bytes are base64-encoded or forwarded internally

#### Scenario: Declared or streamed image-edit body exceeds its limit

- **WHEN** a usable `Content-Length` exceeds 64 MiB or actual streamed multipart bytes cross 64 MiB
- **THEN** the service returns HTTP 413 with OpenAI error `code = payload_too_large` and `type = invalid_request_error`
- **AND** no usage reservation, account selection, base64 conversion, or internal Responses request occurs

#### Scenario: Image binary limit is exceeded

- **WHEN** one source image or mask reaches 50,000,000 bytes, or their combined binary bytes reach 50,000,000
- **THEN** the service returns HTTP 413 with OpenAI error `code = payload_too_large`, `type = invalid_request_error`, and the applicable `image` or `mask` parameter
- **AND** bytes beyond the applicable limit are not retained in a spool or handler buffer

#### Scenario: Image text-field resources are bounded

- **WHEN** an image-edit request exceeds 32 text fields or 256 KiB in any text part
- **THEN** the service rejects the request with the documented OpenAI-compatible count or byte-limit response
- **AND** it records one invalid-request route observation without invoking image-edit route logic

#### Scenario: Compressed image edit is rejected without prebuffering

- **GIVEN** image edit has passed proxy authorization
- **WHEN** it declares a non-identity `Content-Encoding`
- **THEN** the service returns HTTP 400 with OpenAI error `code = invalid_request_error` and `type = invalid_request_error` before reading the request body
- **AND** a no-op `identity` encoding is handled as an ordinary multipart request governed by the 64 MiB dedicated body limit
- **AND** exactly one invalid-request route observation is recorded without parsing the multipart body

#### Scenario: Generic ingress does not preempt encoded image-edit authorization

- **GIVEN** an image-edit request fails proxy authorization
- **WHEN** it declares a non-identity `Content-Encoding` and a `Content-Length` greater than the generic raw HTTP budget
- **THEN** the existing authentication response is returned instead of a generic HTTP 413 or encoded-body HTTP 400
- **AND** the request body is not consumed
- **AND** exactly one auth-error route observation is recorded

#### Scenario: Image-edit cleanup preserves transport failures

- **WHEN** parsing succeeds, fails a limit, encounters malformed multipart, receives a client disconnect, or is cancelled
- **THEN** every created multipart spool is closed
- **AND** disconnect and cancellation are not converted to HTTP 413

### Requirement: Daybreak capability intent fails closed on Images HTTP routes

The Codex-base and `/v1` image generation and edit routes MUST require a valid proxy API key whenever `X-Codex-LB-Required-Capability` is present, even when deployment-wide API-key authentication is disabled. After authentication they MUST return HTTP 400 with `error.code = "required_capability_transport_unsupported"` before request-body parsing that is not already required by framework validation, model-source lookup, usage reservation, account selection, internal Responses construction, or upstream dispatch. The rejection MUST emit exactly one bounded `images_route_complete` observation. Headerless Images requests MUST preserve their existing behavior.

#### Scenario: Authenticated Daybreak image request fails closed

- **WHEN** the Daybreak provider sends a generation or edit request with its valid proxy API key and capability carrier
- **THEN** the Images route returns HTTP 400 `required_capability_transport_unsupported`
- **AND** no model source, reservation, account, internal Responses request, or upstream attempt is selected
- **AND** exactly one bounded invalid-request route observation is emitted

#### Scenario: Daybreak image request authenticates before transport denial

- **WHEN** a capability-bearing generation or edit request omits the proxy API key or supplies an invalid key
- **THEN** the Images route returns the existing HTTP 401 `invalid_api_key` response
- **AND** no image body is decoded and no account or upstream request is selected

#### Scenario: Ordinary Images behavior remains unchanged

- **WHEN** an Images request omits the required-capability carrier
- **THEN** the route retains its existing authentication, validation, account-routing, observability, and response behavior

### Requirement: GPT Image 2.5 variants are accepted by the Images adapter

The Images adapter MUST accept `gpt-image-2.5-sunburst`, `gpt-image-2.5-flare`, `gpt-image-2.6-sunburst`, `gpt-image-2.6-flare`, and every other name admitted by pattern, on:
- `/v1/images/generations`, `/v1/images/edits`, and their `/backend-api/codex/images/*` equivalents;
- generation JSON, edit multipart and Codex edit data-URL inputs;
- streaming and non-streaming output.

Existing trailing-slash and mounted-path behavior MUST remain equivalent for these names.

After existing request-schema admission, the effective public image model MUST be the API key's `enforced_model` when that is an image model. Otherwise it is the explicit requested model, and otherwise the effective `images_default_model`. Cross-field parameter validation, image-policy checks, model-scoped reservations, tool forwarding and request accounting MUST use that effective public model. The adapter MUST forward that effective ID unchanged in the internal `image_generation` tool's `model`, independently of the Responses host model. An enforced model that is not an image model MUST have no effect on the Images routes.

On the verified paid ChatGPT path, upstream reports `gpt-image-2-codex` for every request, whatever model is requested. The requested name therefore serves client compatibility, API-key policy and accounting; it does not select an engine. The built-in default MUST remain `gpt-image-2`.

#### Scenario: Either variant reaches generation and edit tools unchanged

- **GIVEN** an authorized, valid image generation or edit request using a GPT Image 2.5 or 2.6 ID and no API-key enforced model
- **WHEN** any supported Images route processes the request
- **THEN** the internal image tool receives the exact requested ID
- **AND** the internal host selection follows the existing Responses host policy
- **AND** a successful upstream image result is translated into the existing route-specific JSON or SSE response shape

#### Scenario: A configured variant resolves an omitted model

- **GIVEN** the effective `images_default_model` is a GPT Image 2.5 or 2.6 ID and the API key has no enforced model
- **WHEN** a valid generation or edit request omits `model`
- **THEN** validation, forwarding, authorization and accounting use that configured ID
- **AND** without any dashboard or environment override, an omitted model still resolves to `gpt-image-2`

#### Scenario: Enforced model determines the parameter profile

- **GIVEN** an API key enforces `gpt-image-2` and permits that model
- **WHEN** the client requests a GPT Image 2.5 or 2.6 variant with `quality=max`
- **THEN** the request fails with HTTP 400 and `param: quality` under the effective `gpt-image-2` profile
- **AND** no upstream request is opened

#### Scenario: An enforced variant takes precedence over request and default

- **GIVEN** an API key enforces and permits `gpt-image-2.5-flare`
- **WHEN** a generation or edit request supplies `gpt-image-2.5-sunburst`, or omits `model`, with parameters valid for Flare
- **THEN** validation, the image tool, allowed-model checks, reservations and request accounting use `gpt-image-2.5-flare`
- **AND** the Responses host remains independent of that enforced image ID

#### Scenario: Unknown or unplanned snapshot IDs are rejected

- **WHEN** an Images request uses a name outside the admission pattern (for example `gpt-image-2.5_unknown`, a name longer than 64 characters, or a non-`gpt-image-` ID)
- **THEN** the service returns HTTP 400 with an OpenAI `invalid_request_error` and `param: model`
- **AND** it does not open an upstream request
- **AND** a name that matches the pattern, including a dated snapshot such as `gpt-image-2.5-flare-2026-09-08` or `gpt-image-2.5-unknown`, is admitted instead

### Requirement: GPT Image 2.5 parameters have a distinct validation profile

For every admitted image model other than exactly `gpt-image-2` and the legacy `gpt-image-1.5`, `gpt-image-1` and `gpt-image-1-mini`, the adapter MUST:
- accept quality `auto`, `low`, `medium`, `high`, `xhigh` and `max`, with `auto` as the default;
- accept `size=auto`, or positive `WIDTHxHEIGHT` dimensions where both edges are multiples of 16, each edge is at most 3840 pixels, the longer-to-shorter edge ratio is at most 3:1, and the total pixel count is between 655360 and 8294400 inclusive.

Background MUST accept `auto`, `opaque` and `transparent`. Explicit `transparent` MUST require `output_format=png` or `webp`; explicit `transparent` with `jpeg` MUST return HTTP 400 with `param: output_format`. These models MUST reject a supplied non-null `input_fidelity` with `param: input_fidelity` under this adapter contract. The existing `n=1`, the `partial_images` range of 0 through 3, and the remaining common parameter limits MUST remain in force.

Invalid parameters MUST return the existing OpenAI `invalid_request_error` envelope before upstream dispatch. Accepted values MUST be preserved in the internal tool configuration, subject to the existing streaming-only handling of `partial_images`. These quality and background permissions MUST NOT change legacy model validation.

#### Scenario: Extended quality and custom size are preserved

- **WHEN** a valid generation or edit request selects a model using this profile with `quality=xhigh` or `max` and `size=1536x864`
- **THEN** the service accepts and forwards those values unchanged
- **AND** streaming output preserves upstream-supplied quality and size metadata in the existing route-specific SSE events
- **AND** non-streaming output keeps the existing `{created, data, usage?}` envelope without adding quality or size fields

#### Scenario: Transparent output requires a compatible format

- **WHEN** a model using this profile requests `background=transparent` with `output_format=png` or `webp`
- **THEN** the request passes background and format validation
- **WHEN** the same request specifies `output_format=jpeg`
- **THEN** it fails before dispatch with HTTP 400, `type: invalid_request_error` and `param: output_format`

#### Scenario: Invalid dimensions and extended legacy quality are rejected

- **WHEN** a model using this profile requests a size outside any of the specified dimension, ratio or pixel-count limits
- **THEN** it fails before dispatch with HTTP 400 and `param: size`
- **WHEN** a legacy supported image model requests `quality=xhigh` or `max`
- **THEN** it still fails with HTTP 400 and `param: quality`

#### Scenario: Unsupported fidelity and multi-image requests remain rejected

- **WHEN** a model using this profile supplies `input_fidelity=low` or `high` with otherwise valid parameters
- **THEN** the service returns HTTP 400 with `param: input_fidelity`
- **WHEN** an otherwise valid request specifies `n=2`
- **THEN** the service returns HTTP 400 with `param: n`

### Requirement: GPT Image 2.5 requests preserve public identity and upstream failures

For either variant, policy checks, model-scoped reservations, request logs, and successful route telemetry MUST use the effective public image ID after existing API-key enforcement. A successful image result MUST use the existing image-tool usage settlement contract and MUST NOT settle a second time as the host model. Unsupported upstream model or parameter failures MUST retain the existing OpenAI-compatible error translation; after effective-model resolution, the adapter MUST NOT silently replace a variant or quality with a different value to turn that failure into success.

#### Scenario: Public identity is retained through settlement

- **WHEN** either variant returns a successful image result with image-tool token usage
- **THEN** request logging and image-route telemetry retain the effective public ID
- **AND** a limited API-key reservation is settled exactly once using captured image-tool usage

#### Scenario: Upstream model or quality rejection is surfaced

- **WHEN** upstream rejects an accepted variant or its requested quality
- **THEN** the client receives the existing structured failure representation for its JSON or streaming route
- **AND** the adapter does not retry using a substituted image model or lower quality
- **AND** the reservation is finalized or released by the existing single-owner failure path

### Requirement: Internal host selection
Images generation and edit routes MUST select the first candidate with nonempty registry plan visibility and no suppression, ordered as `gpt-6-luna`, `gpt-5.6-luna`, `gpt-5.5`. If none qualifies, they MUST use `gpt-6-luna`. Public image model IDs MUST remain unchanged.

#### Scenario: Cold registry prefers the current host
- **WHEN** the registry uses the bootstrap catalog
- **THEN** the internal model is `gpt-6-luna`

#### Scenario: Preferred model unavailable in registry
- **WHEN** only `gpt-5.5` among the candidates has registry plan visibility without suppression
- **THEN** the internal model is `gpt-5.5`

#### Scenario: No candidate qualifies
- **WHEN** neither candidate has plan visibility without suppression
- **THEN** the selected host is `gpt-6-luna` and existing downstream error handling applies

### Requirement: Image model names are admitted by pattern

The Images adapter MUST admit an image model name when it is a known supported ID, or when it is at most 64 characters long and fully matches `gpt-image-[a-z0-9]+(?:[.-][a-z0-9]+)*`. A partial match MUST NOT count; for example a trailing newline is rejected. This applies to `/v1/images/generations`, `/v1/images/edits`, their `/backend-api/codex/images/*` equivalents, and to the dashboard image default setting.

The known supported IDs are `gpt-image-2.6-sunburst`, `gpt-image-2.6-flare`, `gpt-image-2.5-sunburst`, `gpt-image-2.5-flare`, `gpt-image-2`, `gpt-image-1.5`, `gpt-image-1` and `gpt-image-1-mini`.

Profile selection MUST be:
- `gpt-image-1.5`, `gpt-image-1` and `gpt-image-1-mini` use the legacy profile;
- exactly `gpt-image-2` uses the Image 2 profile;
- every other admitted name uses the GPT Image 2.5 profile.

A name that is not admitted MUST return HTTP 400 with an OpenAI `invalid_request_error` and `param: model`, without opening an upstream request. A name that is syntactically valid but mistyped (for example `gpt-image-2.6-flar`) is admitted. The upstream paid ChatGPT path does not select an engine by name, so the adapter does not try to detect such typos.

API-key image-policy and `enforced_model` checks MUST keep comparing exact effective IDs, so pattern admission MUST NOT widen what a restricted key may use.

#### Scenario: New and future names are admitted and forwarded unchanged

- **WHEN** an authorized request uses `gpt-image-2.6-flare`, `gpt-image-2.6-sunburst`, `gpt-image-3`, `gpt-image-latest` or `gpt-image-2.5-flare-2026-09-08`
- **THEN** the service accepts it and the internal `image_generation` tool receives that exact ID
- **AND** request logs record that ID

#### Scenario: Malformed names are rejected before upstream

- **WHEN** a request uses `dall-e-3`, `gpt-image-`, `gpt-image-2.6_flare`, a 65-character name, or a name with a trailing newline
- **THEN** the service returns HTTP 400 with `param: model`
- **AND** no upstream request is opened

#### Scenario: Unknown names use the GPT Image 2.5 profile

- **WHEN** a request uses `gpt-image-3` with `quality=max` and `size=1536x864`
- **THEN** the request passes parameter validation
- **WHEN** it uses `background=transparent` with `output_format=jpeg`, or a non-null `input_fidelity`
- **THEN** it fails with HTTP 400 naming that parameter

### Requirement: Image default model is managed from the dashboard

`images_default_model` MUST be an inheritable dashboard setting stored in the nullable column `dashboard_settings.images_default_model`. The effective value MUST resolve in this order: the non-NULL dashboard value; otherwise the `CODEX_LB_IMAGES_DEFAULT_MODEL` environment value when it is set; otherwise `gpt-image-2`. The settings row MUST NOT be seeded from the environment.

`GET /api/settings` and the `PUT /api/settings` response MUST report the effective value as `imagesDefaultModel` and its provenance under `provenance.images_default_model`. `PUT /api/settings` MUST treat the field as tri-state:
- an omitted field leaves the value unchanged;
- an explicit `null` returns the setting to inheritance;
- a string is stored when it is an admitted image model name. Any other string, including an empty one, MUST return HTTP 400 and change nothing.

Images routes MUST read the setting through the request-bound dashboard overlay. The effective model MUST resolve in this order: the API key's `enforced_model` when it is an image model; otherwise the requested model; otherwise the effective `images_default_model`. A saved value MUST apply on the replica that accepted the PUT for the next request, and on other replicas after the existing settings-snapshot invalidation.

The dashboard MUST show the setting as one row in Settings → Advanced → Models, using the shared inherited affordance.
- Saving an empty field sends `null`.
- Suggestions are limited to admitted image model names from `GET /api/models`.
- Controls are disabled while busy or without write permission.
- When the settings response does not contain `imagesDefaultModel`, the row is hidden, because the backend predates the setting.
- When a PUT that carries `imagesDefaultModel` returns a response without it, the save is reported as failed and settings are refetched.

#### Scenario: Dashboard value overrides the environment until reset

- **GIVEN** `CODEX_LB_IMAGES_DEFAULT_MODEL` is set and the dashboard value is NULL
- **WHEN** an operator saves `gpt-image-2.6-flare`
- **THEN** generation and edit requests without `model` and without an enforced model send `gpt-image-2.6-flare` to the image tool
- **WHEN** the operator resets the setting with `null`
- **THEN** such requests use the environment value again

#### Scenario: Invalid default is rejected

- **WHEN** `PUT /api/settings` sends `imagesDefaultModel` as `dall-e-3` or `""`
- **THEN** the service returns HTTP 400 and the stored value is unchanged

#### Scenario: Enforced model wins over the dashboard default

- **GIVEN** the dashboard default is `gpt-image-2.6-flare` and an API key enforces `gpt-image-2`
- **WHEN** that key sends an image request without `model`
- **THEN** the effective model is `gpt-image-2`
