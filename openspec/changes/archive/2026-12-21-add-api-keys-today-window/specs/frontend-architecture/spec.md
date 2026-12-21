## MODIFIED Requirements

### Requirement: Dashboard overview active API key usage summary

`GET /api/dashboard/overview` SHALL accept an optional `apiKeyWindow` query parameter (`30m`, `1h`, `4h`, `8h`, `today`; default `1h`) and include an optional nullable `apiKeyUsage` summary (`{ window, usedKeyCount, rows }`) scoped to that short activity window whenever the authenticated principal holds `Permission.API_KEYS_READ` at scope `all` (`api_keys:read:all`), and MUST return `apiKeyUsage: null` without executing key-usage queries otherwise. The rolling windows cover `[now - duration, now)`. `today` SHALL cover `[local midnight, now)`, where local midnight is the start of the calendar date that contains `now` in the timezone named by the optional `timezone` query parameter; a calendar day MAY therefore span 23 to 25 hours across DST changes. A `timezone` value the server's timezone database can resolve SHALL be used as given (including aliases); a missing or unresolvable value SHALL fall back to UTC. Rolling windows MUST ignore `timezone`. `GET /api/dashboard/projections` MUST NOT add `apiKeyUsage` or run the overview key-usage query.

When authorized, `apiKeyUsage` SHALL be identical for `weeklyPace=true` and `weeklyPace=false` (`weeklyPace=false` keeps `weeklyCreditPace: null`). It SHALL be computed in a single watermark-consistent query combining folded `request_usage_hourly_rollups` rows and disjoint raw `request_logs` complement time ranges, preserving exact JSON rollup parity before and after hourly folding on both SQLite and PostgreSQL. The aggregation MUST include both subscription and model-source (`account_id IS NULL`) traffic, include only keys that still exist in `api_keys`, exclude warmup requests, soft-deleted rows, and keyless traffic, count errors using `NON_ERROR_STATUSES` (`success` and `cancelled` excluded), clamp per-row `cachedInputTokens` identically to `cached_input_tokens_clamped` (returning `0` when all matching rows are `NULL` or negative), floor per-key `totalTokens` at `0` after combining folded and raw branches, derive each key's `lastRequestAt` as the latest `request_logs.requested_at` inside `[since, until)` among rows that pass the same filters (not soft-deleted, not warmup), computed once per candidate key in the same statement, exclude from `rows` and from `usedKeyCount` any key without such a row (for example while an account deletion has removed raw rows before rollup finalization), while totals of a key that still has a qualifying row MAY include folded requests of an account whose deletion has not finalized yet, report total active key count before truncation in `usedKeyCount`, and return at most 25 rows ordered by `lastRequestAt DESC, requestCount DESC, totalTokens DESC, apiKeyId ASC` so the most recently used key is first. Each row MUST expose only `{ apiKeyId, name, requestCount, errorCount, totalTokens, cachedInputTokens, lastRequestAt, limits, streamSlots, oldestSlotAcquiredAt }` with `lastRequestAt` serialized as a UTC ISO-8601 timestamp, and MUST NEVER include `key_hash`, plain key, or `key_prefix`. `limits` SHALL list every limit rule of that key as `{ id, limitType, limitWindow, maxValue, currentValue, modelFilter, resetAt }` (`[]` for a key without rules), loaded for all returned rows with exactly one SQL query and none when `rows` is empty, only inside the authorized path. `currentValue` MUST be reported as `0` when a non-lifetime rule's `resetAt` is strictly before the request time (the stored counter would be reset by enforcement), MUST otherwise equal the stored counter, and reading the overview MUST NOT modify any limit row.

The authorized `apiKeyUsage` summary SHALL also include `streamSlots: { status, slotCount, keyCount, unlistedKeys }` and every row SHALL include `streamSlots` (integer, `0` when none) and `oldestSlotAcquiredAt` (UTC ISO-8601 or `null`). A stream slot is an account stream lease (`kind == "stream"`) carrying an API key ID; `response_create` leases, keyless leases, leases past their stale TTL, and model-source streams MUST NOT be counted. Each replica MUST publish, on every periodic ring heartbeat, a read-only snapshot of its stream slots to `bridge_ring_members.inflight_json` as `{ v: 1, sampled_at, keys: { <apiKeyId>: [count, oldestAcquiredAt] } }` (epoch seconds, a valid empty sample when the proxy service has not been created), MUST write `NULL` on registration and whenever the snapshot fails, and a snapshot failure MUST NOT prevent the heartbeat from refreshing the member; taking the snapshot MUST NOT change admission, fair-share, or lease state. The overview SHALL sum samples of ring members whose heartbeat is within `RING_STALE_THRESHOLD_SECONDS` (30 s, inclusive), treating a sample as invalid when it is missing, malformed, not version `1`, has a `sampled_at` more than 30 s from the reader's time in either direction, or contains any entry whose key is not valid UTF-8 text, whose count is not an integer from 1 to 2^53−1 (booleans excluded), or whose timestamp is a boolean, non-finite, or not representable as a UTC datetime; one invalid sample MUST NOT fail the request, and a merged total above 2^53−1 SHALL make `status` `unavailable`. `status` SHALL be `unavailable` when no fresh member has a valid sample (counts `0`, `unlistedKeys` empty), `partial` when some but not all fresh members have one, and `ok` otherwise. Per key, counts SHALL be summed and `oldestSlotAcquiredAt` SHALL be the earliest acquisition time, clamped to the request time. Keys that no longer exist MUST be dropped before `slotCount`/`keyCount` are computed. `unlistedKeys` SHALL list every remaining live key absent from `rows` as `{ apiKeyId, name, streamSlots, oldestSlotAcquiredAt }` ordered by the returned (clamped) `oldestSlotAcquiredAt ASC, apiKeyId ASC` without truncation, resolving names in sequential bounded `IN` batches (no query when empty). These reads MUST run only inside the authorized path; `GET /api/dashboard/projections` MUST NOT read ring samples or key names, and historical `rows`, ordering, `limits`, `usedKeyCount`, and rollup parity MUST be unaffected.

On `/dashboard/overview`, when the active session holds `api_keys:read:all` and `overview.apiKeyUsage` is present, the page SHALL render a compact read-only **API keys in use** list between **Accounts** and **Recent requests** with an inline `30m | 1h | 4h | 8h | Today` segmented selector (default `1h`, persisted in URL `?apiKeyWindow=...` when non-default; **Today** requests `apiKeyWindow=today` with the browser's timezone in `timezone`, and its cache entry is keyed by that timezone while every other window's request and cache key stay unchanged and carry no `timezone`) without adding any new dashboard-data API endpoint (dashboard-data paths MUST remain strictly `{"/api/dashboard/overview", "/api/request-logs"}`). The compact card SHALL render one row per key in server order (most recent first) as aligned columns under a header row (**Key**, **Last used**, **Requests**, **Tokens**, **Errors**, **Limit**) that stays visible while the row list scrolls, showing key name, time since `lastRequestAt` ("just now" when the timestamp is not in the past; no age when a row lacks `lastRequestAt`), request count, total tokens, and error count (with cached input tokens and error rate in hover details), plus a limit cell: for a key with rules, a progress bar with the percentage and window of the rule with the highest `currentValue / maxValue` (colored at ≥70% and ≥90%), operable by pointer, tap, and keyboard to reveal every rule as type, window, model filter when set, current and maximum value (cost rules shown in dollars without rounding a positive amount to `$0.00`); for a key without rules, `—`. On phones the name and age MAY share a first line above the metric columns, keep the row list within a bounded scroll height in both collapsed and expanded states without horizontal page overflow at 320px, show up to 12 keys collapsed with a local client-side expand/collapse toggle reaching key #25 (never issuing extra network requests and clearly distinguishing `usedKeyCount` from the top-25 cap), and reset expanded state when the selected activity window changes. The card SHALL show the stream slot total next to the key count (`N stream slots`, `… · partial` when `status` is `partial`, `Stream slots: —` when unavailable or absent; also shown in the pending/stale window-change status while previous badges remain visible), a compact badge with the slot count and the age of the oldest held slot beside the name of each row with `streamSlots > 0` (wrapping below the name rather than shrinking it when the column is narrow) (no warning color; its tooltip states that WebSockets may keep a slot between turns, idle HTTP bridges release theirs, model-source traffic is excluded, and updates typically lag about 70 seconds), and, when `unlistedKeys` is non-empty, a bounded scrolling list titled **Holding slots outside the list above** with the same badge; badges and that list MUST NOT render when `status` is `unavailable`. When the session lacks `api_keys:read:all` or `apiKeyUsage` is absent/null, the section MUST NOT render.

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

#### Scenario: Key usage rows carry limit rules with expired counters reported as zero

- **GIVEN** an authorized session and two returned keys, one with a daily token rule at `95/100` and a weekly token rule, plus two daily token rules that differ only by `modelFilter`, and one key without rules
- **WHEN** the client requests `GET /api/dashboard/overview`
- **THEN** each row's `limits` lists exactly that key's rules (the key without rules reports `[]`) and the backend executes exactly one SQL query on `api_key_limits`
- **AND** a rule whose `resetAt` is before the request time reports `currentValue: 0`, a rule whose `resetAt` equals or follows the request time reports its stored counter, and the stored rows are unchanged afterwards
- **AND** when no key has traffic the backend executes no query on `api_key_limits`, and the unauthorized path and `GET /api/dashboard/projections` never query limits

#### Scenario: API keys in use renders columns with a limit progress cell

- **GIVEN** an authorized session on `/dashboard/overview` whose rows include a key with rules at 95% (daily) and 40% (weekly), a key with a sub-cent cost rule, and a key without rules
- **THEN** the list shows the header row **Key · Last used · Requests · Tokens · Errors · Limit** with each row's values under those headers, and the header stays visible after scrolling the expanded 25-row list
- **AND** the first key's limit cell shows a bar with `95%` and the daily window, and activating it by click or Enter reveals both rules with their windows, model filters, and current and maximum values
- **AND** the sub-cent cost rule shows non-zero dollar amounts, and the key without rules shows `—`
- **AND** the page has no horizontal overflow at 320px, 375px, 768px, and 1440px in light and dark mode

#### Scenario: Overview sums held stream slots across fresh replicas

- **GIVEN** two fresh ring members publish valid samples holding slots for an active key and for a key with no request in the window, a third member's heartbeat is 31 s old, and a sample references a deleted key
- **WHEN** an authorized principal requests `GET /api/dashboard/overview`
- **THEN** the active key's row reports the summed `streamSlots` and the earliest `oldestSlotAcquiredAt`, the other key appears in `unlistedKeys` with its name, the stale member and the deleted key are excluded from `slotCount` and `keyCount`, and `status` is `ok`
- **AND** with no fresh member or only members without a valid sample `status` is `unavailable`, and with a fresh member lacking a valid sample next to a valid one `status` is `partial`

#### Scenario: Every live key outside the activity rows is listed

- **GIVEN** 26 keys with requests in the window (one ranked #26) and 26 more keys with no requests all hold slots
- **WHEN** an authorized principal requests the overview
- **THEN** `rows` has 25 entries and `unlistedKeys` lists all 27 remaining live keys ordered by oldest acquisition

#### Scenario: Card shows slot badges and sample state

- **GIVEN** an authorized session whose overview reports `streamSlots` for some rows and one unlisted key
- **THEN** the card shows `N stream slots`, a badge with count and oldest-held age beside each row holding slots, and the **Holding slots outside the list above** list
- **AND** a `partial` sample shows `… · partial`, an `unavailable` sample shows `Stream slots: —` with no badges, and the page has no horizontal overflow at 320px, 375px, 768px, and 1440px in light and dark mode

#### Scenario: Today window counts usage from the viewer's local midnight

- **GIVEN** the server time is `2026-06-01T23:59:59Z` and three API keys each have one qualifying request: at `16:59:59Z`, at `17:00:00Z` (midnight on 2026-06-02 in `Asia/Ho_Chi_Minh`), and at exactly `23:59:59Z`
- **WHEN** an authorized client requests `GET /api/dashboard/overview?apiKeyWindow=today&timezone=Asia/Ho_Chi_Minh`
- **THEN** `apiKeyUsage.window` is `today`, `usedKeyCount` is `1`, and only the key whose request was at `17:00:00Z` is listed
- **AND** the same request with a missing or unresolvable `timezone` uses `2026-06-01T00:00:00Z` as the start
- **AND** a principal without `api_keys:read:all` requesting `apiKeyWindow=today` receives `apiKeyUsage: null` without the key-usage query running

#### Scenario: Overview page offers a translated Today window

- **GIVEN** an authorized session on `/dashboard/overview`
- **WHEN** the operator selects **Today**
- **THEN** the URL holds `?apiKeyWindow=today`, the overview request carries the browser timezone in `timezone`, and the card shows the window as the translated **Today** label in loading, failure and empty states (`No API keys used today` when empty) instead of the raw value `today`
- **AND** while a refetch for the same **Today** label is pending or failed, the status reads as previous data rather than naming the same window twice
- **AND** selecting **1h** again removes `apiKeyWindow` from the URL and reuses the default overview cache entry
