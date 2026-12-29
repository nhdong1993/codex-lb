# Tự nhận model ảnh theo mẫu tên + model ảnh mặc định trên dashboard
## Plan schema
loop-plan/v1
## Target
Người dùng (2026-12-29) yêu cầu ba việc:
1. codex-lb nhận GPT Image 2.6 (`gpt-image-2.6-sunburst`, `gpt-image-2.6-flare`) và **tự động nhận** model ảnh mới theo mẫu tên `gpt-image-*`, không phải sửa code mỗi khi OpenAI ra tên mới.
2. Model ảnh mặc định chỉnh được trên dashboard, có hiệu lực ngay. Ô để trống thì thừa hưởng env `CODEX_LB_IMAGES_DEFAULT_MODEL`, không có env thì là `gpt-image-2`.
3. Tài liệu ghi rõ: trên account ChatGPT trả phí, upstream luôn báo `gpt-image-2-codex`, nên tên model chỉ phục vụ tương thích client, policy API key và kế toán.

Làm trên nhánh production fork (`feature/multi-file-account-import`).

## Hướng làm đã duyệt
Phương án A. `/review-think` đồng thuận sau 2 vòng (phiên `review-think-20261229-001`). Cổng A tự chốt (auto); hai lựa chọn chính do người dùng chọn qua AskUserQuestion.
- **Một predicate admission chung** `is_supported_image_model`: tên thuộc tập đã biết, **hoặc** thỏa `len(model) <= 64` và `re.fullmatch(r"gpt-image-[a-z0-9]+(?:[.-][a-z0-9]+)*", model)`. Giới hạn 64 là giới hạn của adapter để giữ đầu vào sạch, không phải hợp đồng của OpenAI.
- **Profile:** tên legacy 1.x dùng profile legacy; đúng `gpt-image-2` dùng profile Image 2; mọi tên hợp lệ khác (2.5, 2.6, tên tương lai, snapshot) dùng profile 2.5 (quality thêm `xhigh`/`max`, hình học Image 2, transparent chỉ với png/webp, không nhận `input_fidelity`). Phải sửa cả nhánh kiểm kích thước lẫn nhánh kiểm tham số.
- `SUPPORTED_IMAGE_MODELS` vẫn là tập hữu hạn, thêm 2 tên 2.6. Tập này dùng cho picker API key và nhãn metrics. Nhãn có bốn giá trị: tên đã biết, `other` (tên khớp mẫu), `invalid` (tên bị từ chối), `unknown` (thiếu model).
- Policy API key (`enforced_model`, `allowed_models`, quota theo model) giữ nguyên. Thứ tự áp dụng: `enforced_model` > model client gửi > giá trị dashboard > env > `gpt-image-2`.
- Pricing: thêm 2 entry 2.6, giá bằng 2.5. Thêm alias cuối `gpt-image-*` trỏ về giá 2.5 để tên mới vẫn có ước tính chi phí.
- Default trên dashboard: thêm cột nullable `dashboard_settings.images_default_model` và đưa vào `DASHBOARD_OVERRIDE_SETTINGS` (nới kiểu overlay sang `float | str`) và `_ENVIRONMENT_INHERITABLE_SETTINGS` (có provenance).
  - PUT theo ba trạng thái: bỏ trống field thì giữ nguyên, `null` thì trở về thừa hưởng, chuỗi thì lưu. Tên sai (kể cả `""`) trả 400 qua `DashboardBadRequestError`.
  - `resolve_public_image_model` đọc qua overlay.
  - UI: một ô gọn trong Settings → Advanced → Models, đặt trên ModelSourcesSettings, dùng `InheritBadge`.
- OpenSpec: tạo change có delta cho `images-api-compat` và `api-keys`. Không sửa `configuration-tiers`, theo tiền lệ C2-1/C2-2: env được giữ làm fallback deprecated, tiers ghi `T3 → dashboard`, bỏ mục `MIGRATING`.

## Phạm vi
- Backend: chấp nhận tên model theo mẫu, profile, nhãn metrics, pricing, setting dashboard (migration, model, settings API/service/repository/schemas, overlay), chỗ `resolve_public_image_model` đọc default.
- Frontend: schema của settings, ô "Default image model" trong mục Models, i18n en/ko/vi/zh-CN.
- Test backend và frontend; OpenSpec change và context; `docs/reference/settings.md` (sinh lại), `app/core/config/tiers.py`.

## Ngoài phạm vi
- Port sang `main` (nhánh đó còn chưa có 2.5).
- Deploy production (chỉ làm khi người dùng yêu cầu ở Cổng C).
- Đổi default trong code khỏi `gpt-image-2`; bỏ các tên legacy 1.x.

## Cố ý không làm
- Các tham số riêng của 2.6 (`complexity`, `output_format` svg/gif, `markup`, `encrypted_edit_state`): upstream của gói trả phí không cho chọn engine, nhận thêm các tham số này cũng vô ích.
- Không ghi engine thật (`gpt-image-2-codex`) vào request log. Log vẫn ghi tên công khai như hiện nay.
- Picker API key không liệt kê tên tương lai chưa biết. Key không giới hạn model vẫn dùng được các tên đó.
- Thông báo lỗi `Unsupported image model '<tên>'` vẫn chèn nguyên tên dù tên rất dài. Đây là hành vi có sẵn, không do thay đổi này gây ra. `shortcut:` không cần, vì không thêm code mới nào bị giới hạn ở chỗ đó.
- Quota tính theo tên model chứ không theo engine: key có quota riêng cho Flare vẫn gọi được `gpt-image-3`. Giữ đúng ngữ nghĩa hiện tại và ghi vào context. Muốn giới hạn toàn bộ thì dùng allowlist, enforce hoặc quota không lọc model.
- Không sửa requirement 285 của `configuration-tiers`, theo tiền lệ C2-1/C2-2.
- Frontend chép regex nhận tên model ảnh (`frontend/src/features/settings/image-models.ts`) để lọc gợi ý, có `shortcut:`; PUT vẫn kiểm ở backend. Bỏ khi `/api/models` tự đánh dấu model ảnh.

## Tệp và symbol
- `app/core/openai/images.py`: `_GPT_IMAGE_2_5_MODELS` (thêm 2 tên 2.6), `SUPPORTED_IMAGE_MODELS`, `is_supported_image_model` (thêm mẫu và độ dài), `validate_image_size` (nhánh non-legacy), `validate_image_request_parameters` (nhánh profile 2.5 = mọi tên trừ gpt-image-2 và legacy), docstring đầu module.
- `app/modules/proxy/images_observability.py`: `_bounded_model_label`.
- `app/core/usage/pricing.py`: 2 entry 2.6 và alias `gpt-image-*`.
- `app/modules/proxy/images_service.py`: `resolve_public_image_model` đọc `with_dashboard_overrides(get_settings())`.
- `app/core/config/dashboard_overrides.py`: kiểu `float | str`, thêm `images_default_model` vào `DASHBOARD_OVERRIDE_SETTINGS`.
- `app/core/config/settings.py`: comment `T3 → dashboard (deprecated env alias)`. `app/core/config/tiers.py`: bỏ mục `images_default_model` khỏi `MIGRATING`.
- `app/db/models.py` `DashboardSettings.images_default_model` (`String`, nullable). Migration mới `app/db/alembic/versions/20261229_000000_add_images_default_model.py`, parent `20261226_000000_add_client_app_tags`.
- `app/modules/settings/{schemas,service,repository,api}.py`: thêm field theo khuôn `proxy_overload_isolation_seconds` (response, update request, data, update data, `_ENVIRONMENT_INHERITABLE_SETTINGS`, repository set/clear, `_dashboard_value`/`_clears_dashboard_value`, danh sách audit changed-fields) và kiểm tên bằng `is_supported_image_model`, trả 400 `DashboardBadRequestError`.
- Frontend: `frontend/src/features/settings/schemas.ts` (response `imagesDefaultModel: z.string().optional()` — thiếu field nghĩa là backend cũ chưa hỗ trợ; update request `z.string().nullable().optional()`), component mới `frontend/src/features/settings/components/image-default-model-settings.tsx` + test, `frontend/src/features/settings/hooks/use-settings.ts` (`mutationFn`: payload có key `imagesDefaultModel` mà response PUT thiếu field → ném lỗi "backend chưa hỗ trợ, thử lại"; `onError` toast lỗi và refetch settings — không báo "Settings saved"), `frontend/src/__integration__/settings-sections-flow.test.tsx` (ca MSW với hook thật), `settings-page.tsx` (mục Models), `frontend/src/i18n/locales/{en,ko,vi,zh-CN}.json`, `frontend/src/test/mocks/factories.ts` nếu factory cần field.
- Tests: `tests/unit/test_images_schemas.py` (chuyển các assertion cũ từ chối 2.5-unknown/snapshot sang nhận; giữ coverage từ chối bằng tên sai cú pháp), `tests/unit/test_pricing.py`, `tests/integration/test_proxy_images.py` (sửa `:142-165` tương tự; thêm ca nhãn metric/log phát ra thật), `tests/integration/test_v1_models.py` (picker + collision 2.6), `tests/unit/test_settings_service.py` (mapping provenance), `tests/integration/test_settings_api.py` (tập key provenance), `tests/integration/test_settings_audit_changed_fields.py`, module mới `tests/integration/test_images_default_model_setting.py` (AC-7, không chịu autouse fixture monkeypatch `get_settings`/`get_settings_cache` của `test_proxy_images.py:99-133`; chỉ giả lập upstream), test migration mới `tests/integration/test_images_default_model_migration.py` (parent đúng, một head, cột NULL trên hàng cũ, giữ dữ liệu khác, downgrade/re-upgrade), các test đang ghim head `20261226_000000_add_client_app_tags` cập nhật literal sang head mới theo tiền lệ cbad0804f.
- OpenSpec: `openspec/changes/auto-accept-image-models/{proposal,tasks,context}.md` + `specs/images-api-compat/spec.md`, `specs/api-keys/spec.md`.

## Thay đổi dữ liệu
- Migration chỉ thêm cột nullable `dashboard_settings.images_default_model` (String). Không seed, không backfill: NULL nghĩa là thừa hưởng env.
- Chạy lại an toàn: cả upgrade và downgrade đều kiểm cột trước khi thêm hoặc xóa, theo khuôn 591743a6d.
- Rollback: downgrade xóa cột. Trên production rollback theo kiểu roll-forward, vì image cũ từ chối revision mới. Trước khi deploy sao lưu bảng `dashboard_settings` vào `~/codex-lb-backups`, việc này nằm trong bước deploy nếu người dùng yêu cầu.
- Chỉ chạy trên SQLite hoặc Postgres tạm trong test. Không ghi production.

## Phân công song song
Làm tuần tự trong phiên này: các phần cùng chạm settings và images, chia nhỏ không lợi.

## Kiểm thử và kiểm chứng
- Môi trường: venv riêng của worktree (`uv sync --dev --frozen`, đã làm); frontend `bun install --frozen-lockfile` trong `frontend/` (đã làm; repo dùng Bun, không có package-lock). Mọi lần chạy test/build đi qua `~/.agents/bin/test-slot` với `TEST_SLOT_NAME`.
- Backend (khoanh vùng): `uv run pytest tests/unit/test_images_schemas.py tests/unit/test_pricing.py tests/unit/test_settings_service.py tests/integration/test_proxy_images.py tests/integration/test_v1_models.py tests/integration/test_settings_api.py tests/integration/test_settings_audit_changed_fields.py tests/integration/test_images_default_model_setting.py tests/integration/test_images_default_model_migration.py` và các test migration đã sửa head.
- `make lint` (ruff, kiến trúc, `check_settings_tiers`), `make migration-check` (cổng migration/drift của CI), `uv run ty check` trên các tệp đã sửa.
- Frontend (trong `frontend/`): `bunx vitest run <tệp>` cho test component mới, `settings-page.test.tsx`, payload/use-settings nếu chạm tới; `bun run typecheck`; `bunx eslint <tệp đã sửa>`.
- UI: ảnh **trước** (mục Models hiện tại) và **sau**, render thật ở desktop, tablet, mobile, light và dark, dữ liệu giả.
- OpenSpec: `npx --yes @fission-ai/openspec@1.11.0 validate auto-accept-image-models --strict` và `npx --yes @fission-ai/openspec@1.11.0 validate --specs` (cùng phiên bản CI).

### Completion criteria (hành trình người dùng)
Trên backend local (SQLite tạm, upstream giả) + dashboard dev, đi qua Settings → Advanced → Models:
1. Lần đầu (cột NULL, env `CODEX_LB_IMAGES_DEFAULT_MODEL` đặt khác default): ô hiện giá trị env kèm nhãn thừa hưởng env.
2. Nhập `gpt-image-2.6-flare`, Lưu → PUT có `imagesDefaultModel` + `expectedVersion`; refetch hiện source dashboard; `POST /v1/images/generations` không truyền model gửi tool `gpt-image-2.6-flare` (upstream giả ghi lại).
3. Nhập tên sai (`dall-e-3`) → lỗi 400 hiện trên UI, giá trị cũ giữ nguyên.
4. Reset về thừa hưởng → PUT `null`; Images lại dùng env.
5. Tài khoản chỉ đọc (không có quyền ghi) thấy ô bị khóa.
6. Backend cũ: GET thiếu field → ô không hiện, trang Settings vẫn chạy; GET mới nhưng PUT trúng backend cũ (response thiếu field) → báo lỗi có thể thử lại, refetch, không báo lưu thành công.
Hiệu lực "ngay" nghĩa là trên replica nhận PUT ngay sau PUT; replica khác nhận sau chu kỳ invalidation snapshot hiện có (không đổi cơ chế).

## Rollback
Revert các commit của nhánh. Migration có downgrade. Trên production: roll-forward bằng build giữ migration và cột (cách xử lý đã dùng nhiều lần).

## Tài liệu chức năng
Repo không có `docs/chuc-nang/`. Tài liệu chức năng của dự án là OpenSpec (`openspec/specs/images-api-compat/{spec,context}.md`, `openspec/specs/api-keys/spec.md`) cộng `docs/reference/settings.md`. Cập nhật qua change `auto-accept-image-models`. Context ghi kết quả thử thật ngày 2026-12-29.

## Review checkpoint
`/ponytail-review` (lặp tới khi đạt) → `/review-impl`. Trọng tâm cho reviewer:
- ranh giới tin cậy: regex `fullmatch`, giới hạn độ dài, không nới policy API key;
- cardinality của nhãn metrics;
- migration: một head, parent đúng, các test ghim head;
- tri-state của setting và overlay áp đúng trên route thật;
- `Security:` có chạm validation đầu vào của API công khai, không chạm quyền hay secret.

## Plan Review
APPROVE (review-plan review-plan-20261229-001, 2026-12-29)

## Phase 1: OpenSpec + tự nhận model ảnh theo mẫu tên
### Goal
Các route Images nhận tên `gpt-image-*` theo mẫu, áp đúng profile, nhãn metrics có giới hạn, pricing có ước tính, picker có 2.6. OpenSpec change ghi trước.
### Các bước
1. Tạo `openspec/changes/auto-accept-image-models/` (proposal, tasks, context, delta `images-api-compat` + `api-keys`) **đầy đủ cho cả 3 phase trước khi sửa code**: MODIFIED requirement endpoint generations (thứ tự default: enforced > requested > dashboard > env > `gpt-image-2`), các requirement 2.5 (bỏ tập đóng; scenario "unknown/snapshot bị từ chối" thành tên khớp mẫu được nhận, tên sai cú pháp hoặc > 64 bị từ chối), requirement telemetry (nhãn `other`), requirement picker (thêm 2.6; `imageOnly` chỉ cho entry do adapter thêm); ADDED requirement "Image default model is managed from the dashboard" (tri-state, provenance, 400, env fallback, ô UI ẩn khi backend chưa trả field). Context ghi kết quả thử thật và các giới hạn đã nêu.
2. Viết test đỏ: unit `is_supported_image_model` (12 tên hợp lệ, tên sai, 64/65 ký tự, newline cuối) + profile cho `gpt-image-3` (xhigh/max và 1536x864 được nhận; transparent+jpeg và input_fidelity bị từ chối); integration route generations/edits/Codex với `gpt-image-2.6-flare` và `gpt-image-3` (tool và request log giữ đúng tên công khai) và `dall-e-3` (400, không gọi upstream); integration nhãn metric + log phát ra thật (theo mẫu `test_proxy_images.py:2600-2661`) với 2 tên chưa biết, 1 tên đã biết, 1 tên sai; pricing 2.6 và `gpt-image-3`; picker có 2.6 (catalog rỗng → `imageOnly`; trùng catalog công khai → giữ metadata subscription). Chuyển các assertion cũ đang từ chối tên nay hợp lệ sang nhận.
3. Sửa `images.py`, `images_observability.py`, `pricing.py` cho test xanh; chạy lại các test ảnh hiện có (2.5, legacy, gpt-image-2) để chắc không lệch.
### Acceptance criteria
- [x] AC-1: `gpt-image-2.6-sunburst`, `gpt-image-2.6-flare`, `gpt-image-3`, `gpt-image-latest`, `gpt-image-2.5-flare-2026-09-08` được nhận trên generations, edits và route Codex, và tool `image_generation` nhận đúng tên đó. `dall-e-3`, `gpt-image-`, `gpt-image-2.6_flare`, tên dài 65 ký tự và tên có newline cuối trả 400 `param: model`, không mở upstream. Chứng minh bằng test unit và integration mới trong `test_images_schemas.py` và `test_proxy_images.py`. — đạt: test_images_schemas + test_proxy_images (474+638 pass), 29/12
- [x] AC-2: tên chưa biết dùng profile 2.5. `gpt-image-2` và legacy giữ nguyên hành vi. Chứng minh bằng test unit profile mới cộng toàn bộ `test_images_schemas.py` và `test_proxy_images.py` xanh. — đạt: TestImage25Parameters 6 model + test cũ gpt-image-2/legacy xanh, 29/12
- [x] AC-3: nhãn metric (`image_requests_total`, `image_request_duration_seconds`) và log `images_route_complete` phát ra trên route thật chỉ nhận tên đã biết, `other`, `invalid` hoặc `unknown`. Chứng minh bằng integration test trong `test_proxy_images.py` đọc metric và log thực tế. — đạt: test_image_route_labels_stay_bounded_for_pattern_names; bỏ logic thì đỏ, 29/12
- [x] AC-4: pricing có entry cho 2 tên 2.6, `gpt-image-3` có giá ước tính khác 0, và các alias cũ không đổi. Chứng minh bằng `tests/unit/test_pricing.py`. — đạt: test_pricing 2.6 + gpt-image-3/latest $0.0074, alias cũ giữ, 29/12
- [x] AC-5: `GET /api/models` của dashboard có 2 tên 2.6 đúng một lần; entry do adapter thêm có `imageOnly=true`, entry trùng catalog công khai giữ metadata subscription. Chứng minh bằng `tests/integration/test_v1_models.py`. — đạt: test_v1_models có 2.6 + collision 2.6-sunburst, 29/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(images): accept gpt-image-* model names by pattern and add GPT Image 2.6`

## Phase 2: Model ảnh mặc định trên dashboard (backend + migration)
### Goal
`images_default_model` thừa hưởng env và chỉnh được qua Settings API, có hiệu lực ngay trên route ảnh.
### Các bước
1. Viết test đỏ:
   - migration: parent đúng, một head, cột NULL trên hàng cũ, giữ dữ liệu khác, downgrade/upgrade lại;
   - `test_settings_service.py` + tập key provenance trong `test_settings_api.py` có `images_default_model`;
   - settings GET/PUT: lưu giá trị, `null` trả về thừa hưởng, `""` và tên sai trả 400, provenance đúng, audit ghi changed-field;
   - integration end-to-end trong module riêng `test_images_default_model_setting.py` (facade và settings cache thật, chỉ giả lập upstream, env đặt khác default code): PUT đặt `gpt-image-2.6-flare` → generations và edits không truyền model thì tool nhận Flare → key có `enforced_model` vẫn thắng → PUT `null` → tool nhận lại giá trị env.
2. Migration và model. Cập nhật các test đang ghim head.
3. Nới kiểu overlay, thêm field vào `DASHBOARD_OVERRIDE_SETTINGS` và `_ENVIRONMENT_INHERITABLE_SETTINGS`, nối schemas/service/repository/api, sửa `resolve_public_image_model` đọc qua overlay. Cập nhật tiers, comment trong settings và sinh lại `docs/reference/settings.md`.
### Acceptance criteria
- [x] AC-6: Settings API trả `imagesDefaultModel` và `provenance.images_default_model`. PUT nhận giá trị hợp lệ (source `dashboard`); `null` trả về `env`/`default`; `""` và `dall-e-3` trả 400; bỏ trống field thì giữ nguyên; audit ghi field. Chứng minh bằng `tests/integration/test_settings_api.py` và `test_settings_audit_changed_fields.py`. — đạt: test_settings_api tri-state + test_settings_audit_changed_fields, 29/12
- [x] AC-7: route Images không truyền model dùng giá trị dashboard ngay sau PUT. Reset `null` thì quay về env. `enforced_model` vẫn thắng dashboard. Chứng minh bằng integration test mới qua app thật, không monkeypatch `get_settings`. — đạt: test_images_default_model_setting (đỏ trước khi code: route vẫn ra env), 29/12
- [x] AC-8: migration có parent đúng, một head, giữ dữ liệu, downgrade/upgrade lại sạch. `make lint` (gồm `check_settings_tiers`) và `make migration-check` xanh. Chứng minh bằng `tests/integration/test_images_default_model_migration.py`, các test head đã sửa, `make lint`, `make migration-check`; `test_settings_service.py` xanh. — đạt: test migration mới + 10 test head + make lint + make migration-check (schema_drift=none), 29/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(settings): manage the default image model from the dashboard`

## Phase 3: Ô "Default image model" trên dashboard
### Goal
Admin xem, đặt và reset model ảnh mặc định trong Settings → Advanced → Models.
### Các bước
1. Viết test đỏ cho component: hiện giá trị hiệu lực kèm InheritBadge; nhập tên và Lưu thì gửi `imagesDefaultModel`; ô trống thì gửi `null`; reset gửi `null`; nút bị khóa khi `busy`/chỉ đọc; hiện gợi ý tên đã biết; response thiếu field (backend cũ) → không hiện ô. Ca MSW với hook thật trong `frontend/src/__integration__/settings-sections-flow.test.tsx` (không dùng `settings-page.test.tsx` vì tệp đó mock `useSettings`): payload PUT thật có `imagesDefaultModel` + `expectedVersion`; lỗi 400 hiện ra; GET mới rồi PUT trả response thiếu field (backend cũ) cho cả lưu và reset → toast lỗi, không toast "saved", có refetch.
2. Chụp ảnh **trước** mục Models. Thêm schema, component (một dòng: input có `datalist` gợi ý các id từ `/api/models` thỏa đúng hợp đồng admission (cùng regex `gpt-image-[a-z0-9]+(?:[.-][a-z0-9]+)*` và ≤ 64 ký tự; không lọc theo `imageOnly` để không mất tên trùng catalog công khai; test với tên trùng catalog, tên có `_`, tên 65 ký tự và tên hợp lệ), nút Lưu, InheritBadge; callback lưu và reset của ô tự bắt Promise bị reject sau khi mutation đã toast/refetch — theo tiền lệ `model-plan-routing-settings.tsx:34-42` —, giữ draft khi thất bại, không toast trùng; ca MSW phải exit 0 không có unhandled rejection), gắn vào `settings-page.tsx` trên ModelSourcesSettings, i18n 4 locale.
3. Chạy hành trình ở mục Completion criteria; chụp ảnh **sau** ở desktop, tablet và mobile, cả light và dark.
4. Sau xác minh: đồng bộ delta vào spec chính và context chính (`openspec/specs/images-api-compat/context.md` sửa các câu mâu thuẫn ở dòng 110-117, 165-167, 178: ghi phạm vi bằng chứng Plus ngày 2026-12-29, tên công khai phục vụ tương thích/policy/kế toán, pricing là ước tính), archive change, validate lại.
### Acceptance criteria
- [x] AC-9: component và trang hoạt động đúng các ca ở bước 1; hành trình Completion criteria 1–6 đạt. `bun run typecheck` và eslint xanh. Có ảnh trước/sau ở desktop, tablet, mobile (light và dark), không tràn ngang. Chứng minh bằng `bunx vitest run` trên test component, `settings-page.test.tsx` và `src/__integration__/settings-sections-flow.test.tsx`, `bun run typecheck`, ghi chép hành trình, ảnh lưu trong change folder. — đạt: vitest 307 pass (13 mới), typecheck + eslint sạch; hành trình 1–6 đạt 25/25 trên backend local + upstream giả; 11 ảnh trước/sau trong change folder; bỏ guard/catch thì đỏ, 29/12
- [x] AC-10: spec/context chính đã đồng bộ (không còn câu mâu thuẫn), change đã archive; `openspec validate --specs` (và `--strict` trước khi archive) đạt bằng `npx --yes @fission-ai/openspec@1.11.0`. — đạt: archive 2026-12-29-auto-accept-image-models (+2 ~5 requirement), context chính sửa 3 chỗ mâu thuẫn + mục mới, validate --strict valid, validate --specs 67/67, 29/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(dashboard): edit the default image model in Settings > Models`

## Progress Log
- 2026-12-29: AgentLegion: fbc260b3-2626-4777-abf0-b52436c7b0aa
- 2026-12-29: Thử thật trên production với account Plus 8247d1aa (người dùng cho phép), tạo 4 ảnh chất lượng low. Qua `/codex/responses`, cả 2.6-flare, 2.5-flare và tên bịa đều thành công, upstream luôn báo `gpt-image-2-codex`. Qua `/codex/images/generations`, tên bịa kèm size `7x7` vẫn trả 200. Script tạm chạy bằng `docker exec … python -` (stdin), không để lại tệp hay tiến trình.
- 2026-12-29: Decision: user — nhận tên theo mẫu; default cấu hình trên dashboard (AskUserQuestion).
- 2026-12-29: Decision: auto — Cổng A tự chốt sau `/review-think` đồng thuận 2 vòng (giới hạn 64, không sửa configuration-tiers, UI ở mục Models).
- 2026-12-29: Tài nguyên tạo: worktree `/Users/nhdong1993/Coding/worktrees/codex-lb/gpt-image-2-6` (nhánh `claude/gpt-image-2-6`, từ c13e526b9).
- 2026-12-29: review-plan APPROVE sau 4 vòng (12 issue: 11 sửa, 1 sửa một phần + 2 điểm phản biện được reviewer chấp nhận).
- 2026-12-29: Decision: auto — Cổng B tự chốt sau review-plan APPROVE; Worker implement: tự implement (mặc định auto).
- 2026-12-29: GitNexus impact (index main, cùng symbol): is_supported_image_model HIGH (17, route edits/generations, nhãn, resolver), _bounded_model_label HIGH (22, mọi đường ghi metric ảnh), dashboard_overrides CRITICAL (15, middleware bind mọi request) — đúng phạm vi dự kiến; thay đổi overlay chỉ thêm một tên vào tuple.
- 2026-12-29: Phase 1 — xong code + test: unit 638 pass, integration test_proxy_images + test_v1_models 474 pass; kiểm đỏ khi bỏ logic nhãn. Decision: auto — gộp các checkpoint review của 3 phase thành một lượt `/ponytail-review` → `/review-impl` trên bản tích hợp cuối (theo Bước 4 mục 7 của quy trình), tránh 6 lượt review lặp.
- 2026-12-29: Phase 2 — xong: 124 test settings/migration/e2e pass; make lint, make migration-check, ty sạch.
- 2026-12-29: Phase 3 — UI xong; hành trình Completion criteria 1–6 đạt (journey.mjs ở scratchpad, real backend + fake upstream + Chromium). AC-10 (sync spec/context + archive) làm sau review.
- 2026-12-29: Tài nguyên test (tạo bởi task, định danh PID + giờ bắt đầu): fake upstream 127.0.0.1:18090 pid 78619 (09:25:59); backend local 127.0.0.1:2499 pid 78632 (09:25:59, SQLite tạm `/private/tmp/claude-501/s/892281660552/scratchpad/journey/data`); vite sau 127.0.0.1:4271 pid 79602 (09:26:20); vite trước 127.0.0.1:4272 pid 80637 (09:26:38); worktree tạm detached `/private/tmp/claude-501/s/892281660552/scratchpad/base-checkout` (inode 332608590, c13e526b9).
- 2026-12-29: Phase 3 — /ponytail-review lượt 1: Ship, 1 mục Có thì tốt (comment shortcut thiếu điều kiện nâng cấp) đã sửa + ghi vào Cố ý không làm.
- 2026-12-29: Phase 3 — /review-impl vòng 1 (review-impl-20261229-001): REVISE, 7 issue, chấp nhận cả 7: giữ draft khi 409/refetch (state riêng, chỉ reseed khi field sạch); InheritBadge dùng chung cho phép co/xuống dòng (64 ký tự ở 375/820 px, sáng/tối: không tràn); mô tả UI + lỗi 400 nêu đúng luật tên; test backend cũ đo riêng từng lần lưu/reset; test tri-state ghim env; test gợi ý không phụ thuộc thứ tự; delta OpenSpec thêm MODIFIED endpoint generation. Kiểm: vitest 309 pass, đỏ khi bỏ logic giữ draft và khi guard chỉ bắt null; pytest settings 69 pass + chạy với CODEX_LB_IMAGES_DEFAULT_MODEL đặt sẵn; openspec strict valid; hành trình 25/25.
- 2026-12-29: Tài nguyên test: backend local khởi động lại trên code mới — pid 60445 (09:56:33), cùng SQLite tạm; pid 78632 cũ đã dừng.
- 2026-12-29: Phase 3 — /review-impl vòng 2: REVISE, 6/7 đã đóng; ISSUE-4 (đếm cả lỗi inline) sửa bằng đếm riêng toast sonner; ISSUE-8 (lỗi do sửa vòng 1: lưu thành công rồi giữ giá trị gửi dù có writer mới) sửa bằng coi giá trị gửi là saved+sạch. Đỏ khi bỏ từng sửa; vitest 310 pass, typecheck exit 0, hành trình 24/24 + read-only.
- 2026-12-29: Phase 3 — /review-impl vòng 3: REVISE, ISSUE-9 (refetch lỗi sau PUT thành công làm ô và expectedVersion quay về bản cũ) sửa ở use-settings.ts: ghi response PUT vào cache settings trừ khi cache có version mới hơn. Test flow mới đỏ khi bỏ dòng này; vitest 311 pass, typecheck rc 0, hành trình 24/24.
- 2026-12-29: Phase 3 — /review-impl APPROVE (review-impl-20261229-001) sau 4 vòng, 9 issue, sửa cả 9, không bác. AC-10 xong (sync + archive). make lint rc 0. Tài liệu chức năng: OpenSpec spec/context images-api-compat là SSOT của repo (không có docs/chuc-nang).
- 2026-12-29: Accepted (user, 2026-12-29). Bàn giao: Tất cả (commit → merge vào feature/multi-file-account-import → push nhdong1993 → dọn worktree); dừng 4 server test; xóa base-checkout và dữ liệu tạm.
