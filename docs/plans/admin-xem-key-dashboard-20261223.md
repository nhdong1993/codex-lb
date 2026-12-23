# Admin mở key-dashboard của bất kỳ API key nào từ trang APIs
## Plan schema
loop-plan/v1
## Target
Admin từ trang `/apis` mở và xem được key-dashboard của bất kỳ API key nào (kể cả key đã tắt hoặc hết hạn) mà không cần giá trị key. Thiết kế phải được kiểm tra bảo mật.

Base: `b931640cb` (nhánh fork production `feature/multi-file-account-import`; `/key-dashboard` không tồn tại trên `main`). Nhánh task: `claude/admin-xem-key-dashboard`.
## Hướng làm đã duyệt
`Decision: auto` sau `/review-think` đồng thuận 2 vòng.
- DB chỉ giữ hash của key, nên không "đăng nhập hộ" bằng key; không tạo token mạo danh.
- Ba route GET chỉ-admin `/api/api-keys/{key_id}/dashboard/{overview,request-logs,group}` dùng lại service và schema allowlist của key-dashboard. Route Bearer cũ giữ nguyên, không nhận bộ chọn key hay cookie.
- Trang riêng `/apis/:keyId/dashboard` trong `AuthGate`, có tab Overview và Group keys, không có Install (cần key thật).
- Reviewer tái hiện được lỗi 429 sai khi một lần đọc usage ghi reset hạn mức đúng lúc sang kỳ, nên đường đọc của admin chỉ tính, không ghi.

Thang nhỏ nhất: (1) cần tồn tại, chưa có cách xem; (2) dùng lại `KeyDashboardService`, `require_dashboard_admin_access`, `KeyProfileCard`, `KeyGroupPanel`, `RecentRequestsTable`; (3)(4) react-query đã cài; (6) phần còn lại là code nối.
## Phạm vi
Backend 3 route đọc, trang admin, nút mở trong chi tiết key, OpenSpec, docs, test.
## Ngoài phạm vi
Deploy; port sang `main`; sửa race 429 sẵn có trong admission; vai trò khác ngoài admin/guest.
## Cố ý không làm
- Tab Install cho admin: cần key thật, DB chỉ có hash.
- Audit log cho lượt xem: `/api/request-logs` đã cho admin xem dữ liệu chi tiết hơn mà không ghi audit.
- Header `no-store` trên response lỗi: chỉ áp cho response thành công.
- Sửa Vite dev proxy `/api` khớp nhầm `/apis/...` khi tải trực tiếp ở dev server: lỗi sẵn có của `/apis`, production không bị.
## Tệp và symbol
- `app/modules/api_keys/service.py`: thêm `ApiKeysService.find_key(key_id) -> ApiKeyData | None` (không lọc active/expired; không nới `get_key_by_id` vì WebSocket dùng nó để xác thực lại). `get_key_usage_summary_for_self(key_id, *, persist_resets=True)`: khi `False` thì chỉ hạn mức có `reset_at < now` (cùng điều kiện với `_lazy_reset_expired_limits`; bằng hoặc sau `now` giữ nguyên) hiển thị 0 và `reset_at` tính bằng `advance_limit_reset`, không `UPDATE`/`COMMIT`.
- `app/modules/proxy/api.py`: tách thân `v1_usage` thành `build_key_usage_response(api_key, *, persist_resets=True) -> V1UsageResponse | None`; `v1_usage` gọi lại, hành vi không đổi.
- `app/modules/key_dashboard/schemas.py`: `KeyDashboardOverviewResponse {profile, usage}`.
- `app/modules/key_dashboard/api.py`: `admin_router` với dependency cấp router `require_dashboard_admin_access` + `set_dashboard_error_format`; rồi tới một dependency cấp router kiểm key còn tồn tại bằng một truy vấn chỉ lấy ID (`KeyDashboardService.key_exists`), trả 404 `DashboardNotFoundError` và đặt `Cache-Control: private, no-store`; 3 route. Chỉ `overview` tải đủ key qua `find_key`; `find_key` hoặc `build_key_usage_response` trả `None` cũng ra 404.
- `app/main.py`: đăng ký `admin_router`.
- `frontend/src/features/key-dashboard/components/key-dashboard-overview.tsx` (mới): tách phần Overview từ `key-dashboard-page.tsx` để dùng chung, giữ `allowSensitiveDetails={false}` và cột an toàn.
- `key-group-panel.tsx`: nhận `loadGroup(signal)` thay cho `apiKey`, thêm `adminView` để đổi chữ "You"/"your key"/"Ask your administrator"; bảng thành viên có khung cuộn `max-h-[min(50dvh,28rem)]` và sticky header theo quy tắc UI của người dùng.
- `key-profile-card.tsx`: nhãn `Expired` khi quá hạn, màu xanh chỉ khi đang dùng được.
- `frontend/src/features/key-dashboard/components/admin-key-dashboard-page.tsx` (mới), `api.ts`, `schemas.ts`, `App.tsx` (route).
- `frontend/src/features/apis/components/api-detail.tsx`: nút "Open key dashboard", chỉ hiện với admin; dùng chung cho Detail và List.
- `frontend/src/i18n/locales/{en,ko,zh-CN}.json`: khóa `apis.keyDashboard.*`. MSW handlers + handler-coverage nếu bộ test đòi.
- `openspec/changes/admin-view-key-dashboard/`, `openspec/specs/api-key-dashboard/context.md`, `docs/api-keys.md`.
## Thay đổi dữ liệu
N/A. Không migration, không setting mới; route mới không ghi DB.
## Phân công song song
Làm tuần tự trong phiên này.
## Kiểm thử và kiểm chứng
- `~/.agents/bin/test-slot uv run pytest tests/integration/test_admin_key_dashboard.py tests/integration/test_key_dashboard_api.py tests/integration/test_key_dashboard_groups.py tests/integration/test_v1_usage.py -q` (SQLite test riêng, dữ liệu giả).
- `cd frontend && ~/.agents/bin/test-slot npx vitest run src/__integration__/admin-key-dashboard-flow.test.tsx src/__integration__/key-dashboard-flow.test.tsx src/features/apis src/features/key-dashboard src/i18n src/test/mocks`
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run ty check`; `cd frontend && bun run lint && bun run typecheck`, rồi `cd frontend && ~/.agents/bin/test-slot bun run build`.
- Ảnh render thật trang mới và nút mở: 1440/768/390, light/dark, không tràn ngang.
- `npx --yes @fission-ai/openspec@1.11.0 validate admin-view-key-dashboard --strict`; sau khi kiểm chứng thì sync + archive và chạy `… validate --specs`.
- Kịch bản hoàn tất trên app thật (backend local riêng, SQLite tạm, dữ liệu giả, bản build frontend): đăng nhập admin → `/apis` → chọn key → bấm nút → thấy Overview và Group keys của đúng key; đổi sang guest → mở lại URL đó không thấy dữ liệu, API trả 403.
## Rollback
Revert commit; không có dữ liệu cần khôi phục.
## Tài liệu chức năng
Repo dùng OpenSpec làm nguồn chuẩn: cập nhật spec/context `api-key-dashboard` và `docs/api-keys.md`.
## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`.

Security: ai — chỉ principal ADMIN; dữ liệu — đúng key trong đường dẫn, chỉ trường allowlist; trạng thái — key còn tồn tại (active, tắt, hết hạn); thực thi — `require_dashboard_admin_access` ở cấp router, trước khi tải key. Trọng tâm: guest/ẩn danh/chỉ Bearer bị chặn ở cả 3 route; key đã xóa không lộ log lịch sử; xem không ghi hạn mức; dữ liệu admin không còn hiển thị sau khi mất quyền; không đụng key đã ghi nhớ của `/key-dashboard`.
Bất biến: (1) chỉ principal ADMIN đọc được, kiểm quyền trước khi tra key; (2) route Bearer chỉ phục vụ đúng key trong header; (3) admin xem không ghi DB; (4) sau 401/403/404 dữ liệu admin không hiện lại; (5) hai kho thông tin đăng nhập (phiên dashboard, key đã ghi nhớ) tách rời.
## Plan Review
APPROVE (review-plan review-plan-20261223-001, 2026-12-23)
## Phase 1: Xem key-dashboard bằng quyền admin
### Goal
Admin mở được dashboard của mọi key từ `/apis`, mọi principal khác bị chặn ở server.
### Các bước
1. Viết OpenSpec change (proposal, tasks, delta spec `api-key-dashboard`).
2. Test backend đỏ → `find_key`, `persist_resets`, `build_key_usage_response`, `admin_router` → xanh.
3. Test frontend đỏ → tách Overview, sửa `KeyGroupPanel`/`KeyProfileCard`, trang admin, route, nút mở, i18n → xanh.
   - Trang và nút mở chỉ hiện khi `initialized && authenticated && role === "admin"` (store mặc định `role: "admin"` kể cả khi lấy phiên lỗi).
   - Dữ liệu nằm trong state của component, không vào cache react-query, nên mất ngay khi gỡ component. Trang log chỉ đổi khi dữ liệu trang mới đã về; lỗi hay tải chậm giữ nguyên trang đang xem.
   - Mọi request của trang (overview, log, group) đi qua một hàm bọc: gặp 401/403/404 thì chốt trạng thái `denied`, gỡ toàn bộ nội dung, không tự mở lại. Request không dùng handler 401 chung (handler đó gỡ rồi gắn lại trang, gây vòng lặp gọi API khi phiên vẫn hợp lệ); trang tự gọi `refreshSession` một lần khi gặp 401 để hiện màn đăng nhập nếu phiên đã hết. Lỗi khác giữ dữ liệu cũ kèm cảnh báo.
   - Tự làm mới 30 giây và khi tab hiện lại, chỉ tab đang mở; log chỉ tự làm mới ở trang đầu.
4. Cập nhật docs/context; chụp ảnh; validate OpenSpec.
### Acceptance criteria
- [x] AC-1: Admin nhận 200 kèm `private, no-store` từ cả 3 route cho key active, tắt, hết hạn. Key active: nội dung bằng response của route Bearer tương ứng. Key tắt/hết hạn: đúng giá trị đã seed, còn route Bearer vẫn 401 — chứng minh bằng `test_admin_key_dashboard.py` — đạt: 3 trạng thái key, so khớp với route Bearer, 10/10 test backend, 23/12
- [x] AC-2: Ở cả 3 route, với key có thật lẫn không có thật: có mật khẩu admin và tắt guest thì ẩn danh và người chỉ có Bearer hợp lệ nhận 401; guest (kể cả guest không mật khẩu) nhận 403 `admin_access_required` — chứng minh bằng `test_admin_key_dashboard.py` — đạt: 401/403 ở 3 route, key có thật và không có thật; lặp lại trên app thật, 23/12
- [x] AC-3: Key không tồn tại hoặc đã xóa (còn log lịch sử) nhận 404 ở cả 3 route, không trả log — chứng minh bằng `test_admin_key_dashboard.py` — đạt: 404 ở 3 route, 23/12
- [x] AC-4: Mỗi route chỉ có đúng tập trường allowlist của nó (usage giữ `limits[].source` và `account_pool_usage` tổng hợp); không có key thô, hash, ID key, danh tính account/model source, client IP, user-agent, chi tiết lỗi tự do; không có log của key khác — chứng minh bằng `test_admin_key_dashboard.py` — đạt: so tập trường từng route và chuỗi cấm, 23/12
- [x] AC-5: Với hạn mức quá kỳ, admin thấy usage 0 và `reset_at` mới nhưng DB (`current_value`, `reset_at`, `last_used_at`) không đổi; sau đó chủ key đã được cache xác thực gọi `/v1/usage` thì DB được reset như cũ; hạn mức chưa quá kỳ giữ nguyên — chứng minh bằng `test_admin_key_dashboard.py` — đạt: DB không đổi khi admin xem, chủ key vẫn reset; bỏ cờ thì test đỏ, 23/12
- [x] AC-6: Route Bearer cũ và `/v1/usage` không đổi hành vi — chứng minh bằng các test sẵn có của key-dashboard và v1_usage vẫn đạt — đạt: 574 test backend liên quan đạt, 42 skip, 23/12
- [x] AC-7: Từ chi tiết key trên `/apis`, admin bấm nút và thấy Overview + Group keys, không có Install; guest không thấy nút và mở URL trực tiếp không thấy dữ liệu — chứng minh bằng `admin-key-dashboard-flow.test.tsx` — đạt: Detail, List, guest đều đạt, 23/12
- [x] AC-8: Mất quyền (403) hoặc key bị xóa (404) khi đang xem, ở Overview hoặc Group, thì dữ liệu biến mất và lỗi 500 sau đó không làm hiện lại (chạy với `retry: 1` như production); lỗi 500 thường giữ dữ liệu; phiên lỗi khởi tạo không thấy nút hay dữ liệu; key đã ghi nhớ của `/key-dashboard` trong localStorage giữ nguyên — chứng minh bằng `admin-key-dashboard-flow.test.tsx` — đạt: 401/403/404 rồi 500 trên Overview và Group, key ghi nhớ giữ nguyên, 23/12
- [x] AC-9: Giao diện không tràn ngang ở 1440/768/390, light và dark — chứng minh bằng ảnh render và phép đo `scrollWidth` — đạt: tràn ngang 0 px ở 6 khung hình, 3 màn hình mỗi khung, 23/12
- [x] AC-11: Tab đang mở tự làm mới sau 30 giây khi trang hiện và một lần khi trang hiện lại, không khi ẩn; log ở trang sau giữ nguyên — chứng minh bằng `admin-key-dashboard-flow.test.tsx` — đạt: test làm mới 30 giây, ẩn/hiện, trang log sau, 23/12
- [x] AC-12: Kịch bản hoàn tất trên app thật đạt — chứng minh bằng ảnh và mã trạng thái — đạt: luồng thật trên uvicorn local với bản build cuối, 23/12
- [x] AC-10: OpenSpec strict, lint, typecheck, build đạt — chứng minh bằng đầu ra các lệnh — đạt: strict, 67 spec, ruff, eslint, tsc, build đạt; ty không có lỗi mới ở tệp đã sửa, 23/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(key-dashboard): let administrators open any key's dashboard`
## Progress Log
2026-12-23: Decision: auto — Cổng A theo đồng thuận `/review-think` (3 route, không Install, đọc không ghi hạn mức).
2026-12-23: `/review-plan` APPROVE sau 3 vòng (11 issue; 2 issue bác được reviewer chấp nhận, 3 issue bác một phần).
2026-12-23: Decision: auto — Cổng B, reviewer APPROVE, không chạm điểm quan trọng.
2026-12-23: Worker implement: tự implement (mặc định auto).
2026-12-23: Phase 1 — tài nguyên test: backend local PID 880 (bắt đầu Wed Dec 23 15:35:14 2026    , cổng 24655), thư mục /private/tmp/claude-501/s/193212840902/scratchpad/app-run-kd1 inode 290498546.
2026-12-23: Phase 1 — backend local khởi động lại PID 4757 (bắt đầu ).
2026-12-23: Phase 1 — backend local hiện tại PID 6862 (bắt đầu Wed Dec 23 15:37:16 2026    ).
2026-12-23: Phase 1 — backend local hiện tại PID 9373 (bắt đầu Wed Dec 23 15:38:13 2026    ); DB thử tạo lại trong cùng thư mục.
2026-12-23: Phase 1 — `/ponytail-review` đạt ở lượt 1.
2026-12-23: Phase 1 — `/review-impl` vòng 1 REVISE (8 issue). Decision: auto — bỏ react-query ở trang admin, giữ dữ liệu trong state; trang tự xử lý 401 (cùng mục tiêu và phạm vi).
2026-12-23: Phase 1 — backend local hiện tại PID 95984 (bắt đầu Wed Dec 23 16:08:27 2026    ).
2026-12-23: Phase 1 — backend local hiện tại PID 38467 (bắt đầu Wed Dec 23 16:23:36 2026    ).
2026-12-23: Phase 1 — `/review-impl` APPROVE sau 4 vòng (11 issue: 9 đã sửa, ISSUE-1 sửa một phần và làm rõ spec, ISSUE-7 bác được chấp nhận). Kiểm chứng cuối đạt; OpenSpec đã sync và archive.
2026-12-23: Phase 1 — bộ frontend đầy đủ 1667/1669; 2 test hỏng sẵn trên base: dashboard-overview-error (Retry) luôn hỏng, use-accounts (older list read) chập chờn ~50%.
2026-12-23: Phase 1 — `detect_changes` không chạy: index GitNexus thuộc `main`, không có worktree này; thay bằng grep nơi gọi.
2026-12-23: Accepted (user, 2026-12-23).
2026-12-23: Decision: user — commit, merge vào feature/multi-file-account-import, push, dọn worktree và tài nguyên thử.
