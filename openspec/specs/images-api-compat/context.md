# Images API compatibility context

## Purpose and scope

codex-lb exposes OpenAI-compatible `/v1/images/*` endpoints and Codex-native
aliases below `/backend-api/codex/images/*`. The native aliases let Codex's
built-in `$imagegen` tool use the same account selection, validation, usage
accounting, and response pipeline as other image clients.

Codex client setup is part of this compatibility boundary. A working server
route is insufficient when a custom-provider gateway hides the image tool
before it makes an HTTP request.

## Codex provider eligibility

Codex has two distinct provider-authentication paths that can make built-in
image generation eligible:

1. A provider with `requires_openai_auth = true` and current authentication
   backed by Codex. This is the path used by the standard codex-lb examples in
   the README; it does not require an actor-authorization header.
2. A provider that deliberately skips OpenAI login with
   `requires_openai_auth = false` and supplies a non-empty
   `x-openai-actor-authorization` entry in `http_headers`.

For the second path, a minimal provider fragment is:

```toml
base_url = "http://127.0.0.1:2455/backend-api/codex"
wire_api = "responses"
requires_openai_auth = false
http_headers = { "x-openai-actor-authorization" = "codex-lb" }
```

The static `codex-lb` value is a non-secret client capability marker. It does
not authenticate requests to codex-lb. A deployment that requires codex-lb API
key authentication must still configure `env_key = "CODEX_LB_API_KEY"` and
provide that credential independently.

## Verified upstream behavior

This contract was checked against `openai/codex` commit
[`0d1733b5e9ea027a0ff9d75cc3e11103f045f1ce`](https://github.com/openai/codex/commit/0d1733b5e9ea027a0ff9d75cc3e11103f045f1ce)
(2026-07-10):

- Codex recognizes the actor-authorized path only when
  `requires_openai_auth` is false and `http_headers` contains a
  case-insensitive, non-empty `x-openai-actor-authorization` entry
  ([source](https://github.com/openai/codex/blob/0d1733b5e9ea027a0ff9d75cc3e11103f045f1ce/codex-rs/model-provider-info/src/lib.rs#L400-L408)).
- Image-tool planning accepts either that actor-authorized path or
  `requires_openai_auth = true` with current Codex-backend authentication. It
  also checks provider image-generation capability and model image input
  modality before exposing the tool
  ([source](https://github.com/openai/codex/blob/0d1733b5e9ea027a0ff9d75cc3e11103f045f1ce/codex-rs/core/src/tools/spec_plan.rs#L372-L399)).
- The standalone image extension applies the corresponding provider eligibility
  checks before registering its tool
  ([source](https://github.com/openai/codex/blob/0d1733b5e9ea027a0ff9d75cc3e11103f045f1ce/codex-rs/ext/image-generation/src/extension.rs#L36-L45)).
- The published Codex configuration schema supports provider `http_headers` as
  a string-to-string map in `config.toml`
  ([configuration reference](https://developers.openai.com/codex/config-reference/)).

These conditions are alternatives. Adding the actor marker to a provider that
keeps `requires_openai_auth = true` does not activate the actor-authorized path.

## Constraints and security boundary

- The marker MUST NOT be described as authentication accepted by codex-lb.
- The marker does not replace `Authorization: Bearer ...` when API-key auth is
  enabled.
- The header value must be non-empty. No secret storage or rotation mechanism is
  appropriate for the static `codex-lb` value.
- The provider `base_url` remains the Codex base, not `/v1`, because the built-in
  image client joins `images/generations` and `images/edits` directly onto it.

## Failure modes and operations

- Cloudflare closes a proxied request whose origin stays silent for about two
  minutes, so a slow image used to be generated and charged but never
  delivered. After 90 seconds a non-streaming request therefore answers HTTP
  200 and sends spaces until the JSON is ready; JSON parsers skip them. Example:
  a 140-second image arrives as a few spaces followed by
  `{"created": ..., "data": [...]}`.
- A failure after those 90 seconds arrives as HTTP 200 with an `{"error": ...}`
  body. Clients must check for `error`; the `images_route_complete` log keeps
  the real status. Failures before that keep their own status code.
- A client that disconnects during the wait is still charged, because the image
  is finished upstream.
- A `requires_openai_auth = false` provider without the marker does not satisfy
  the actor-authorized eligibility path.
- Provider capability state is initialized for a thread. Start a new Codex
  session after changing provider eligibility settings.
- A missing or invalid codex-lb API key still produces the normal proxy
  authentication error even when the actor marker is present.
- Route-level validation and upstream errors remain governed by the normative
  requirements in [spec.md](./spec.md).

## Example user flow

1. Choose the Codex-backed authentication path documented in the README, or
   configure both `requires_openai_auth = false` and the actor marker.
2. Preserve `env_key = "CODEX_LB_API_KEY"` when the deployment requires it.
3. Start a new CLI or IDE session and invoke `$imagegen`.
4. When the remaining model and feature gates allow the tool, Codex posts to
   `/backend-api/codex/images/generations` or
   `/backend-api/codex/images/edits`; codex-lb handles the request through the
   existing Images compatibility pipeline.

## GPT Image 2.5 and newer variants

The adapter knows eight IDs (the three legacy 1.x IDs, `gpt-image-2`, and the
2.5/2.6 Sunburst and Flare variants) and also admits any name that fully
matches `gpt-image-[a-z0-9]+(?:[.-][a-z0-9]+)*` with at most 64 characters
(see [Image model admission](#image-model-admission-and-dashboard-default)).
The parameter and policy contracts are in
[spec.md](./spec.md#requirement-gpt-image-25-variants-are-accepted-by-the-images-adapter).
The 2.5 profile, used by every admitted name except the legacy IDs and exact
`gpt-image-2`, adds `xhigh`/`max` quality and transparent PNG/WebP output while
reusing Image 2 geometry validation. Legacy and Image 2 behavior is unchanged.
The default for requests without `model` is managed from the dashboard (see
below); `CODEX_LB_IMAGES_DEFAULT_MODEL` is the inherited fallback.

API-key `enforced_model` takes precedence over a valid requested model or the
configured default. Validation, authorization, quota, the image tool, and
accounting use that effective public ID. The Responses host remains independent.
For example, a key pinned to Image 2 rejects a Sunburst request with `quality=max`
because the effective Image 2 profile does not accept that quality. A key that
only allows Sunburst, without an enforced model, rejects Flare.

A generation request using an allowed Sunburst key can send:

```json
{
  "model": "gpt-image-2.5-sunburst",
  "prompt": "Create a simple red circle on a transparent background",
  "quality": "xhigh",
  "size": "1024x1024",
  "background": "transparent",
  "output_format": "png"
}
```

The same options work with Flare and with the existing edit upload/data-URL
inputs. Explicit transparency with JPEG fails locally. Explicit non-null
`input_fidelity` remains unsupported for these variants in this adapter; the
general OpenAI edit reference does not establish its Codex subscription-tool
behavior. Editing retains existing image/mask attachment translation: the mask
is an additional image plus a prompt hint, without a new native inpainting
contract.

Non-streaming responses keep `created`, `data`, and optional `usage`. Existing
SSE events preserve supplied quality, size, background, and format; missing
metadata is not synthesized. The locked Python SDK accepts both model strings
and decodes JSON/SSE at runtime, but its quality annotations predate `xhigh` and
`max`. Callers can send extended qualities through `extra_body={"quality":
"max"}`. This does not promise strict enum compatibility in older clients.

The canonical 2.5 pricing entries retain the project's aggregate-token estimate
of USD 5/2/30 per million input/cached-input/output tokens. Official
[pricing](https://developers.openai.com/api/docs/pricing), checked 2026-09-25,
separates image input/cached input/output (8/2/30) and text input/cached input
(5/1.25). The existing accounting model cannot express this split. For 1000
image-tool input tokens including 200 cached, plus 100 output tokens, the
estimate is `(800*5 + 200*2 + 100*30)/1e6 = $0.0074`. Host Responses counters
are not charged as image usage; missing image-tool usage remains uncharged.

Local tests use controlled upstream events and disposable databases. They prove
adapter admission, forwarding, policy, response translation, and accounting.
They do not prove account entitlement. A live probe on 2026-12-29 (one Plus
account, four images) showed that the paid ChatGPT upstream reports
`gpt-image-2-codex` as the tool model for 2.5, 2.6 and even invented names, so
the public name selects codex-lb policy and accounting, not the engine. Upstream model or
quality errors are surfaced without silently replacing the effective request.
OpenAI's [image guide](https://developers.openai.com/api/docs/guides/image-generation)
and [tool guide](https://developers.openai.com/api/docs/guides/tools-image-generation)
provide the public feature references; subscription availability remains an
upstream property.

## Internal host compatibility

Images and default account probes prefer `gpt-6-luna`, then `gpt-5.6-luna`,
then `gpt-5.5`, using registry plan visibility and suppression. With no candidate
available, they default to `gpt-6-luna`. The host only invokes the
`image_generation` tool, which receives the effective public `gpt-image-*` name;
on paid ChatGPT accounts upstream rendered with `gpt-image-2-codex` whatever
name was sent (probe 2026-12-29). For example, a stale catalog still advertising `gpt-5.5` now
selects a current Luna host rather than the withdrawn host reported in #2134. Visibility does
not establish account entitlement. Existing errors are preserved; no host retry
is performed. Public image models and explicit account-probe models are unchanged.

## Edit masks

OpenAI masks mark the area to edit with fully transparent pixels. codex-lb sends
the mask as the last attached image and explains it in the prompt, so the host
model follows it as guidance, not as a pixel-exact limit. The public Responses
`image_generation` tool also has `input_image_mask`; it is not used because the
Codex backend is not confirmed to accept it, and a rejected field would fail
every masked edit. Switching needs a live check of both acceptance and result.

## Request-log accounting

The host model's `response.usage` and the image tool's `tool_usage.image_gen` are
separate counts. Image log rows carry only the image counts, the same ones that
are charged to the API key. For example, host usage of 1,000 input and 200 output
tokens with image usage of 7 input (2 cached) and 13 output tokens is logged as
7/13/2 and costs $0.000419. The rewrite runs in the background with a 30-second
retry budget; if it fails, the row keeps the host model and usage, and a warning
is logged.

## Image model admission and dashboard default

Upstream publishes no image catalog (the `/codex/models` snapshot lists no image
slugs) and ignores the requested image name, so codex-lb admits names by
pattern instead of keeping an operator-maintained list. The pattern uses a full
match; the 64-character cap is an input guard, not an OpenAI limit (the longest
real ID is 33 characters). A typo that matches the grammar is admitted, because
upstream would ignore the name anyway. Unlisted names share the `other`
telemetry label so metric cardinality stays bounded, and price through the
`gpt-image-*` alias as an aggregate estimate.

Quota filtered to one model name does not cover other names: quota is per name,
not per engine. To cap all image use, operators use an allowlist, an enforced
model, or a quota without a model filter.

`images_default_model` is an inheritable dashboard setting
(`dashboard_settings.images_default_model`, NULL = inherit). It follows the
C2-1/C2-2 precedent: the environment variable stays as a deprecated fallback
and the tier is `T3 → dashboard`. For example, an operator saves
`gpt-image-2.6-flare` in Settings → Advanced → Models; `POST
/v1/images/generations {"prompt": "..."}` then sends the tool model
`gpt-image-2.6-flare` upstream and logs that name. "Reset to inherited" returns
to `CODEX_LB_IMAGES_DEFAULT_MODEL`, or to `gpt-image-2` when it is unset. An
API key's enforced model still wins.

During an HA rollout a GET from an older replica omits `imagesDefaultModel`,
and the dashboard hides the row. A PUT answered by an older replica ignores the
field; the dashboard reports that save as failed and refetches instead of
showing "saved".
