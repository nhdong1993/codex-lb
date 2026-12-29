## Why

OpenAI released GPT Image 2.6 (`gpt-image-2.6-sunburst`, `gpt-image-2.6-flare`) on 2026-11-04. It deprecated `gpt-image-2`, which shuts down on 2027-02-10, and shut down every 1.x model on 2026-12-01. Clients now default to the 2.6 names, but codex-lb still rejects them with HTTP 400 because its allowlist is a closed set. Each new OpenAI release would need a code change.

A live probe on 2026-12-29 with a production Plus account showed that the ChatGPT Codex backend ignores the requested image model. Every Responses `image_generation` call reports `gpt-image-2-codex`, even for an invented name. The dedicated `/codex/images/generations` route also returns an image for an invented name. A model name therefore serves only client compatibility, API-key policy and accounting. It does not select an engine.

Operators also cannot change the default image model without editing the environment and restarting.

## What Changes

- Admit any image model name that matches `gpt-image-[a-z0-9]+(?:[.-][a-z0-9]+)*` (full match, at most 64 characters), on top of the known IDs. Known legacy 1.x IDs and exact `gpt-image-2` keep their profiles. Every other admitted name uses the GPT Image 2.5 profile.
- Add `gpt-image-2.6-sunburst` and `gpt-image-2.6-flare` to the known set, which feeds the API-key picker and gets canonical prices. Unknown admitted names get the aggregate price estimate through a final `gpt-image-*` alias.
- Bound telemetry labels: known IDs keep their name, other admitted names report `other`, rejected names report `invalid` and a missing model reports `unknown`.
- Manage `images_default_model` from the dashboard (Settings → Advanced → Models). The setting is a nullable column with tri-state PUT and provenance, and it inherits the `CODEX_LB_IMAGES_DEFAULT_MODEL` environment value while unset.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `images-api-compat`: pattern admission, profile selection, bounded labels, dashboard-managed default.
- `api-keys`: picker includes the GPT Image 2.6 IDs.

## Impact

- Code: `app/core/openai/images.py`, `app/modules/proxy/images_observability.py`, `app/modules/proxy/images_service.py`, `app/core/usage/pricing.py`, `app/core/config/dashboard_overrides.py`, `app/modules/settings/*`, `app/db/models.py`, one Alembic revision, and the dashboard settings UI.
- Data: one nullable column, `dashboard_settings.images_default_model`, with no seed and no backfill.
- No new dependency, environment variable or navigation item.

## Non-goals

2.6-only request parameters (`complexity`, SVG/GIF output, `markup`, `encrypted_edit_state`); recording the upstream engine; changing the code default `gpt-image-2`; removing legacy IDs; porting to `main`; deployment.
