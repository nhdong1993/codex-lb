## Why

ChatGPT removes the `image_generation` tool from Codex requests made with a Free account, so a forced image call fails with HTTP 400 `Tool choice 'image_generation' not found in 'tools' parameter.` The Codex pricing page states that the Free plan does not include built-in image generation. In a pool with mostly Free accounts, `/images/*` requests were routed to them and failed even when a paid account was available.

## What Changes

- Images generation and edit requests select only accounts whose plan is not `free`, within the API key's account scope.
- When no such account is usable, the request fails before any upstream call with `no_plan_support_for_model` (HTTP 503, or the Images `error` event when streaming) and a message that a paid ChatGPT account is needed.
- Images requests ignore a subscription Plan restriction on their internal host model; otherwise restricting that model to `free` leaves no account for images.
- Responses requests keep the normal selection on every transport, so ordinary turns still use Free accounts.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `images-api-compat`: account eligibility for image requests.

## Impact

Streaming account selection only. No new setting, schema, migration, or dependency.
