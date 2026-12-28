# Context window của model source theo từng model
## Plan schema
loop-plan/v1
## Target
Người dùng: "Model source điều chỉnh context window set theo từng model không dùng config chung như hiện tại. Có thể tăng width modal để hiển thị dễ hơn. Vẫn 1 model 1 row". Trong hộp thoại tạo và sửa model source, mỗi model ID có ô Context Window riêng, nằm trên cùng một dòng với cấu hình reasoning của model đó; hộp thoại rộng hơn. Sửa context của một model không đổi model khác.
## Hướng làm đã duyệt
Hiện trạng: backend đã lưu `contextWindow` theo từng model (`frontend/src/features/model-sources/schemas.ts:8,48`: int dương hoặc null). Form dùng một ô chung: `ModelSourceDraft.contextWindow`, `draftFromSource` đọc từ model đầu, `modelInputsFromForm` gán cùng giá trị cho mọi model, form sửa ghi đè contextWindow của mọi model khi ô chung đổi (`getModelDraftChangeFlags`/`buildModelInputs`).
Hướng (chỉ frontend, review-think đồng thuận sau 2 vòng):
- Draft thêm `contextWindowByModel: Map<string, string>`, bỏ `contextWindow` chung; giữ nguyên `reasoningByModel`.
- Hàng theo-model có 5 cột `Model | Context Window | Reasoning | Supported reasoning efforts | Default reasoning effort`, hàng ngang từ `md` (768px), dưới `md` xếp dọc có nhãn hiện. Hai dialog `sm:max-w-5xl`.
- Kiểm số khi lưu: ô context của model hiện có trong form chỉ được trống hoặc số nguyên dương thuần chữ số (`/^\d+$/`, 1 ≤ n ≤ 2147483647 — cột DB là `Integer`, cùng cận `MAX_MODEL_CONTEXT_WINDOW` ở `app/modules/settings/schemas.py`). Ô của model có sẵn mà chuỗi vẫn bằng chuỗi ban đầu (`numberToInput` của giá trị đã lưu) không bị kiểm và payload giữ nguyên số đã lưu (vd. giá trị > cận đã lưu trên SQLite); form tạo kiểm mọi ID hiện tại. Sai thì một `toast.error` nêu model ID và không gọi API (kể cả khi ô sai nằm ở trang khác). Không lọc ký tự khi gõ (reviewer chứng minh `0` hiện ra nhưng ghi `null`, và con trỏ nhảy).
Thang nhỏ nhất: (1) cần tồn tại: có, người dùng yêu cầu; (2) dùng lại hàng theo-model, `usePagedRows`, `PaginationControls`, `Input`, pattern Map của reasoning, pattern `parseContextWindow` ở `frontend/src/features/settings/components/model-catalogue-settings.tsx`, `toast` (sonner) như `use-model-sources.ts`; (3–4) không thêm thư viện; (5) không một dòng được; (6) code mới tối thiểu ở trên.
## Phạm vi
- Hai hộp thoại tạo và sửa model source, ba locale en/ko/zh-CN, test vitest, browser smoke, OpenSpec change `configure-model-source-context-window-per-model`.
## Ngoài phạm vi
- Backend, API, schema, migration.
- Max Output Tokens, giá, streaming/tools/vision vẫn dùng chung (người dùng chỉ nêu context window).
- Merge, push, port sang fork và deploy production.
## Cố ý không làm
- Nút "áp dụng cho tất cả" context: không ai yêu cầu.
- Trạng thái lỗi theo từng ô, tự chuyển trang, quản lý focus khi số sai: một toast nêu model ID là đủ, draft vẫn giữ nguyên để sửa.
- Đổi model ID trong ô Models làm ID mới có context trống (không mang giá trị của ID cũ) — giống hành vi reasoning hiện có.
- Không đổi parser Max Output Tokens và giá.
## Tệp và symbol
GitNexus impact upstream: `draftFromSource`, `modelInputsFromForm`, `buildModelInputs`, `getModelDraftChangeFlags`, `ModelSourceFormFields` đều LOW, chỉ hai dialog và trang Settings.
- `frontend/src/features/model-sources/components/model-source-form.ts`: `ModelSourceDraft`, `initialModelSourceDraft`, `modelInputsFromForm`, `draftFromSource`; thêm `parseContextWindowInput` (trả `number | null | undefined`: trống → null, sai → undefined) và `invalidContextWindowModel(models, inputs, initialInputs = new Map())` (ID đầu tiên có ô sai, bỏ qua ID có chuỗi bằng `initialInputs.get(id)`).
- `model-source-form-fields.tsx`: bỏ ô Context Window chung; `ModelReasoningFields` thành khối "Per-model settings" 5 cột.
- `model-source-edit-dialog.tsx`: bỏ cờ `contextWindow` khỏi `ModelDraftChangeFlags`/`getModelDraftChangeFlags`; `buildModelInputs` lấy context theo ID; điều kiện gửi `models` so cả context; guard trước submit; `sm:max-w-5xl`.
- `model-source-create-dialog.tsx`: guard trước submit; lọc cả hai Map sau khi tạo thành công từ state mới nhất (không từ snapshot trước `await`), theo tập ID đang có trong form lúc success (`splitModelIds(form.getValues("models"))`), không theo `payload.models`; `sm:max-w-5xl`.
- `modelSourceDraftReducer` (`model-source-form.ts`): nhận thêm patch dạng hàm `(state) => Partial<ModelSourceDraft>` để lọc theo state mới nhất.
- Test: `model-source-edit-dialog.test.tsx`, `model-source-create-dialog.test.tsx`, `model-source-form.test.ts`.
- `frontend/src/i18n/locales/{en,ko,zh-CN}.json`: thêm `modelSources.fields.perModelSettings`, `modelSources.fields.perModelSettingsDescription`, `modelSources.fields.model`, `modelSources.validation.contextWindowInvalid` (có `{{model}}`); bỏ `reasoningEffortsDescription` nếu không còn dùng.
- `frontend/browser-smoke/dashboard.spec.ts`: thêm viewport 768 và kiểm `scrollWidth <= clientWidth` trên scroll region ở CẢ test dialog tạo và test dialog sửa; fixture dialog sửa thêm một model ID dài (~120 ký tự) có reasoning bật; ca mới sửa CHỈ context trang 1 và trang 2 qua API thật.
- `openspec/changes/configure-model-source-context-window-per-model/{proposal,tasks}.md`, `specs/frontend-architecture/spec.md` (ADDED requirement).
## Thay đổi dữ liệu
N/A. Không migration. Context đã lưu chỉ đổi khi người dùng sửa đúng ô của model đó.
## Bất biến
- Payload `models` của PATCH luôn đủ mọi model ID hiện tại (PATCH thay cả danh sách); model không sửa giữ nguyên mọi trường (`displayName: null`, `isEnabled`, giá, capability, metadata).
- Draft khóa theo model ID, nằm trên tầng phân trang: đổi trang không mất.
- Chỉ sửa context (không đổi gì khác) vẫn phải gửi `models`; hoàn tác về giá trị cũ thì không gửi.
- Dialog có đúng một vùng cuộn dọc, footer ngoài vùng cuộn.
## Phân công song song
Làm tuần tự trong phiên này: mọi phần sửa chung vài tệp.
## Kiểm thử và kiểm chứng
Điều kiện trước (worktree mới chưa có `frontend/node_modules`): `make frontend-install` (`bun install --frozen-lockfile`) trước bước test đỏ, để lần đỏ là đỏ do assertion hành vi, không do thiếu dependency.
Từ `frontend/`:
- `TEST_SLOT_NAME="model-sources vitest" ~/.agents/bin/test-slot npx vitest run src/features/model-sources src/i18n`
- `TEST_SLOT_NAME="frontend typecheck" ~/.agents/bin/test-slot bun run typecheck`
- `npx eslint src/features/model-sources browser-smoke/dashboard.spec.ts`
Từ gốc worktree:
- `TEST_SLOT_NAME="dashboard browser smoke" ~/.agents/bin/test-slot make test-dashboard-browser-smoke` (320, 390, 768, 1440)
- `npx --yes @fission-ai/openspec@1.11.0 validate configure-model-source-context-window-per-model --strict` và `… validate --specs`
- Ảnh render thật 1440, 1024, 768, 390 sáng và tối với source nhiều model, scrollWidth không vượt.
Sync spec và archive OpenSpec change: sau nghiệm thu, cùng bước bàn giao.
## Feasibility evidence
- Backend lưu context theo từng model: `app/modules/model_sources/service.py` (create/update từng model), `frontend/src/features/model-sources/schemas.ts:8,48`.
- review-think `review-think-20261228-001`: prototype Tailwind/Chromium 5 cột ở 768px không tràn (cột co giãn 166px), 640px không đủ; mutation spike nhánh PATCH cho thấy bỏ so sánh context làm mất thay đổi chỉ-context; spike ánh xạ ID `a,b,d → b,c,a`.
- Không chạy lại các spike này; AC-3, AC-7, AC-8 kiểm lại trên code thật.
## Capacity
- `usePagedRows` hiển thị 25 dòng/trang (`frontend/src/hooks/use-paged-rows.ts`); phân trang chỉ giới hạn phần hiển thị. Draft (hai Map), guard và payload `models` luôn duyệt TOÀN BỘ ID hiện tại trong ô Models, không cắt theo trang. Chi phí lưu là một lượt duyệt danh sách model của source.
## Completion Criteria
- Mọi AC-1…AC-10 tick có bằng chứng; kịch bản AC-8 (Settings → Models → Edit → sửa context trang 1 và trang 2 → Save → mở lại → GET `/api/model-sources/`) xanh trên API thật; vitest, typecheck, eslint, browser smoke, OpenSpec validate xanh trên bản sau lần sửa cuối; `/ponytail-review` Ship và `/review-impl` APPROVE.
## Rollback
Revert commit; dữ liệu giữ nguyên định dạng nên bản cũ đọc được.
## Tài liệu chức năng
N/A theo mẫu docs/chuc-nang: repo dùng OpenSpec làm SSOT, hành vi ghi ở delta spec `frontend-architecture`; `docs/` chưa mô tả form model source.
## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: payload PATCH thay cả danh sách `models` (mất context hoặc metadata của model không sửa), guard số chặn đúng ca sai ở trang khác, bố cục 5 cột không tràn ngang ở 768.
## Plan Review
APPROVE (review-plan review-plan-20261228-001, 2026-12-28)
## Phase 1: Context window theo từng model
### Goal
Mỗi model giữ context window riêng từ lúc mở form tới lúc lưu, trong hộp thoại rộng hơn, một model một dòng.
### Các bước
1. Viết OpenSpec change: ADDED requirement `Model-source per-model context window editor` với scenario: prefill từng model; sửa một model chỉ đổi model đó; xóa ô gửi `null`; hoàn tác không gửi `models`; số sai chặn lưu và nêu model; danh sách dài sửa qua hai trang.
2. `make frontend-install`; viết test trước, thấy đỏ đúng assertion hành vi.
3. `model-source-form.ts`: `contextWindowByModel` thay `contextWindow`; `draftFromSource` nạp theo model (`numberToInput`); `parseContextWindowInput`; `invalidContextWindowModel(splitModelIds(values.models), draft)`; `modelInputsFromForm` dùng `parseContextWindowInput(map.get(model) ?? "") ?? null`.
4. Hộp thoại sửa: bỏ cờ chung; `buildModelInputs` lấy context theo ID (chuỗi bằng chuỗi ban đầu → giữ số đã lưu, khác → `parseContextWindowInput`); guard truyền `initialInputs` = `draftFromSource(source).contextWindowByModel`; điều kiện gửi `models` thêm `model.contextWindow !== existing?.contextWindow` cho model có sẵn; guard trước khi dựng payload; `sm:max-w-5xl`.
5. Hộp thoại tạo: guard; sau khi tạo thành công lọc cả `reasoningByModel` và `contextWindowByModel` bằng `updateDraft((current) => …)` (reducer nhận patch dạng hàm), tập ID giữ lại lấy từ `form.getValues("models")` lúc success; `sm:max-w-5xl`.
6. Form: bỏ ô context chung (Max Output Tokens ở lại). Khối "Per-model settings" với mô tả; header sticky 5 cột từ md; mỗi dòng: tên model | Input context (aria-label `Context Window: <model>`, `inputMode="numeric"`) | Checkbox (aria-label `Reasoning: <model>`, nhãn "Reasoning" chỉ hiện dưới md) | Input efforts | Select default (hai ô sau chỉ hiện khi bật reasoning). Dưới md: context có nhãn hiện. Chiều cao control đồng bộ `h-9`.
7. Ba locale; browser smoke (768 + scrollWidth; ca context 26 model qua hai trang).
### Acceptance criteria
- [x] AC-1: Mở form sửa với hai model có context khác nhau thì mỗi dòng hiện đúng giá trị của model đó — chứng minh bằng test trong `model-source-edit-dialog.test.tsx` — đạt: test prefill từng model, 28/12
- [x] AC-2: Sửa CHỈ context của một model thì payload có `models` đủ mọi model, chỉ model đó đổi context, các model khác giữ nguyên mọi trường; xóa ô gửi `null`; hoàn tác về giá trị cũ thì không có `models` — chứng minh bằng test trong `model-source-edit-dialog.test.tsx` — đạt: 3 test (sửa một model, xóa → null, hoàn tác không gửi models), 28/12
- [x] AC-3: Source `a=32768, b=4096, d=2048`, sửa `b=8192`, đổi danh sách thành `b, c, a` thì payload context là `[8192, null, 32768]` — chứng minh bằng test trong `model-source-edit-dialog.test.tsx` — đạt: test `b, c, a` → [8192, null, 32768], 28/12
- [x] AC-4: Form tạo gửi context riêng từng model (một dòng trống → null); tạo thành công thì lọc cả hai Map theo state mới nhất (trong lúc request chờ: sửa context của ID đã gửi, hoặc thêm ID mới và nhập context/reasoning cho nó, thì sau success vẫn giữ giá trị mới), tạo lỗi thì giữ draft — chứng minh bằng `model-source-create-dialog.test.tsx` (Promise điều khiển được) — đạt: 2 test cũ + 2 test mới (context riêng, sửa/thêm ID khi request chờ); gỡ thử lọc theo snapshot làm test đỏ, 28/12
- [x] AC-5: Ô context nhập `0`, `32,768`, `128k` hoặc `2147483648` (kể cả ở trang 2 khi đang đứng trang 1) thì không gọi submit và hiện toast nêu model ID; `2147483647` lưu được; sửa lại hoặc bỏ model đó thì lưu được; form sửa: (A) model `a` đã lưu `2147483648`, chỉ sửa `b` thì lưu được và `a` giữ `2147483648`; (B) `a` từ `2147483647` sửa thành `2147483648` thì bị chặn — chứng minh bằng test trong thư mục `model-sources` — đạt: 4 test (trang 2, `0`, `2147483648` mới bị chặn, giá trị cũ ngoài cận giữ nguyên); gỡ thử cận/ngoại lệ đều làm test đỏ, 28/12
- [x] AC-6: Vitest, typecheck và eslint đạt — chứng minh bằng ba lệnh đầu ở mục Kiểm thử và kiểm chứng — đạt: vitest 45/45, tsc và eslint sạch, 28/12
- [x] AC-7: Hai hộp thoại có đúng một phần tử cuộn dọc, nút lưu trong khung nhìn, scroll region `scrollWidth <= clientWidth` (dialog sửa có model ID dài, reasoning bật) ở 320, 390, 768, 1440 — chứng minh bằng `make test-dashboard-browser-smoke` — đạt: smoke 10/10, scrollWidth ≤ clientWidth ở 320/390/768/1440 cả hai dialog, 28/12
- [x] AC-8: Kịch bản API thật: source 26 model, sửa CHỈ context một dòng trang 1 và một dòng trang 2, lưu, mở lại thì cả hai còn và 24 model khác không đổi — chứng minh bằng ca mới trong `browser-smoke/dashboard.spec.ts` — đạt: ca `context windows are saved per model across pages`, 28/12
- [x] AC-9: Một model một dòng ở ≥ 768px, đọc rõ, không tràn ngang ở desktop, tablet, mobile, sáng và tối — chứng minh bằng ảnh render thật — đạt: ảnh 1440/1024/768/390 sáng và tối, scrollWidth không vượt, 28/12
- [x] AC-10: OpenSpec change hợp lệ — chứng minh bằng `validate configure-model-source-context-window-per-model --strict` và `validate --specs` — đạt: change valid --strict; --specs 67/67, 28/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(dashboard): configure model source context window per model`
## Progress Log
- 2026-12-28: AgentLegion: 5143a4cc-21b3-4238-8ec2-40b3a288e4c7
- 2026-12-28: Worktree `/Users/nhdong1993/Coding/worktrees/codex-lb/context-window-theo-model` (inode 325233327), nhánh `claude/context-window-theo-model`, từ main ee9afbb9f.
- 2026-12-28: review-think: đồng thuận sau 2 vòng (5 cột, md, sm:max-w-5xl; guard khi lưu thay cho lọc ký tự).
- 2026-12-28: Decision: auto — Cổng A theo hướng chỉ frontend, Map context theo model; reviewer đồng thuận, impact LOW, không đổi API.
- 2026-12-28: review-plan vòng 1: REVISE, 5 issue đã sửa (cận 2147483647, lọc Map theo state mới nhất, smoke dialog sửa 768 + tràn ngang, cài dependency trước test đỏ, Feasibility/Capacity/Completion).
- 2026-12-28: review-plan vòng 2: REVISE, 2 issue đã sửa (guard bỏ qua ô không đổi so với giá trị ban đầu và giữ số đã lưu; lọc Map theo ID đang có trong form lúc success).
- 2026-12-28: review-plan: APPROVE sau 3 vòng, 7 issue đã sửa, 0 bác.
- 2026-12-28: Decision: auto — Cổng B, plan được APPROVE, không chạm điểm quan trọng (không đổi API/schema/dữ liệu).
- 2026-12-28: Worker implement: tự implement (mặc định auto).
- 2026-12-28: Phase 1 — implement xong. 11 test mới đỏ trên code HEAD (thiếu ô context theo model), xanh 45/45; gỡ thử 4 nhánh logic (lọc theo snapshot, so context khi quyết định gửi models, ngoại lệ giá trị cũ, cận trên) đều làm test đỏ.
- 2026-12-28: Phase 1 — lệch plan nhỏ (Decision: auto): dialog dùng `sm:max-w-[min(64rem,calc(100%-2rem))]` thay `sm:max-w-5xl` vì class sau xóa lề 1rem ở 768–1024 (thấy trên ảnh); cột cố định `7rem 4.5rem … 9rem` + `gap-2` để ô effort không cắt chữ ở 768. Header cột Model dùng lại key `settings.modelCatalogue.table.model`.
- 2026-12-28: Tài nguyên test: server smoke/ảnh và DB tạm do harness `tempfile` tự dọn; spec ảnh tạm `frontend/browser-smoke/shots.{config,spec}.ts` đã xóa; ảnh ở scratchpad. Còn worktree (gồm node_modules, app/static build).
- 2026-12-28: Tài liệu chức năng: OpenSpec change `configure-model-source-context-window-per-model`; sync và archive sau nghiệm thu.
- 2026-12-28: ponytail-review: Ship ở lượt 2 (lượt 1: 1 Nên sửa — assert toast quá lỏng, đã sửa).
- 2026-12-28: review-impl: APPROVE sau 2 vòng; 2 issue test đã sửa (AC-2 so `toStrictEqual`, thêm test lọc context sau tạo lỗi/thành công), 1 issue bác và reviewer rút: model ID chứa dấu phẩy bị tách là lỗi có sẵn trên HEAD (spike: chỉ đổi tên source đã tách `local-coder,fp8`), ngoài phạm vi.
- 2026-12-28: detect_changes: risk low, 0 process; không có `shortcut:` mới. Bằng chứng cuối: vitest 46/46, tsc 0, eslint 0 (sau sửa test); smoke 10/10 và ảnh trên bản code sản phẩm cuối.
- 2026-12-28: Accepted (user, 2026-12-28)
- 2026-12-28: OpenSpec change đã sync vào spec chính và archive.
