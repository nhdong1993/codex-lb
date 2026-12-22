# Cột App và tag Effort cho request log
## Plan schema
loop-plan/v1
## Target
Overview log có cột App: phân loại app đang gọi từ dữ liệu client gửi lên, mỗi app một màu (Codex app, Codex TUI, Codex VS Code, Pi Windows…). Effort thành tag màu riêng như hole-d. Trang key-dashboard có cùng hai cột.
## Hướng làm đã duyệt
Decision: auto — phân loại lúc đọc từ `request_logs.useragent` đã lưu, trả về một mã `clientApp` trong tập đóng; bảng dùng chung `RecentRequestsTable` thêm hai cột `app`, `effort`. `/review-think` đồng thuận sau 1 vòng.
- Bằng chứng: `useragent_group` rỗng ở hầu hết dòng production (nhánh source không ghi), còn `useragent` có gần đủ; dòng cũ hiện được ngay, không cần migration.
- Mã: `codex_app`, `codex_mobile`, `codex_tui`, `codex_cli` (`codex_cli_rs`, `codex-cli`), `codex_exec`, `codex_vscode`, `codex_antigravity`, `orca`, `pi_windows`, `pi_macos`, `pi_linux`, `pi`, `claude_code`, `opencode`, `browser`, `api_client` (SDK/thư viện HTTP), `other` (UA lạ), null (không có UA).
- Tên lấy từ sản phẩm ở đầu UA, khớp nguyên token (`Codex Desktop` là tên hai từ duy nhất), không phân biệt hoa thường; UA có thể không kèm phiên bản. Chỉ với `Codex Desktop` và `codex_vscode` thì đuôi `(tên; phiên bản)` nằm ở cuối UA, đủ cả tên và phiên bản, bên trong không có ngoặc nào khác, và phía trước đã có một ngoặc đóng, thì được xét (đây là nhãn hiển thị, không kiểm cú pháp phần UA phía trước): điện thoại điều khiển từ xa → `codex_mobile`, `codex_exec` → `codex_exec`, `Antigravity IDE` → `codex_antigravity`. Đuôi lạ: `Codex Desktop` → `other`; `codex_vscode` → `codex_vscode`.
- Hệ điều hành chỉ tách cho Pi (đúng chữ "pi window" người dùng nêu); app khác không hiện, vì UA của phiên điều khiển từ xa mang hệ điều hành của máy desktop.
- Khách (guest) của dashboard thấy `clientApp`: spec `proxy-runtime-observability` đã cho khách xem `useragentGroup`, thông tin tương đương. UA gốc vẫn che.
- Màu effort lấy của hole-d; ở nền sáng bốn màu low, medium, xhigh, ultra được làm đậm hơn một chút vì bản gốc dưới chuẩn 4,5:1 (4,2:1 trên nền trắng, medium 4,3:1 khi rê chuột): `#136c35`, `#005bb5`, `#a24a08`, `#915806`. `disabled` và `persistent` hiện là tag `persistent` nổi bật có hiệu ứng (Codex gửi chế độ persistent dưới tên `disabled`), tooltip ghi giá trị gốc. Giá trị khác (`minimal`, `none`, tên do nguồn tự đặt) là tag xám; không có effort thì hiện `--`.
- Thang nhỏ nhất: cần cột mới (bậc 1); dùng lại `RecentRequestsTable`, `Badge`, `request-log-columns` (bậc 2; `telemetry/clients.py` quá thô, gộp TUI với exec và không xét đuôi); không dependency; còn lại là một hàm thuần và hai map màu.
- Tính khả thi và bất biến: endpoint đã đọc nguyên dòng `RequestLog`, phân loại một lượt lúc trả về, không thêm truy vấn. Giới hạn trang giữ nguyên (1000 dòng ở dashboard, 100 ở key-dashboard). Hàm chạy tuyến tính theo độ dài UA (đã đo: regex tìm đuôi mất 18 s với UA dài bất thường, tách chuỗi mất 1 ms). Mã trả về không bao giờ chứa chữ lấy từ UA.
## Phạm vi
Backend: hàm phân loại, hai schema trả về. Frontend: cột, tag, layout đã lưu, key-dashboard, i18n en/ko/zh-CN. OpenSpec và docs.
## Ngoài phạm vi
Lọc/thống kê theo app; sửa việc ghi `useragent_group`; đổi hiển thị effort ở Conversations, Automations, Reports; deploy; đưa sang `main`.
## Cố ý không làm
- Không lưu cột app trong DB: chưa có nhu cầu lọc hay thống kê.
- UA lạ gộp thành "Other"; admin xem UA gốc trong Details.
- Tab key-dashboard đang mở lúc deploy cần tải lại: schema Zod cũ là `strictObject`, không sửa được từ bản mới. Chiều ngược lại (tab mới, node cũ) chạy được vì field mới có mặc định null.
## Tệp và symbol
- mới `app/modules/request_logs/client_app.py`: `classify_client`
- `app/modules/request_logs/{schemas,mappers}.py`: `RequestLogEntry`, `to_request_log_entry`
- `app/modules/key_dashboard/{schemas,service}.py`: `KeyDashboardRequestLog`, `_to_safe_request`
- mới `frontend/src/features/dashboard/request-log-tags.ts`: map nhãn/màu (effort dùng `Map` vì nguồn model tự đặt tên effort)
- `frontend/src/features/dashboard/{request-log-columns,schemas}.ts`, `components/recent-requests-table.tsx`, `hooks/use-request-log-table-preferences.ts`
- `frontend/src/features/key-dashboard/{schemas.ts,components/key-dashboard-page.tsx}`
- `frontend/src/i18n/locales/{en,ko,zh-CN}.json`, `frontend/src/test/mocks/factories.ts`
- test: `tests/unit/test_request_log_client_app.py` (mới), `tests/integration/{test_request_logs_api,test_key_dashboard_api}.py`, `frontend/src/features/dashboard/components/{recent-requests-table,dashboard-page}.test.tsx`, `frontend/src/features/dashboard/hooks/use-request-log-table-preferences.test.tsx`, `frontend/src/__integration__/key-dashboard-flow.test.tsx`
- `openspec/changes/show-client-app-in-request-logs/**`, `docs/api-keys.md`, `docs/usage-reporting.md`
## Thay đổi dữ liệu
N/A — chỉ đọc. localStorage: layout mới lưu ở khóa `…:v2`. Chưa có v2 thì đọc v1, thêm `app`, `effort`, giữ độ rộng và cột đã ẩn; không ghi đè v1. Nút khôi phục mặc định xóa cả hai khóa.
## Phân công song song
Làm tuần tự trong phiên này.
## Kiểm thử và kiểm chứng
Test trước, đỏ rồi xanh. Lệnh (test qua `~/.agents/bin/test-slot`, chạy trong worktree):
- PY: `~/.agents/bin/test-slot .venv/bin/python -m pytest tests/unit/test_request_log_client_app.py tests/integration/test_request_logs_api.py tests/integration/test_key_dashboard_api.py -q`
- WEB (trong `frontend/`): `~/.agents/bin/test-slot npx vitest run src/features/dashboard/components/recent-requests-table.test.tsx src/features/dashboard/components/dashboard-page.test.tsx src/features/dashboard/components/dashboard-overview-page.test.tsx src/features/dashboard/hooks/use-request-log-table-preferences.test.tsx src/features/dashboard/schemas.test.ts src/__integration__/key-dashboard-flow.test.tsx src/i18n/index.test.ts`
- LINT: `.venv/bin/ruff check app tests && .venv/bin/ruff format --check app tests`, `.venv/bin/ty check app`; trong `frontend/`: `npx eslint src`, `~/.agents/bin/test-slot bun run build` (gồm typecheck)
- SPEC: `npx --yes @fission-ai/openspec@1.11.0 validate show-client-app-in-request-logs --strict --no-interactive` và `validate --specs`
Kịch bản hoàn tất: cùng một bộ request mẫu, mở `/dashboard/overview`, `/dashboard` và `/key-dashboard`; thấy hai tag đúng ở cả ba; key-dashboard không có UA gốc; tải lại trang thì layout đã chỉnh còn nguyên.
Ảnh render thật overview và key-dashboard ở desktop/tablet/mobile, sáng và tối, với API giả.
## Rollback
Revert commit. Bản cũ đọc lại khóa v1 còn nguyên, nên layout trước khi nâng cấp không mất.
## Tài liệu chức năng
Repo dùng OpenSpec thay `docs/chuc-nang`: sửa spec `api-key-dashboard` (response và danh sách cột) và `frontend-architecture` qua change folder.
## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: response của key-dashboard không lộ UA gốc; phân loại đúng với mẫu UA thật; nâng cấp layout đã lưu (schema response và localStorage).
## Plan Review
APPROVE (review-plan review-plan-20261222-001, 2026-12-23)
## Phase 1: Cột App và tag Effort
### Goal
Hai cột mới hiển thị đúng ở overview log và key-dashboard.
### Các bước
1. OpenSpec change (proposal, tasks, delta spec).
2. Test rồi viết `classify_client`; nối vào hai mapper.
3. Test rồi viết cột, tag, nâng cấp layout; Model bỏ effort, giữ tier.
4. key-dashboard: schema, `SAFE_COLUMNS`, độ rộng.
5. i18n, mock, docs; lint, typecheck, build; chụp ảnh.
### Acceptance criteria
- [x] AC-1: bảng UA → mã phủ đủ các mã, đúng ranh giới tên, đuôi hợp lệ/không ở cuối/không đóng ngoặc/lồng trong ngoặc khác/thừa ngoặc đóng/thiếu phiên bản/có ngoặc escape phía trước, đuôi trên host không liên quan, cả hai dạng Pi, Pi không rõ nền tảng, `pi-probe`, UA trống và UA lạ — chứng minh bằng PY (`test_request_log_client_app.py`) — đạt: 44 ca pytest, 23/12
- [x] AC-2: cùng một UA thật với `useragent_group` rỗng trả đúng mã cho admin, khách và chủ API key; UA lạ ra `other`, không UA ra null; khách và key-dashboard không nhận UA gốc; danh sách field key-dashboard khớp chính xác — chứng minh bằng PY (hai tệp integration) — đạt: pytest integration, tổng PY 76/76, 23/12
- [x] AC-3: bảng có cột App và Effort; mỗi app một màu khác nhau (các biến thể Pi chung màu); effort theo màu hole-d; mọi tag đạt 4,5:1 ở nền thường và khi rê chuột, sáng và tối; cột Model bỏ effort nhưng giữ tier; hộp Details giữ nhãn gộp cũ — chứng minh bằng WEB (`recent-requests-table.test.tsx`) và số đo trên trang render — đạt: vitest + đo trên Chrome, thấp nhất 4,61:1, 23/12
- [x] AC-4: người đã lưu layout v1 thấy hai cột mới, độ rộng và cột đã ẩn giữ nguyên, khóa v1 không bị ghi; ẩn cột mới rồi tải lại vẫn ẩn; khôi phục mặc định xóa cả hai khóa; cột cuối cùng không ẩn được; nút chọn cột đếm 14 — chứng minh bằng WEB (`use-request-log-table-preferences.test.tsx`, `dashboard-page.test.tsx`) — đạt: vitest, cộng tải lại trang thật, 23/12
- [x] AC-5: key-dashboard hiện hai cột từ response, vẫn chạy khi response cũ thiếu `clientApp`; trang không tràn ngang ở desktop/tablet/mobile — chứng minh bằng WEB (`key-dashboard-flow.test.tsx`) và ảnh render — đạt: vitest + ảnh 3 cỡ, không tràn trang, 23/12
- [x] AC-6: LINT và SPEC đều thoát mã 0 (trừ lỗi nền có sẵn, ghi rõ) — đạt: ruff/eslint/tsc/build/openspec mã 0; ty còn 3 lỗi nền ở tệp không đụng, 23/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(dashboard): show the calling app and colour-coded effort in request logs`
## Progress Log
- 2026-12-23: Worker implement: tự implement (mặc định auto).
- 2026-12-23: Decision: auto — tách worktree từ nhánh production 31f7e7a2b vì key-dashboard chỉ có ở đó.
- 2026-12-23: Decision: auto — chốt Cổng A theo `/review-think` (đồng thuận, 1 vòng); nhận: tập mã đóng, chỉ xét đuôi với hai host Codex, tách Codex CLI khỏi TUI, OS chỉ cho Pi, tăng tương phản nền sáng, đánh version cho layout đã lưu.
- 2026-12-23: Decision: auto — chốt Cổng B sau `/review-plan` APPROVE vòng 4 (8 góp ý: 7 sửa, 1 sửa một phần và bác một phần).
- 2026-12-23: tài nguyên test: vite 127.0.0.1:4197 PID 99361, bắt đầu Wed Dec 23 04:27:38 2026
- 2026-12-23: Phase 1 — xong. PY 76/76, WEB 164/164, LINT và SPEC đạt. `/ponytail-review` Ship lượt 1 (2 mục nhỏ đã sửa). `/review-impl` APPROVE vòng 2, 4 góp ý đã sửa: tag tràn cột, tier bị cắt ở key-dashboard, tra màu effort, câu docs.
- 2026-12-23: Lệch: GitNexus `detect_changes` không chạy, vì index chỉ có checkout `main`, không có nhánh production. Vite 4197 đã dừng.
- 2026-12-23: tài nguyên test: vite 127.0.0.1:4197 PID 37689, bắt đầu Wed Dec 23 04:50:03 2026
- 2026-12-23: Decision: user — effort `persistent` là effort VIP, cần thiết kế riêng có hiệu ứng.
- 2026-12-23: Phase 1 — thêm tag `persistent`: test đỏ rồi xanh, WEB 165/165, tương phản thấp nhất 5,02:1, dừng khi giảm chuyển động. Review: `/ponytail-review` Ship; không chạy lại `/review-impl` vì chỉ đổi giao diện. Vite 4197 lần hai đã dừng.
- 2026-12-23: Accepted (user, 2026-12-23)
- 2026-12-23: Decision: user — commit, merge vào nhánh production, push, dọn worktree; chưa deploy.
