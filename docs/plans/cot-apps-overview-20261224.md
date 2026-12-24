# Cột Apps cho bảng API keys in use
## Plan schema
loop-plan/v1
## Target
Overview, bảng "API keys in use": bổ sung cột Apps, hiển thị các tag app mà mỗi key đã dùng trong khung thời gian đang chọn (30m/1h/4h/8h/Today). Tag giống cột App của request log.
## Hướng làm đã duyệt
Decision: auto, `/review-think` đồng thuận sau 1 vòng (`.cross-review/sessions/review-think-20261224-001`).
- Nền: nhánh production fork `feature/multi-file-account-import` (556a5da00), vì `classify_client_app` và `clientAppTag` chỉ có ở đó. `main` chưa có cột App.
- Đọc `request_logs.useragent` của các key đã liệt kê, trong đúng khung thời gian, gộp SQL theo (key, useragent), rồi phân loại bằng `classify_client_app`. Không dùng `useragent_group` hay rollup: 97% dòng production có group rỗng, còn `useragent` có đủ 31.373/31.373 dòng trong 24 giờ.
- Chi phí đo trên production: 25 key, 24 giờ, 30.484 dòng, 49 ms (EXPLAIN ANALYZE, cache nóng). Truy vấn cũng chạy cho dashboard chính (chu kỳ mặc định 15 s) và status bar (khung 1h), không chỉ trang Overview.
- Thang nhỏ nhất: dùng lại classifier, tag, `Badge` và grid đang có; code mới chỉ gồm một truy vấn, một phép gộp và một ô.
- Từ `lg` cột Apps đứng riêng giữa Key và Last used. Dưới `lg` tag nằm ở dòng riêng cuối hàng, vì thử nghiệm của reviewer cho thấy cột riêng ở 768 px làm cắt chữ.
- Bất biến truy vấn: `get_overview` truyền đúng `api_key_since` và `now` đã chụp cho truy vấn số đếm, không gọi lại `utcnow()`. Điều kiện giống hệt `_api_key_usage_raw_select`: `requested_at >= since`, `requested_at < until`, `deleted_at IS NULL`, `request_kind NOT IN WARMUP_REQUEST_KINDS`; thêm `useragent IS NOT NULL` và giới hạn theo key đã liệt kê (tối đa 25).
- Bất biến bố cục: dưới `lg` giữ nguyên grid cũ, ô Apps là dòng cuối `col-span-full` và ẩn khi rỗng. Từ `lg` hai track Key và Apps là `minmax(0,1fr)` và `minmax(0,1.5fr)`, các track số liệu giữ nguyên. Ô Apps có `min-w-0 flex-wrap`; chữ trong tag không `truncate`.
## Phạm vi
Backend overview, bảng trên Overview, i18n nhãn cột (en/ko/zh-CN), OpenSpec change `show-apps-per-api-key-on-overview`, `docs/usage-reporting.md`.
## Ngoài phạm vi
- Port sang `main`; deploy.
- Danh sách "key đang giữ slot ngoài bảng" (không có request trong khung nên không có app).
## Cố ý không làm
- Không có "+N", số đếm hay bộ lọc theo app: mã app là tập đóng, tag tự xuống dòng.
- Không cache, index, setting hay thêm chiều vào rollup: truy vấn đang ở mức 49 ms.
- Hai lần đọc không cùng snapshot: request đến giữa hai truy vấn có thể hiện app sớm hơn số đếm một nhịp làm mới. Chấp nhận với tag hiển thị.
## Tệp và symbol
- `app/modules/dashboard/repository.py`: thêm `DashboardRepository.api_key_useragent_counts(api_key_ids, since, until) -> list[tuple[str, str, int]]`.
- `app/modules/dashboard/service.py`: `get_overview` gọi sau `api_key_limits_for`, chỉ khi `key_usage_rows` không rỗng; hàm mức module `_client_apps_by_key(rows)` cộng theo mã, bỏ `None`, sắp `(-count, code)`.
- `app/modules/dashboard/schemas.py`: `DashboardApiKeyUsageRow.client_apps: list[str] = Field(default_factory=list)`.
- `frontend/src/features/dashboard/schemas.ts`: `clientApps: z.array(z.string()).optional()`.
- `frontend/src/features/dashboard/components/dashboard-overview-page.tsx`: `API_KEY_ROW_GRID`, `ApiKeyUsageRowItem`, header trong `ApiKeysChipCard`.
- `frontend/src/i18n/locales/{en,ko,zh-CN}.json`: `dashboard.overview.apiKeys.columns.apps`. `vi.json` chỉ phục vụ key-dashboard, không có nhóm khóa này.
- Test: `tests/integration/test_dashboard_overview.py`, `tests/integration/test_request_usage_rollup_parity.py`, `tests/unit/test_dashboard_client_apps.py`, `frontend/src/features/dashboard/components/dashboard-overview-page.test.tsx`.
## Thay đổi dữ liệu
N/A
## Phân công song song
Làm tuần tự trong phiên này.
## Kiểm thử và kiểm chứng
- PY: `~/.agents/bin/test-slot .venv/bin/python -m pytest tests/integration/test_dashboard_overview.py tests/integration/test_request_usage_rollup_parity.py tests/unit/test_request_log_client_app.py -q`
- WEB (trong `frontend/`): `~/.agents/bin/test-slot npx vitest run src/features/dashboard`
- LINT: `.venv/bin/ruff check` và `ruff format --check` trên tệp Python đã đổi, `.venv/bin/ty check app` (3 lỗi nền đã biết ở tệp không đụng, chỉ lỗi mới mới chặn); trong `frontend/`: `npx eslint` trên tệp đã đổi và `bun run typecheck`.
- SPEC: `npx --yes @fission-ai/openspec@1.11.0 validate show-apps-per-api-key-on-overview --strict --no-interactive`
- UI: `node .cross-review/spikes/cot-apps-overview/shots.mjs` mở `/dashboard/overview` trên Vite dev server với API giả lập (một key có đủ 17 mã app, key 1–3 app, key không app), ở 320, 375, 768, 1024, 1440 px, sáng và tối. Script thoát mã khác 0 khi trang hoặc bảng có `scrollWidth > clientWidth`, khi khung của một tag vượt ra ngoài ô Apps hay chồng lên ô khác, khi chữ trong tag bị cắt, hoặc khi từ `lg` tên key `zalo_TranNguyenKhuyen` (tên thật trong ảnh của người dùng) bị cắt ở dòng có 1–3 app; đồng thời lưu ảnh để xem bằng mắt.
## Rollback
Revert commit; không có dữ liệu hay cấu hình cần hoàn tác. Trường mới chỉ thêm vào, dashboard cũ bỏ qua nó.
## Tài liệu chức năng
`docs/usage-reporting.md`: thêm cột Apps. Luồng nghiệp vụ không đổi nên không tạo `docs/chuc-nang/`.
## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: khung thời gian khớp với số đếm, không lộ chuỗi user agent, bố cục responsive.
## Plan Review
APPROVE (review-plan review-plan-20261224-001, 2026-12-24)
## Phase 1: Cột Apps
### Goal
Mỗi dòng key trong bảng cho biết các app đã dùng key đó trong khung đang chọn.
### Các bước
1. Viết test backend, thấy đỏ: nhiều phiên bản cùng app gộp làm một; thứ tự theo số request rồi theo mã; loại warmup, xóa mềm, thiếu UA; request đúng tại `since` được tính, trước `since` 1 giây và đúng tại `until` thì không; request qua model source; không có key thì không chạy truy vấn; phản hồi không chứa chuỗi user agent.
2. Thêm truy vấn, phép gộp và trường schema. Cập nhật các assertion so khớp toàn dòng; thêm UA vào dữ liệu test parity để so trước và sau khi fold.
3. Viết test frontend, thấy đỏ: tiêu đề Apps, tag đúng thứ tự, "—" khi rỗng, payload thiếu `clientApps` vẫn hiện bảng.
4. Thêm cột, i18n, tài liệu.
5. Tạo `.cross-review/spikes/cot-apps-overview/shots.mjs` (Playwright của `frontend/`, tự bật Vite trên 127.0.0.1 ở cổng trống, trả lời `/api/**` từ dữ liệu cố định trong script, tự tắt Vite và trình duyệt trong `finally`). Xác nhận script báo lỗi khi tạm đặt `truncate`/độ rộng cứng cho tag, rồi chạy trên bản thật và xem ảnh. Script là công cụ kiểm tạm, không commit.
6. Chạy LINT và SPEC.
### Acceptance criteria
- [x] AC-1: API trả `clientApps` đúng tập app, đúng thứ tự, chỉ trong khung đã chọn, không chứa chuỗi user agent — chứng minh bằng PY — đạt: 97/97 pytest, 24/12
- [x] AC-2: kết quả giống nhau trước và sau khi fold rollup; không có key thì không chạy truy vấn app — chứng minh bằng PY — đạt: 97/97 pytest, 24/12
- [x] AC-3: bảng có cột Apps với tag giống request log, "—" khi không có, và vẫn chạy với backend cũ — chứng minh bằng WEB — đạt: 394/394 vitest, 24/12
- [x] AC-4: không tràn ngang, không cắt tag ở 320/375/768/1024/1440 px, sáng và tối — chứng minh bằng UI — đạt: 10/10 bố cục, đã xem ảnh, 24/12
- [x] AC-5: LINT và SPEC đạt — đạt: ruff, eslint, tsc, openspec sạch; ty còn 3 lỗi nền, 24/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(dashboard): show the apps behind each API key on Overview`
## Progress Log
- 2026-12-24: `/review-plan` vòng 2 REVISE, 2 góp ý, đều nhận: thêm bước tạo script UI, thay mốc 80 px bằng tên key thật.
- 2026-12-24: `/review-plan` vòng 1 REVISE, 4 góp ý: nhận 3 (mốc thời gian, bố cục, ty check), nhận một phần 1 (lệnh UI, bất biến).
- 2026-12-24: Decision: auto — làm trên nhánh fork production, vì bộ phân loại và tag app chỉ có ở đó.
- 2026-12-24: Decision: auto — chốt Cổng A sau `/review-think` CONSENSUS vòng 1; nhận góp ý đặt cột riêng từ `lg`.
- 2026-12-24: `/review-plan` APPROVE vòng 3. Decision: auto — chốt Cổng B. Worker implement: tự implement (mặc định auto).
- 2026-12-24: Phase 1 — xong. PY 97/97, WEB 394/394, UI 10/10 bố cục, SPEC và LINT sạch. `/ponytail-review` Ship lượt 1. `/review-impl` APPROVE vòng 2: 2 góp ý về test đã sửa (mốc đầu khung, unit test phép gộp); phá thử 6 điều kiện, test đều đỏ.
- 2026-12-24: Decision: auto — script UI dùng Chrome cài sẵn vì thiếu Chromium của Playwright, không tải thêm.
- 2026-12-24: Lệch: không chạy `detect_changes`, vì index GitNexus chỉ có `main`. `impact` trên `main` báo get_overview CRITICAL do khớp tên; nơi gọi thật chỉ có `api.py:37`.
- 2026-12-24: tài nguyên test: Vite do script UI tự bật (PID 32003, 32227, 33059 và các lần sau) tự tắt khi script kết thúc.
- 2026-12-24: Accepted (user, 2026-12-24)
- 2026-12-24: Decision: user — commit, merge vào nhánh production, push, dọn worktree; chưa deploy.
