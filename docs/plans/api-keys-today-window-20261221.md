# Overview "API keys in use": thêm chế độ Today
## Plan schema
loop-plan/v1
## Target
Trên `/dashboard/overview`, mục **API keys in use** có thêm lựa chọn **Today** bên cạnh `30m | 1h | 4h | 8h`: số liệu từ 00:00 hôm nay theo giờ trình duyệt của người xem tới hiện tại.

## Hướng làm đã duyệt
Cổng A tự chốt (auto) sau `/review-think` đồng thuận 2 vòng (`.cross-review/sessions/review-think-20261221-001`):
- Thêm `today` vào enum cửa sổ (backend Literal + zod). API overview nhận query tùy chọn `timezone`, chỉ dùng khi `apiKeyWindow=today`; giá trị mà `zoneinfo.ZoneInfo` dựng được thì dùng (như reports, gồm alias hợp lệ như `Asia/Saigon`, `Etc/GMT+5`), thiếu hoặc không dựng được → UTC. Hợp đồng ghi đúng như vậy ("resolvable by the server tz database"), không hứa lọc theo danh sách IANA. Server tính `since` = nửa đêm local của ngày chứa `now` (lấy ngày từ `now` đã quy đổi về tz, rồi quy nửa đêm về UTC naive; không trừ 24h), `until = now`, dùng lại `aggregate_api_key_usage_window`.
- Dời hai helper `_resolve_timezone`, `_local_midnight_to_utc_naive` của reports thành public trong `app/core/utils/time.py`; reports import lại (không đổi hành vi).
- Frontend lấy tz trực tiếp bằng `Intl.DateTimeFormat().resolvedOptions().timeZone`; gửi `timezone` và thêm tz vào query key chỉ khi window=today. Không đưa ngày vào key: server tự suy ngày mỗi lần gọi, polling 60s/focus refetch lo việc qua nửa đêm.
- Nhãn cửa sổ dịch qua i18n (Today); text rỗng riêng "No API keys used today"; chuỗi chuyển trạng thái dùng nhãn đã dịch, khi nhãn hiển thị = nhãn yêu cầu thì dùng chuỗi "previous".

## Bằng chứng khả thi (đã có, không chạy lại)
- `/review-think` spike: aggregation thật trên SQLite với 43.200 log/60 key cho kết quả giống nhau trước/sau fold ở cửa sổ fall-back New York 24h45m và Kathmandu +05:45; `EXPLAIN QUERY PLAN` dùng range index giới hạn (`usage_time_rollup_read.py:606-760`). Test parity hiện có (`tests/integration/test_request_usage_rollup_parity.py:755-1058`) đã phủ biên đầu lẻ giờ.
- Spike QueryObserver 5.104.1: cùng key Today vẫn đổi ngày đúng qua polling 60s/focus refetch; thiếu tz trong key thì LA → NY trả dữ liệu cũ.

## Bất biến
- Dashboard-data chỉ gọi `/api/dashboard/overview` và `/api/request-logs`.
- `apiKeyUsage` vẫn chỉ trả khi có `api_keys:read:all`; không có quyền thì `null` và không chạy query (test sẵn `tests/integration/test_dashboard_permission_gates.py:572-618`).
- Query key mặc định `1h` (dùng chung StatusBar) và key các cửa sổ rolling không đổi; request rolling không gửi `timezone`.
- Cửa sổ là `[since, now)`; `now` lấy một lần đầu `get_overview`.
- Không giới hạn 24h: ngày lịch có thể 23–25h (DST); aggregation sẵn có tự giới hạn bằng rollup giờ + raw biên.

## Phạm vi
- Backend: enum, query `timezone`, tính `since` cho today, helper time dùng chung.
- Frontend: enum zod, nút Today, gửi tz, query key, i18n en/ko/zh-CN, chuỗi trạng thái/rỗng.
- OpenSpec change `add-api-keys-today-window` (delta spec frontend-architecture), cập nhật `openspec/specs/frontend-architecture/context.md` dòng 86 và `docs/usage-reporting.md`.
- Test backend + frontend.

## Ngoài phạm vi
- Timeframe khác của Overview, Reports, weekly pace top keys.
- Cài đặt timezone lưu trong server/người dùng.

## Cố ý không làm
- Không đưa ngày local vào query key, không hẹn giờ nửa đêm: Today đổi ngày theo nhịp refresh sẵn có (tới ~1–2 chu kỳ poll). Ghi trong context.md.
- Không trả lại timezone đã dùng trong response (tz trình duyệt luôn hợp lệ; sai thì UTC).
- Không thêm test parity dual-DB mới: cùng hàm aggregation, test parity hiện có đã phủ biên đầu lẻ giờ.

## Tệp và symbol
- `app/core/utils/time.py`: thêm `resolve_timezone`, `local_midnight_to_utc_naive`.
- `app/modules/reports/service.py`: bỏ hai hàm private, import từ core (alias giữ tên cũ).
- `app/modules/dashboard/schemas.py:14` `DashboardApiKeyUsageWindowKey` thêm `"today"`.
- `app/modules/dashboard/service.py`: `API_KEY_USAGE_WINDOW_MINUTES` giữ nguyên; `get_overview` nhận `api_key_timezone: str | None`; hàm nhỏ `_api_key_usage_since(window, now, tz)`.
- `app/modules/dashboard/api.py`: query `timezone` (alias), truyền xuống.
- `frontend/src/features/dashboard/schemas.ts:167` enum.
- `frontend/src/features/dashboard/api.ts`: `DashboardOverviewParams.timezone`, gửi khi today.
- `frontend/src/features/dashboard/hooks/use-dashboard.ts`: tz trong key + request khi today.
- `frontend/src/features/dashboard/components/dashboard-overview-page.tsx`: nút Today, nhãn dịch, chuỗi trạng thái/rỗng.
- `frontend/src/i18n/locales/{en,ko,zh-CN}.json`: `dashboard.overview.apiKeys.windowToday`, `emptyToday`.
- Test: `tests/unit/` (helper + since), `tests/integration/test_dashboard_overview.py`, `frontend/src/features/dashboard/components/dashboard-overview-page.test.tsx`, `frontend/src/features/dashboard/schemas.test.ts`.

## Thay đổi dữ liệu
N/A

## Phân công song song
Làm tuần tự trong phiên này.

## Kiểm thử và kiểm chứng
- Unit (`tests/unit/test_time_utils_timezone.py` mới): `_api_key_usage_since` với `now=2026-06-01T23:59:59Z` + Asia/Ho_Chi_Minh → `2026-06-01T17:00Z` (khác ngày UTC); Asia/Kathmandu (+05:45); America/New_York 2026-03-08 và 2026-11-01 (DST); `now` đúng nửa đêm local → since == now (rỗng); tz thiếu, `Not/AZone`, chuỗi rác → nửa đêm UTC; cửa sổ rolling bỏ qua tz.
- Integration (`tests/integration/test_dashboard_overview.py`): `fixed_now = 2026-06-01 23:59:59` (UTC naive), `?apiKeyWindow=today&timezone=Asia/Ho_Chi_Minh`; seed 3 key: một log 1 giây trước nửa đêm local (`16:59:59`), một log đúng nửa đêm (`17:00:00`), một log đúng `fixed_now`; chỉ key nửa đêm có mặt, `window == "today"`, `usedKeyCount == 1`. Thêm một lượt `timezone` sai → since là nửa đêm UTC (`00:00:00`).
- Frontend hook (`hooks/use-dashboard.test.ts`, dùng client kiểu production ở `use-dashboard.test.ts:401-405` vì `gcTime: 0` mặc định chỉ giữ một entry): Today với hai tz khác nhau (mock `Intl.DateTimeFormat().resolvedOptions`) → hai request có `timezone` tương ứng, hai cache entry khác nhau; key `1h`/`8h` không đổi và request rolling không có `timezone`.
- Frontend page (`components/dashboard-overview-page.test.tsx`): bấm Today → URL `?apiKeyWindow=today`, MSW theo window trả `window: "today"`, hiển thị rows và nhãn "Today"; trạng thái chờ/lỗi chuyển 1h → Today dùng nhãn đã dịch (`Showing 1h data · loading Today…`); chuyển Today(tz A) → Today khi lỗi dùng chuỗi previous (`Showing previous data · Today failed`) — qua kiểm tra hàm nhãn; text rỗng "No API keys used today"; quay lại `1h` xoá `apiKeyWindow` khỏi URL.
- Lệnh (chạy trong worktree, qua slot):
  - `~/.agents/bin/test-slot uv run pytest tests/unit/test_time_utils_timezone.py tests/integration/test_dashboard_overview.py tests/integration/test_reports_api.py tests/integration/test_dashboard_permission_gates.py -q`
  - `cd frontend && ~/.agents/bin/test-slot npx vitest run src/features/dashboard src/i18n`
  - `uv run ruff check app tests && uv run ruff format --check app tests`; `cd frontend && ~/.agents/bin/test-slot bun run typecheck && npx eslint src/features/dashboard`
  - `npx --yes @fission-ai/openspec@1.11.0 validate --type change --strict --no-interactive -- add-api-keys-today-window` và `npx --yes @fission-ai/openspec@1.11.0 validate --specs`
- UI: ảnh render desktop/tablet/mobile 320px, sáng/tối, kiểm 5 nút không tràn.

## Rollback
Revert commit; không có dữ liệu/migration.

## Tài liệu chức năng
`docs/usage-reporting.md` (đoạn Dashboard) + OpenSpec context.md. Repo không có `docs/chuc-nang/`; OpenSpec là SSOT.

## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: hợp đồng API additive (enum + query `timezone`), cache key không phá key mặc định `1h` dùng chung với StatusBar, quyền `api_keys:read:all` không đổi. Security: không chạm ranh giới bảo mật (query chỉ đổi mốc thời gian trong nhánh đã cấp quyền; tz sai → UTC).

## Plan Review
APPROVE (review-plan review-plan-20261221-001, 2026-12-21)

## Phase 1: Chế độ Today cho API keys in use
### Goal
Người có `api_keys:read:all` chọn Today và thấy key dùng từ nửa đêm theo giờ trình duyệt.
### Các bước
1. OpenSpec change `add-api-keys-today-window`: proposal, tasks, context.md, delta spec `## MODIFIED Requirements` chép **nguyên** requirement "Dashboard overview active API key usage summary" hiện tại (`openspec/specs/frontend-architecture/spec.md:4252-4355`, giữ đủ mọi scenario cũ với đúng tên) rồi sửa danh sách cửa sổ + `timezone` (UTC fallback, bỏ qua với rolling) và thêm scenario Today.
2. Test đỏ backend (unit helper/since, integration today).
3. Helper core + reports import; enum + api + service. **Checkpoint hợp đồng API:** test backend + reports + permission gates xanh trước khi sang frontend.
4. Test đỏ frontend; enum zod, api, hook key, nút + i18n + chuỗi.
5. Docs `docs/usage-reporting.md`, context.md main spec dòng 86.
6. Lint/typecheck, validate OpenSpec, ảnh UI (dev server với dữ liệu thật/local: Today hiển thị rows, quay lại 1h).
7. Sau nghiệm thu ở Cổng C và trước commit: `/opsx:verify` rồi archive change (đồng bộ delta vào `openspec/specs/frontend-architecture/spec.md`), chạy lại `npx --yes @fission-ai/openspec@1.11.0 validate --specs`.
### Acceptance criteria
- [x] AC-1: `GET /api/dashboard/overview?apiKeyWindow=today&timezone=Asia/Ho_Chi_Minh` lúc `2026-06-01T23:59:59Z` trả `window == "today"`, chỉ tính log đúng nửa đêm local (`17:00Z`), loại log 1 giây trước và log tại `now` — chứng minh bằng test integration mới. — đạt: test integration today pass, 21/12
- [x] AC-2: tz thiếu/không dựng được → mốc nửa đêm UTC; tz bị bỏ qua cho `30m|1h|4h|8h`; ngày local khác ngày UTC, DST xuân/thu, múi lẻ (+05:45) và `now` đúng nửa đêm cho mốc đúng — chứng minh bằng `tests/unit/test_time_utils_timezone.py`. — đạt: 15/15 test unit, 21/12
- [x] AC-3: Reports giữ nguyên hành vi sau khi dời helper — chứng minh bằng test reports hiện có xanh. — đạt: test_reports_api.py trong lượt 100 passed, 21/12
- [x] AC-4: Overview có nút Today; bấm → URL `?apiKeyWindow=today`, request kèm `timezone`; hai tz khác nhau cho hai cache entry; key `1h`/rolling không đổi và không gửi `timezone`; quay lại 1h xoá param — chứng minh bằng `use-dashboard.test.ts` + `dashboard-overview-page.test.tsx`. — đạt: hook test + page test Today pass, 21/12
- [x] AC-5: Nhãn/chuỗi Today dịch đủ en/ko/zh-CN, không lộ chuỗi thô `today` ở trạng thái chờ/lỗi/rỗng; nhãn hiển thị = nhãn yêu cầu dùng chuỗi previous; text rỗng "No API keys used today" — chứng minh bằng test vitest + `src/i18n` test. — đạt: page test (Today/previous/empty) + i18n parity pass, 21/12
- [x] AC-6: OpenSpec change hợp lệ — `npx --yes @fission-ai/openspec@1.11.0 validate --type change --strict --no-interactive -- add-api-keys-today-window` và `npx --yes @fission-ai/openspec@1.11.0 validate --specs` (chạy lại lệnh sau sau archive). — đạt: change valid strict + validate --specs 67/67, 21/12 (chạy lại sau archive)
- [x] AC-8: Không có quyền `api_keys:read:all` vẫn `apiKeyUsage: null`, không chạy query, cả khi `apiKeyWindow=today` — chứng minh bằng thêm một request `apiKeyWindow=today&timezone=Asia/Ho_Chi_Minh` không quyền vào test forbidden-query sẵn có của `tests/integration/test_dashboard_permission_gates.py` (dùng lại assert null + không query). — đạt: test_dashboard_permission_gates.py pass với request today, 21/12
- [x] AC-7: UI 5 nút không tràn ở 320px, desktop/tablet, sáng/tối — chứng minh bằng ảnh render. — đạt: ảnh desktop tối, tablet tối, mobile 320 sáng; scrollWidth=320, 21/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(dashboard): add Today window to Overview API keys in use`
## Progress Log
- 2026-12-21: /review-plan APPROVE sau 3 vòng (7 issue: 6 sửa, ISSUE-1 sửa một phần bằng đổi hợp đồng — reviewer chấp nhận). Decision: auto — Cổng B tự chốt. Worker implement: tự implement (mặc định auto).
- 2026-12-21: /review-plan vòng 2 REVISE: sửa ISSUE-5 (AC-6 lệnh pinned), ISSUE-6 (`bun run typecheck`), ISSUE-7 (thêm request today không quyền).
- 2026-12-21: /review-plan vòng 1 REVISE: sửa ISSUE-1 (hợp đồng tz = dựng được bởi ZoneInfo), ISSUE-2 (biên AC-1), ISSUE-3 (test hook/transition), ISSUE-4 (bất biến, lệnh, checkpoint), ISSUE-5 (openspec pinned, MODIFIED đủ, archive).
- 2026-12-21: Decision: auto — Cổng A tự chốt sau /review-think CONSENSUS (2 vòng): tz trình duyệt + query `timezone`, tz trong key, không có ngày trong key.
- 2026-12-21: Worktree `.agents/worktrees/api-keys-today`, nhánh `claude/api-keys-today`, từ `9243fb0c7`.
- 2026-12-21: Tài nguyên test tạo mới: thư mục dữ liệu `/private/tmp/claude-501/s/959966984785/scratchpad/api-keys-today-data` (store.db tạm) và backend codex-lb PID 47160 (đã dừng, thư mục tạo lại) rồi PID 47783 bắt đầu Mon Dec 21 11:10:13 2026, cổng 127.0.0.1:2466. Dữ liệu seed chỉ nằm trong store.db tạm này (key tên `today-ui-*`).
- 2026-12-21: Tài nguyên test: Vite dev server PID 48061 bắt đầu Mon Dec 21 11:10:34 2026, cổng 5174 (proxy tới 2466).
- 2026-12-21: Phase 1 — implement xong: backend 100 passed (unit+overview+reports+permission), frontend dashboard+i18n 405/406 (1 lỗi nền `use-request-logs.test.ts` hỏng y hệt trên main), typecheck/eslint/ruff sạch, OpenSpec valid. Lỗi seed UI: chèn log sau khi rollup gập bị bỏ → tạo lại thư mục tạm, migrate→seed→chạy server.
- 2026-12-21: Tài liệu chức năng: docs/usage-reporting.md + openspec context.md đã cập nhật.
- 2026-12-21: /ponytail-review lượt 1: Verdict Ship, 0 Phải sửa/Nên sửa.
- 2026-12-21: /review-impl APPROVE vòng 1 (0 issue).
- 2026-12-21: Accepted (user, 2026-12-21).
- 2026-12-21: OpenSpec change archived as 2026-12-21-add-api-keys-today-window; validate --specs 67/67.
- 2026-12-21: User chọn Tất cả (commit → merge → push → dọn) và dừng backend 47783 + Vite 48061.
