# Biểu đồ tần suất request và quota (24h, 7D) ở key-dashboard
## Plan schema
loop-plan/v1
## Target
Key-dashboard đang có vùng trống bên phải Usage limits. Bổ sung ở đó thống kê tần suất request và quota theo biểu đồ, giống biểu đồ ở tab Group keys, với cửa sổ 24h và 7D.

Base: `61b2080f7` (nhánh fork production `feature/multi-file-account-import`; `/key-dashboard` không có trên `main`). Nhánh task: `claude/bieu-do-key-dashboard`.
## Hướng làm đã duyệt
`Decision: auto` sau `/review-think` đồng thuận 1 vòng.
- Dữ liệu: một chuỗi 168 giờ UTC cho đúng một key, gồm số request, token, USD. Dùng lại `ApiKeysRepository.trends_by_key` (rollup theo giờ + log thô, loại warmup), chỉ thêm số request.
- Hai route GET chỉ đọc mới, không thêm trường vào response cũ vì schema Zod ở trình duyệt là strict, thêm trường làm hỏng tab đang mở.
- "Quota" hiểu là mức tiêu thụ quota theo thời gian: token và USD, đúng đơn vị của hạn mức. Hệ thống không lưu lịch sử % hạn mức nên không vẽ được %.
- 24h là 24 điểm cuối của chuỗi 7D, đều theo giờ; chuyển cửa sổ hay chỉ số không gọi lại mạng.

Thang nhỏ nhất: (1) cần, chưa có; (2) dùng lại `trends_by_key`, `admin_router`, mẫu biểu đồ/tooltip/bảng của `KeyGroupDailyChart`; (3)(4) recharts, date-fns đã cài; (6) còn lại là code nối và một component.
**Đổi theo người dùng 24/12/2026** ("cần panel nhỏ thống kê để cân đối với usage limit thôi", "ưu tiên tốc độ k ảnh hưởng tới hiệu năng hệ thống", "chỉ của apikey này thôi"): biểu đồ thành panel nhỏ bằng SVG, cao xấp xỉ thẻ hạn mức; bỏ bảng số liệu, phân trang, trục và recharts; tải riêng ngoài batch Overview, làm mới 5 phút; không thêm index. Các mục dưới đã sửa theo quyết định này.
## Phạm vi
Backend 2 route đọc; biểu đồ trong Overview của cả `/key-dashboard` và trang admin `/apis/:keyId/dashboard`; OpenSpec; docs; test.
## Ngoài phạm vi
Deploy; port sang `main`; cảnh báo hạn mức; đổi tab Group keys.
## Cố ý không làm
- Lịch sử % hạn mức: không có dữ liệu lưu.
- Chỉ số token vào/ra/cache riêng, lọc theo model: không ai yêu cầu.
- Bảng số liệu theo giờ: người dùng chỉ cần panel nhỏ; rê vào đường để đọc từng giờ.
- Index `(api_key_id, bucket_epoch)` cho rollup: đo với 180 key mất khoảng 4 ms mỗi lần đọc, 5 phút một lần; thêm index làm chậm mỗi lượt gộp.
- Nhớ lựa chọn 24h/7D qua lần mở sau: mặc định Requests + 24h mỗi lần mở; làm mới tự động vẫn giữ lựa chọn.
- Gộp theo ngày cho 7D: dùng luôn điểm theo giờ.
## Tệp và symbol
- `app/modules/api_keys/repository.py`: `ApiKeyTrendBucket.request_count: int = 0` (có mặc định để fixture cũ không đổi); `trends_by_key` cộng `request_count` từ rollup và `count()` từ log thô.
- `app/modules/key_dashboard/schemas.py`: `KeyDashboardUsageHour {start, request_count, total_tokens, total_cost_usd}`, `KeyDashboardUsageTrendResponse {hours}`.
- `app/modules/key_dashboard/repository.py`: `usage_by_hour(key_id, since, until)` gọi `ApiKeysRepository(session).trends_by_key`.
- `app/modules/key_dashboard/service.py`: `get_usage_trend(key_id)`: lưới cố định 168 giờ bắt đầu ở `floor_giờ(now) - 167h`; luôn đủ 168 điểm kể cả khi `now` đúng đầu giờ.
- `app/modules/key_dashboard/api.py`: `GET /api/key-dashboard/usage-trend` (key chỉ lấy từ Bearer, `Cache-Control: private, no-store`, `Vary: Authorization`) và `GET /api/api-keys/{key_id}/dashboard/usage-trend` trên `admin_router`.
- `frontend/src/features/key-dashboard/{schemas,api}.ts`: schema strict (đúng 168 giờ), `getKeyDashboardUsageTrend`, `getAdminKeyDashboardUsageTrend`.
- `key-dashboard-page.tsx`, `admin-key-dashboard-page.tsx`, `key-dashboard-overview.tsx`: truyền `usageTrend` (panel tự tải); nút Refresh tải lại panel; 401 ngắt kết nối, trang admin dùng `guard` để chốt mất quyền.
- `key-profile-card.tsx`: mục Usage limits thành lưới 2 cột từ `lg`: trái là hạn mức xếp dọc (hoặc dòng "chưa có hạn mức"), phải là biểu đồ; dưới `lg` xếp dọc.
- `key-usage-trend.tsx` (mới): tự tải, hủy request khi gỡ, SVG, chọn chỉ số và cửa sổ. `use-visible-refresh.ts`: thêm tham số chu kỳ.
- `frontend/src/i18n/locales/{en,ko,zh-CN,vi}.json`: `keyDashboard.trend.*`.
- `openspec/changes/add-key-usage-trend-chart/`, `openspec/specs/api-key-dashboard/`, `docs/api-keys.md`.
## Thay đổi dữ liệu
N/A. Không migration, không setting; route mới không ghi DB.
## Phân công song song
Làm tuần tự trong phiên này.
## Kiểm thử và kiểm chứng
DB test là SQLite tạm trong `tests/conftest.py`, dữ liệu giả.
- `~/.agents/bin/test-slot uv run pytest tests/integration/test_key_dashboard_usage_trend.py tests/integration/test_admin_key_dashboard.py tests/integration/test_key_dashboard_api.py tests/integration/test_key_dashboard_groups.py tests/integration/test_api_keys_trends_api.py tests/integration/test_request_usage_rollup_parity.py tests/integration/test_warmup_accounting_exclusions.py -q`
- `cd frontend && ~/.agents/bin/test-slot npx vitest run src/__integration__/key-dashboard-flow.test.tsx src/__integration__/admin-key-dashboard-flow.test.tsx src/features/key-dashboard src/i18n src/test/mocks`
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run ty check` (so lỗi với base); `cd frontend && bun run lint && bun run typecheck`; `cd frontend && ~/.agents/bin/test-slot bun run build`.
- App thật local (SQLite tạm, dữ liệu giả, bản build): ảnh 1440/768/390, light/dark, đo tràn ngang.
- `npx --yes @fission-ai/openspec@1.11.0 validate add-key-usage-trend-chart --strict` khi change còn mở. Chỉ sau khi kiểm chứng và cả hai lượt review đạt mới sync + archive, rồi chạy `validate --specs --strict`.
- Kịch bản hoàn tất trên app thật: mở `/key-dashboard`, nhập key có log giả → thấy biểu đồ Requests 24h bên phải Usage limits, tổng khớp dữ liệu seed → chọn 7D, Tokens, Cost → số liệu khớp; vào `/apis/:keyId/dashboard` bằng admin thấy cùng số.

Khả thi: `trends_by_key` đã được test parity rollup/raw và loại warmup cho token/cost; rollup đã lưu `request_count` (`usage_time_rollup.py:515-539`); reviewer chạy spike lưới 168 giờ ở 12:30 và 12:00. Phần mới (đếm request) do AC-1, AC-2 chứng minh.
Tải: một request mỗi 5 phút cho mỗi tab đang hiện, response cố định 168 dòng; truy vấn quét rollup 7 ngày theo index sẵn có (khoảng 4 ms với 180 key trên SQLite) và phần log thô chưa gộp.
## Rollback
Revert commit; không có dữ liệu cần khôi phục.
## Tài liệu chức năng
Repo dùng OpenSpec làm nguồn chuẩn: cập nhật spec `api-key-dashboard` và `docs/api-keys.md`.
## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`.

Security: ai — chủ key qua Bearer còn hiệu lực, hoặc principal ADMIN; dữ liệu — usage theo giờ của đúng một key; trạng thái — route Bearer từ chối key tắt/hết hạn, route admin phục vụ cả hai nhưng 404 với key đã xóa; thực thi — `validate_usage_api_key`, `require_dashboard_admin_access` trước `_require_existing_key`.
Bất biến: (1) chủ key chỉ đọc usage của key trong header, tham số không mở rộng được; (2) chỉ ADMIN dùng bộ chọn key, kiểm quyền trước khi tra key; (3) đọc không ghi DB; (4) response không có ID, hash, tài khoản, model source.
## Plan Review
APPROVE (review-plan review-plan-20261223-001, 2026-12-24)
## Phase 1: Biểu đồ usage của key trong Overview
### Goal
Người xem key-dashboard thấy tần suất request và mức dùng quota của key trong 24 giờ và 7 ngày, ngay cạnh Usage limits.
### Các bước
1. OpenSpec change: proposal, tasks, delta spec.
2. Test backend đỏ → `request_count`, service, 2 route → xanh.
3. Test frontend đỏ → schema, api, batch, biểu đồ, bố cục, i18n → xanh.
4. Docs, ảnh render, validate OpenSpec.
5. `/ponytail-review` → `/review-impl`; đạt rồi mới sync và archive OpenSpec.
### Acceptance criteria
- [x] AC-1: Response có đúng 168 giờ UTC liên tiếp, kết thúc ở giờ hiện tại, kể cả khi `now` đúng đầu giờ; giờ trống bằng 0; số request, token, USD đúng với log đã seed, loại warmup, không tính log ngoài cửa sổ — chứng minh bằng `test_key_dashboard_usage_trend.py` — đạt: test đúng giờ, giữa giờ, warmup, ngoài cửa sổ, 24/12
- [x] AC-2: Gộp rollup không làm đổi số request và token (USD lệch tối đa một phần triệu do làm tròn), không đếm hai lần, kể cả khi log thô đã bị xóa — chứng minh bằng `test_key_dashboard_usage_trend.py` — đạt: test trước/sau gộp và sau khi xóa log, 24/12
- [x] AC-3: Route Bearer trả usage của đúng key trong header dù thêm tham số chọn key khác, kèm `private, no-store` và `Vary: Authorization`; thiếu, sai, tắt, hết hạn thì 401; response chỉ có trường allowlist — chứng minh bằng `test_key_dashboard_usage_trend.py` — đạt: cách ly key, no-store, Vary, 4 ca 401, 24/12
- [x] AC-4: Route admin trả đúng nội dung của route Bearer; ẩn danh và chỉ có Bearer nhận 401, guest nhận 403, key đã xóa hoặc không có nhận 404 — chứng minh bằng `test_admin_key_dashboard.py` — đạt: 401/403/404 và khớp route Bearer, 24/12
- [x] AC-5: Panel mặc định Requests + 24h; đổi chỉ số hoặc cửa sổ thì đường, tổng, cao nhất đổi theo, không có request mới; rê vào đường thấy giờ và số; làm mới 5 phút giữ lựa chọn — chứng minh bằng `key-dashboard-flow.test.tsx` — đạt: 2 test flow, 24/12
- [x] AC-6: Panel có ở trang admin; trend chậm hoặc lỗi không ảnh hưởng phần còn lại; ngắt kết nối hủy request đang chờ; 401 ngắt kết nối ở `/key-dashboard`, 403/404 gỡ dữ liệu ở trang admin — chứng minh bằng hai tệp test flow — đạt: 4 test flow, 24/12
- [x] AC-7: Ở 1440 panel nằm bên phải Usage limits, cao xấp xỉ một thẻ hạn mức, với key không có hạn mức (dòng "chưa có hạn mức" bên trái), một hạn mức và nhiều hạn mức (xếp dọc bên trái); 768 và 390 xếp dọc; không tràn ngang; light và dark rõ chữ — chứng minh bằng ảnh render, phép đo vị trí hai cột và `scrollWidth` — đạt: panel 106 px bằng thẻ hạn mức, tràn 0 px ở 1440/768/390, 24/12
- [x] AC-8: Tab Group keys không đổi hành vi; test liên quan, lint, typecheck, build, OpenSpec strict đạt — chứng minh bằng đầu ra các lệnh — đạt: 165 test backend, 94 test frontend, ruff, eslint, tsc, build, 67 spec strict, 24/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(key-dashboard): chart a key's hourly requests, tokens and cost`
## Progress Log
2026-12-24: Decision: auto — Cổng A theo đồng thuận `/review-think` 1 vòng; quota hiểu là mức dùng token/USD theo giờ, mặc định Requests + 24h.
2026-12-24: `/review-plan` APPROVE sau 3 vòng (5 issue: đã sửa cả 5; phần tên mục của ISSUE-1 bác, reviewer chấp nhận).
2026-12-24: Decision: auto — Cổng B, reviewer APPROVE, không chạm điểm quan trọng.
2026-12-24: Worker implement: tự implement (mặc định auto).
2026-12-24: Phase 1 — tài nguyên test: backend local PID 45001 (bắt đầu Thu Dec 24 01:01:37 2026, cổng 24661), thư mục /private/tmp/claude-501/s/600376701547/scratchpad/app-run-trend inode 293407437.
2026-12-24: Phase 1 — backend local khởi động lại PID 46236 (bắt đầu Thu Dec 24 01:03:06 2026).
2026-12-24: Phase 1 — `/ponytail-review` đạt ở lượt 1. Kiểm chứng: 164 test backend liên quan, 120 test frontend (TZ=UTC), ruff, eslint, tsc, build, OpenSpec strict, ảnh 1440/768/390.
2026-12-24: Decision: user — thu thành panel nhỏ cân với thẻ hạn mức, ưu tiên tốc độ và không ảnh hưởng hiệu năng hệ thống, chỉ usage của key này. Bỏ bảng, recharts, polling 30 giây.
2026-12-24: Decision: auto — không thêm index rollup (ISSUE-9), theo ưu tiên hiệu năng của người dùng và số đo 4 ms.
2026-12-24: Phase 1 — `/ponytail-review` lượt 2 trên bản panel nhỏ: đạt. Test bắt lỗi khi phá logic (3 đột biến, 3 test đỏ).
2026-12-24: Phase 1 — `/review-impl` APPROVE sau 3 vòng (12 issue: 10 đã sửa, ISSUE-4 và ISSUE-7 bác được chấp nhận). OpenSpec đã sync và archive.
2026-12-24: Phase 1 — `detect_changes` không chạy: index GitNexus thuộc `main`; thay bằng grep nơi gọi.
2026-12-24: Decision: user — đường biểu đồ màu xanh (sky-500, cùng màu thanh hạn mức) cho cả ba chỉ số.
2026-12-24: Accepted (user, 24/12/2026)
2026-12-24: Decision: user — commit, merge vào feature/multi-file-account-import, push nhdong1993, dọn.
