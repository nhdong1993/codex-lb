## Why

Reasoning metadata is stored, advertised and enforced per source model, and the source
editor already has one row per model alias. Reasoning was the exception: one switch, one
effort list and one default covered the whole source. Opening a source whose models
declare different efforts showed the first model's list, and any reasoning edit wrote it
onto every model, dropping their own lists and level descriptions.

## What Changes

- Move reasoning into the model row: an Auto / On / Off choice, and for On the effort
  list and default effort of that model.
- Remove the source-wide Reasoning checkbox, its hints and its Reset to Auto action.
- Rewrite reasoning metadata only for rows whose own reasoning changed, and keep the
  stored entry of every effort that stays in the list.
- Start a pasted alias with its target's reasoning, and any other new row with the
  reasoning all listed rows share, or Auto when they differ.
- Show what is stored: On without declared efforts has an empty list, and a missing or
  stale default is blank instead of showing the first effort.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `frontend-architecture`: the model-source reasoning metadata editor works per model row.

## Impact

- Dashboard only: `frontend/src/features/model-sources/components/`, the en, ko and zh-CN
  locales, and the dashboard browser smoke test.
- No API, schema, persistence, dependency or configuration change.
- `main` carries the same behavior for its own, simpler editor
  (`configure-model-source-reasoning-per-model`).
