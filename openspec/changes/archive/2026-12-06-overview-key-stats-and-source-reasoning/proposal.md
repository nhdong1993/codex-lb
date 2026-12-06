# Proposal: Overview API-Key Usage Stats and Model-Source Reasoning Logs

## Why

Operators using `/dashboard/overview` currently hit two observability gaps:

1. **Model-source request rows omit reasoning metadata.** While subscription-routed requests record `reasoning_effort` and `reasoning_tokens` in `request_logs` and `RecentRequestsTable` already renders both fields, model-source requests (`/v1/responses`, `/backend-api/codex/responses`, `/v1/chat/completions`) never persist `reasoning_effort` or parse `completion_tokens_details.reasoning_tokens` / `output_tokens_details.reasoning_tokens` from provider responses.
2. **Overview lacks a compact live view of active API keys.** Operators cannot see which API keys generated traffic in recent operational windows (`30m`, `1h`, `4h`, `8h`) without navigating away or issuing heavy lifetime API-key calls. Meanwhile, weekly credit pace per-key attribution (`weeklyCreditPace.topApiKeys`) needs explicit `api_keys:read:all` RBAC gating so principals without global API-key read permission cannot infer API-key identities from dashboard responses.

## What Changes

- **Model-source reasoning capture (`model-source-routing`):**
  - Extend `SourceUsage` to parse `reasoning_tokens` from `completion_tokens_details.reasoning_tokens` (Chat Completions JSON/SSE) and `output_tokens_details.reasoning_tokens` (Responses JSON/SSE) — scoped via `include_reasoning=True` to those two endpoints only — preserving `0` and treating missing/invalid/out-of-range values as `None` without discarding valid usage.
  - Extract normalized `reasoning_effort` read-only from the final outbound model-source payload after shaping/sanitization and persist both `reasoning_effort` and `reasoning_tokens` in `request_logs` across all Responses and Chat Completions terminal paths (including Chat settlement-failure rows after upstream usage arrived, without changing billing/cost persistence).
- **Overview active API-key usage summary and RBAC gating (`frontend-architecture`):**
  - Add optional `apiKeyWindow` query parameter (`30m`, `1h`, `4h`, `8h`; default `1h`) and optional/nullable `apiKeyUsage` (`{ window, usedKeyCount, rows }`, top 25 existing keys ordered by `requestCount DESC, totalTokens DESC, apiKeyId ASC`) to `GET /api/dashboard/overview` (identical for `weeklyPace=true` and `weeklyPace=false` when authorized), computed by a single watermark-consistent SQLAlchemy query over `RequestUsageHourlyRollup` + two disjoint raw time-range complement branches with exact rollup parity on SQLite and PostgreSQL.
  - Gate both `apiKeyUsage` (Overview lite/full) and `weeklyCreditPace.topApiKeys` (Overview full and Projections) on `Permission.API_KEYS_READ` (`Scope.ALL`, fail-closed) before issuing key queries.
  - Render a compact read-only **API keys in use** chip card on `/dashboard/overview` between Accounts and Recent requests with an inline `30m | 1h | 4h | 8h` segmented selector (default `1h`, URL `?apiKeyWindow=...`), up to 12 inline pills collapsed + local client-side expand/collapse toggle up to top 25 (keeping strictly two dashboard-data endpoints), and enforce client-side session/cache isolation (including `AbortSignal` forwarding, shared `dashboardAccessFingerprint` query keys, same-session/same-timeframe `placeholderData` guard, `["dashboard"]` eviction on authorization-fingerprint change, and `WeeklyCreditsPaceCard` render gating).
- **Published usage docs:** Update `docs/usage-reporting.md` to reflect model-source reasoning reporting and document the Overview active API-key usage summary.

## Impact

- No database migrations, no new `CODEX_LB_*` settings, no new HTTP endpoints, no new navigation items, and no new dependencies.
- Backward-compatible wire format: `apiKeyUsage` is optional/nullable on `GET /api/dashboard/overview` and `DashboardProjectionsResponse` is unchanged.
