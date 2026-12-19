# Fix Images flow accounting, mask polarity and host model

## Why

- Masked edits told the host model to change the non-transparent region. OpenAI masks mean the opposite: fully transparent pixels mark the area to edit.
- Image request logs showed the public `gpt-image-*` model and price with the host model's tokens, so dashboard cost was wrong. API-key quota already used the image tokens.
- A non-streaming image request that was cancelled or failed mid-stream held its API-key reservation until the six-hour stale sweep; a late upstream error after a finished image released it uncharged.
- `/backend-api/codex/images/edits` had no source-image limit, unlike `/v1/images/edits`.
- The spec named `image_generation.*` events for edits, while the routes emit OpenAI's `image_edit.*`.
- `gpt-6-luna` is the current host model for images and default account probes.

## What Changes

- Prefer `gpt-6-luna`, then `gpt-5.6-luna`, then `gpt-5.5`; fall back to `gpt-6-luna` when none is visible.
- Correct the mask instruction sent with masked edits.
- Store captured image tokens, and the cost computed from them, on the request log.
- Settle or release the reservation on every non-streaming failure path.
- Reject more than 16 images on the Codex edit alias with a 400.
- Correct the edit event names in the spec. Emitted events do not change.

## Capabilities

### Modified Capabilities

- `images-api-compat`
- `usage-refresh-policy`

## Impact

No new setting, dependency or migration. Existing request-log rows are not rewritten. Masks are still sent as an attached image: the public `input_image_mask` tool field is not confirmed on the Codex backend, so using it needs a live check first.
