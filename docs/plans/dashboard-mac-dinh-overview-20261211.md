# Dashboard mặc định mở Overview + sửa row error bị pin đầu grid log

## Plan schema
loop-plan/v1

## Target
Người dùng: "Điều chỉnh dashboard mặc định mở overview" và "Kiểm tra grid log các row error hay bị pin lên đầu".
Hành vi mong muốn: mọi lối vào thông thường của dashboard (mở `/`, đăng nhập xong, bấm logo, bấm nút nav "Dashboard") mở trang Overview (`/dashboard/overview`); trang Dashboard cũ vẫn ở `/dashboard` qua tab. Grid log luôn hiện đúng các row của lần tải mới nhất, đúng thứ tự server, mỗi row một lần — không còn row error cũ bị kẹt lại trên đầu sau auto-refresh.

## Hướng làm đã duyệt
Cổng A tự chốt (auto) sau `/review-think` đồng thuận 2 vòng (`.cross-review/sessions/review-think-20261211-001/summary.md`).
- Giữ cả hai URL. Thêm hằng `DASHBOARD_HOME = "/dashboard/overview"` trong `nav-items.ts`; các lối vào dùng hằng này. Nav item Dashboard thêm metadata `home` (đích link), còn `to: "/dashboard"` giữ nguyên cho quyền (`routePermission`) và trạng thái active.
- Nguyên nhân frontend đã tái hiện được (chưa đối chiếu được với sự cố ở prod vì không đọc được DB prod) của row bị pin: `recent-requests-table.tsx:404` dùng `key={request.requestId}`, trong khi một `request_id` có thể có nhiều row (`app/modules/request_logs/repository.py:1156`). Khi key trùng, React không xóa được row cũ → row cũ (thường là error) còn lại ở đầu bảng. Reviewer đã tái hiện bằng spike: `[error, ok]` cùng id → thay bằng 2 row ok → DOM còn 3 row, row error cũ nằm đầu. Sửa bằng key `JSON.stringify([requestId, requestedAt, n])`, với `n` là thứ tự xuất hiện trong cặp (id, thời điểm) đó.
- Server: sau khi đăng nhập OIDC thành công, trình duyệt được 303 về `OIDC_DASHBOARD_PATH` → đổi giá trị thành `/dashboard/overview`.

## Phạm vi
- Redirect `/` và `/auth/pending` (khi đã đăng nhập) trong `App.tsx`; `/login` khi đã đăng nhập theo đường thường (`signedInLoginDestination` qua `DASHBOARD_ROUTE` trong `oidc-window.ts`; nhánh có flow marker hợp lệ vẫn về `/settings?org=1#oidc`, không đổi); link logo ở header; pill "Dashboard" trên nav desktop và mobile (active và `aria-current="page"` ở cả `/dashboard` lẫn `/dashboard/overview`).
- Redirect OIDC thành công (`oidc_api.py` `OIDC_DASHBOARD_PATH`).
- Key row của `RecentRequestsTable`, bảng dùng chung cho Dashboard và Overview.
- OpenSpec change `default-dashboard-overview`.

## Ngoài phạm vi
- Fallback của RouteGuard (trang bị chặn → `/dashboard`) và link "Về dashboard" ở trang lỗi/not-found: giữ `/dashboard` để không tạo vòng lặp và không đổi hành vi khôi phục.
- Đổi thứ tự tab Dashboard | Overview; đổi URL trang Dashboard cũ.
- Thêm `id` của DB vào API request-logs.
- Đối chiếu dữ liệu prod (không có quyền đọc DB prod).

## Cố ý không làm
- Không thêm field id vào API: key tổ hợp ở frontend đã đủ duy nhất trong mỗi lần render, không cần đổi hợp đồng API.
- Không chuyển hướng OIDC qua `/`: hai nơi cùng nêu đường mặc định (SPA + hằng server). Ghi comment ở hằng server; nếu sau này đường mặc định thành tùy chọn cấu hình thì đổi về `/`.

## Tệp và symbol
- `frontend/src/components/layout/nav-items.ts`: `NavItem` (thêm `home?`), `CORE_NAV_ITEMS`, hằng mới `DASHBOARD_HOME`, helper mới `navItemHref(item: NavItem)` (trả `item.home ?? item.to`; nhận kiểu `NavItem` nên typecheck được với mảng `as const`).
- `frontend/src/components/layout/app-header.tsx`: link logo; pill core desktop và mobile vẫn là `NavLink` khi `navItemHref(item) === item.to` (giữ nguyên hành vi router cho Reports/Accounts/APIs/Settings). Chỉ item có `home` (Dashboard) render `Link` tới `home`, active và `aria-current="page"` tính bằng `matchPath({ path: item.to, end: false }, pathname)` của react-router (cùng ngữ nghĩa NavLink: không phân biệt hoa thường, ranh giới `/`). `advancedActive` và `routePermission` không đổi.
- `frontend/src/App.tsx`: route `/`, `/auth/pending`.
- `frontend/src/features/auth/oidc-window.ts`: `DASHBOARD_ROUTE` → `DASHBOARD_HOME`.
- `frontend/src/features/dashboard/components/recent-requests-table.tsx`: key của row.
- `app/modules/dashboard_auth/oidc_api.py`: `OIDC_DASHBOARD_PATH`.
- Test cập nhật: `recent-requests-table.test.tsx`; `components/layout/app-header.test.tsx`; `features/auth/oidc-window.test.ts` (ba ca mặc định → `/dashboard/overview`, ca marker hợp lệ giữ Settings); `__integration__/pending-identity-route.test.tsx`; `__integration__/local-login-route.test.tsx` (ca signed-in thường → overview, ca `sso=failed` → Settings giữ nguyên); `__integration__/route-scroll-flow.test.tsx` (bấm pill → heading Overview, cuộn về 0); `frontend/browser-smoke/dashboard.spec.ts` (desktop: bấm pill → `/dashboard/overview`, heading Overview, cuộn 0, rồi bấm tab Dashboard để vào workbench trước phần Request Logs/history — tính thêm một mục history khi `goBack`; mobile: bấm pill → `/dashboard/overview`, heading Overview); `tests/integration/test_oidc_login_flow.py` (assert literal `"/dashboard/overview"` ở ca thành công).
- Test mới: `__integration__/default-dashboard-landing.test.tsx` — session đã đăng nhập mở `/` → URL `/dashboard/overview`, thấy heading Overview; bấm tab Dashboard → URL `/dashboard`, thấy heading Dashboard (workbench).
- Không đổi: `nav-permissions-flow.test.tsx` (guard fallback vẫn `/dashboard`), `route-recovery-flow.test.tsx`.
- OpenSpec: `openspec/changes/default-dashboard-overview/{proposal.md,tasks.md,context.md,specs/frontend-architecture/spec.md}`. Requirement trang chờ (`Signed in on the pending route`) chưa có trong spec chính, chỉ nằm trong ba change đang mở (`auth-provider-abstraction:21`, `local-login-policy-and-break-glass:116`, `oidc-connect-wizard:301`) → sửa dòng THEN của cả ba thành `/dashboard/overview` để không còn hai đáp án cho cùng một trường hợp; ca chưa đăng nhập (trang chờ hiện ra) giữ nguyên. Delta của change mới: MODIFIED requirement `App header brand links to dashboard`; ADDED requirement `Dashboard default landing` (lối vào → Overview, guard/recovery vẫn `/dashboard`); ADDED requirement `Request-log rows match the latest response` (mọi entry của response hiện mỗi entry một lần, đúng thứ tự response sau refresh, kể cả entry trùng `requestId` và thời điểm).

## Thay đổi dữ liệu
N/A

## Phân công song song
Làm tuần tự trong phiên này.

## Kiểm thử và kiểm chứng
- Chuẩn bị: `cd frontend && bun install --frozen-lockfile` (theo `Makefile` `frontend-install`); `uv sync --frozen` nếu `.venv` của worktree chưa có. OpenSpec CLI không cài sẵn: dùng `npx --yes @fission-ai/openspec@1.11.0` như CI (`.github/workflows/ci.yml:93`).
- AC-1: `~/.agents/bin/test-slot npx vitest run src/features/dashboard/components/recent-requests-table.test.tsx`.
- AC-2/AC-3/AC-6: `~/.agents/bin/test-slot npx vitest run src/components/layout/app-header.test.tsx src/features/auth/oidc-window.test.ts src/__integration__/pending-identity-route.test.tsx src/__integration__/local-login-route.test.tsx src/__integration__/route-scroll-flow.test.tsx src/__integration__/nav-permissions-flow.test.tsx src/__integration__/route-recovery-flow.test.tsx src/__integration__/default-dashboard-landing.test.tsx src/features/dashboard/components/dashboard-overview-page.test.tsx`.
- AC-3 smoke: `~/.agents/bin/test-slot make test-dashboard-browser-smoke` từ gốc repo (harness tự dựng backend và đặt biến môi trường; CI dùng đúng target này). Harness không chạy được thì AC-3 để mở, không tính là đạt.
- AC-4: `~/.agents/bin/test-slot uv run pytest tests/integration/test_oidc_login_flow.py -q`.
- AC-5: `bun run typecheck`, `bun run lint` (frontend), `uv run ruff check app/modules/dashboard_auth/oidc_api.py tests/integration/test_oidc_login_flow.py`, `npx --yes @fission-ai/openspec@1.11.0 validate default-dashboard-overview --strict` và `... validate --specs`, `python3 .github/scripts/check_simplicity_budgets.py` (nếu chạy được cục bộ).
- Bằng chứng UI trước/sau (CONTRIBUTING): ảnh trước (trên `main`) và sau, bằng dev server và dữ liệu local: mở `/` (trước: workbench; sau: Overview), header desktop + mobile ở `/dashboard` và `/dashboard/overview` (pill active), light và dark.
- Bất biến và tải: key tính trong một vòng qua một trang response (≤ giới hạn trang hiện có của API, `app/modules/request_logs/api.py:74–77`), không sort, không lọc, không đổi API. Tính khả thi của key: spike của reviewer trong `/review-think` (`.cross-review/sessions/review-think-20261211-001`).

## Rollback
Revert commit (chỉ frontend + một hằng server; không có dữ liệu).

## Tài liệu chức năng
Không có `docs/chuc-nang` trong repo này; tài liệu hành vi là OpenSpec (change `default-dashboard-overview`, thêm context.md).

## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: `routePermission` và guard không đổi (nav `to` giữ nguyên), `aria-current` của pill, key duy nhất với mọi requestId hợp lệ, redirect OIDC chỉ đổi luồng thành công.

## Plan Review
APPROVE (review-plan review-plan-20261211-001, 2026-12-11)

## Phase 1: Mặc định Overview và key row duy nhất
### Goal
Lối vào mở Overview; grid log không còn row kẹt.
### Các bước
1. OpenSpec change (proposal, tasks, context, delta spec: sửa requirement link logo, thêm requirement trang mặc định, thêm requirement row grid log khớp response).
2. TDD key: test rerender với id trùng (đỏ) → sửa key (xanh).
3. TDD lối vào: cập nhật test pending/login/root/header (đỏ) → `DASHBOARD_HOME`, `home`, `navItemHref`, `matchPath` cho pill Dashboard, header, App, oidc-window (xanh).
4. TDD OIDC: assert `"/dashboard/overview"` (đỏ) → đổi hằng (xanh).
5. Cập nhật route-scroll-flow, browser smoke, ba scenario trang chờ trong các change đang mở.
6. Typecheck, lint, ruff, OpenSpec validate, chụp ảnh trước/sau. Chưa archive change (archive chỉ sau verify, khi người dùng yêu cầu).
### Acceptance criteria
- [x] AC-1: Trang đầu có row error và row ok cùng `requestId` và cùng `requestedAt` hiện đủ cả hai, đúng thứ tự response; sau khi thay bằng trang mới, thân bảng chỉ còn đúng các row của trang mới, đúng thứ tự và đúng số lượng — chứng minh bằng test mới trong `recent-requests-table.test.tsx` (assert cả trước và sau; đỏ trước khi sửa) — đạt: test mới đỏ (row error cũ còn đầu bảng) → xanh, 36/36, 11/12
- [x] AC-2: Mở `/`, mở `/auth/pending` khi đã đăng nhập, hoặc `/login` khi đã đăng nhập không có flow marker hợp lệ đều dẫn tới `/dashboard/overview`; `/login` có marker hợp lệ vẫn về `/settings?org=1#oidc` — chứng minh bằng `oidc-window.test.ts`, `pending-identity-route.test.tsx`, `local-login-route.test.tsx`, `default-dashboard-landing.test.tsx` — đạt: oidc-window, pending-identity, local-login, default-dashboard-landing xanh, 11/12
- [x] AC-3: Logo và pill "Dashboard" (desktop và mobile) trỏ tới `/dashboard/overview`; pill active với `aria-current="page"` ở `/dashboard`, `/dashboard/overview` và `/Dashboard`, không active ở `/dashboarding`; pill Settings vẫn active ở `/Settings/access`; session thiếu quyền vẫn bị chặn ở `/accounts` và quay về `/dashboard`; bấm pill từ trang khác mở Overview ở đầu trang — chứng minh bằng `app-header.test.tsx`, `nav-permissions-flow.test.tsx`, `route-scroll-flow.test.tsx`, browser smoke `dashboard.spec.ts` — đạt: app-header 31/31, nav-permissions, route-scroll-flow xanh; browser smoke 8/8 (make test-dashboard-browser-smoke), 11/12
- [x] AC-4: Đăng nhập OIDC thành công trả 303 với `Location: /dashboard/overview` — chứng minh bằng `tests/integration/test_oidc_login_flow.py` — đạt: test_oidc_login_flow 26/26 (đỏ trước khi đổi hằng), 11/12
- [x] AC-5: OpenSpec validate (change `--strict` và `--specs`), typecheck và lint frontend, ruff đều sạch; ba scenario trang chờ trong các change đang mở đã thống nhất `/dashboard/overview` — chứng minh bằng lệnh và `grep` — đạt: openspec change --strict + 67 spec + 3 change liên quan hợp lệ; typecheck, eslint, ruff sạch; budgets 5/5, 11/12
- [x] AC-6: Hoàn tất end-to-end: session đã đăng nhập mở `/` thấy heading Overview, bấm tab Dashboard thấy workbench; có ảnh trước/sau — chứng minh bằng `default-dashboard-landing.test.tsx` và ảnh chụp dev server — đạt: default-dashboard-landing xanh; ảnh trước/sau desktop+mobile light/dark trong scratchpad/shots, 11/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(dashboard): open Overview by default and keep request-log rows unique`

## Progress Log
- 2026-12-11: Decision: auto — Cổng A tự chốt sau `/review-think` đồng thuận (2 vòng); chế độ đủ theo `/quy-trinh-task-auto`.
- 2026-12-11: Worktree `.agents/worktrees/dashboard-mac-dinh-overview`, nhánh `claude/dashboard-mac-dinh-overview` từ `695342212`.
- 2026-12-11: `/review-plan` APPROVE sau 3 vòng (8 issue, đã sửa cả 8, không bác issue nào).
- 2026-12-11: Decision: auto — Cổng B tự chốt sau APPROVE của review-plan, không chạm điểm quan trọng.
- 2026-12-11: Worker implement: tự implement (mặc định auto).
- 2026-12-11: Phase 1 — implement xong; 10 tệp test vitest 129/129 xanh, OIDC 26/26, browser smoke 8/8, typecheck/lint/ruff/openspec sạch. GitNexus impact: LOW (RecentRequestsTable, CORE_NAV_ITEMS); AppHeader/App/signedInLoginDestination không có trong index → dùng grep cho nơi gọi. Lệch plan: bỏ helper `navItemHref` (không còn chỗ gọi) — component nội bộ `CoreNavLink` trong app-header đọc `item.home` trực tiếp.
- 2026-12-11: Tài nguyên test do task tạo: git worktree tạm `/private/tmp/claude-501/s/880839519947/scratchpad/before-main` (detached 695342212, inode 235087479) để chụp ảnh "trước"; thư mục dữ liệu tạm `scratchpad/data-before`, `scratchpad/data-after`; ảnh `scratchpad/shots/`; hai backend tạm (task bri441aox cổng 18765, bslr7dxy8 cổng 18766) — đã dừng, cổng đã trống. `.venv` và `frontend/node_modules` trong worktree task.
- 2026-12-11: `/ponytail-review` đạt sau 1 lượt (Ship; 0 Phải sửa, 0 Nên sửa, 1 Có thì tốt đã sửa: tên test header). `/review-impl` APPROVE vòng 1 (review-impl-20261211-001), 0 issue.
- 2026-12-11: Accepted (user, 2026-12-11).
