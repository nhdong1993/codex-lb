# Add a Today window to Overview "API keys in use"

## Why

Operators read the Overview **API keys in use** card to see which keys are active. The short rolling windows (`30m`, `1h`, `4h`, `8h`) answer "right now", but not "which keys have been used today", which is the natural question at the end of a working day.

## What Changes

- `GET /api/dashboard/overview` accepts `apiKeyWindow=today` and an optional `timezone` query parameter. `today` covers `[local midnight, now)` in that timezone; a missing or unresolvable timezone falls back to UTC, the same rule Reports uses. Rolling windows ignore `timezone`.
- The Overview selector gains a translated **Today** option that sends the browser timezone. Only the Today request and cache key carry the timezone; the default `1h` entry shared with the status bar and the other rolling windows are unchanged.
- Loading, failure and empty texts show translated window labels instead of raw window values.
- The timezone helpers Reports already uses move to `app/core/utils/time.py` so both modules share them; Reports behaviour is unchanged.

## Capabilities

### Modified Capabilities

- `frontend-architecture`: the Overview active API key usage summary gains the `today` window and the `timezone` parameter.

## Impact

Additive API change (new enum value, new optional query parameter). No schema, migration, new endpoint, dependency or permission change. Aggregation reuses the existing rollup-plus-raw query, which already serves arbitrary windows.
