# Mỗi model của model source nằm trên đúng một hàng
## Plan schema
loop-plan/v1
## Target
Trong form tạo và sửa model source, mỗi model chỉ chiếm một hàng. Hàng Efforts/Default bên dưới (hiện khi Reasoning là On) được bỏ. Người dùng phản hồi kèm ảnh: "nhìn rối quá tôi muốn bố trí lại 1 row model thôi".
## Hướng làm đã duyệt
- Ô Reasoning thành một nút ghi tóm tắt: `Auto`, `Off`, `low · 7` (default · số effort), `On · 2` khi chưa có default khớp, `On` khi chưa có effort. Không tự bịa default.
- Bấm nút mở `Popover` (đã có trong repo) chứa đúng ba điều khiển hiện nay: chọn Auto/On/Off, ô Efforts, chọn Default. Popover ở chế độ `modal` để cuộn được bên trong dialog và trả focus về nút khi đóng.
- Thay đổi vào form ngay như hiện nay, không có nút Áp dụng.
- Cột, chiều rộng dialog, khung cuộn, dữ liệu lưu, luật lưu và luật kế thừa của dòng mới giữ nguyên.
- Đã loại: thêm cột cho effort (7 effort cần khoảng 290px, làm ô ID quá hẹp); thu gọn bằng mũi tên (mở ra vẫn là hai hàng).
## Phạm vi
`model-rows-editor.tsx`, bản dịch en/ko/zh-CN, test dialog, browser smoke, OpenSpec.
## Ngoài phạm vi
Các đoạn mô tả phía trên bảng; nhánh `main` (form ở đó khác, không có bảng dòng model); deploy.
## Cố ý không làm
- Không bó chiều rộng danh sách Default cho effort dài bất thường (reviewer thử 90 ký tự): có sẵn từ trước, effort thật dài nhất là `persistent`.
- Không ép một hàng khi có lỗi nhập (ví dụ trùng ID): thông báo lỗi vẫn hiện dưới ô.
## Tệp và symbol
- `frontend/src/features/model-sources/components/model-rows-editor.tsx`: `ROW_GRID`, `ModelRowsEditor`, `ReasoningEffortFields` đổi thành `ReasoningCell`.
- `frontend/src/i18n/locales/{en,ko,zh-CN}.json`: thêm `modelSources.models.reasoningEditAria` = "Edit reasoning on {{model}}: {{summary}}". `vi.json` chỉ phục vụ `/key-dashboard`, không đụng.
- `model-source-edit-dialog.test.tsx`, `model-source-create-dialog.test.tsx`, `frontend/browser-smoke/dashboard.spec.ts`.
- `openspec/changes/fit-source-model-on-one-row/`.
## Thay đổi dữ liệu
N/A
## Phân công song song
Làm tuần tự trong phiên này.
## Bất biến
- Payload lưu của mọi thao tác giống trước: `mergeReasoningMetadata`, `reasoningKey`, `buildModelInputs`, `bulkModelRows`, `sharedReasoning` không sửa.
- Dòng không sửa giữ nguyên giá trị reasoning và mô tả effort (so theo JSON đã parse; việc ghi lại chuỗi vẫn như bản gốc); alias dán vào lấy reasoning của model gốc; "Add model" lấy phần chung hoặc Auto.
## Bằng chứng khả thi và tải
Prototype Chromium trong review-think-20261226-001: dòng On từ 91px còn 49px (gồm đường kẻ), khung 448px hiện 9 dòng thay vì 4; popover `modal` cuộn được, Escape đóng Select rồi popover rồi mới tới dialog. Giới hạn dữ liệu mới: N/A.
## Kiểm thử và kiểm chứng
Trong `frontend/`:
- `~/.agents/bin/test-slot npx vitest run src/features/model-sources src/i18n`: 0 failed.
- `bun run typecheck` và `npx eslint src/features/model-sources browser-smoke/dashboard.spec.ts`: không lỗi.

Ở gốc repo:
- `~/.agents/bin/test-slot make test-dashboard-browser-smoke`: ca `the model source editor saves reasoning per model` (sửa, lưu, mở lại qua API thật; Escape, focus, Enter) và `the model source edit dialog…` đạt. Ca "the built dashboard accepts real backend responses" đỏ sẵn (25/12, ERR_ABORTED), chỉ chặn khi lỗi khác đi.
- `npx --yes @fission-ai/openspec@1.11.0 validate fit-source-model-on-one-row --strict`: valid.

Test nặng qua `~/.agents/bin/test-slot`. Test vitest mở nút rồi thao tác trong popover, giữ nguyên các assert về payload và kế thừa. Smoke chạy trên trình duyệt thật. Ảnh 1440/768/390, sáng và tối, lúc đóng và mở popover.
## Rollback
Revert một commit; không có dữ liệu cần hoàn lại.
## Tài liệu chức năng
N/A — flow nghiệp vụ không đổi; OpenSpec là nơi ghi hành vi của repo này.
## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: lớp Select trong Popover trong Dialog, Escape, focus, không mất cấu hình đã lưu.
## Plan Review
APPROVE (review-plan review-plan-20261226-001, 2026-12-26)
## Phase 1: Một hàng cho mỗi model
### Goal
Dòng model gọn một hàng, sửa reasoning trong popover.
### Các bước
1. OpenSpec: change MODIFY requirement `Model-source reasoning metadata editor`: mỗi model một hàng, hàng hiện tóm tắt, chi tiết mở theo yêu cầu, Escape chỉ đóng phần chi tiết và trả focus; giữ mọi luật lưu, kế thừa.
2. Sửa test trước cho đỏ: helper mở nút `Edit reasoning on <model>: …`, đóng bằng Escape (popover modal ẩn phần còn lại khỏi trợ năng). Thêm test tóm tắt cho năm trạng thái và test Escape.
3. Thêm `ReasoningCell`: nút `outline` cao bằng ô nhập (h-9), rộng hết cột, chữ `text-xs`, `px-2` và `gap-1` thay cho `px-4 gap-2` mặc định; tên effort cắt bằng `truncate`, số lượng không bị cắt; `title` là danh sách effort và chỉ có khi On có effort (Auto/Off giữ nháp cũ trong form nhưng không hiện ra). Popover rộng 28rem để thấy đủ 7 effort, cách mép màn hình 16px, giới hạn chiều cao theo `--radix-popover-content-available-height` và tự cuộn. Chuyển nguyên luật điền sẵn `low, medium, high`/`medium` và luật bỏ qua giá trị rỗng của Radix.
4. Xóa hàng phụ và thẻ bọc; cột Reasoning rộng 6rem, chỉnh nếu ảnh cho thấy bị cắt.
5. Cập nhật smoke và chụp ảnh.
### Acceptance criteria
- [x] AC-1: Mỗi model đúng một hàng ở mọi trạng thái reasoning, không còn hàng phụ — chứng minh bằng smoke: phần nội dung của cả dòng (`clientHeight`, không tính đường kẻ) ≤ 48px (ô 36px + đệm 12px) cho On, Auto, Off; không có ô Efforts/Default nào trong dialog khi popover đóng — đạt: smoke 48px cho On/Auto/Off, không còn ô phụ, 26/12
- [x] AC-2: Nút hiện đúng tóm tắt cho Auto, Off, `default · số`, `On · số`, `On`; Auto/Off không lộ effort cũ qua `title`, bật On lại thì nháp không rỗng còn nguyên, nháp rỗng được điền sẵn `low, medium, high`/`medium` như hiện nay — chứng minh bằng vitest `model-source-edit-dialog.test.tsx` — đạt: vitest, gỡ chữ hiển thị thì 5 ca đỏ, 26/12
- [x] AC-3: Sửa trạng thái, effort và default trong popover rồi lưu cho payload như trước; dòng không sửa không đổi; kế thừa của dòng mới không đổi — chứng minh bằng các test payload hiện có trong `src/features/model-sources` — đạt: 113/113 và ca lưu, mở lại qua API thật, 26/12
- [x] AC-4: Escape đóng popover, focus về nút, dialog vẫn mở; Enter trong ô Efforts không lưu form — chứng minh bằng smoke — đạt: smoke, 26/12
- [x] AC-5: Dialog không tràn ngang và popover nằm trong màn hình ở 1440, 768, 390, sáng và tối; `medium · 3` và `persistent · 7` không bị cắt chữ — chứng minh bằng smoke/ảnh render — đạt: smoke tạm và ảnh 1440/768/390 sáng, tối; thêm khung 320 và 844×390, 26/12
- [x] AC-6: vitest model-sources và i18n, typecheck, ESLint, OpenSpec strict đều đạt — chứng minh bằng các lệnh ở mục Kiểm thử và kiểm chứng, exit 0 — đạt: 113/113, tsc, eslint, openspec valid, 26/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(dashboard): fit each source model on one row`
## Completion Criteria
Mọi AC đạt trên bản code cuối, có ảnh trước/sau; ponytail-review Ship và review-impl APPROVE trên toàn bộ diff; người dùng nghiệm thu. Sau nghiệm thu, trước commit cuối, chạy `npx --yes @fission-ai/openspec@1.11.0 archive fit-source-model-on-one-row --yes` rồi `npx --yes @fission-ai/openspec@1.11.0 validate --specs`. Deploy là việc riêng, người dùng quyết.
## Progress Log
- 2026-12-26: AgentLegion: c9e83a0b-045e-4032-8dd2-4bb5e473c68a. Worktree inode 308268706, nhánh claude/gon-row-model từ c6da8690c.
- 2026-12-26: Decision: auto — Cổng A: phương án một ô tóm tắt + popover, review-think đồng thuận vòng 1.
- 2026-12-26: Worker implement: tự implement (mặc định auto).
- 2026-12-26: review-plan: APPROVE sau 3 vòng, 6 issue đã sửa. Decision: auto — Cổng B.
- 2026-12-26: Phase 1 — implement xong; 15 ca đỏ trước, 113/113 xanh. Smoke 12/13 trên bản cuối, ca Overview ERR_ABORTED là lỗi nền.
- 2026-12-26: Decision: auto — popover rộng 28rem (thấy đủ 7 effort) và cách mép 16px.
- 2026-12-26: Escape trong khoảng 150ms sau khi chọn option bị danh sách đang đóng nhận; bấm lại là được, chấp nhận.
- 2026-12-26: ponytail-review: 1 mục Có thì tốt, đã sửa. review-impl: APPROVE vòng 2; 2 issue đã sửa, 1 đã bác (effort chứa dấu phẩy: 0/322 trên production) và reviewer rút.
- 2026-12-26: Accepted (user, 2026-12-26): commit, push, deploy ba node, kiểm tra rồi dọn. OpenSpec đã archive.
