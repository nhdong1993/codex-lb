## Why

The Overview **API keys in use** list (one row per key, most recently used first) shows its metrics as an inline `req · tok · err` string. Operators find it hard to compare keys and cannot see from Overview which keys are about to hit their limits.

## What Changes

- Each `apiKeyUsage.rows[]` entry of `GET /api/dashboard/overview` gains `limits`: the key's limit rules (`id, limitType, limitWindow, maxValue, currentValue, modelFilter, resetAt`), loaded for all returned keys with one query; an expired non-lifetime window reports `currentValue: 0` without writing.
- The list renders aligned columns under a sticky header: Key, Last used, Requests, Tokens, Errors, Limit.
- The Limit column shows a progress bar for the key's most-used rule (percent + window); activating it reveals every rule with model filter and values. Keys without rules show `—`.

## Capabilities

### New Capabilities

- None.

### Modified Capabilities

- `frontend-architecture`: requirement "Dashboard overview active API key usage summary" (row contract and compact list layout).

## Impact

- Backend: `app/modules/dashboard/{repository,schemas,service}.py`.
- Frontend: `frontend/src/features/dashboard/{schemas.ts,components/dashboard-overview-page.tsx}`, i18n.
- No migration, no new endpoint, no new setting.
