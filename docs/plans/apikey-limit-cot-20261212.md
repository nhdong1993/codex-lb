# API keys in use: column layout and limit progress column
## Plan schema
loop-plan/v1
## Target
User (2026-12-12): "Các dữ liệu hiển thị column để dễ nhìn. thêm cột progressbar limit để dễ theo dõi" — on /dashboard/overview, the "API keys in use" list must show its data as aligned columns with headers, plus a new column with a progress bar of each key's limit usage so the operator can see which keys are close to their limit.

## Hướng làm đã duyệt
Self-chosen (user gave the request directly; no review-think — global CLAUDE.md only requires review-plan for plans):
- Backend: each `DashboardApiKeyUsageRow` gains `limits: list[LimitRuleResponse]` (reuse the existing API-key limit response model, already a `DashboardModel`, camelCase + `Z` datetimes). The service loads limits of the ≤25 returned keys with one `SELECT … FROM api_key_limits WHERE api_key_id IN (…)` after the usage query. A limit whose `reset_at < now` (same strict predicate as enforcement: `ApiKeysRepository` reset query and the admission helper skip reset while `reset_at >= now`) is returned with `current_value = 0`; at equality the stored counter is shown. Reading never writes (counter and `reset_at` stay unchanged). The lookup runs only inside the existing authorized `include_api_key_usage` block and only when rows exist; projections never call it.
- Frontend: the list becomes a column grid with a header row: Key | Last used | Requests | Tokens | Errors | Limit. Cells show bare numbers (header names the unit). Limit cell: bar + `NN%` + window label for the limit with the highest `currentValue/maxValue`; colors as the existing API key info bar (≥90 red, ≥70 orange, else primary). The limit cell is a button (`aria-expanded`) that toggles an inline read-only detail line under the row listing every limit as `type window [model]: current / max (NN%)` — works by tap, keyboard and pointer; the model filter is shown when set. Cost values convert microdollars → dollars with 2 decimals for amounts ≥ $0.01, otherwise up to 6 decimals (the stored microdollar precision, trailing zeros trimmed), so no positive amount shows as `$0.00` (e.g. 19/20 µ$ → `$0.000019 / $0.00002`). The row keeps its existing `title` with cached tokens and error rate. Key without limits: `—` (not a button).
- The header row is `sticky top-0` inside the existing bounded, focusable scroller (keyboard scrolling and local 12→25 expansion unchanged), so labels stay visible while scrolling to key #25.
- Phones (<sm): row line 1 = name + age, line 2 = metric grid (Req | Tok | Err | Limit); the sticky header shows only the metric labels aligned with line 2.

Smallest-change ladder: (1) needed — user asked; (2) reuse `LimitRuleResponse`, bar markup/colors from `features/apis/components/api-key-info.tsx`, `apiKeys.limitWindows.*` / `apiKeys.limitTypes.*` i18n, microdollar conversion (`/1_000_000`) from `api-key-table.tsx` with sub-cent precision added; (3)-(6) no new dependency; new code = one repository method, one schema field, one cell component.

## Phạm vi
- Backend: repository method, schema field, service wiring, integration tests.
- Frontend: schema field (optional for legacy responses), grid layout + header, limit cell, i18n (en/ko/zh-CN), component tests.
- OpenSpec change `api-keys-in-use-limit-column` (MODIFIED requirement "Dashboard overview active API key usage summary"), sync main spec + context, `docs/usage-reporting.md` line.

## Ngoài phạm vi
- Porting to the production fork / deploy (ask after acceptance).
- Sorting by limit, editing limits from Overview, limits of keys not in the top 25.

## Cố ý không làm
- No new endpoint or query parameter; limits ride on the existing overview payload.
- No per-limit multi-bar: one bar (worst limit) keeps the row one line; all limits are in the toggled detail line.

## Tệp và symbol
- `app/modules/dashboard/repository.py`: `DashboardRepository.api_key_limits_for(api_key_ids)`.
- `app/modules/dashboard/schemas.py`: `DashboardApiKeyUsageRow.limits`.
- `app/modules/dashboard/service.py`: `get_overview` API-key block.
- `tests/integration/test_dashboard_overview.py`: two keys with different limits attached to the right IDs (incl. two rules sharing type+window with different `model_filter`); frozen clock at `reset_at − 1s` (stored value), `== reset_at` (stored value), `+ 1s` (0) and DB row unchanged after the read; key without limits gets `[]`; exactly one SQL SELECT on `api_key_limits` (counted with `before_cursor_execute` around the HTTP request, as in `tests/integration/test_dashboard_trailing_demand_cache.py`) for several returned keys and zero for no rows; existing expectations gain `"limits": []`. Also `tests/integration/test_request_usage_rollup_parity.py` expectations if they compare whole rows.
- `tests/integration/test_dashboard_permission_gates.py`: the denied-overview and projections tests also forbid `api_key_limits_for`.
- `frontend/src/features/dashboard/schemas.ts`, `components/dashboard-overview-page.tsx` (`ApiKeysChipCard` rows), `components/dashboard-overview-page.test.tsx`, `src/i18n/locales/{en,ko,zh-CN}.json`.
- OpenSpec/docs as above.

## Thay đổi dữ liệu
N/A — read-only query, no migration.

## Phân công song song
Làm tuần tự trong phiên này.

## Kiểm thử và kiểm chứng
- Narrow: `uv run pytest tests/integration/test_dashboard_overview.py tests/integration/test_request_usage_rollup_parity.py tests/integration/test_dashboard_permission_gates.py -k "api_key or permission or rollup_parity"` (SQLite) through test-slot, confirming the new test names ran; the new limit tests also on a temporary PostgreSQL.
- Real handoff: start the local backend on a temporary SQLite DB seeded with 25 recently used keys, including one with two limits at unequal ratios (e.g. 95% daily, 40% weekly) and one without limits, fetch the real `/api/dashboard/overview` JSON, and feed that captured JSON unchanged to the screenshot harness; verify the key, `95%`, window and the `—` control row render.
- Capacity note: one indexed lookup (`api_key_limits.api_key_id` FK index) over at most 25 key IDs; rules per key are not capped (prod has 0–2).
- `npx vitest run src/features/dashboard`, typecheck, eslint, `bun run build`.
- Screenshots 320/375/768/1440, light + dark, with long names, 0/1/2 limits, 95%/75%/10% usage, lifetime label, 25 rows expanded: no horizontal overflow; after expanding to 25 rows and scrolling the list, `scrollTop` increased and a later row is visible while the header is still at the top and cells line up under their labels; one before/after pair.
- OpenSpec: `npx --yes @fission-ai/openspec@1.11.0 validate --type change --strict --no-interactive -- api-keys-in-use-limit-column`, then sync and `validate --specs --strict --no-interactive`.

## Rollback
Revert the commit; no data change.

## Tài liệu chức năng
OpenSpec spec/context + `docs/usage-reporting.md` (repo's docs model).

## Review checkpoint
Contract checkpoint after backend/schema (step 3): run the narrow backend tests and the permission test before frontend work. Final: `/review-impl` (new DB read on the dashboard path). Focus: payload contract (`limits` optional on the client), strict expiry predicate, permission gate, one batched read, sticky header and alignment on phones.

## Plan Review
APPROVE (review-plan review-plan-20261211-001, 2026-12-12)

## Phase 1: Column layout and limit column
### Goal
Overview "API keys in use" shows aligned columns with headers and a limit progress column fed by the overview payload.
### Các bước
1. OpenSpec change (proposal, tasks, delta spec) and validate it with the change command.
2. Backend tests first (integration + permission gate), see them fail.
3. Backend repository/schema/service; contract checkpoint (narrow tests green).
4. Frontend component tests first, then schema, grid + sticky header, limit cell + detail toggle, i18n.
5. Sync spec + context + docs; verify (tests, build, real-handoff screenshots), `/review-impl`.
### Acceptance criteria
- [x] AC-1: `/api/dashboard/overview` rows carry `limits` with `limitType, limitWindow, maxValue, currentValue, modelFilter, resetAt` on the right key; `currentValue` is overridden to 0 only when `resetAt < now` (stored value at equality and before) and the read changes no DB row; a key without limits reports `[]`; limits load with exactly one SQL SELECT on `api_key_limits` for many rows and none for zero rows (statement capture); denied overview and projections never call the lookup — chứng minh bằng new tests in test_dashboard_overview.py and test_dashboard_permission_gates.py. — đạt: test_dashboard_overview_api_key_usage_rows_carry_limits + permission gate, 60/60 SQLite, PG pass, 12/12
- [x] AC-2: The list renders a header row (Key, Last used, Requests, Tokens, Errors, Limit) and each row's cells in those columns; the limit cell shows the highest-ratio limit's percent and window with a bar, `—` without limits; activating it (click/Enter) reveals every limit with model filter and sub-cent cost precision (19/20 µ$ and an ordinary dollar cap) — chứng minh bằng vitest component test. — đạt: vitest 31/31 dashboard-overview-page, 12/12
- [x] AC-3: At 320/375/768/1440 px in light and dark mode, rendering the real captured backend JSON, the section has no horizontal overflow, cells line up under their headers, and the header stays visible after scrolling the list — chứng minh bằng screenshots + `scrollWidth <= clientWidth` + header/cell bounding-box checks after scroll. — đạt: real JSON 8/8 viewport/theme, overflow 0, aligned, sticky after scroll, 12/12
- [x] AC-4: The OpenSpec change validates with `validate --type change --strict` before code, and the synced main spec validates with `validate --specs --strict` — chứng minh bằng both commands' output. — đạt: change valid + specs 67/67, 12/12
### Review
Checkpoint: contract check after step 3 → `/review-impl`
### Commit
`feat(dashboard): show API keys in use as columns with a limit progress bar`
## Progress Log
- 2026-12-12: Plan written; worktree `.agents/worktrees/apikey-limit-cot`, branch `claude/apikey-limit-cot` from main 8ea5e4d6e.
- 2026-12-12: review-plan round 1 REVISE (7 issues) — accepted all: strict expiry predicate, sticky header, tap/keyboard details with model filter, sub-cent cost precision, permission-gate test, OpenSpec first with change validation, real backend JSON handoff check.
- 2026-12-12: review-plan round 2 REVISE (3 issues) — accepted: 25-key real capture with scroll proof, 6-decimal microdollar precision, SQL statement count instead of method calls.
- 2026-12-12: Phase 1 — implemented; backend 60 passed (SQLite), new test PG pass (permission-gate PG failures are a pre-existing fixture tz bug); vitest 588 + baseline use-request-logs failure; build 0; real-JSON screenshots 8/8. review-impl APPROVE after 2 rounds (fixed threshold-after-rounding). Temp harness files, Vite PIDs 73159/73161 and PG container limitcol-* removed.
- 2026-12-12: Accepted (user, 2026-12-12).
