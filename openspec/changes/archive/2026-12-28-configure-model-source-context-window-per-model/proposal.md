## Why

Each model row of a model source stores its own `context_window`, and the catalog
advertises it per model. The model source dialogs showed one Context Window field,
prefilled from the first model, and wrote that one value onto every model of the
source whenever it changed. A source serving models with different context windows
could not be configured from the dashboard, and fixing one model overwrote the others.

## What Changes

- Replace the shared Context Window field with one field per model ID, on the same row
  as that model's reasoning controls (one row per model).
- Rewrite only the context window of models whose own field changed; a field cleared on
  an existing model stores `null`.
- Block saving, with a message naming the model, when a changed field is not a whole
  number between 1 and 2147483647 (the database column is a 32-bit integer).
- Widen the create and edit dialogs so the per-model row fits.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `frontend-architecture`: the model-source dialogs edit the context window per model.

## Impact

- Dashboard only: `frontend/src/features/model-sources/components/`, the three locales,
  and the dashboard browser smoke test.
- No API, schema, persistence, dependency or configuration change. Max output tokens,
  pricing and the other capability toggles stay shared across the source's models.
