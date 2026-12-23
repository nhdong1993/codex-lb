# Ghim thanh trên cùng của /key-dashboard khi cuộn
## Plan schema
loop-plan/v1
## Target
"/key-dashboard top panel không pin khi scroll": thanh trên cùng (tên, ngôn ngữ, sáng/tối, Làm mới, Ngắt kết nối) phải luôn hiện khi cuộn trang.

Base: worktree `claude/bieu-do-key-dashboard` trên `61b2080f7`, đang có thay đổi panel usage chưa commit (task trước, ngoài phạm vi).
## Hướng làm đã duyệt
`Decision: auto` sau `/review-think` đồng thuận 1 vòng.
- Nguyên nhân: header của trang chỉ có `border-b bg-card/80 backdrop-blur`, thiếu `sticky`. Đo trên Chromium: cuộn 600 px thì header ở -600 px. Header trang quản trị đã dùng `sticky top-0 z-20`.
- Dùng đúng mẫu `sticky top-0 z-20`. z-20 nằm trên tay nắm đổi cỡ cột (z-10).
- Ghim header làm phần tử nhận focus bằng Tab có thể khuất dưới nó (reviewer tái hiện ở 9/9 tổ hợp), nên chừa chỗ cuộn bằng `scroll-padding-top` bằng chiều cao header, chỉ khi trang này hiện.

Thang nhỏ nhất: (2) mẫu header có sẵn; (3) `position: sticky` và `scroll-padding-top` của trình duyệt; (5) hai dòng.
## Phạm vi
Header của `/key-dashboard`, OpenSpec.
## Ngoài phạm vi
Trang admin (đã ghim sẵn); deploy; panel usage.
## Cố ý không làm
- Ghim thanh tab: yêu cầu chỉ nói thanh trên cùng.
- `position: fixed` hay vùng cuộn riêng: nhiều thay đổi hơn mà không lợi hơn.
## Tệp và symbol
- `frontend/src/features/key-dashboard/components/key-dashboard-page.tsx`: class của `<header>` thêm `key-dashboard-header sticky top-0 z-20`.
- `frontend/src/index.css`: `html:has(.key-dashboard-header) { scroll-padding-top: calc(4rem + 1px); }` (`h-16` + viền).
- OpenSpec change `pin-key-dashboard-header`.
## Thay đổi dữ liệu
N/A
## Phân công song song
Làm tuần tự trong phiên này.
## Kiểm thử và kiểm chứng
jsdom không tính bố cục, nên bằng chứng là đo trên Chromium với bản build (script tạm ngoài repo), chạy đỏ trước khi sửa và xanh sau khi sửa:
- 1440 (dark), 768 và 390 (light) × ba tab: cuộn rồi đo `header.top`, phần tử trên cùng tại header, tràn ngang; focus Ngắt kết nối, cuộn 175/195 px, bấm Tab, đo phần tử nhận focus nằm dưới mép header.
- Điều kiện của phép đo: script báo lỗi nếu `scrollY` không dương trước khi đo AC-1, và nếu tab đang chọn chưa nằm trong vùng 65 px trên cùng trước khi bấm Tab ở AC-2. Key thử `demo-one` thuộc nhóm có 2 thành viên nên cả ba tab đều cuộn được (đã đo 372–600 px).
- Màn nhập key (chưa kết nối) và bảng log cuộn dưới header: xem ảnh.
- `cd frontend && bun run lint && bun run typecheck`; `~/.agents/bin/test-slot bun run build`; `~/.agents/bin/test-slot env TZ=UTC npx vitest run src/__integration__/key-dashboard-flow.test.tsx`.
- `npx --yes @fission-ai/openspec@1.11.0 validate pin-key-dashboard-header --strict`; sau review mới archive và `validate --specs --strict`.
## Rollback
Revert commit.
## Tài liệu chức năng
Spec `api-key-dashboard`.
## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`
## Plan Review
APPROVE (review-plan review-plan-20261223-002, 2026-12-24)
## Phase 1: Ghim header
### Goal
Header luôn hiện và bấm được khi cuộn, không che phần tử đang focus.
### Các bước
1. OpenSpec change.
2. Chạy phép đo, thấy đỏ.
3. Sửa hai dòng, build, đo lại xanh, xem ảnh.
### Acceptance criteria
- [x] AC-1: Sau khi cuộn, header ở mép trên (`top` = 0), nằm trên nội dung và nút Làm mới bấm được, ở 1440/768/390 trên cả ba tab — chứng minh bằng phép đo Chromium — đạt: 9/9 tổ hợp, bản cũ trôi 9/9, 24/12
- [x] AC-2: Bấm Tab từ header tới nội dung đã cuộn qua thì phần tử nhận focus hiện trọn dưới header, ở cả 9 tổ hợp — chứng minh bằng phép đo Chromium — đạt: 9/9, chỉ ghim thì khuất 9/9, 24/12
- [x] AC-3: Không tràn ngang, chữ trên header đọc rõ khi nội dung chạy dưới ở light và dark — chứng minh bằng phép đo và ảnh — đạt: tràn 0 px, đã xem ảnh light và dark, 24/12
- [x] AC-4: Trang quản trị không có `scroll-padding-top` mới; test liên quan, lint, typecheck, build, OpenSpec đạt — chứng minh bằng phép đo và đầu ra lệnh — đạt: admin giữ `auto`; 63 test, eslint, tsc, build, spec strict, 24/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`fix(key-dashboard): keep the header in view while scrolling`
## Progress Log
2026-12-24: Decision: auto — Cổng A theo đồng thuận `/review-think`; "top panel" hiểu là thanh trên cùng, không gồm tab.
2026-12-24: `/review-plan` APPROVE sau 2 vòng (2 issue đã sửa).
2026-12-24: Decision: auto — Cổng B, reviewer APPROVE. Worker implement: tự implement (mặc định auto).
2026-12-24: Phase 1 — `/ponytail-review` đạt lượt 1; `/review-impl` APPROVE sau 2 vòng (1 issue bác được chấp nhận, chuyển người dùng quyết: báo lỗi Làm mới khi đang ở cuối trang). OpenSpec đã archive.
2026-12-24: Accepted (user, 24/12/2026)
2026-12-24: Decision: user — commit, merge vào feature/multi-file-account-import, push nhdong1993, dọn.
