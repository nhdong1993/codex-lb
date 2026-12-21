# Tasks

## 1. Backend

- [x] 1.1 Move the Reports timezone helpers to `app/core/utils/time.py` (`resolve_timezone`, `local_midnight_to_utc_naive`); Reports imports them.
- [x] 1.2 Add `today` to `DashboardApiKeyUsageWindowKey`, accept `timezone` on `GET /api/dashboard/overview`, and compute the Today start from the localized date of `now`.
- [x] 1.3 Unit tests for the start computation (local date differing from UTC, DST, fractional offsets, exact midnight, invalid/missing timezone, rolling windows ignore timezone); integration test for the Today boundaries; unauthorized Today request in the permission-gate test.

## 2. Frontend

- [x] 2.1 Add `today` to the window schema, the **Today** selector option, and send `timezone` only for Today; key the Today query by timezone.
- [x] 2.2 Translate window labels in loading, failure and empty texts (en, ko, zh-CN); add `No API keys used today`.
- [x] 2.3 Hook and page tests: timezone in request and cache key, rolling keys unchanged, translated transitions, return to `1h`.

## 3. Docs and verification

- [x] 3.1 Update `openspec/specs/frontend-architecture/context.md` and `docs/usage-reporting.md`.
- [x] 3.2 Run targeted pytest and Vitest, ruff, typecheck, eslint, strict OpenSpec validation; capture UI screenshots.
