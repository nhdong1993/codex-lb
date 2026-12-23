## Why

Overview of the key dashboard shows how much of a limit is used, but not when. A holder who sees a limit filling up cannot tell a steady load from a burst, and the space beside the usage limits is empty. The Group keys chart is daily, covers 30 days, has no request count, and needs a group.

## What Changes

- Show a small panel beside the usage limits with the key's hourly requests, tokens, or USD cost for the last 24 hours or 7 days, its total, and its hourly peak.
- Load the panel on its own every 5 minutes, so it adds little load and never delays the rest of Overview.
- Add two read-only endpoints that return the same 168 hourly entries: `/api/key-dashboard/usage-trend` for the key in the Bearer credential, and `/api/api-keys/{key_id}/dashboard/usage-trend` for administrators. New endpoints, because the existing responses are validated strictly and an extra field would break pages that are already open.
- Stack the limit cards in one column so the panel has the other half.
- Show consumption only: past percentages of a limit are not stored and cannot be derived.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `api-key-dashboard`: hourly usage trend and its panel in Overview.

## Impact

- Backend: `key_dashboard` router, service, repository, and schemas; the existing per-key hourly trend query in `api_keys` also counts requests.
- Frontend: Overview of the holder and administrator pages, drawn as inline SVG without loading the chart library. Four locales.
- No migration, index, setting, or dependency. The query reads one week of hourly aggregates through the existing index.
