# Give each API key its own image-model policy

## Why
Image models share one list with regular models on an API key. Every key with a restricted model list loses image generation unless someone adds each `gpt-image-*` name by hand, and a key pinned to a regular model cannot use the Images API at all. On `/key-dashboard`, the assigned models are one comma-joined paragraph in a narrow column, with image and regular names mixed.

## What Changes
- An API key gains `allowedImageModels`, separate from `allowedModels`. The default is every image model, also for existing keys whose list has no image name.
- A key whose `allowedModels` already lists image names keeps exactly those until it gets a policy of its own.
- `allowedImageModels: []` turns the Images API off for that key.
- `enforcedModel` applies to the Images API only when it is an image model.
- The API key dialogs get a separate image-model control; the regular picker no longer lists image models.
- `/key-dashboard` shows regular and image models as two panels with one chip per exact name.

## Impact
- One additive nullable column, `api_keys.allowed_image_models`, without a backfill. `allowed_models` is never rewritten by the migration, because an external shop writes and compares it.
- Keys with a restricted list and no image name gain access to the paid accounts that serve images. Image tokens still count against the key's limits.
- The built-in `image_generation` tool of the Responses API is not affected.
