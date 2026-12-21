# Context: frontend-architecture

Normative requirements live in [`spec.md`](./spec.md). This document currently
covers the progressive-disclosure navigation and settings model.

## Progressive disclosure (nav + settings)

### Purpose

Part of the simplicity effort (PRINCIPLES.md P3, progressive disclosure): keep
the first-run dashboard surface small — import accounts, hand out an API key,
point a client at the proxy — while every power feature stays one explicit
interaction away.

### Decisions

- **Core vs Advanced split.** Nav: Dashboard, Reports, Accounts, APIs,
  Settings are core; Automations (scheduled warm-up jobs) is the only advanced
  destination today. Settings: Appearance, Import, Guest Access, Password,
  Session, TOTP, and API Keys stay flat; Routing tuning, Upstream Proxy pools,
  Model Sources, Firewall, Quota Planner, and Sticky Sessions collapse into
  the Advanced group.
- **One-item Advanced menu is intentional, not over-engineering.** The menu is
  the mandated landing zone for future power features per PRINCIPLES.md P3: a
  new page-level destination defaults to the Advanced menu unless a spec
  explicitly designates it core.
- **Advanced sections fetch on expand, not on page load — intentional.** The
  Advanced settings group unmounts its children while collapsed (Radix
  Collapsible default, no `forceMount`). Sections that issue queries on mount
  (firewall entries, quota planner, sticky sessions, model sources) therefore
  do not fire network requests when an operator merely opens `/settings`; the
  requests fire on the first expand. This trims first-paint work for the
  common path and must not be flagged as a data-loading regression.
- **Arrays stay in `app-header.tsx`.** `CORE_NAV_ITEMS` and
  `ADVANCED_NAV_ITEMS` are flat `as const` arrays in the header component (no
  separate nav-items module); the CI simplicity budget manifest
  (`.github/simplicity-budgets.toml`, `[core_nav]`) points at this file.
- **No new routes.** `/automations` deep links stay as-is. The legacy
  `/firewall` compatibility route redirects to `/settings?advanced=1#firewall`
  so Advanced expands and the firewall section is in view; plain `/settings`
  stays collapsed by default. Regression tests cover both.

### Example

A read-only guest opens `/settings`: they see Appearance, Import, and API Keys
cards plus a collapsed "Advanced settings" row. No firewall/quota/sticky-session
requests have been issued. One click on the row mounts all six advanced
sections with their controls disabled by the existing `canWrite` gating.

### Testing notes

- Tests that asserted advanced sections on load (settings-page unit test,
  firewall integration flow, header Automations link) expand/open first —
  asserting through the same one-interaction path an operator uses.
- The accounts reset-credits badge stays on the core Accounts item in both
  desktop and mobile navs.

## Dashboard partial-failure isolation

### Purpose and scope

The dashboard overview and request-log listing are independent operator surfaces. A request-log storage or listing outage should not remove healthy fleet quota and account controls. Normative behavior lives in [`spec.md`](./spec.md); while the change is active, its added requirement lives in [`../../changes/preserve-dashboard-overview-on-log-failure/specs/frontend-architecture/spec.md`](../../changes/preserve-dashboard-overview-on-log-failure/specs/frontend-architecture/spec.md).

### Decision rationale

The page composes overview-backed view data as soon as overview data exists and treats request logs as a section-local state machine: initial loading, terminal error announced through a local alert semantic, or ready. Recovery calls the existing request-log query's local refetch operation. A broader dashboard invalidation was rejected because it would refetch healthy data and could make usable incident context disappear.

### Constraints and non-goals

This boundary does not change API shapes, query keys, retry policy, polling, or backend reliability. It does not preserve stale rows after later refetch failures, introduce route splitting or global state, or define global live-region behavior. The header refresh action intentionally keeps its existing broad refresh semantics; only the Request Logs Retry action is local.

### Failure mode and example

If overview, projections, and request-log options return successfully while the initial listing reaches terminal HTTP 500, operators continue to see statistics, quota charts, and account controls. The Request Logs heading remains visible with a locally announced endpoint error and native Retry control. After the endpoint recovers, keyboard-activating Retry replaces that error with the returned rows without issuing another overview request.

### Testing notes

The product-boundary regression renders the real `/dashboard` App route with the production query retry policy and MSW handlers. It counts each request family, seeds unique values for a statistic, quota surface, projection metric, and account control, focuses and keyboard-activates native Retry, holds the recovered listing response pending long enough to assert all healthy surfaces remain mounted, and then verifies the recovered row.

## Import multiple auth files

Sequential imports reuse the existing single-file request and refresh hook. A batch of A, B, C that fails on B retains B and C for retry and never resubmits A. Selection and submission are disabled while a request is in flight. The API and OAuth flows remain unchanged.

## Overview active API key usage summary and session isolation

- **Two-endpoint budget preserved & short activity windows:** Active API-key stats are embedded directly into `GET /api/dashboard/overview` as `apiKeyUsage` (`window` in `30m | 1h | 4h | 8h | today`, default `1h`; `today` starts at the viewer's local midnight from the browser timezone sent as `timezone`, UTC when missing or unresolvable, and its cache key includes that timezone but not the date because the server recomputes the start on every poll, `usedKeyCount` + top 25 rows, omitting `costUsd` to preserve exact float-free JSON rollup parity across hourly folding). Overview omits `apiKeyWindow` on the default `1h` window so it keeps sharing the lite Overview cache with `StatusBar` and never calls `GET /api/api-keys/`. UI renders a compact list, one row per key (first 12 keys collapsed + local expand/collapse up to top 25, bounded scroll), with the time since each key's last request.
- **Most recent key first:** rows are ranked by `lastRequestAt` (latest non-deleted, non-warmup `request_logs.requested_at` inside the window), then request count, tokens and id, sorted before the 25-row cap. The timestamp comes from one indexed lookup per candidate key (`idx_logs_api_key_time`) inside a `MATERIALIZED` CTE; keys whose raw rows are gone (mid account deletion, before rollup finalization) drop out of rows and `usedKeyCount`. A key that also has surviving rows stays listed, and until that deletion finalizes its counts can still include the deleted account's folded requests (as they did before this change). `api_keys.last_used_at` is not used: warmups touch it and its 30 s write-behind can leave the newest key `NULL`. Example: `batch` (900 requests, last 10:05) and `chat` (3 requests, last 10:41) render as `chat` "4m ago" above `batch` "40m ago".
- **Columns and limit bar:** rows render as a column grid (Key, Last used, Requests, Tokens, Errors, Limit) with a sticky header inside the bounded scroller; on phones name and age sit above the metric columns. Each row carries the key's `limits` (one `IN (...)` query over at most 25 keys, authorized path only). The bar shows the rule with the highest `currentValue / maxValue`; tapping it lists all rules. Expiry mirrors enforcement (`resetAt < now`, lifetime never expires) and the dashboard never writes the reset. Cost rules are microdollars; amounts below $0.01 keep up to six decimals. Example: a daily 5M-token rule at 4.75M and a weekly 20M rule at 8M render `95% · Daily` in red, and the details list both.
- **Single-snapshot disjoint-range SQL & nonnegative measures:** `aggregate_api_key_usage_window` reads `hourly_folded_through` inside one statement; sub-hour/1h windows execute a single bounded raw index-range scan, while `4h`/`8h` split folded hourly rollups and up to two strictly disjoint raw time ranges (`[since, lo)` and `[tail_start, until)`) so SQLite (even after `ANALYZE`) and PostgreSQL scan time-bounded ranges rather than full key history. Raw branches apply the exact hourly-fold per-row cached-token clamp (`NULL -> 0`, `input_tokens IS NULL -> greatest(0, cached_input_tokens)`, else `greatest(0, least(cached_input_tokens, input_tokens))`) matching `RequestUsageHourlyRollup.cached_input_tokens_clamped` on the folded branch, and the post-union per-key `total_tokens` sum is floored at `0` (`greatest(0, sum)`) for both ordering and serialization so malformed negative historical rows never invalidate the Overview schema while maintaining exact rollup parity. Under steady-state folding (`FOLD_LAG = 2h`), the raw tail spans 2–3 hours; when the DB is cold or catching up, the tail expands to the unfolded window to preserve exact parity.
- **Held stream slots per key:** `apiKeyUsage` also carries live account stream slots (`rows[].streamSlots`/`oldestSlotAcquiredAt`, summary `streamSlots`). Each replica publishes a read-only, stale-expired per-key lease snapshot into `bridge_ring_members.inflight_json` on its 10 s ring heartbeat; Overview sums fresh samples and reports `ok | partial | unavailable` so a missing observation never reads as zero. The unit is a slot, not a logical turn: WebSockets keep a slot between turns, idle HTTP bridges release theirs, and model-source streams are excluded. Live keys outside the 25 activity rows are listed in `unlistedKeys` without truncation. Nominal lag is about 70 s. See `openspec/changes/archive/2026-12-18-api-keys-in-use-stream-slots/context.md` for failure modes and an example.
- **RBAC and mounted-observer isolation:** Backend gates both `apiKeyUsage` and `weeklyCreditPace.topApiKeys` on `Permission.API_KEYS_READ` (`Scope.ALL`, fail-closed) before executing key queries. Client hooks (`useDashboard`, `useDashboardProjections`, `useRequestLogs`, and Overview `RequestsSection`) forward `AbortSignal`, share a single `dashboardAccessFingerprint` (subject, assigned `user.role.id` or coarse role fallback, wire `role`, and response-shaping grants `api_keys:read`, `accounts:write`, `accounts:read`, `dashboard:read`, `conversations:read`) across query keys and cache eviction, restrict `placeholderData` strictly to same-session (and for Overview, same-timeframe) transitions, reset mounted `RecentRequestsTable` details state on fingerprint changes, cancel/evict `["dashboard"]` whenever that fingerprint changes, and guard render sites (`ApiKeysUsageSection`, `WeeklyCreditsPaceCard`) on `api_keys:read:all`. On a failed `apiKeyWindow` switch after a prior load in the same `(timeframe, mode, fingerprint)`, Overview retains the prior window's data labeled as stale (`Showing <shown> data · <requested> failed`) so the operator can retry or switch back without losing the selector, while cold starts, timeframe switches, and session switches never retain prior data.
