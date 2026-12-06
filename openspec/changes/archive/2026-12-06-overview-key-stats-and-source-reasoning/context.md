# Context: Overview API-Key Usage Stats and Model-Source Reasoning Logs

## Purpose

Close two observability gaps centered on `/dashboard/overview` while preserving codex-lb's simplicity gates (no new endpoints, no migrations, no new settings), rollup parity guarantees, and RBAC boundaries.

## Key Design Decisions

1. **Read-only reasoning effort extraction after outbound shaping:**
   - `extract_source_reasoning_effort(payload)` copies only reasoning-related keys (`reasoning`, `reasoning_effort`, `reasoningEffort`, `thinking`, `enable_thinking`), normalizes aliases via `normalize_reasoning_aliases`, and returns the stripped lowercase effort or `None` without mutating the outbound payload.
   - Running extraction after `_shape_source_responses_payload()` (Responses) and `sanitize_source_chat_payload()` (Chat Completions) guarantees `request_logs.reasoning_effort` reflects what was actually sent upstream (including source model request overrides and stripping when `allow_reasoning=False`).

2. **Provider-reported `reasoning_tokens` as a subset of `output_tokens`:**
   - Parsed from `completion_tokens_details.reasoning_tokens` (Chat) and `output_tokens_details.reasoning_tokens` (Responses) in shared JSON/SSE parsers.
   - `0` is preserved verbatim; missing, `bool`, non-integer, `< 0`, or `> output_tokens` clears only `reasoning_tokens = None` without rejecting valid `input_tokens`/`output_tokens`.
   - Never estimated from effort or double-counted in output tokens, cost, or API-key quota settlement.
   - On Chat error paths that omit `usage` to keep persisted `input_tokens=None`, `output_tokens=None`, and `cost_usd=0.0` (such as `usage_settlement_failed` after upstream usage arrived), `reasoning_tokens` is threaded independently into `_log_source_chat_completion` so reported reasoning is never silently lost.

3. **Single watermark-consistent SQLAlchemy query for `apiKeyUsage`:**
   - Reads `AccountUsageRollupState.hourly_folded_through` (`_STATE_ROW_ID`) via scalar subquery inside one statement so folded hourly buckets and raw complement rows come from one snapshot.
   - Splits the raw complement into two strictly disjoint time ranges (`[since, lo)` when `since < lo`, and `[greatest(lo, least(coalesce(watermark_dt, lo), hi)), until)`) when `lo < hi` (or one `[since, until)` raw branch when `hi <= lo`). Avoiding an `OR` predicate ensures SQLite (even after `ANALYZE`) and PostgreSQL use time-bounded range scans on `requested_at` instead of scanning the full key history.
   - Uses `COALESCE(SUM(CASE WHEN status NOT IN NON_ERROR_STATUSES THEN 1 ELSE 0 END), 0)` (PostgreSQL 16+ compatible, identical to hourly fold), applies the same per-row cached-token clamp (`NULL -> 0`, `input_tokens IS NULL -> greatest(0, cached_input_tokens)`, else `greatest(0, least(cached_input_tokens, input_tokens))`) on raw branches to match `RequestUsageHourlyRollup.cached_input_tokens_clamped` on the folded branch (preserving `0` for all-`NULL` and negative rows before and after fold), and floors combined per-key `total_tokens` at `0` (`greatest(0, sum)`) after combining folded and raw branches so ordering and serialization both satisfy the nonnegative contract with exact rollup parity.
   - Joins `INNER JOIN api_keys` (existing keys only, excluding keyless and deleted-key traffic), counts `usedKeyCount` with `COUNT(*) OVER()` before `LIMIT 25`, and omits `costUsd` because floating-point summation across hourly boundaries breaks exact `after.json() == before.json()` rollup parity (demonstrated by splitting `9 * 0.0000015` across 2+7 hours).

4. **RBAC gating and live-observer session isolation:**
   - Route gates keep `Permission.ACCOUNTS_READ` (`403` when absent). Within authorized routes (`200`), both `apiKeyUsage` and `weeklyCreditPace.topApiKeys` require `principal.has(Permission.API_KEYS_READ)` (`Scope.ALL`, fail-closed default `False` in `DashboardService`). Unauthorized callers (`guest`, `viewer`, custom roles with `api_keys:read:own` or no `api_keys:read`) skip key queries completely.
   - Client dashboard hooks forward `AbortSignal` to `api-client.ts`, share one `dashboardAccessFingerprint` (subject, assigned `user.role.id` or coarse role fallback, wire `role`, and Overview-shaping grants `api_keys:read`, `accounts:write`, `accounts:read`, `dashboard:read`) across query keys and cache eviction, evict (`cancelQueries` + `removeQueries`) `["dashboard"]` whenever that fingerprint changes, and enforce `grantedScope(permissions, "api_keys:read") === "all"` at render time in both `ApiKeysUsageSection` and `WeeklyCreditsPaceCard`.

## Constraints & Failure Modes

- **Cold DB / catching-up hourly fold:** Under steady-state folding (`FOLD_LAG = 2h`), the raw tail spans 2–3 hours; when the watermark is absent or behind target, the raw tail intentionally expands up to the full selected window to preserve exact parity.
- **Totals vs. Activity cards:** Because `apiKeyUsage` applies `INNER JOIN api_keys` and excludes keyless/deleted-key traffic, the sum of displayed rows can be lower than the Overview Activity card totals.
- **Top-25 truncation & compact windows:** `apiKeyUsage` uses an independent short activity window (`apiKeyWindow` in `30m | 1h | 4h | 8h`, default `1h`; omitted from the query string on default `1h` so Overview shares the lite cache with `StatusBar`). Overview renders a compact inline pill/chip card showing the first 12 keys collapsed with a local expand/collapse toggle up to the 25 returned rows, and states `Showing top 25 of Y keys` when `usedKeyCount > 25` so operators are never misled into expecting row 26.

## Concrete Examples

- **Model-source Chat Completions with reasoning:** Client sends `POST /v1/chat/completions` with `reasoning_effort: "high"` using API key `key-alpha` to an OpenAI-compatible source that returns `completion_tokens: 80, completion_tokens_details: { reasoning_tokens: 32 }`. The written `request_logs` row records `reasoning_effort="high"` and `reasoning_tokens=32`; `GET /api/request-logs` renders `high` next to the model and `32 reasoning` under tokens; `GET /api/dashboard/overview?timeframe=1d&weeklyPace=false` increments `key-alpha`'s `requestCount` by `1` and `totalTokens` by `input_tokens + 80`.
- **Privilege downgrade while mounted:** Admin A viewing `/dashboard/overview` (or `/dashboard`) with an in-flight delayed overview request switches to Viewer (or Admin B). The prior request's `AbortSignal` aborts, `["dashboard"]` cache entries are removed, mounted components drop A's key tables/attribution immediately (both before and after the delayed promise settles), and the new session loads only data authorized for it.
