## MODIFIED Requirements

### Requirement: Dashboard weekly credits pace

The dashboard SHALL show weekly quota runway when account weekly capacity credits, remaining credits, reset time, and window length are available. The card MUST present, in priority order: fleet headroom (percent and credits), depletion ETA at the recent burn rate, the next reset relief (arrival time and credits returned), a survives-to-relief verdict, and — when the principal holds `api_keys:read:all` — per-API-key burn attribution for the trailing two hours. The runway calculation MUST use credit totals rather than averaging per-account percentages, because weekly ChatGPT quota credits are not the same unit as raw request tokens. The dashboard MUST render the card immediately from the `weeklyCreditPace` object in `GET /api/dashboard/overview` without waiting for any other request, and MAY refine it when the projections payload arrives; it MAY fall back to a local calculation only for older responses that do not include that field. Card status MUST derive from the relief verdict (`safe`, `tight`, `runs_dry`) rather than from deviation against a linear schedule. Linear-schedule pace fields SHALL remain populated in the response for one release for wire compatibility. The dashboard projections payload SHALL expose smoothed weekly pace gap fields for display while preserving instantaneous live usage fields.

#### Scenario: Weekly credits pace uses account reset deadlines

- **WHEN** multiple accounts have weekly quota data with different `resetAtSecondary` values
- **THEN** the system computes depletion, relief, and expected remaining weekly credits from each account's own reset time and window length before summing fleet totals

#### Scenario: Weekly credits pace excludes hard-blocked or stale usage rows

- **WHEN** an account is `reauth_required`, paused, deactivated, missing from the account table, or its latest weekly usage sample is older than the freshness window derived from the usage refresh interval
- **THEN** the account is not included in weekly runway totals or forecasts
- **AND** the response reports the excluded stale account count separately from the included account count

#### Scenario: Exhausted accounts still count in weekly credits pace

- **WHEN** an account is `rate_limited` or `quota_exceeded`
- **AND** it has complete, fresh weekly capacity, remaining credits, reset time, and window length
- **THEN** the account is included in weekly runway totals and forecasts

#### Scenario: Current schedule gap is separate from forecast shortfall

- **WHEN** actual remaining weekly credits are lower than scheduled remaining weekly credits
- **THEN** the response reports `scheduleGapCredits` for the current deficit against the linear schedule
- **AND** the response reports `projectedShortfallCredits` only for a future shortfall forecast based on recent burn
- **AND** any surface that presents the linear-schedule deficit describes it as over planned usage, fewer credits remaining than scheduled, or equivalent over-consumption wording rather than "behind schedule"
- **AND** the dashboard labels the two concepts separately

#### Scenario: Displayed pace gap uses configured smoothing

- **GIVEN** the weekly pace gap smoothing window is configured
- **WHEN** recent weekly usage samples are available for the current weekly reset/window segment
- **THEN** the response includes `smoothedDeltaPercent`, `smoothedScheduleGapCredits`, and `paceGapSmoothingMinutes`
- **AND** `actualUsedPercent` remains the live current value
- **AND** the Weekly credits pace card displays the smoothed gap while keeping `actualUsedPercent` as the live current value

#### Scenario: Weekly pace smoothing resets with quota window

- **GIVEN** a smoothing time window contains samples from before and after a weekly quota reset
- **WHEN** the latest sample belongs to the new reset/window segment
- **THEN** the smoothed pace gap excludes the samples from the previous reset/window segment

#### Scenario: Forecast burn uses recent weekly usage slope

- **WHEN** an account has high cumulative weekly usage from earlier in the window but no recent increase in weekly used percent
- **THEN** the depletion forecast is based on the recent slope and does not assume the earlier full-window average continues

#### Scenario: Near-reset depletion is not a false alarm

- **WHEN** an account has consumed 99% of its weekly quota and 99% of its weekly window has elapsed
- **THEN** the runway verdict treats that account's imminent reset as relief rather than reporting it as over plan

#### Scenario: Missing weekly credit data is omitted

- **WHEN** an account is missing weekly capacity credits, remaining credits, reset time, or window length
- **THEN** that account is omitted from weekly runway calculation

#### Scenario: No valid weekly credit data hides pace

- **WHEN** no account has complete, fresh weekly credits pace data for an `active`, `rate_limited`, or `quota_exceeded` account
- **THEN** the dashboard does not render a fake weekly runway value

#### Scenario: Relief falls back to the full fleet when no account is near exhaustion

- **WHEN** no included account is at or above 95 percent weekly usage
- **THEN** the next relief time is the soonest reset among all included accounts
- **AND** the relief credits sum the used credits of included accounts whose reset falls within one hour of that soonest reset

#### Scenario: Verdict reflects whether relief arrives before depletion

- **WHEN** the depletion ETA at the recent burn rate falls before the soonest reset among accounts at or above 95% weekly usage
- **THEN** the response reports `runwayStatus` as `runs_dry`
- **AND** the card presents the depletion time and the missed relief time together

#### Scenario: Surviving to relief is not an incident

- **WHEN** the depletion ETA falls after the soonest relief reset
- **AND** the margin between them is at least 24 hours and fleet headroom is at least 12 percent
- **THEN** the response reports `runwayStatus` as `safe`
- **AND** the card renders without warning emphasis

#### Scenario: Per-key attribution names the burn source

- **WHEN** request logs exist in the trailing two hours
- **AND** the authenticated principal holds `api_keys:read:all`
- **THEN** `GET /api/dashboard/overview` (with `weeklyPace=true`) and `GET /api/dashboard/projections` list the top API keys by requests and by billable tokens with request count, billable tokens, and dominant model
- **AND** the card renders them so an operator can identify the consumer without leaving the dashboard

#### Scenario: Per-key attribution is omitted without global API-key read access

- **WHEN** request logs exist in the trailing two hours
- **AND** the authenticated principal enters `GET /api/dashboard/overview` or `GET /api/dashboard/projections` without `api_keys:read:all` (including guest, viewer, or `api_keys:read:own`-only principals)
- **THEN** the backend MUST NOT query per-key attribution and returns `topApiKeys: []` whenever `weeklyCreditPace` is present
- **AND** the card MUST NOT render the per-key attribution list when the active client session does not hold `api_keys:read:all`

#### Scenario: Saturated fleet labels demand as a floor

- **WHEN** every included account is at or above 99.5 percent weekly usage
- **THEN** demand-derived figures are labeled as at-least floors rather than exact demand

#### Scenario: Add-capacity recommendation is stable and gated

- **WHEN** trailing seven-day fleet demand in quota-weeks exceeds current fleet weekly capacity
- **AND** the runway verdict is `runs_dry` or at least one account is saturated
- **THEN** the response recommends additional Pro accounts computed from the weekly demand surplus
- **AND** the recommendation does not change materially from hour to hour under steady traffic

#### Scenario: Throttle guidance precedes purchase guidance

- **WHEN** the runway verdict is `runs_dry`
- **AND** `throttleToPercent` is available
- **THEN** the card presents throttling to the sustainable rate as the first remedy before any add-capacity suggestion

#### Scenario: Card paints without the projections request

- **WHEN** the overview response has arrived and the projections request is still in flight or failed
- **THEN** the weekly runway card renders its full content from the overview payload with a stable layout footprint

## ADDED Requirements

### Requirement: Dashboard overview active API key usage summary

`GET /api/dashboard/overview` SHALL accept an optional `apiKeyWindow` query parameter (`30m`, `1h`, `4h`, `8h`; default `1h`) and include an optional nullable `apiKeyUsage` summary (`{ window, usedKeyCount, rows }`) scoped to that short activity window whenever the authenticated principal holds `Permission.API_KEYS_READ` at scope `all` (`api_keys:read:all`), and MUST return `apiKeyUsage: null` without executing key-usage queries otherwise. `GET /api/dashboard/projections` MUST NOT add `apiKeyUsage` or run the overview key-usage query.

When authorized, `apiKeyUsage` SHALL be identical for `weeklyPace=true` and `weeklyPace=false` (`weeklyPace=false` keeps `weeklyCreditPace: null`). It SHALL be computed in a single watermark-consistent query combining folded `request_usage_hourly_rollups` rows and disjoint raw `request_logs` complement time ranges, preserving exact JSON rollup parity before and after hourly folding on both SQLite and PostgreSQL. The aggregation MUST include both subscription and model-source (`account_id IS NULL`) traffic, include only keys that still exist in `api_keys`, exclude warmup requests, soft-deleted rows, and keyless traffic, count errors using `NON_ERROR_STATUSES` (`success` and `cancelled` excluded), clamp per-row `cachedInputTokens` identically to `cached_input_tokens_clamped` (returning `0` when all matching rows are `NULL` or negative), floor per-key `totalTokens` at `0` after combining folded and raw branches, report total active key count before truncation in `usedKeyCount`, and return at most 25 rows ordered by `requestCount DESC, totalTokens DESC, apiKeyId ASC`. Each row MUST expose only `{ apiKeyId, name, requestCount, errorCount, totalTokens, cachedInputTokens }` and MUST NEVER include `key_hash`, plain key, or `key_prefix`.

On `/dashboard/overview`, when the active session holds `api_keys:read:all` and `overview.apiKeyUsage` is present, the page SHALL render a compact read-only **API keys in use** chip summary between **Accounts** and **Recent requests** with an inline `30m | 1h | 4h | 8h` segmented selector (default `1h`, persisted in URL `?apiKeyWindow=...` when non-default) without adding any new dashboard-data API endpoint (dashboard-data paths MUST remain strictly `{"/api/dashboard/overview", "/api/request-logs"}`). The compact card SHALL render inline pills showing key name, request count, total tokens, and error badge when non-zero (with cached input tokens and error rate in hover details), show up to 12 keys collapsed with a local client-side expand/collapse toggle reaching key #25 (never issuing extra network requests and clearly distinguishing `usedKeyCount` from the top-25 cap), and reset expanded state when the selected activity window changes. When the session lacks `api_keys:read:all` or `apiKeyUsage` is absent/null, the section MUST NOT render.

Client dashboard queries (`useDashboard`, `useDashboardProjections`, and dashboard request-log queries) MUST forward `AbortSignal` to HTTP transport, isolate cached observations by a shared authorization fingerprint (subject, assigned role ID, wire role, and response-shaping grants including `api_keys:read`, `accounts:write`, `accounts:read`, `dashboard:read`, and `conversations:read`), never reuse `placeholderData` across different authorization fingerprints or overview timeframes, reset mounted request-detail state on fingerprint changes, and cancel and evict `["dashboard"]` queries whenever that fingerprint changes so mounted views never retain or overwrite DOM with stale key attribution, request-log key identity, or unredacted account identity from a previous session.

#### Scenario: Authorized overview returns top-25 active keys identically for lite and full modes

- **GIVEN** 26 existing API keys have non-warmup, non-deleted traffic inside the selected `apiKeyWindow` (`30m`, `1h`, `4h`, or `8h`, including model-source traffic, mixed `success`/`cancelled`/`error` statuses, positive cached tokens, and an all-`NULL` cached key)
- **AND** the principal holds `accounts:read:all` and `api_keys:read:all`
- **WHEN** the client requests `GET /api/dashboard/overview?timeframe=7d&weeklyPace=false&apiKeyWindow=8h` and `GET /api/dashboard/overview?timeframe=7d&weeklyPace=true&apiKeyWindow=8h`
- **THEN** both responses return identical `apiKeyUsage` with `window: "8h"`, `usedKeyCount: 26`, and 25 rows ordered by `requestCount DESC, totalTokens DESC, apiKeyId ASC`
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
- **THEN** the page displays the compact **API keys in use** chip card between **Accounts** and **Recent requests** defaulting to `1h`, showing the first 12 keys with a local expand toggle reaching key #25 without implying key #26 can be browsed and without extra network requests
- **AND** switching between `30m`, `1h`, `4h`, and `8h` updates `?apiKeyWindow=...`, resets expanded state (including on browser Back/Forward), and loads the selected window from `GET /api/dashboard/overview` on cache miss or when stale (reusing fresh cached entries without redundant fetches; expand/collapse never initiates a fetch)
- **AND** dashboard-data API requests remain strictly `["/api/dashboard/overview", "/api/request-logs"]` (never calling `/api/api-keys/` or other endpoints)

#### Scenario: Mounted overview and dashboard isolate key attribution across session switches

- **GIVEN** a mounted `/dashboard/overview` or `/dashboard` view with a delayed overview or projections response in flight for principal A (`api_keys:read:all`)
- **WHEN** the auth session transitions from `all` to `own`/guest, from `all(A)` to `all(B)`, or changes assigned role for the same user dropping `accounts:write:all`
- **THEN** the prior request's `AbortSignal` is aborted and `["dashboard"]` cache entries are evicted
- **AND** neither the **API keys in use** section nor `WeeklyCreditsPaceCard` renders principal A's attribution before or after the delayed response settles
- **AND** the new session loads and renders only its own authorized data
