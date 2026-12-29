# Context — auto-accept image models

## Evidence (2026-12-29)

A temporary script ran inside a production node with the Plus account ending `8247d1aa` and its own proxy route. It used four low-quality images and wrote no database rows.

- `/codex/responses` with an `image_generation` tool returned an image for the tool models `gpt-image-2.6-flare`, `gpt-image-2.5-flare` and the invented `gpt-image-9-khong-ton-tai`. In every case `response.completed.response.tools[0].model` was `gpt-image-2-codex`, and the requested `size` was not honored (1024x1024 requested, 1536x1024 or 1254x1254 returned).
- `/codex/images/generations`, the route Codex CLI uses with a fixed `gpt-image-2`, returned HTTP 200 with an image for an invented model and `size=7x7`.
- The production registry snapshot of `/codex/models` lists no image slugs, so there is no upstream catalog to discover image models from.
- Before this change, production logs over 30 days showed 261 successful `gpt-image-2.5-*` requests on Plus and Team accounts. Given the probe, those were served by the same engine.

The evidence covers one Plus account on one day. It does not prove that every paid plan behaves this way at all times.

## Decisions

- The user chose pattern admission over an admin-maintained list. They also chose a dashboard-managed default over an environment-only setting.
- The regex uses full match. A 64-character cap guards the input; it is not an OpenAI limit. The longest real ID is 33 characters.
- Unknown names use the newest profile (2.5/2.6). Legacy and exact `gpt-image-2` keep their profiles.
- Typos that match the grammar are admitted. Upstream would ignore the name anyway.
- Quota scoped to one model name does not limit other names, because quota is per name and not per engine. To cap all image use, operators use an allowlist, an enforced model, or a quota that does not filter by model.
- `configuration-tiers` keeps its retirement requirement unchanged. This follows the C2-1 and C2-2 precedent: the environment variable stays as a deprecated fallback, the tier is marked `T3 → dashboard`, and the `MIGRATING` entry is removed.

## Example

An operator opens Settings → Advanced → Models and saves `gpt-image-2.6-flare`. `POST /v1/images/generations {"prompt": "..."}` then sends `{"type": "image_generation", "model": "gpt-image-2.6-flare", ...}` upstream, and the request log records `gpt-image-2.6-flare`. "Reset to inherited" returns to `CODEX_LB_IMAGES_DEFAULT_MODEL`, or to `gpt-image-2` when that variable is unset.
