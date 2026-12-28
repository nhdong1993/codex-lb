## Why

The production source editor has a single Context Window field for the whole source. It loads the first model's value and, when edited, writes it to every model. Production sources already mix values (one source stores 131072, 256000 and 500000 across seven models), so the field shows a wrong value and editing it overwrites the others. The backend already stores a context window per model.

## What Changes

- Each model row in the create and edit forms gets its own Context window input; the source-wide field is removed.
- Values are validated per row (whole number 1–2147483647, blank = no override) and saved per model.
- New rows start from the shared value or, for a pasted alias, from the model it matches; the shown value is what is saved.
- The default-context note moves under the model table and explains that metadata, then a matching registry model, then the default decide a blank row.
- The create and edit dialogs widen to `min(64rem, 100% - 2rem)` so the extra column fits while each model stays on one row.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `model-source-routing`: the dashboard edits the context window per model row.

## Impact

- Frontend only: `frontend/src/features/model-sources/components/*`, locales en/ko/zh-CN, browser smoke.
- No API, schema, migration or backend change. A blank value still saves `null`, as before.
