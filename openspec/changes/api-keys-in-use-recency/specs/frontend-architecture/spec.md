## MODIFIED Requirements

### Requirement: Dashboard overview active API key usage summary

`GET /api/dashboard/overview` SHALL accept an optional `apiKeyWindow` query parameter (`30m`, `1h`, `4h`, `8h`; default `1h`) and include an optional nullable `apiKeyUsage` summary (`{ window, usedKeyCount, rows }`) scoped to that short activity window whenever the authenticated principal holds `Permission.API_KEYS_READ` at scope `all` (`api_keys:read:all`), and MUST return `apiKeyUsage: null` without executing key-usage queries otherwise. `GET /api/dashboard/projections` MUST NOT add `apiKeyUsage` or run the overview key-usage query.

When authorized, `apiKeyUsage` SHALL be identical for `weeklyPace=true` and `weeklyPace=false` (`weeklyPace=false` keeps `weeklyCreditPace: null`). It SHALL be computed in a single watermark-consistent query combining folded `request_usage_hourly_rollups` rows and disjoint raw `request_logs` complement time ranges, preserving exact JSON rollup parity before and after hourly folding on both SQLite and PostgreSQL. The aggregation MUST include both subscription and model-source (`account_id IS NULL`) traffic, include only keys that still exist in `api_keys`, exclude warmup requests, soft-deleted rows, and keyless traffic, count errors using `NON_ERROR_STATUSES` (`success` and `cancelled` excluded), clamp per-row `cachedInputTokens` identically to `cached_input_tokens_clamped` (returning `0` when all matching rows are `NULL` or negative), floor per-key `totalTokens` at `0` after combining folded and raw branches, derive each key's `lastRequestAt` as the latest `request_logs.requested_at` inside `[since, until)` among rows that pass the same filters (not soft-deleted, not warmup), computed once per candidate key in the same statement, exclude from `rows` and from `usedKeyCount` any key without such a row (for example while an account deletion has removed raw rows before rollup finalization), while totals of a key that still has a qualifying row MAY include folded requests of an account whose deletion has not finalized yet, report total active key count before truncation in `usedKeyCount`, and return at most 25 rows ordered by `lastRequestAt DESC, requestCount DESC, totalTokens DESC, apiKeyId ASC` so the most recently used key is first. Each row MUST expose only `{ apiKeyId, name, requestCount, errorCount, totalTokens, cachedInputTokens, lastRequestAt }` with `lastRequestAt` serialized as a UTC ISO-8601 timestamp, and MUST NEVER include `key_hash`, plain key, or `key_prefix`.

On `/dashboard/overview`, when the active session holds `api_keys:read:all` and `overview.apiKeyUsage` is present, the page SHALL render a compact read-only **API keys in use** list between **Accounts** and **Recent requests** with an inline `30m | 1h | 4h | 8h` segmented selector (default `1h`, persisted in URL `?apiKeyWindow=...` when non-default) without adding any new dashboard-data API endpoint (dashboard-data paths MUST remain strictly `{"/api/dashboard/overview", "/api/request-logs"}`). The compact card SHALL render one row per key in server order (most recent first) showing key name, time since `lastRequestAt` ("just now" when the timestamp is not in the past; no age when a row lacks `lastRequestAt`), request count, total tokens, and error count when non-zero (with cached input tokens and error rate in hover details), keep the row list within a bounded scroll height in both collapsed and expanded states without horizontal page overflow at 320px, show up to 12 keys collapsed with a local client-side expand/collapse toggle reaching key #25 (never issuing extra network requests and clearly distinguishing `usedKeyCount` from the top-25 cap), and reset expanded state when the selected activity window changes. When the session lacks `api_keys:read:all` or `apiKeyUsage` is absent/null, the section MUST NOT render.

Client dashboard queries (`useDashboard`, `useDashboardProjections`, and dashboard request-log queries) MUST forward `AbortSignal` to HTTP transport, isolate cached observations by a shared authorization fingerprint (subject, assigned role ID, wire role, and response-shaping grants including `api_keys:read`, `accounts:write`, `accounts:read`, `dashboard:read`, and `conversations:read`), never reuse `placeholderData` across different authorization fingerprints or overview timeframes, reset mounted request-detail state on fingerprint changes, and cancel and evict `["dashboard"]` queries whenever that fingerprint changes so mounted views never retain or overwrite DOM with stale key attribution, request-log key identity, or unredacted account identity from a previous session.

#### Scenario: Authorized overview returns top-25 active keys identically for lite and full modes

- **GIVEN** 26 existing API keys have non-warmup, non-deleted traffic inside the selected `apiKeyWindow` (`30m`, `1h`, `4h`, or `8h`, including model-source traffic, mixed `success`/`cancelled`/`error` statuses, positive cached tokens, and an all-`NULL` cached key)
- **AND** the principal holds `accounts:read:all` and `api_keys:read:all`
- **WHEN** the client requests `GET /api/dashboard/overview?timeframe=7d&weeklyPace=false&apiKeyWindow=8h` and `GET /api/dashboard/overview?timeframe=7d&weeklyPace=true&apiKeyWindow=8h`
- **THEN** both responses return identical `apiKeyUsage` with `window: "8h"`, `usedKeyCount: 26`, and 25 rows ordered by `lastRequestAt DESC, requestCount DESC, totalTokens DESC, apiKeyId ASC`
- **AND** `weeklyPace=false` keeps `weeklyCreditPace: null`
- **AND** the key with `success`, `cancelled`, and `error` rows reports `requestCount: 3` and `errorCount: 1`, and the all-`NULL` cached key reports `cachedInputTokens: 0`

#### Scenario: Overview key summary preserves exact hourly rollup parity

- **GIVEN** active API keys span both foldable hourly buckets (`> 2h` old inside `apiKeyWindow=8h`) and raw tail buckets (including keys with positive/negative/over-input cached tokens, a negative-total malformed row floored to `0`, an all-`NULL` cached key, mixed statuses, tied request counts, sentinel-escaped key IDs, and more than 25 active keys)
- **WHEN** `run_hourly_fold_pass()` folds eligible buckets
- **THEN** `GET /api/dashboard/overview?timeframe=7d&apiKeyWindow=8h` returns byte-for-byte identical JSON (`after.json() == before.json()`) on both SQLite and PostgreSQL

#### Scenario: Unauthorized caller receives null apiKeyUsage without querying keys

- **GIVEN** active API keys have traffic in the selected `apiKeyWindow`
- **WHEN** a principal with `accounts:read:all` but without `api_keys:read:all` (guest, viewer, or `api_keys:read:own`-only role) requests `GET /api/dashboard/overview`
- **THEN** the response returns `200` with `apiKeyUsage: null`
- **AND** the backend does not execute the API-key usage aggregation query
- **AND** a principal lacking `accounts:read` continues to receive `403`

#### Scenario: Overview page renders compact chips with 30m/1h/4h/8h selector without adding endpoints

- **GIVEN** an authorized session (`api_keys:read:all`) opens `/dashboard/overview` with `usedKeyCount: 26` and 25 returned rows
- **THEN** the page displays the compact **API keys in use** row list between **Accounts** and **Recent requests** defaulting to `1h`, showing the first 12 keys with a local expand toggle reaching key #25 without implying key #26 can be browsed and without extra network requests
- **AND** switching between `30m`, `1h`, `4h`, and `8h` updates `?apiKeyWindow=...`, resets expanded state (including on browser Back/Forward), and loads the selected window from `GET /api/dashboard/overview` on cache miss or when stale (reusing fresh cached entries without redundant fetches; expand/collapse never initiates a fetch)
- **AND** dashboard-data API requests remain strictly `["/api/dashboard/overview", "/api/request-logs"]` (never calling `/api/api-keys/` or other endpoints)

#### Scenario: Mounted overview and dashboard isolate key attribution across session switches

- **GIVEN** a mounted `/dashboard/overview` or `/dashboard` view with a delayed overview or projections response in flight for principal A (`api_keys:read:all`)
- **WHEN** the auth session transitions from `all` to `own`/guest, from `all(A)` to `all(B)`, or changes assigned role for the same user dropping `accounts:write:all`
- **THEN** the prior request's `AbortSignal` is aborted and `["dashboard"]` cache entries are evicted
- **AND** neither the **API keys in use** section nor `WeeklyCreditsPaceCard` renders principal A's attribution before or after the delayed response settles
- **AND** the new session loads and renders only its own authorized data

#### Scenario: Most recently used key ranks first and crosses the top-25 cutoff

- **GIVEN** 26 existing API keys have qualifying traffic inside `apiKeyWindow=8h`, where 25 keys have many requests older than the single request of key `K`
- **WHEN** the client requests `GET /api/dashboard/overview?apiKeyWindow=8h`
- **THEN** key `K` is the first row with its `lastRequestAt`, and the oldest-used key is the one left out of the 25 rows
- **AND** a newer warmup or soft-deleted request for another key does not move that key ahead of `K`
- **AND** keys with equal `lastRequestAt` keep `requestCount DESC, totalTokens DESC, apiKeyId ASC` order

#### Scenario: Key without a qualifying request is excluded during account deletion

- **GIVEN** a key whose only requests in the window are counted in folded hourly rollups but whose raw rows were removed or soft-deleted by a committed account-deletion chunk before rollup finalization
- **WHEN** the client requests `GET /api/dashboard/overview`
- **THEN** that key is absent from `rows` and not counted in `usedKeyCount`, while an unrelated active key is still reported

#### Scenario: Refresh moves the newly used key to the top

- **GIVEN** a mounted `/dashboard/overview` showing key `A` above key `B`
- **WHEN** the next successful overview fetch reports a newer `lastRequestAt` for `B`
- **THEN** `B` renders first with its updated age and `A` follows, with no duplicate rows and without remounting the page
