# Context window theo từng model trên nhánh production
## Plan schema
loop-plan/v1
## Target
Production (nhánh fork `feature/multi-file-account-import`) chưa cấu hình được context window theo từng model: editor chỉ có một ô Context Window chung cho cả source. Người dùng muốn mỗi dòng model trong bảng có ô context window riêng (vẫn một model một dòng, dialog đủ rộng để dễ nhìn), và lưu đúng giá trị từng model.

## Hướng làm đã duyệt
Phương án A, đồng thuận `/review-think` (`review-think-20261228-001`, 3 vòng, consensus): context window thành trường của từng `ModelRow`, cột riêng trong `ModelRowsEditor`; bỏ ô chung, `ModelSourceDraft.contextWindow` và cờ `contextWindow` của edit dialog. Seed một lần lúc tạo dòng (hiện ngay trong ô), lưu đúng giá trị đang hiện, không fallback ẩn lúc lưu.

## Phạm vi
- `ModelRow.contextWindow: string` + Zod theo dòng dùng `parseContextWindowInput` (trim; chỉ chữ số thập phân; 1..2147483647; rỗng → null; sai → undefined → lỗi `modelSources.validation.contextWindowInvalid` dưới ô, chặn submit).
- `modelRowsFromSource` nạp `model.contextWindow` từng model; `newModelRow` nhận context seed; Add thủ công seed giá trị chung hợp lệ khi mọi dòng có cùng giá trị đã chuẩn hóa, không thì rỗng; `bulkModelRows` seed theo model đã lưu khớp ID, rồi dòng/model khớp upstream target (cùng chuỗi tìm `source` của reasoning), rồi giá trị chung, rồi rỗng.
- Lưu: create (`modelInputsFromForm`) và edit (`buildModelInputs`) gửi `parseContextWindowInput(row.contextWindow) ?? null` cho từng dòng; `rowSignature` thêm giá trị đã chuẩn hóa.
- Paste: chỉ `remove(blankRows)` khi `added.length > 0`.
- Submit có lỗi ở `models` thì `ModelRowsEditor` xóa bộ lọc để mọi lỗi dòng hiện ra.
- Cột "Context window" sau Upstream model: `aria-label` theo model (`modelSources.models.contextWindowAria`), `inputMode="numeric"`, placeholder ngắn, padding ngang gọn (`px-1`) để `2147483647` hiện trọn không cuộn trong ô; hint amber chung `modelSources.fields.contextWindowDefault` dưới bảng khi còn dòng bật mà ô trống (đáp ứng delta `warn-default-source-context-window`, chỉ xét dòng bật). Sửa nội dung key này ở ba locale cho đúng nghĩa ô trống: bỏ override của trường này cho model đó; metadata của model (`context_window`/`max_context_window`) vẫn có thể quyết định, rồi tới registry khớp, cuối cùng mặc định {{tokens}} token.
- Dialog create/edit `sm:max-w-[min(64rem,calc(100%-2rem))]`; bảng `min-w` ~47.5rem; cột context ~7rem; dòng bình thường vẫn cao 48px.
- i18n en/ko/zh-CN (vi chỉ dành cho key dashboard, fallback en).
- OpenSpec change `configure-source-context-window-per-model`: ADDED requirement trong `model-source-routing`.

## Ngoài phạm vi
- Backend/API/schema/migration (đã lưu theo model, `ge=1`, cột Integer).
- Nhánh `main` (đã có tính năng ở c85b32ee9).
- Lỗi có sẵn: `buildModelInputs` chuẩn hóa lại `displayName`/`rawMetadataJson` của dòng không sửa mỗi khi gửi `models` (có từ `c81a30ff4e`/`0732614ffc`) — đề xuất task riêng.
- Pagination/sticky footer cho editor.
- Deploy production: chỉ khi người dùng cho phép sau Cổng C.

## Cố ý không làm
- Nút "áp cho tất cả" / ô context chung: không ai yêu cầu; dòng mới đã seed giá trị chung.
- Add thủ công không kế thừa context của model đã xóa khi gõ target trỏ tới nó (nhất quán với reasoning của Add thủ công; spec chỉ đòi kế thừa cho bulk-pasted `alias=target`; giá trị hiện trong ô nên người dùng sửa được ngay).
- Validate mọi dòng thay vì chỉ dòng đã sửa: production là PostgreSQL int4, không thể có giá trị > 2147483647.

## Tệp và symbol
- `frontend/src/features/model-sources/components/model-source-form.ts`: `ModelRow`, `createModelSourceFormSchema`, `newModelRow`, `sharedContextWindow` (mới, cạnh `sharedReasoning`), `bulkModelRows`, `modelRowsFromSource`, `parseContextWindowInput`/`MAX_CONTEXT_WINDOW` (mới), `ModelSourceDraft`/`initialModelSourceDraft`/`draftFromSource` (bỏ `contextWindow`), `modelInputsFromForm`.
- `frontend/src/features/model-sources/components/model-rows-editor.tsx`: `ROW_GRID`, cột mới, `addRow`, `applyBulk`, xóa filter khi submit lỗi, hint amber chung.
- `frontend/src/features/model-sources/components/model-source-form-fields.tsx`: bỏ ô Context Window chung.
- `frontend/src/features/model-sources/components/model-source-edit-dialog.tsx`: `ModelDraftChangeFlags`, `getModelDraftChangeFlags`, `newRowChangeFlags`, `rowSignature`, `buildModelInputs`, `DialogContent` width.
- `frontend/src/features/model-sources/components/model-source-create-dialog.tsx`: `DialogContent` width.
- `frontend/src/i18n/locales/{en,ko,zh-CN}.json`: `modelSources.models.contextWindow`, `modelSources.models.contextWindowAria`, `modelSources.validation.contextWindowInvalid`.
- Test: `model-source-form.test.ts`, `model-source-edit-dialog.test.tsx`, `model-source-create-dialog.test.tsx`, `frontend/browser-smoke/dashboard.spec.ts`.
- OpenSpec: `openspec/changes/configure-source-context-window-per-model/` (proposal, tasks, `specs/model-source-routing/spec.md`).

## Thay đổi dữ liệu
N/A — chỉ đổi cách dashboard gửi giá trị đã có cột theo model; không migration, không ghi dữ liệu production khi phát triển.

## Phân công song song
Làm tuần tự trong phiên này.

## Kiểm thử và kiểm chứng
- Chuẩn bị: `make frontend-install` (worktree mới chưa có `frontend/node_modules`) trước lượt test đầu, để lần đỏ đầu tiên là do thiếu tính năng chứ không phải môi trường.
- TDD: viết test trước, thấy đỏ trên code cũ, rồi code cho xanh. Mọi lượt test/build qua `~/.agents/bin/test-slot` với `TEST_SLOT_NAME` riêng: trong `frontend/` `npx vitest run src/features/model-sources src/i18n`; `bun run typecheck`; `npx eslint` đúng các tệp bị sửa; từ root `make test-dashboard-browser-smoke` (target này đã build, không build lặp trên cùng bản code). OpenSpec dùng bản CI: `npx --yes @fission-ai/openspec@1.11.0 validate configure-source-context-window-per-model --strict` và `validate --specs`.
- Unit form: nạp theo model; seed Add (giá trị chung / rỗng khi khác nhau); seed bulk (ID → target → chung); parser (rỗng, `1`, `2147483647`, `0`, `2147483648`, `32,768`, `1e5`, `1.5`, `128k`, ` 4096 `).
- Edit dialog: giữ giá trị khác nhau của từng model; chỉ sửa context một dòng → gửi `models` với đúng dòng đó đổi, đủ mọi dòng kể cả dòng tắt/bị lọc; clear → null; revert/nhập lại `0131072` → không gửi `models`; rename giữ giá trị; dòng tắt giữ giá trị; giá trị sai chặn submit và hiện lỗi kể cả khi đang lọc; paste toàn ID trùng giữ dòng nháp; ca kết hợp: xóa dòng `m0=131072` → paste `alias=m0` (seed 131072) → xóa trắng ô vừa seed → lưu gửi `null` cho alias.
- Create dialog: mỗi dòng gửi giá trị riêng; hint amber hiện khi còn dòng bật trống, ẩn khi đã nhập.
- Browser smoke (`frontend/browser-smoke/dashboard.spec.ts`): luồng Settings → Models → Edit → sửa context một dòng → Save → GET `/api/model-sources/` và mở lại dialog thấy đúng giá trị từng model; ở 390/768/1440 cả create và edit: chiều rộng dialog thực tế = `min(64rem, viewport - 2rem)` (sai số 1px), dialog không tràn ngang (`scrollWidth <= clientWidth`), dòng model cao 48px, ô chứa `2147483647` có `scrollWidth <= clientWidth`; ảnh chụp dark/light.

## Feasibility evidence
- Backend lưu theo model và PATCH thay toàn bộ danh sách: `app/modules/model_sources/service.py:113-128`, `repository.py:198-208`; schema `ge=1`, cột Integer (`app/db/models.py:1491`).
- Prototype của reviewer trong `review-think-20261228-001` (vòng 3) chứng minh seed một lần + lưu đúng giá trị hiện đạt 16/16 tổ hợp `{null,131072,256000,500000}`, clear alias gửi `null`, và guard `added.length > 0` đạt 4/4 ca paste: hai ca toàn ID trùng (`m0`, `m0=other`) giữ dòng nháp, hai ca có model mới (`m0,next`, `next`) thay dòng nháp như cũ.
- Spike layout (Chromium, review-plan vòng 1): dialog 1024px ở 1440, 736px ở 768; padding 0.25rem cho ô context không cuộn với `2147483647` ở 390, dòng 48px.

## Invariants
- Chỉ khi danh sách hoặc thiết lập model thực sự thay đổi thì `models` trong PATCH gồm đủ mọi dòng hiện có (kể cả dòng tắt và dòng bị bộ lọc ẩn); đổi riêng thuộc tính source (tên, base URL, key, route flags) vẫn bỏ `models`.
- Giá trị context của một dòng chỉ được điền sẵn một lần lúc tạo dòng; lúc lưu không có fallback ẩn; ô trống luôn gửi `null`.
- Dòng không bị sửa giữ nguyên context đã lưu (signature chuẩn hóa không đổi khi nhập lại giá trị tương đương).
- Không đổi backend và không đổi logic xử lý metadata/displayName hiện có của `buildModelInputs` (lỗi chuẩn hóa có sẵn nằm ở Ngoài phạm vi); thay đổi này không tạo tác dụng phụ mới ngoài trường `contextWindow`.

## Capacity
Áp dụng cho toàn bộ danh sách model của source (prod hiện tối đa 19 model/source), không giới hạn theo phần đang hiển thị qua bộ lọc; không thêm phân trang.

## Completion Criteria
- AC-1…AC-7 có bằng chứng trên bản code sau lần sửa cuối.
- Luồng Settings → Models → Edit → Save → GET → mở lại chạy đúng trong browser smoke.
- `/ponytail-review` Ship và `/review-impl` APPROVE.
- Sau nghiệm thu: verify rồi archive OpenSpec change (theo `AGENTS.md`); commit/merge/push/deploy chỉ khi người dùng cho phép.

## Rollback
Trước commit: xóa worktree/nhánh `claude/context-window-theo-model-prod`. Sau deploy: deploy lại `51852f5d7` hoặc dùng ảnh rollback được tag trước deploy; không có migration nên quay về an toàn.

## Tài liệu chức năng
OpenSpec change `configure-source-context-window-per-model` (repo dùng OpenSpec làm SSOT, không có `docs/chuc-nang`). Flow nghiệp vụ không đổi (vẫn tạo/sửa source), chỉ nơi nhập context window đổi từ ô chung sang từng dòng.

## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: không mất/ghi đè context window của model không sửa (signature, PATCH thay toàn bộ danh sách), seed một lần không fallback ẩn, validate biên int4, dialog không tràn.

## Plan Review
APPROVE (review-plan review-plan-20261228-001, 2026-12-29)

## Phase 1: Context window theo dòng trong editor model source
### Goal
Mỗi dòng model có ô context window riêng, nạp và lưu đúng giá trị của model đó trong create và edit.
### Các bước
1. Ghi `AgentLegion: 38c6f30d-ff72-4de9-b3f0-1d2649a6f858` vào Progress Log; `make frontend-install`; GitNexus: index hiện dựng theo `main`, nên dò caller thủ công các symbol trên (chỉ dùng trong `features/model-sources`) và ghi lại.
2. Viết OpenSpec change và validate `--strict`.
3. Viết test unit/edit/create mới (đỏ trên code cũ), rồi sửa code theo Phạm vi tới xanh.
4. Sửa test cũ dùng ô chung (`Context Window` label trong create test).
5. Thêm browser smoke, chạy ở desktop/768/390, chụp ảnh dark/light.
6. Chạy bộ lệnh ở mục Kiểm thử (vitest, `bun run typecheck`, eslint các tệp sửa, OpenSpec 1.11.0 qua `npx`); không build lại sau `make test-dashboard-browser-smoke` trên cùng revision.
### Acceptance criteria
- [x] AC-1: Bảng model trong dialog create/edit có cột Context window cho từng dòng, ô chung dưới bảng không còn — chứng minh bằng test create/edit tìm ô theo `aria-label` từng model và ảnh chụp dialog — đạt: test create/edit tìm ô `Context window for <model>`, ô chung không còn; ảnh light/dark, 29/12
- [x] AC-2: Edit một source có model mang giá trị khác nhau hiện đúng giá trị từng model; chỉ sửa context của một dòng thì payload `models` gồm đủ mọi dòng và chỉ dòng đó đổi; xóa trắng gửi `null` (kể cả alias vừa được seed từ model đã xóa); nhập lại giá trị tương đương không gửi `models` — chứng minh bằng test edit dialog — đạt: 5 test edit dialog (một dòng, clear, retype tương đương, rename, alias seed rồi clear), 29/12
- [x] AC-3: Create gửi giá trị riêng của từng dòng; Add seed giá trị chung khi mọi dòng bằng nhau, không thì rỗng; bulk seed theo model đã lưu khớp ID rồi target; paste toàn ID trùng giữ dòng nháp — chứng minh bằng test form/create/edit — đạt: test form (bulk ID→target→chung, Add chung/rỗng) + create mỗi dòng giá trị riêng + paste toàn ID trùng giữ nháp, 29/12
- [x] AC-4: Giá trị không phải số nguyên thập phân 1..2147483647 (`0`, `2147483648`, `32,768`, `1e5`, `1.5`, `128k`) bị chặn với lỗi dưới ô, kể cả khi dòng lỗi đang bị bộ lọc ẩn (bộ lọc được xóa khi submit lỗi) — chứng minh bằng test parser và test edit dialog — đạt: 13 ca parser + test edit lỗi sau bộ lọc (bộ lọc được xóa, lỗi hiện, không submit), 29/12
- [x] AC-5: Hint default amber (nội dung mới: ô trống bỏ override; metadata, rồi registry, rồi mặc định 128,000) hiện khi còn dòng bật có ô trống và ẩn khi mọi dòng bật đã có giá trị — chứng minh bằng test create dialog — đạt: test create hint hiện/ẩn với nội dung mới, 29/12
- [x] AC-6: Ở 390/768/1440, dialog create và edit rộng đúng `min(64rem, viewport - 2rem)`, không tràn ngang, dòng model cao 48px, ô `2147483647` không cuộn nội bộ; Edit → Save → GET → mở lại thấy đúng giá trị từng model — chứng minh bằng `make test-dashboard-browser-smoke` và ảnh dark/light — đạt: browser smoke 1440/768/390 + Edit→Save→GET→mở lại xanh; ảnh light/dark, 29/12
- [x] AC-7: `npx vitest run src/features/model-sources src/i18n`, `bun run typecheck`, `npx eslint` các tệp sửa xanh; OpenSpec 1.11.0 `validate configure-source-context-window-per-model --strict` và `validate --specs` hợp lệ — chứng minh bằng đầu ra các lệnh — đạt: vitest 141/141, typecheck + eslint sạch, OpenSpec strict valid và --specs hợp lệ, 29/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(dashboard): configure model source context window per model row`

## Progress Log
- 2026-12-29: AgentLegion: 38c6f30d-ff72-4de9-b3f0-1d2649a6f858
- 2026-12-29: Worktree `/Users/nhdong1993/Coding/worktrees/codex-lb/context-window-theo-model-prod`, nhánh `claude/context-window-theo-model-prod` từ `nhdong1993/feature/multi-file-account-import` 51852f5d7 (đang chạy production).
- 2026-12-29: Phân tích: dữ liệu prod chỉ đọc — 9router (3 giá trị), Sub2API (2), ch-relay (2) có context khác nhau giữa các model; ô chung chỉ hiện model đầu và ghi đè tất cả khi sửa.
- 2026-12-29: review-think `review-think-20261228-001`: consensus sau 3 vòng.
- 2026-12-29: Decision: auto — Cổng A, phương án A theo đồng thuận, không đổi API/hợp đồng, đúng yêu cầu người dùng.
- 2026-12-29: review-plan vòng 1: REVISE, 4 issue đã sửa (AC-6 đo chiều rộng/48px/ô 10 chữ số; nội dung hint đúng nghĩa ô trống; make frontend-install + lệnh nghiệm thu chạy được; thêm Feasibility/Invariants/Capacity/Completion Criteria + ca xóa alias vừa seed + archive OpenSpec sau nghiệm thu).
- 2026-12-29: review-plan vòng 2: REVISE, 3 issue đã sửa (bỏ lệnh nghiệm thu cũ/build lặp; Invariants giới hạn vào context và không tác dụng phụ mới; mô tả đúng 4 ca paste).
- 2026-12-29: review-plan: APPROVE sau 3 vòng, 7 issue đã sửa, 0 bác.
- 2026-12-29: Decision: auto — Cổng B, plan APPROVE, không chạm điểm quan trọng (không đổi API/dữ liệu; deploy vẫn chờ người dùng).
- 2026-12-29: Worker implement: tự implement (mặc định auto).
- 2026-12-29: Phase 1 — `make frontend-install`; caller của các symbol sửa chỉ nằm trong `features/model-sources` (dò bằng grep, GitNexus index theo main). 28 test mới đỏ trên code cũ (97 cũ xanh); sau sửa vitest model-sources+i18n 141/141, typecheck sạch, eslint sạch (đổi `useEffect` xóa filter thành state dẫn xuất theo `submitCount` vì `react-hooks/set-state-in-effect`; Save luôn xóa filter để filter cũ không hiện lại). OpenSpec `configure-source-context-window-per-model` `--strict` valid. Browser smoke 12/13; test `the built dashboard accepts real backend responses` đỏ cả trên base 51852f5d7 (`GET /api/dashboard/overview: net::ERR_ABORTED`) → lỗi nền. Ảnh light/dark: scratchpad `shots-cw/`.
- 2026-12-29: Tài nguyên test: DB tạm của smoke runner (`TemporaryDirectory`, tự xóa); ảnh ở scratchpad. Không tạo container/server lâu dài.
- 2026-12-29: ponytail-review: Ship ở lượt 1, không mục Phải/Nên sửa.
- 2026-12-29: review-impl `review-impl-20261228-001`: APPROVE ở vòng 1, không issue. Không có `shortcut:` mới. `openspec validate --specs` hợp lệ.
- 2026-12-29: Accepted (user, 2026-12-29) — người dùng yêu cầu commit và deploy production.
