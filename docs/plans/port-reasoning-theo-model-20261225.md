# Port sang production: reasoning theo từng dòng model
## Plan schema
loop-plan/v1
## Target
Trên nhánh production `feature/multi-file-account-import`, trình sửa model source cấu hình reasoning riêng cho từng model alias. Sửa một model không đổi model khác. Đây là bản tương ứng của main `a8bf6d8b4`.
## Hướng làm đã duyệt
Không cherry-pick được: nhánh này đã có trình sửa theo dòng (`model-rows-editor.tsx`: bật, Model ID, upstream model, Sub-agents, Fast) nhưng reasoning vẫn là một draft chung, với ba trạng thái Auto (không có `supports_reasoning`), On (`true`), Off (`false`).
Hướng: đưa reasoning thành trường của `ModelRow` như `subagentsAllowed` và `fastMode`. Thêm cột Reasoning (select Auto/On/Off); khi On, dòng đó có thêm một hàng phụ gồm ô effort và default.
Dữ liệu production (đọc 25/12): 63 model ở 8 source; `hole-d2` có 9 model với 3 bộ effort, 7 model dùng level dạng object có `description`.
## Phạm vi
- Form tạo và sửa ở `frontend/src/features/model-sources/components`, ba locale (en, ko, zh-CN; `vi` chỉ phục vụ `/key-dashboard`), test, browser smoke, OpenSpec.
## Ngoài phạm vi
- Backend, API, migration. Context, giá, vision, tool forwarding vẫn theo source.
- Fast và Sub-agents của model mới thêm giữ như hiện tại.
- Hộp thoại tạo giữ dữ liệu sau khi tạo xong (hành vi có sẵn).
- Push và deploy: hỏi người dùng sau review.
## Cố ý không làm
- Nút áp dụng cho tất cả. Model mới lấy sẵn reasoning khi mọi dòng hiện có giống nhau, nên thêm model không phải nhập lại.
- Dấu phẩy trong tên effort: dòng không sửa vẫn giữ nguyên metadata.
## Bất biến
- Dòng không sửa reasoning giữ nguyên các khóa reasoning đã lưu, kể cả `description`.
- Đổi tên Model ID giữ cấu hình vì trường nằm trên dòng, `originModel` không đổi.
- Dòng dán lấy reasoning theo thứ tự như `buildModelInputs`: model đã lưu trùng Model ID; dòng hiện có tên là `target`; model đã lưu tên là `target`; reasoning chung của các dòng; Auto. Nhờ vậy xóa hoặc đổi tên `target` trước khi dán không làm mất cấu hình.
- Dòng thêm bằng nút lấy reasoning chung hoặc Auto; gõ upstream sau đó không đổi reasoning, dòng lưu đúng thứ nó đang hiện.
- Một luật so sánh `reasoningKey` cho lưu, `rowSignature` và "mọi dòng giống nhau": so trạng thái, chỉ khi On mới so danh sách effort đã tách và default đã chọn.
## Tệp và symbol
- `model-source-form.ts`: thêm `RowReasoning = { state: "auto" | "on" | "off"; effortsInput; defaultEffort }` vào `ModelRow` và schema; `newModelRow`, `bulkModelRows`, `modelRowsFromSource`, `mergeReasoningMetadata`, `modelInputsFromForm`, `parseReasoningMetadata`; bỏ các trường reasoning khỏi `ModelSourceDraft`, reducer, `draftFromSource`.
- `model-source-edit-dialog.tsx`: `buildModelInputs`, `rowSignature`, cờ thay đổi, `newRowChangeFlags`.
- `model-rows-editor.tsx`, `model-source-form-fields.tsx`.
- Test ba tệp có sẵn, `frontend/browser-smoke/dashboard.spec.ts`.
- `openspec/changes/configure-source-reasoning-per-row/`: MODIFIED requirement `Model-source reasoning metadata editor` trong `frontend-architecture` (Auto/On/Off theo dòng, khung cuộn giới hạn, luật kế thừa của dòng mới); bỏ chữ "reasoning" khỏi danh sách thiết lập theo source trong delta của `redesign-source-model-editor`.
## Thay đổi dữ liệu
N/A. Không migration; metadata chỉ đổi khi người dùng sửa đúng dòng đó.
## Phân công song song
Làm tuần tự trong phiên này.
## Kiểm thử và kiểm chứng
Từ `frontend/`:
- `~/.agents/bin/test-slot npx vitest run src/features/model-sources src/i18n`
- `~/.agents/bin/test-slot bun run typecheck`; `npx eslint src/features/model-sources browser-smoke/dashboard.spec.ts`
Từ gốc worktree:
- `~/.agents/bin/test-slot make test-dashboard-browser-smoke`
- `npx --yes @fission-ai/openspec@1.11.0 validate configure-source-reasoning-per-row --strict` và cùng lệnh cho `redesign-source-model-editor`
- Ảnh render thật 1440, 768, 390, sáng và tối.
## Rollback
Revert commit và deploy lại `2f49cfd12`. Định dạng metadata không đổi nên bản cũ đọc được.
## Tài liệu chức năng
OpenSpec change ở trên (repo dùng OpenSpec làm SSOT).
## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: không mất `description` và khóa lạ của model production, kế thừa của dòng mới và alias.
## Plan Review
APPROVE (review-plan review-plan-20261225-001, 2026-12-25)
## Phase 1: Reasoning theo dòng trên nhánh production
### Goal
Mỗi dòng model giữ và lưu reasoning riêng.
### Các bước
1. OpenSpec change, rồi test đỏ.
2. `model-source-form.ts`:
   - `rowReasoningFromMetadata` trả đúng thứ đã lưu: On chưa khai báo level thì ô trống; `defaultEffort` giữ nguyên chuỗi đã lưu.
   - Khi gõ danh sách effort không đổi `defaultEffort` đã chọn. Select hiện effort khớp với default theo cách của catalog (cắt khoảng trắng, không phân biệt hoa thường), không khớp thì để trống; `onValueChange` bỏ qua giá trị rỗng mà Radix tự gửi. Khi lưu dòng có thay đổi mà default không khớp thì ghi effort đầu tiên.
   - `mergeReasoningMetadata(existing, reasoning)`: khi `reasoningKey` của dòng bằng của thứ đã lưu thì trả nguyên chuỗi cũ. Auto xóa ba khóa; Off ghi `supports_reasoning: false` và xóa level; On ghi level (giữ object cũ của effort còn lại) và default đã chuẩn hóa.
   - `newModelRow` nhận reasoning; dòng mới lấy theo mục Bất biến. Model đã lưu đọc từ `defaultValues` của form.
3. Dialog sửa: `rowSignature` gồm `reasoningKey`; bỏ cờ reasoning chung; luôn gộp reasoning theo dòng.
4. Giao diện: cột Reasoning; hàng phụ khi On với ô effort và select default, nhãn truy cập kèm tên model; lần đầu chọn On mà chưa có effort thì điền low, medium, high và medium. Khung danh sách cao tối đa `min(50dvh, 28rem)`. Bỏ ô Reasoning chung, gợi ý và nút Reset to Auto của nó, cùng khóa dịch không còn dùng.
### Acceptance criteria
- [x] AC-1: Mỗi dòng hiện đúng trạng thái, effort và default của model đó; model chưa lưu default thì select trống và chọn effort đầu tiên vẫn lưu được — chứng minh bằng test `model-source-edit-dialog.test.tsx` — đạt: 2 test, 25/12
- [x] AC-2: Sửa reasoning một dòng thì metadata model khác không đổi, `description` của effort giữ lại còn nguyên — chứng minh bằng test `model-source-edit-dialog.test.tsx` — đạt: test sửa một dòng + smoke, 25/12
- [x] AC-3: Auto xóa khóa reasoning, Off ghi `supports_reasoning: false`, khóa khác giữ nguyên; Auto → On → Auto, gõ nhầm rồi sửa lại ô effort, và xóa hết rồi gõ lại như cũ, đều không gửi `models` và giữ default (On chưa khai báo level → Off → On thì điền lại mặc định, là ngoại lệ có chủ đích) — chứng minh bằng test trong thư mục `model-sources` — đạt: test merge, Auto, gõ nhầm, gõ lại, 25/12
- [x] AC-4: Đổi tên Model ID giữ reasoning; dòng mới lấy reasoning chung khi mọi dòng giống nhau, không thì Auto; alias dán lấy của target, kể cả khi target đã bị xóa hoặc đổi tên trong form — chứng minh bằng test trong thư mục `model-sources` — đạt: test alias ×3, dòng mới; smoke, 25/12
- [x] AC-5: Vitest, typecheck, eslint đạt — chứng minh bằng ba lệnh đầu ở mục Kiểm thử và kiểm chứng — đạt: 112/112, tsc và eslint sạch, 25/12
- [x] AC-6: Lưu qua API thật rồi mở lại còn đúng reasoning của từng dòng — chứng minh bằng ca browser smoke — đạt: ca `the model source editor saves reasoning per model`, 25/12
- [x] AC-7: Đọc rõ, không tràn hộp thoại ở 1440, 768, 390, sáng và tối — chứng minh bằng ảnh render thật — đạt: ảnh 1440/768/390 sáng và tối, 25/12
- [x] AC-8: Hai OpenSpec change hợp lệ — chứng minh bằng hai lệnh validate ở trên — đạt: cả hai valid, 25/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(dashboard): configure model source reasoning per model`
## Progress Log
- 2026-12-25: AgentLegion: 9f9aa2aa-a724-4f6e-bfac-f6812b6ffcaa
- 2026-12-25: Worktree `/Users/nhdong1993/Coding/worktrees/codex-lb/port-reasoning-theo-model` (inode 301548136), nhánh `claude/port-reasoning-theo-model`, từ 2f49cfd12.
- 2026-12-25: Decision: auto — đặt reasoning thành cột của dòng model, theo mẫu Sub-agents và Fast sẵn có; người dùng yêu cầu port và sẽ duyệt trước khi deploy.
- 2026-12-25: Worker implement: tự implement (mặc định auto).
- 2026-12-25: review-plan: APPROVE sau 3 vòng, 5 issue đã sửa. Decision: auto — Cổng B.
- 2026-12-25: Phase 1 — implement xong, test đỏ trước (18 ca), xanh 112/112; gỡ thử 4 phần logic đều đỏ.
- 2026-12-25: Lỗi nền: smoke "the built dashboard accepts real backend responses" đỏ cả trên 2f49cfd12 (ERR_ABORTED /api/dashboard/overview).
- 2026-12-25: ponytail-review: Ship lượt 1. review-impl: APPROVE vòng 1, 0 issue.
- 2026-12-25: Accepted (user, 2026-12-25): yêu cầu commit và push trước, deploy chung với task khác sau.
- 2026-12-25: Đã deploy trong 55a4bd0b5 (do phiên "Tắt code mode trong lệnh install Codex"); ba node healthy, bản build có form mới. Chưa thử thao tác form trên production.
- 2026-12-25: OpenSpec change đã sync và archive.
