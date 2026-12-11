## Why

Operators open the Overview to see which API keys are being used right now. The **API keys in use** card ranks keys by request count, so a key that just started sending traffic stays buried (or falls outside the top 25) behind keys that were busy earlier in the window. The card also uses a wrapping chip strip with no clear "top", and the Overview is long and loose on phones.

## What Changes

- `apiKeyUsage.rows` is ordered by each key's latest qualifying request in the selected window (`lastRequestAt DESC`, then the previous tie-breakers), sorted server-side before the 25-row cap. Each row gains `lastRequestAt`.
- Keys whose window traffic no longer has a qualifying raw request (for example mid account deletion) are excluded from rows and from `usedKeyCount`.
- The card renders one compact row per key with the time since its last request, newest first.
- The Overview page uses tighter spacing, smaller tiles and a shorter chart on phones (layout only).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `frontend-architecture`: Dashboard overview active API key usage summary (ordering, row field, list layout).

## Impact

Backend query in `app/modules/accounts/usage_time_rollup_read.py` plus the dashboard schema/service; frontend Overview page, schema and i18n. No migration, setting, dependency, endpoint or permission change. The new field is additive; the client tolerates responses without it.
