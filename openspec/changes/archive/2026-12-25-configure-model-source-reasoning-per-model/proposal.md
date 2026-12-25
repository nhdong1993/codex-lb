## Why

Reasoning metadata is stored, advertised and enforced per model: each model row of a
source has its own `raw_metadata_json`. The model source dialogs ignored that. They
showed the first model's effort list for the whole source and, on any reasoning edit,
wrote that one list and default onto every model. A source serving models with
different effort vocabularies could not be configured correctly from the dashboard, and
fixing one model silently overwrote the others.

## What Changes

- Replace the shared Reasoning toggle, effort list and default effort in the create and
  edit dialogs with one compact row per model ID.
- Rewrite reasoning metadata only for the models whose own row changed.
- Show what is stored: a model with reasoning on and no declared efforts shows an empty
  list instead of an assumed `low, medium, high`. That seed still appears when an
  operator turns reasoning on.
- Keep a stored level's `description` and an existing model's empty display name when a
  source is saved.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `frontend-architecture`: the model-source reasoning metadata editor works per model.

## Impact

- Dashboard only: `frontend/src/features/model-sources/components/`, the three locales,
  and the dashboard browser smoke test.
- No API, schema, persistence, dependency or configuration change. Context, pricing and
  the other capability toggles stay shared across the source's models.
- An operator who wants the same efforts on several models now enters them on each row.
