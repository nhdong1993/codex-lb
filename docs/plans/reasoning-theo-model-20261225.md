# Reasoning efforts của model source theo từng model
## Plan schema
loop-plan/v1
## Target
Người dùng: "Supported reasoning efforts của model source đổi lại config theo từng model alias". Trong hộp thoại tạo và sửa model source, mỗi model ID có công tắc Reasoning, danh sách effort và effort mặc định riêng. Sửa một model không đổi model khác.
## Hướng làm đã duyệt
Hiện trạng: `raw_metadata_json` đã lưu theo từng model và catalog/proxy đọc theo từng model (`app/modules/model_sources/catalog.py`). Lỗi ở form: `draftFromSource` lấy metadata của model đầu tiên, `buildModelInputs` và `modelInputsFromForm` ghi một draft chung lên mọi model.
Hướng: chỉ sửa frontend. Draft reasoning nằm trong `Map` theo model ID; form hiện một dòng cho mỗi model ID thay cho công tắc và ô nhập chung. Đồng thuận với reviewer (review-think, 2 vòng).
Thang nhỏ nhất: cần tồn tại (được yêu cầu); dùng lại `mergeReasoningMetadata`, `parseReasoningMetadata`, `usePagedRows`, `PaginationControls`, `Checkbox`, `Input`, `Select`; không thêm dependency.
## Phạm vi
- Hộp thoại tạo và sửa model source; ba locale en, ko, zh-CN; test; browser smoke; OpenSpec change `configure-model-source-reasoning-per-model`.
## Ngoài phạm vi
- Backend, API, schema. Context, giá, tools, vision vẫn dùng chung như cũ.
- Reset toàn form tạo sau khi tạo xong; kiểm model ID trùng/rỗng ở form (đều là hành vi có sẵn).
- Merge, push, port sang fork và deploy production.
## Cố ý không làm
- Nút "áp dụng cho tất cả": không ai yêu cầu; có thể dán cùng chuỗi effort vào từng dòng.
- Xử lý dấu phẩy nằm trong model ID hoặc tên effort: ô Models và ô effort vốn tách bằng dấu phẩy từ trước; dòng không sửa vẫn giữ nguyên metadata.
- Khung cuộn riêng cho danh sách: spec `fix-compact-model-source-dialogs` buộc mỗi hộp thoại có đúng một vùng cuộn. Thay bằng tiêu đề cột sticky trong vùng cuộn của form và phân trang trên 25 dòng.
## Tệp và symbol
GitNexus impact của các symbol dưới: LOW, chỉ hai hộp thoại và trang Settings.
- `frontend/src/features/model-sources/components/model-source-form.ts`: `ModelSourceDraft`, `initialModelSourceDraft`, `mergeReasoningMetadata`, `modelInputsFromForm`, `parseReasoningMetadata`, `draftFromSource`; thêm `ReasoningDraft`, `reasoningMetadataForModel`, `splitModelIds`; xóa `rawMetadataByModel`, `enabledByModel` và hai tham số `existing…` không nơi nào dùng.
- `model-source-form-fields.tsx`, `model-source-edit-dialog.tsx`, `model-source-create-dialog.tsx` cùng thư mục.
- `model-source-form.test.ts`, `model-source-edit-dialog.test.tsx`, thêm `model-source-create-dialog.test.tsx`.
- `frontend/src/i18n/locales/{en,ko,zh-CN}.json`: sửa `modelSources.fields.reasoningEffortsDescription`.
- `frontend/browser-smoke/dashboard.spec.ts`: selector reasoning và fixture dùng sai khóa `reasoning_efforts`.
- `openspec/changes/configure-model-source-reasoning-per-model/{proposal,tasks}.md`, `specs/frontend-architecture/spec.md`.
## Thay đổi dữ liệu
N/A. Không migration. Metadata đã lưu chỉ đổi khi người dùng sửa đúng dòng model đó.
## Bất biến
- Draft khóa theo đúng model ID và nằm trên tầng phân trang, nên đổi trang không mất.
- Payload `models` luôn đủ mọi model; model không sửa giữ nguyên mọi trường ghi được.
- Phân trang trên 25 dòng (`usePagedRows`); chi phí lưu là một lượt duyệt danh sách model của source.
## Phân công song song
Làm tuần tự trong phiên này: mọi phần sửa chung vài tệp.
## Kiểm thử và kiểm chứng
Từ `frontend/`:
- `~/.agents/bin/test-slot npx vitest run src/features/model-sources src/i18n`
- `~/.agents/bin/test-slot bun run typecheck`
- `npx eslint src/features/model-sources browser-smoke/dashboard.spec.ts`
Từ gốc worktree:
- `~/.agents/bin/test-slot make test-dashboard-browser-smoke` (320, 390, 1440)
- `npx --yes @fission-ai/openspec@1.11.0 validate configure-model-source-reasoning-per-model --strict` và `… validate --specs`
- Ảnh render thật desktop, tablet, mobile, sáng và tối, với source nhiều model.
Sync spec và archive OpenSpec change: làm sau khi nghiệm thu, cùng bước bàn giao.
## Rollback
Revert commit; dữ liệu giữ nguyên định dạng cũ nên bản cũ đọc được.
## Tài liệu chức năng
N/A theo mẫu docs/chuc-nang: repo dùng OpenSpec làm SSOT, hành vi ghi ở delta spec `frontend-architecture`. `docs/` chưa mô tả form model source.
## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: mất metadata của model không sửa, payload PATCH thay cả danh sách `models`.
## Plan Review
APPROVE (review-plan review-plan-20261225-001, 2026-12-25)
## Phase 1: Reasoning theo từng model
### Goal
Mỗi model giữ cấu hình reasoning riêng từ lúc mở form tới lúc lưu.
### Các bước
1. Viết OpenSpec change: MODIFIED requirement `Model-source reasoning metadata editor`, giữ ba scenario cũ (điều chỉnh theo dòng model), thêm scenario: model có effort khác nhau; sửa một dòng giữ nguyên metadata dòng khác; model bật reasoning mà chưa khai báo level hiện danh sách trống; danh sách dài phân trang trong một vùng cuộn.
2. Viết test trước và thấy đỏ.
3. `model-source-form.ts`:
   - `ReasoningDraft = { supportsReasoning, effortsInput, defaultEffort }`; danh sách effort suy ra từ `parseReasoningEffortsInput(effortsInput)`. `ModelSourceDraft.reasoningByModel: Map<string, ReasoningDraft>` thay bốn trường cũ.
   - `draftFromSource` nạp Map từ metadata của từng model. `parseReasoningMetadata` trả đúng thứ đã lưu: không tự bịa low/medium/high khi chưa khai báo, default được so với danh sách theo cách của catalog (cắt khoảng trắng, không phân biệt hoa thường) và hiện theo cách viết trong danh sách; không khớp thì để trống. Khi sửa danh sách hoặc lưu, default không còn khớp thì thành effort đầu tiên.
   - `mergeReasoningMetadata` giữ object level cũ (có `description`) cho effort còn trong danh sách.
   - `reasoningMetadataForModel(existingRaw, draft)`: trả nguyên chuỗi cũ khi draft không khác metadata đã lưu. So sánh công tắc; nếu cả hai đều bật thì so danh sách effort đã tách và default. Khác thì trả kết quả merge.
   - `splitModelIds` dùng chung cho form, tạo và sửa.
4. Hộp thoại sửa: bỏ cờ `supportsReasoning`; `models` chỉ có trong payload khi danh sách ID đổi, trường chung đổi, hoặc metadata của ít nhất một model hiện có đổi. Luôn gửi đủ mọi model vì PATCH thay cả danh sách, và giữ `displayName: null` của model có sẵn (hiện bị ghi đè bằng model ID).
5. Hộp thoại tạo: sau khi tạo thành công, bỏ khỏi Map các ID không nằm trong source vừa tạo.
6. Form: bỏ Reasoning khỏi lưới capability. Khối "Supported reasoning efforts" có mô tả và một dòng cho mỗi model ID không trùng: công tắc + tên model, ô effort, select default (hai ô sau chỉ hiện khi bật). Bật dòng chưa có effort thì điền low, medium, high và default medium. Nhãn truy cập kèm tên model. Desktop một hàng ba cột, mobile xếp dọc.
7. Sửa ba locale và browser smoke: điền model ID trước khi bật reasoning, đếm phần tử cuộn dọc thật trong hộp thoại (phải bằng 1), và kịch bản sửa source 26 model qua API thật.
### Acceptance criteria
- [x] AC-1: Mở form sửa với hai model có effort khác nhau thì mỗi dòng hiện đúng giá trị của model đó — chứng minh bằng test trong `model-source-edit-dialog.test.tsx` — đạt: test prefill từng model, 25/12
- [x] AC-2: Sửa effort hoặc tắt reasoning của một model thì payload chỉ đổi metadata model đó, chuỗi metadata model khác giữ nguyên từng ký tự, payload vẫn đủ mọi model, và model tắt có `displayName: null` không đổi trường nào — chứng minh bằng test trong `model-source-edit-dialog.test.tsx` — đạt: 3 test (sửa một dòng, tắt một dòng, giữ chuỗi có dấu phẩy); smoke kiểm 24 model còn lại, 25/12
- [x] AC-3: Bật rồi tắt lại, hoặc chỉ sửa trường của source, thì payload không có `models` — chứng minh bằng test trong `model-source-edit-dialog.test.tsx` — đạt: 2 test, 25/12
- [x] AC-4: Form tạo gửi reasoning riêng cho từng model; model đã xóa trước khi tạo không mang cấu hình cũ sang lần tạo sau, còn tạo lỗi thì giữ nguyên draft — chứng minh bằng `model-source-create-dialog.test.tsx` — đạt: 3 test form tạo, 25/12
- [x] AC-5: Default khác hoa thường với danh sách (`HIGH` và `high`) vẫn được nhận; đổi default giữ `description` của level dạng object; model bật reasoning chưa khai báo level hiện ô trống — chứng minh bằng test trong thư mục `model-sources` — đạt: 2 test, 25/12
- [x] AC-6: Vitest, typecheck và eslint đạt — chứng minh bằng ba lệnh đầu ở mục Kiểm thử và kiểm chứng — đạt: 34/34, tsc và eslint sạch, 25/12
- [x] AC-7: Hai hộp thoại có đúng một phần tử cuộn dọc và nút lưu trong khung nhìn ở 320, 390, 1440 — chứng minh bằng `~/.agents/bin/test-slot make test-dashboard-browser-smoke` — đạt: smoke 9/9, đếm vùng cuộn = 1, 25/12
- [x] AC-8: Không tràn ngang, đọc rõ ở desktop, tablet, mobile, nền sáng và tối — chứng minh bằng ảnh render thật — đạt: ảnh 1440/768/390/320 sáng và tối, scrollWidth không vượt, 25/12
- [x] AC-9: OpenSpec change hợp lệ — chứng minh bằng `npx --yes @fission-ai/openspec@1.11.0 validate configure-model-source-reasoning-per-model --strict` — đạt: valid; --specs 67/67, 25/12
- [x] AC-10: Kịch bản trọn vẹn với API thật: source 26 model, sửa một dòng ở trang 1 và một dòng ở trang 2, quay lại trang 1, lưu, mở lại thì cả hai thay đổi còn và model khác không đổi — chứng minh bằng ca mới trong `browser-smoke/dashboard.spec.ts` — đạt: ca `reasoning efforts are saved per model across pages`, 25/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(dashboard): configure model source reasoning per model`
## Progress Log
- 2026-12-25: AgentLegion: 9f9aa2aa-a724-4f6e-bfac-f6812b6ffcaa
- 2026-12-25: Worktree `/Users/nhdong1993/Coding/worktrees/codex-lb/reasoning-theo-model` (inode 300643951), nhánh `claude/reasoning-theo-model`, từ main 4a7684e6c.
- 2026-12-25: review-think: đồng thuận sau 2 vòng.
- 2026-12-25: Decision: auto — Cổng A theo hướng form theo từng model, chỉ frontend; reviewer đồng thuận, impact LOW, không đổi API.
- 2026-12-25: review-plan: APPROVE sau 2 vòng, 5 issue đã sửa, 1 issue bác (dấu phẩy trong ID) và reviewer đã rút.
- 2026-12-25: Decision: auto — Cổng B, plan được APPROVE và không chạm điểm quan trọng.
- 2026-12-25: Worker implement: tự implement (mặc định auto).
- 2026-12-25: Phase 1 — implement xong. Test đỏ trước (11 ca), xanh 34/34; gỡ thử 4 phần logic đều làm test đỏ.
- 2026-12-25: Phase 1 — lệch plan: form tạo bắt lỗi submit như form sửa (cần cho ca tạo lỗi của AC-4).
- 2026-12-25: ponytail-review: Ship ở lượt 1. review-impl: APPROVE sau 2 vòng, 1 issue thấp đã sửa (so sánh effort có dấu phẩy).
- 2026-12-25: Tài liệu chức năng: OpenSpec change `configure-model-source-reasoning-per-model`; sync và archive sau nghiệm thu.
- 2026-12-25: Tài nguyên test: server smoke và DB tạm do harness tự dọn; còn worktree (gồm node_modules, .venv).
- 2026-12-25: Accepted (user, 2026-12-25)
- 2026-12-25: OpenSpec change đã sync vào spec chính và archive.
