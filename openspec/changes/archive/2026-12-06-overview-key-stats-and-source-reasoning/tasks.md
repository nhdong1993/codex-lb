# Tasks: Overview API-Key Usage Stats and Model-Source Reasoning Logs

## Phase 1: OpenSpec & Model-Source Reasoning in `request_logs`

- [x] 1.1 Create and strictly validate `openspec/changes/overview-key-stats-and-source-reasoning/` (`model-source-routing` + `frontend-architecture` deltas).
- [x] 1.2 Extend `SourceUsage` and JSON/SSE usage parsers in `app/modules/model_sources/forwarding.py` to parse `reasoning_tokens` from `completion_tokens_details` (Chat) and `output_tokens_details` (Responses), preserving `0` and clearing invalid/out-of-range values to `None` without discarding valid usage.
- [x] 1.3 Add read-only `extract_source_reasoning_effort` in `app/modules/proxy/request_policy.py` and thread `reasoning_effort` + `reasoning_tokens` into `SourceDispatch.write_row` and `_log_source_chat_completion` across all Responses and Chat Completions paths (including Chat error rows after upstream usage arrived without changing persisted cost/tokens).
- [x] 1.4 Add unit and integration coverage in `tests/unit/test_model_sources_forwarding.py`, `tests/unit/test_source_dispatch.py`, `tests/integration/test_model_source_routing.py`, and `tests/integration/test_model_source_dispatch.py`.

## Phase 2: Backend Overview API-Key Usage Summary & RBAC Gating

- [x] 2.1 Implement single watermark-consistent SQLAlchemy query `aggregate_api_key_usage_window` in `app/modules/accounts/usage_time_rollup_read.py` (with disjoint raw head/tail branches, PostgreSQL-compatible `CASE` error count, `COALESCE` cached sum, `INNER JOIN api_keys`, `COUNT(*) OVER()`, top 25 ordering) and expose via `DashboardRepository.aggregate_api_key_usage_between`.
- [x] 2.2 Add `DashboardApiKeyUsageRow`, `DashboardApiKeyUsageSummary`, and `api_key_usage` on `DashboardOverviewResponse`; gate `aggregate_api_key_usage_between` and `_attach_top_api_keys` on `include_api_key_usage=principal.has(Permission.API_KEYS_READ)` (fail-closed default `False`) in `DashboardService` and `app/modules/dashboard/api.py` for Overview lite/full and Projections.
- [x] 2.3 Add integration, rollup parity (SQLite + PostgreSQL live), query plan (`EXPLAIN QUERY PLAN` on 30d `ANALYZE`d fixture), E2E model-source-to-overview, and RBAC matrix tests in `tests/integration/test_dashboard_overview.py`, `tests/integration/test_request_usage_rollup_parity.py`, `tests/integration/test_dashboard_permission_gates.py`, and `tests/integration/test_dashboard_route_permission_matrix.py`.

## Phase 3: Frontend Overview Section, Session Isolation, Docs & Verification

- [x] 3.1 Capture baseline before screenshots of `/dashboard/overview` (desktop/tablet/mobile, light & dark).
- [x] 3.2 Extend `DashboardOverviewSchema` and mock factories for optional/nullable `apiKeyUsage`.
- [x] 3.3 Forward `AbortSignal` and add principal/access-scoped query keys in `dashboard/api.ts` and `dashboard/hooks/use-dashboard.ts`; add `usePermissionScope`; evict `["dashboard"]` (`cancelQueries` + `removeQueries`) in `access-cache-eviction.ts`; gate `WeeklyCreditsPaceCard` `topApiKeys` on `api_keys:read:all`.
- [x] 3.4 Implement compact read-only `ApiKeysUsageSection` on `/dashboard/overview` (inline `30m | 1h | 4h | 8h` segmented selector synced to URL `?apiKeyWindow=...`, inline pill chips with 12-item collapsed cap + local expand/collapse toggle up to top 25, i18n in `en`/`ko`/`zh-CN`, preserving strictly two dashboard-data endpoints).
- [x] 3.5 Update `docs/usage-reporting.md` and run full frontend/backend tests, lint, typecheck, architecture checks, build, and after screenshots.
- [x] 3.6 Verify implementation against OpenSpec change, sync delta specs and stable context into `openspec/specs/{model-source-routing,frontend-architecture}/`, archive the change, and run `openspec validate --specs`.
