# API keys in use: key dùng gần nhất lên đầu + Overview gọn trên mobile

## Plan schema
loop-plan/v1

## Target
Trên `/dashboard/overview`, mục **API keys in use** xếp key theo request hợp lệ gần nhất trong cửa sổ đã chọn (key vừa dùng nhảy lên đầu) và hiển thị "x phút trước" để người vận hành theo dõi key đang dùng. Đồng thời làm trang Overview gọn hơn trên mobile.

## Hướng làm đã duyệt
`Decision: auto` sau `/review-think` (CONSENSUS, session `review-think-20261211-003`).
- Thứ tự server-side, trước `LIMIT 25`: `lastRequestAt DESC, requestCount DESC, totalTokens DESC, apiKeyId ASC`. `lastRequestAt` = `requested_at` lớn nhất của request **hợp lệ** trong `[since, until)`, cùng bộ lọc với phần gộp: `deleted_at IS NULL`, `request_kind NOT IN WARMUP_REQUEST_KINDS`, `api_key_id` khớp. Lấy bằng scalar subquery tương quan `ORDER BY requested_at DESC LIMIT 1` trong cùng statement, đi qua index `idx_logs_api_key_time`. Không migration, không thêm round trip. Rollup không xóa raw rows (retention ≥30 ngày ≫ cửa sổ 8h).
- **Điều kiện tham gia (review-plan ISSUE-1):** key chỉ được tính khi có `lastRequestAt` khác NULL. Ví dụ: khi xóa account đang chạy dở, raw log đã bị xóa/soft-delete nhưng rollup chưa finalize, key chỉ còn số đếm folded mà không còn request hợp lệ. Lọc `lastRequestAt IS NOT NULL` **trước** khi tính `usedKeyCount`, sắp xếp và `LIMIT`. Như vậy backend luôn trả `lastRequestAt` (không bao giờ null).
- **Lookup chỉ chạy một lần mỗi key (review-plan ISSUE-8):** tính `lastRequestAt` cho các key ứng viên trong một CTE `MATERIALIZED` (SQLAlchemy `cte().prefix_with("MATERIALIZED")`; SQLite ≥3.35, PostgreSQL ≥12), rồi lọc non-NULL, đếm, sắp xếp và `LIMIT` trên CTE đó, để điều kiện lọc và sắp xếp dùng lại cùng một kết quả lookup.
- **Bất biến tải:** vẫn một statement; lookup có index cho mỗi key ứng viên (số key hoạt động trong cửa sổ, không phải 25); trả tối đa 25 dòng.
- Bỏ phương án dùng `api_keys.last_used_at`: warmup cũng ghi cột này (`app/modules/quota_planner/warmup.py:204`), còn Overview lọc warmup; thêm nữa touch đang chờ flush là `NULL` nên key mới nhất có thể bị đẩy ra ngoài top 25.
- UI: thay dải chip flex-wrap bằng danh sách gọn, mỗi key một dòng (chấm lỗi | tên co giãn được | thời gian tương đối | req | tok | err), key mới nhất ở trên cùng. Giữ thu gọn 12 / mở rộng 25, reset khi đổi cửa sổ, tooltip cached/error rate, thông báo stale/loading; danh sách giới hạn chiều cao ở cả hai trạng thái.
- Mobile: chỉ đổi class Tailwind (khoảng cách, padding, cỡ chữ, chiều cao chart, lưới stat 2 cột), áp cho cả skeleton. Ô tóm tắt request giữ 2 cột trên điện thoại hẹp.

## Phạm vi
- Backend: thêm `last_request_at` vào statement, dataclass row, schema `DashboardApiKeyUsageRow`, service map.
- Frontend: schema zod `lastRequestAt` **optional ở client** (ISSUE-3: response cũ không có field này vẫn hợp lệ cho cả trang; khi thiếu thì không hiển thị tuổi, không hiện "just now"; giữ nguyên fixture legacy `dashboard-overview-page.test.tsx:1210-1256`), render dòng gọn, chuỗi i18n mới (en/ko/zh-CN), class mobile của trang Overview.
- OpenSpec change `api-keys-in-use-recency` sửa requirement Overview API keys in use; cập nhật `openspec/specs/frontend-architecture/context.md` và `docs/usage-reporting.md`.

## Ngoài phạm vi
- `RecentRequestsTable` (dùng chung với trang khác) và các trang khác Overview.
- Đổi chu kỳ poll của Overview (vẫn 60s khi tab đang mở).
- Hiển thị số request đang chạy (in-flight).

## Cố ý không làm
- Không thêm cột rollup `max(requested_at)` (cần migration); chỉ làm khi plan PostgreSQL của subquery tương quan chậm trên dữ liệu thật.
- Không đánh dấu "đang online" hay highlight theo ngưỡng thời gian; thời gian tương đối đã đủ, chấm màu vẫn chỉ báo lỗi như cũ.
- Thời gian tương đối chỉ cập nhật khi poll, không có timer chạy từng giây.

## Tệp và symbol
- `app/modules/accounts/usage_time_rollup_read.py`: `build_api_key_usage_window_stmt`, `ApiKeyUsageAggregateRow`, `aggregate_api_key_usage_window`
- `app/modules/dashboard/schemas.py`: `DashboardApiKeyUsageRow`
- `app/modules/dashboard/service.py`: map row trong `get_overview`
- `frontend/src/features/dashboard/schemas.ts`: `DashboardApiKeyUsageRowSchema`
- `frontend/src/features/dashboard/components/dashboard-overview-page.tsx`: `ApiKeysChipCard`, khung trang, `StatCard`, `ActivityChart`, `StatusTile`, `QuotaTile`, `SummaryItem`, skeleton
- `frontend/src/i18n/locales/{en,ko,zh-CN}.json`
- `frontend/src/test/mocks/factories.ts` (nếu factory tạo row)
- Test: `tests/integration/test_dashboard_overview.py`, `frontend/src/features/dashboard/components/dashboard-overview-page.test.tsx`, `frontend/src/features/dashboard/schemas.test.ts`
- OpenSpec: `openspec/changes/api-keys-in-use-recency/*`, `openspec/specs/frontend-architecture/spec.md` (sync), `context.md`, `docs/usage-reporting.md`

## Thay đổi dữ liệu
N/A — chỉ đọc, không migration.

## Phân công song song
Làm tuần tự trong phiên này.

## Kiểm thử và kiểm chứng
- Integration (đỏ trước), trong `tests/integration/test_dashboard_overview.py`: key có 1 request mới nhất trong cửa sổ đẩy key nhiều request nhưng cũ hơn ra khỏi top 25 khi có 26 key. Request warmup hoặc soft-deleted mới hơn không được đẩy key lên. Hòa `lastRequestAt` thì xếp theo requestCount/totalTokens/id. JSON `lastRequestAt` là UTC có `Z`. Thứ tự giữ nguyên trước và sau khi fold hourly rollup. Đọc Overview giữa một chunk xóa account đã commit và lúc finalize: key mất request hợp lệ không còn xuất hiện, không bị tính vào `usedKeyCount`; key không liên quan vẫn đúng (ISSUE-1).
- Query plan (ISSUE-2): giữ 2 assertion cho hai nhánh raw có giới hạn thời gian trong `test_api_key_usage_query_plan_uses_time_bounded_ranges_after_analyze`, tách lookup tương quan ra assert riêng (SQLite: `SEARCH request_logs USING INDEX idx_logs_api_key_time (api_key_id=? AND requested_at>? AND requested_at<?)`) và assert lookup đó xuất hiện **đúng một lần** trong plan (CTE được materialize, không có subplan tương quan thứ hai). PostgreSQL: chạy `EXPLAIN` statement thật (xác nhận CTE Materialize và một SubPlan duy nhất dùng index) trên một container Postgres tạm do task tạo, trên dữ liệu có nhiều key và lịch sử dài; ghi lại plan để phân biệt lookup giới hạn theo từng key với scan cả lịch sử.
- Node test phải chạy (ISSUE-4), qua test-slot: `tests/integration/test_dashboard_overview.py` (toàn tệp, gồm `test_dashboard_overview_e2e_model_source_request_appears_in_logs_and_key_usage`), `tests/integration/test_dashboard_permission_gates.py` (toàn tệp), `tests/integration/test_request_usage_rollup_parity.py` (toàn tệp; SQLite, cộng thêm một lượt PostgreSQL qua `CODEX_LB_TEST_DATABASE_URL` trỏ vào container tạm). Cập nhật các kỳ vọng row chính xác để kiểm cả `lastRequestAt`.
- Frontend unit (đỏ trước): render đúng thứ tự server trả về và hiện text thời gian tương đối; `lastRequestAt` bị lệch sang tương lai (clock skew) thì hiện "just now"; row thiếu `lastRequestAt` (fixture legacy giữ nguyên) vẫn render cả trang, không có tuổi; mở rộng 12 → 25 và reset như cũ.
- Chuyển thứ tự khi refresh (ISSUE-5): test frontend mount trang với A trên B, lần fetch sau server trả B mới hơn, bấm refresh (không remount) → B lên đầu với tuổi mới, không trùng dòng. Kiểm thêm trên app thật ở `/dashboard/overview` với dữ liệu local.
- Lệnh: `~/.agents/bin/test-slot uv run pytest tests/integration/test_dashboard_overview.py tests/integration/test_dashboard_permission_gates.py tests/integration/test_request_usage_rollup_parity.py`; `~/.agents/bin/test-slot npx vitest run src/features/dashboard`; lint/typecheck frontend; `uv run ruff check` + `ruff format --check` cho tệp Python đã sửa; OpenSpec (ISSUE-7): `npx --yes @fission-ai/openspec@1.11.0 validate --type change --strict --no-interactive -- api-keys-in-use-recency`, và sau khi sync `npx --yes @fission-ai/openspec@1.11.0 validate --specs --strict --no-interactive`.
- Ảnh render thật (ISSUE-6): 320×568, 375, tablet 768, desktop; dark và light; tên key dài, cặp token `46.4K → 10.2K`, cột lỗi có giá trị. Kiểm cả độ rộng trang (không tràn ngang) lẫn ô số bị cắt (`scrollWidth > clientWidth`), và danh sách cuộn được ở cả trạng thái thu gọn lẫn mở rộng. Chụp một cặp trước/sau ở mobile để thấy trang gọn hơn (CONTRIBUTING yêu cầu ảnh before/after).

## Rollback
Revert commit của nhánh; không có dữ liệu cần khôi phục.

## Tài liệu chức năng
Repo dùng OpenSpec + `docs/` làm tài liệu chức năng (không có `docs/chuc-nang/`). Cập nhật `openspec/specs/frontend-architecture/spec.md` (qua change), `context.md`, `docs/usage-reporting.md`.

## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Thêm một checkpoint hợp đồng API ngay sau khi test backend xanh: tự đối chiếu shape/thứ tự response với spec delta trước khi làm UI. Trọng tâm: tương thích SQLite/PostgreSQL của subquery tương quan và bộ lọc khớp với phần gộp; hợp đồng response (field mới, thứ tự); bảo mật: vẫn gate theo `api_keys:read:all` và không lộ thêm field nhạy cảm.

## Plan Review
APPROVE (review-plan review-plan-20261211-001, 2026-12-11)

## Phase 1: Recency ordering + mobile compact
### Goal
Key dùng gần nhất lên đầu, có thời gian tương đối; Overview gọn trên mobile.
### Các bước
1. Tạo OpenSpec change (proposal, tasks, delta spec MODIFIED requirement, context).
2. Viết integration test thứ tự mới → thấy đỏ; sửa statement/row/schema/service → xanh; sửa test cũ về thứ tự/shape.
3. Viết test frontend → thấy đỏ; sửa schema zod, render dòng, i18n → xanh.
4. Đổi class mobile; chụp ảnh 4 kích thước (320, 375, 768, desktop) × 2 theme, cộng cặp trước/sau ở mobile.
5. Sync spec, context, docs; `openspec validate`.
### Acceptance criteria
- [x] AC-1: `GET /api/dashboard/overview` trả `apiKeyUsage.rows` xếp theo `lastRequestAt DESC, requestCount DESC, totalTokens DESC, apiKeyId ASC` trước khi cắt 25; key 1 request mới nhất vào top 25 thay key cũ nhiều request; key không còn request hợp lệ (đang xóa account) bị loại khỏi rows và `usedKeyCount` — chứng minh bằng test integration mới — đạt: test ranks_by_latest_qualifying_request + drops_key_without_qualifying_raw_request (SQLite + PostgreSQL), 11/12
- [x] AC-2: request warmup/soft-deleted không làm tăng `lastRequestAt`; thứ tự và giá trị giống nhau trước và sau khi fold; JSON là UTC `Z` — chứng minh bằng test integration — đạt: cùng test (warmup/soft-delete không đẩy lên, parity trước/sau fold, "…Z"), 11/12
- [x] AC-3: ba tệp test integration (overview, permission gates, rollup parity) pass trên SQLite, parity pass trên PostgreSQL; query plan SQLite chứng minh lookup đi index và chỉ xuất hiện một lần, PostgreSQL `EXPLAIN` ghi trong Progress Log — chứng minh bằng các lệnh ở mục Kiểm thử — đạt: 3 tệp SQLite 59 passed; PostgreSQL 13 passed; plan SQLite 1 lookup, EXPLAIN PG 1 SubPlan loops=40, 11/12
- [x] AC-4: Overview hiển thị mỗi key một dòng theo đúng thứ tự server, có thời gian tương đối (skew → "just now", thiếu field → không có tuổi), thu gọn/mở rộng 12/25 như cũ; refresh làm key mới dùng nhảy lên đầu không trùng dòng — chứng minh bằng vitest và kiểm trên app thật — đạt: vitest components 223/223 (test recency/refresh/legacy/tabindex), 11/12
- [x] AC-5: ở 320px và 375px không tràn ngang, ô số không bị cắt, danh sách cuộn được; dark/light rõ; có ảnh trước/sau ở mobile — chứng minh bằng ảnh render và đo `scrollWidth` — đạt: ảnh 320/375/768/1440 × light/dark, overflow 0, không ô số bị cắt kể cả $42,000.00 và 123.46K → 78.9K; trước/sau 320: 3793→2959px, 11/12
- [x] AC-6: hai lệnh OpenSpec 1.11.0 (change strict, specs strict) pass; lint/typecheck frontend và ruff backend pass — đạt: OpenSpec change strict + specs strict 67/67; eslint 0; typecheck 0; ruff check/format sạch, 11/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(dashboard): rank API keys in use by latest request and compact overview on mobile`

## Progress Log
- 2026-12-11: Decision: auto — chế độ đủ (skill quy-trinh-task-auto), worktree `.agents/worktrees/apikey-dung-gan-nhat` nhánh `claude/apikey-dung-gan-nhat` từ f034c4550.
- 2026-12-11: Decision: auto — Cổng A: `/review-think` CONSENSUS; đổi từ `api_keys.last_used_at` sang `lastRequestAt` theo request hợp lệ trong cửa sổ (bằng chứng warmup touch + NULL chưa flush).
- 2026-12-11: Worker implement: tự implement (mặc định auto).
- 2026-12-11: review-plan vòng 1 REVISE, chấp nhận ISSUE-1..7 (lọc key không có request hợp lệ, test plan riêng + EXPLAIN PostgreSQL, client chấp nhận thiếu field, liệt kê node test, test refresh, ảnh 320px + trước/sau, lệnh OpenSpec có đích).
- 2026-12-11: review-plan vòng 2 REVISE, chấp nhận ISSUE-8 (CTE MATERIALIZED để lookup chạy một lần/key; assert một subplan).
- 2026-12-11: review-plan vòng 3 APPROVE. Decision: auto — Cổng B tự chốt (reviewer APPROVE, không chạm điểm quan trọng).
- 2026-12-11: Tài nguyên test tạo: symlink `frontend/node_modules` (inode 236468739) và `.venv` (inode 236468740) trong worktree, trỏ về checkout chính; tệp tạm `frontend/browser-smoke/overview-shots.tmp.{spec,config}.ts`; Vite dev server PID 24138 (bắt đầu Fri Dec 11 22:44:27 2026, cổng 5291); container Postgres context `desktop-linux` ID 71547a2b376f…, label `run=apikey-recency-20261211225323-64310`, cổng 127.0.0.1:55432.
- 2026-12-11: Phase 1 backend — test mới đỏ đúng lý do (busy_02 đứng đầu thay fresh; usedKeyCount 2≠1) rồi xanh; 3 tệp integration SQLite 59 passed; PostgreSQL (container tạm) 13 passed gồm rollup parity; SQLite plan: MATERIALIZE api_key_usage_candidates + 1 CORRELATED SCALAR SUBQUERY trên idx_logs_api_key_time; PostgreSQL EXPLAIN ANALYZE (40 key, 200k log): CTE MATERIALIZED, 1 SubPlan loops=40 Index Scan idx_logs_api_key_time 0.019ms, Execution Time 4.7ms. Checkpoint hợp đồng API: row = {apiKeyId,name,requestCount,errorCount,totalTokens,cachedInputTokens,lastRequestAt(UTC Z)} khớp spec delta.
- 2026-12-11: Phase 1 frontend — test refresh/tuổi đỏ đúng lý do (không có "5m ago") rồi xanh; vitest dashboard 394 passed, 1 failed là lỗi nền `use-request-logs.test.ts > maps URL params into filter state and query key` (cũng hỏng trên checkout gốc f034c4550); eslint 0, typecheck 0. Ảnh: 320/375/768/1440 × light/dark, không tràn ngang; chiều cao trang 320: 3793→2959, 375: 3745→2995; cặp token 46.4K → 10.2K hết bị cắt; dòng key trên phone tách tên+tuổi / số liệu. OpenSpec change strict + specs strict pass; spec chính, context.md, docs/usage-reporting.md đã sync.
- 2026-12-11: Tài liệu chức năng: cập nhật OpenSpec spec/context + docs/usage-reporting.md (repo không có docs/chuc-nang).
- 2026-12-11: Phase 1 review — /ponytail-review đạt sau 1 lượt (Ship; 1 mục Có thì tốt về thứ tự class Tailwind đã sửa). /review-impl APPROVE sau 2 vòng: ISSUE-2 (giá trị số bị cắt ở 320px) và ISSUE-3 (WebKit không cuộn danh sách bằng bàn phím) đã sửa; ISSUE-1 (key bị xóa account một phần vẫn tính số folded) — Decision: auto, ghi rõ giới hạn có sẵn từ trước vào spec/context/docs, không đổi query (làm số chính xác lúc xóa là ngoài phạm vi).
- 2026-12-11: detect_changes GitNexus không chạy được trong worktree (index ở checkout chính); thay bằng diff symbol: chỉ build_api_key_usage_window_stmt, ApiKeyUsageAggregateRow, aggregate_api_key_usage_window, DashboardApiKeyUsageRow, map trong get_overview, component Overview. Không có shortcut: mới.
- 2026-12-11: Accepted (user, 2026-12-11).
