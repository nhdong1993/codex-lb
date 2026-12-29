## MODIFIED Requirements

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
