# Model ảnh riêng cho từng API key + hiển thị lại model trên key-dashboard
## Plan schema
loop-plan/v1
## Target
Người dùng (2026-12-29): "Tách model tạo ảnh ra thành config riêng cho api giống model thường. Mặc định all" và "key-dashboard => thiết kế lại hiển thị model được gán".

Quyết định của người dùng (cùng ngày): "all" áp dụng cho **mọi key** chưa cấu hình model ảnh riêng, gồm key cũ chỉ có model thường và key DShop bán mới. Key đang liệt kê `gpt-image-*` giữ đúng các tên đó. Tắt ảnh được cho từng key.

Làm trên nhánh `claude/model-anh-rieng-api-key`, xuất phát từ nhánh production fork `7b9c54c88` (key-dashboard không có trên `main`).

## Hướng làm đã duyệt
`/review-think` đồng thuận sau 2 vòng (`review-think-20261229-001`). Cổng A tự chốt (auto).

**Lưu trữ.** Thêm cột `api_keys.allowed_image_models TEXT NULL`, không backfill, không dọn `allowed_models` (DShop ghi và so sánh thẳng cột này).

| Cột mới | Ý nghĩa |
|---|---|
| SQL NULL | chưa cấu hình: dùng các tên ảnh có trong `allowed_models`; không có tên nào thì là tất cả |
| JSON `null` | tất cả, chọn tường minh |
| JSON list | đúng danh sách đó |
| JSON `[]` | tắt API tạo ảnh |
| hỏng / sai kiểu | coi như tắt (fail closed) |

**Đọc** (`_to_api_key_data`): `allowed_models` trả ra bỏ tên ảnh; `allowed_image_models` theo bảng trên. `allowed_models` chỉ toàn tên ảnh thì giữ nguyên, vì danh sách rỗng nghĩa là "tất cả" và sẽ mở model thường.

**Ghi** (PATCH/POST `/api/api-keys`):
- Có `allowedImageModels` → lưu trạng thái tường minh. Tên không thuộc mẫu `gpt-image-*` → 400.
- PATCH chỉ có `allowedModels`, cột mới đang NULL, danh sách cũ có tên ảnh L, danh sách mới không có tên ảnh → giữ quyền ảnh: danh sách mới khác rỗng thì lưu `mới + L`; rỗng/null thì `allowed_models = NULL` và ghi L vào cột mới.
- `allowedModels` có sẵn tên ảnh (client API cũ) → lưu nguyên.
- Khi PATCH có `allowedModels`, `allowedImageModels` **hoặc** `enforcedModel`: câu lệnh đầu tiên của transaction là một UPDATE không đổi giá trị trên dòng key (`name = name`), rồi mới đọc, suy ra, kiểm và ghi. UPDATE này lấy khóa dòng trên PostgreSQL và quyền ghi trên SQLite, nên một cơ chế đúng cho cả hai; `SELECT … FOR UPDATE` bị SQLite bỏ qua. Khóa giữ tới commit. UPDATE khóa gặp `database is locked` thì rollback và chạy lại cả PATCH bằng đúng cơ chế thử lại đang có (`_SQLITE_BUSY_RETRY_ATTEMPTS`); đã giữ khóa thì các lệnh ghi sau không còn tranh chấp.
- `_validate_model_enforcement`: model ghim là model ảnh thì so với chính sách ảnh, còn lại so với `allowed_models`.

**Chạy.** `/v1/images/generations`, `/v1/images/edits` và alias Codex dùng chung hàm mới trong `request_policy.py`: model hiệu lực = model ghim nếu là model ảnh, không thì model client gửi, không thì mặc định dashboard; policy khác None và không chứa model → 403 `model_not_allowed`. Key ghim model thường không còn bị 400 ở Images. `validate_model_access` và `_effective_model_for_api_key` không đổi.

**Dashboard admin.** Hộp tạo/sửa key có ô "Image models" riêng (dùng lại `ModelMultiSelect` lọc model ảnh, mặc định All) và ô tick tắt Images API. Ô model thường không còn liệt kê model ảnh. Ô lọc model của hạn mức vẫn liệt kê cả hai. Hộp sửa chỉ gửi danh sách nào đã đổi. Trang chi tiết key có thêm dòng model ảnh; cột Models của bảng key ở Settings ghi model thường rồi `· Images: <tắt hoặc danh sách>` khi ảnh không phải Tất cả.
- Danh sách cũ chỉ toàn tên ảnh: bảng và chi tiết ghi "Không có model thường"; hộp sửa giữ các chip đó trong ô model thường kèm dòng giải thích, bỏ hết chip mới là Tất cả.
- Replica cũ trả response thiếu `allowedImageModels` dù request có gửi: một hàm so request với response dùng chung cho cả hai hook (`use-api-keys.ts`, `use-apis.ts`). PATCH → ném lỗi trong `mutationFn`. POST → key đã tạo, vẫn trả key để hiện một lần; `onSuccess` chỉ hiện **một** toast cảnh báo chính sách ảnh chưa được áp dụng **thay cho** toast thành công, để không bị che.

**key-dashboard.** Profile trả thêm `allowedImageModels`. Thẻ hồ sơ: đoạn chữ nối dấu phẩy trong cột hẹp đổi thành khối "Model" rộng hết thẻ, hai khung **Model thường** và **Model tạo ảnh**; mỗi khung có số lượng và mỗi model một chip ghi đúng tên đầy đủ, mỗi tiền tố một hàng (tiền tố chữ mờ, không tiền tố đứng đầu). Trạng thái riêng: Tất cả, Bắt buộc, Không có model thường, API tạo ảnh đang tắt.

Thang thay đổi nhỏ nhất: (1) cần thật; (2) dùng lại `ModelMultiSelect`, `isAdmittedImageModel`, `is_supported_image_model`, mẫu `SettingNotSupportedError`, `ProxyModelNotAllowed`; (3–4) không cần thư viện mới; (5) không đủ; (6) một cột, một hàm tách, một hàm kiểm quyền, một component nhỏ.

## Phạm vi
Backend API key, policy Images, profile key-dashboard, migration; dashboard admin (tạo/sửa/chi tiết key); key-dashboard; i18n; test; OpenSpec; `docs/api-keys.md`.

## Ngoài phạm vi
- Port sang `main`. Sửa DShop. Deploy.
- Ô "model ảnh bắt buộc" riêng (production có 0 key ghim model).
- `expiresAt` luôn được hộp sửa gửi lại, có thể đè lượt gia hạn DShop: lỗi có từ trước, báo người dùng ở Cổng C.

## Cố ý không làm
- Không chặn tool `image_generation` dựng sẵn trong `/responses`: hôm nay cũng không chặn, và spec yêu cầu giữ tool đó. Vì vậy nhãn ghi "tắt API tạo ảnh", không ghi "không tạo được ảnh".
- Không đổi model mặc định khi client bỏ trống `model`: key chỉ được `gpt-image-2.5-flare` mà bỏ trống `model` vẫn 403 như hôm nay.
- Không triển khai hai giai đoạn. Từ lúc bắt đầu cuốn chiếu tới khi **mọi** replica chạy bản mới (kể cả lượt bị ngắt giữa chừng) không lưu key trên dashboard; ghi trong tài liệu change.
- Không thêm nút sao chép trên chip, không khung cuộn (nhiều nhất hiện là 15 model).
- DShop ghi SQL thẳng nên thay đổi có thể trễ tới 60 giây do cache xác thực: như hôm nay với `allowed_models`.

## Tệp và symbol
- `app/db/models.py` (`ApiKey`), `app/db/alembic/versions/20261229_010000_add_api_key_allowed_image_models.py`
- `app/modules/api_keys/{service,repository,schemas,api}.py`: `_to_api_key_data`, `create_key`, `update_key`, `_validate_model_enforcement`, `get_by_id`, `update`
- `app/modules/proxy/request_policy.py` (2 hàm mới), `app/modules/proxy/api.py` (`_proxy_images_generation_request`, `_proxy_images_edit_request`)
- `app/modules/key_dashboard/{schemas,service}.py`
- `frontend/src/features/api-keys/`: `schemas.ts`, `image-policy.ts`, `hooks/use-api-keys.ts`, `components/{model-multi-select,image-model-policy-field,api-key-create-dialog,api-key-edit-dialog,api-key-table}.tsx`
- `frontend/src/features/apis/{hooks/use-apis.ts,components/api-key-info.tsx}`, `frontend/src/features/key-dashboard/{schemas.ts,components/key-profile-card.tsx}`, `frontend/src/i18n/locales/*.json`, mocks
- GitNexus: `_to_api_key_data` CRITICAL (mọi request có key đi qua), `_validate_model_enforcement` LOW, hai hàm Images LOW.

## Thay đổi dữ liệu
Một cột nullable, không rewrite bảng, không backfill. Chạy lại an toàn (kiểm cột trước khi thêm). Downgrade xóa cột: mất cấu hình ảnh tường minh, code cũ quay về `allowed_models`. Sao lưu bảng `api_keys` trước khi deploy.

## Phân công song song
Làm tuần tự trong phiên này: frontend phụ thuộc hợp đồng API, khối lượng vừa.

## Kiểm thử và kiểm chứng
Test đỏ trước, chạy qua `TEST_SLOT_NAME=… TEST_SLOT_WEIGHT=… ~/.agents/bin/test-slot`. Lệnh theo tiêu chí:
- AC-1, AC-2, AC-4: `.venv/bin/python -m pytest tests/integration/test_api_key_image_models.py tests/integration/test_proxy_images.py tests/integration/test_images_default_model_setting.py`
- AC-3, AC-5: `.venv/bin/python -m pytest tests/integration/test_api_key_image_models.py tests/integration/test_api_keys_api.py tests/integration/test_api_key_image_models_migration.py tests/unit/test_api_keys_service.py tests/unit/test_api_keys_validation_error.py`, cộng các test migration đổi head
- AC-5 trên PostgreSQL thật: chạy file mới với `CODEX_LB_TEST_DATABASE_URL` trỏ container tạm `postgres:18` của task (loopback, xóa sau khi xong)
- AC-7: `.venv/bin/python -m pytest tests/integration/test_key_dashboard_api.py tests/integration/test_admin_key_dashboard.py`; `npx vitest run src/__integration__/key-dashboard-flow.test.tsx src/__integration__/admin-key-dashboard-flow.test.tsx`
- AC-6: `npx vitest run src/features/api-keys src/features/apis src/__integration__/api-keys-flow.test.tsx src/__integration__/apis-page-flow.test.tsx`
- AC-9: `npx --yes @fission-ai/openspec@1.11.0 validate separate-api-key-image-models --strict` và `validate --specs`; `make lint`; `.venv/bin/ty check`; `bun run lint`, `bun run typecheck`, `bun run build`

Test cũ phải sửa vì hành vi đổi theo yêu cầu: `test_proxy_images.py` (ca ghim `gpt-5.5` → 400; ca monkeypatch `validate_model_access`), `test_key_dashboard_api.py` và `test_admin_key_dashboard.py` (tập field profile, giữ kiểm chặt), `key-dashboard-flow.test.tsx`, `api-keys-flow.test.tsx`, các test ghi cứng head migration.
 UI kiểm ảnh render: desktop 1440, tablet 820, mobile 390; sáng/tối; vi/en.

## Rollback
Trước khi deploy: bỏ nhánh. Sau khi deploy: image cũ từ chối revision mới, nên rollback là bản build tiến. Khi đã có key lưu chính sách ảnh tường minh, bản đó phải giữ cả cột **lẫn phần thực thi** (đọc chính sách và kiểm ở route Images); chỉ giữ cột thì key đã tắt ảnh sẽ dùng lại được. Kiểm bản rollback bằng một key `[]` và một key giới hạn. Ghi vào `context.md` của change.

## Tài liệu chức năng
Repo dùng OpenSpec làm tài liệu chức năng: change `separate-api-key-image-models` (delta `api-keys`, `images-api-compat`, `api-key-dashboard`), và `docs/api-keys.md`.

## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: không đường ghi nào mở rộng quyền ảnh ngoài ý muốn, tương thích DShop, migration.
Security: ranh giới quyền là "key nào được dùng model ảnh nào". Bất biến: (S1) `[]` và giá trị hỏng luôn bị từ chối; (S2) ghi không nhắc tới ảnh không đổi quyền ảnh; (S3) danh sách chỉ có tên ảnh không mở model thường; (S4) profile không lộ thêm gì ngoài tên model public; (S5) hai lượt ghi chen nhau không khôi phục quyền ảnh đã tắt.
## Plan Review
APPROVE (review-plan review-plan-20261229-001, 2026-12-29)
## Phase 1: Backend
### Goal
API key có chính sách ảnh riêng, đúng ở mọi đường ghi và mọi route Images.
### Các bước
1. OpenSpec change và delta spec.
2. Test đỏ: tách/đọc các trạng thái, PATCH giữ L, ghim model, route Images, profile, migration.
3. Cột, migration, repository, service, API, policy, key_dashboard.
4. Sửa head migration trong các test đang ghi cứng head.
### Acceptance criteria
- [x] AC-1: key có danh sách chỉ gồm model thường tạo ảnh được ở generations, edits và alias Codex; key liệt kê `gpt-image-2` bị 403 với model ảnh khác — chứng minh bằng test route trong `tests/integration/test_proxy_images.py` → test route trong `test_api_key_image_models.py` + `test_proxy_images.py`, 902 test liên quan xanh
- [x] AC-2: `allowedImageModels: []` bị 403 ở mọi route Images; `null` tường minh cho mọi model ảnh kể cả khi `allowed_models` có tên ảnh; danh sách tường minh B thắng tên ảnh cũ A (B chạy, A bị 403) và vẫn thắng sau khi DShop ghi lại `allowed_models`; giá trị hỏng bị từ chối; tên sai bị 400 ở POST và PATCH — chứng minh bằng `tests/integration/test_api_key_image_models.py` → `test_api_key_image_models.py` 22/22 SQLite và 22/22 PostgreSQL 18.6; giá trị không phải chuỗi trả 422 như `allowedModels`
- [x] AC-3: PATCH chỉ `allowedModels` **không chứa tên ảnh** không đổi quyền ảnh; `allowedModels` chứa tên ảnh trên key chưa cấu hình vẫn thay danh sách ảnh như client cũ mong đợi; create/list/regenerate/profile trả cùng một chính sách; PATCH chỉ `allowedImageModels` không đổi cột `allowed_models`; danh sách chỉ có tên ảnh không mở model thường — chứng minh bằng `tests/integration/test_api_keys_api.py` → cùng tệp, thêm ca danh sách kế thừa đổi giữa chừng
- [x] AC-4: ghim model thường vẫn tạo ảnh theo chính sách ảnh; ghim model ảnh ngoài chính sách ảnh bị 400 khi lưu — chứng minh bằng test → `test_enforced_model_applies_to_its_own_kind`
- [x] AC-5: migration lên/xuống/lên lại giữ dữ liệu, một head, không lệch schema; hai phiên ghi chen nhau (tắt ảnh ↔ xóa danh sách thường; ghim ↔ giới hạn, cả hai thứ tự) không làm mất lệnh tắt hay để lại model ghim ngoài chính sách, trên SQLite và PostgreSQL thật; khóa bận một lần ở UPDATE đầu tiên thì PATCH vẫn thành công trên trạng thái mới — chứng minh bằng test migration và test chen phiên → test migration + 3 test chen phiên + test khóa bận; bỏ khóa thì 4 test đỏ
### Review
Checkpoint: toàn bộ test AC-1…AC-5 xanh (hợp đồng API và profile đã chốt bằng test route) trước khi sửa frontend; `/ponytail-review` → `/review-impl` chạy một lần trên bản đủ hai phase
### Commit
`feat(api-keys): give each API key its own image-model policy`
## Phase 2: Giao diện
### Goal
Admin chỉnh model ảnh riêng; chủ key nhìn rõ model được gán.
### Các bước
1. Schema, hai hook, `ModelMultiSelect` lọc theo loại, `ImageModelPolicyField`, hai hộp thoại, trang chi tiết.
2. Khối model mới trong `KeyProfileCard`, i18n 4 ngôn ngữ.
3. Test, ảnh render, `docs/api-keys.md`.
### Acceptance criteria
- [x] AC-6: hộp tạo/sửa có ô model ảnh riêng, mặc định All, tắt được; ô model thường không có model ảnh; hộp sửa chỉ gửi danh sách đã đổi; bảng Settings và trang chi tiết phản ánh đúng Tất cả/giới hạn/tắt/không có model thường; replica cũ: PATCH báo lỗi, POST vẫn hiện key và chỉ có toast cảnh báo, không có toast thành công — chứng minh bằng test dialog và test hai trang → 306 test frontend xanh, spy `toast.success`
- [x] AC-7: key-dashboard hiện hai khung với tên đầy đủ, số lượng, các trạng thái Tất cả/Bắt buộc/Không có model thường/Đang tắt, cả ở trang chủ key và trang admin — chứng minh bằng test tích hợp frontend → `key-dashboard-flow`, `admin-key-dashboard-flow`
- [x] AC-8: không tràn ngang, đọc rõ ở 1440/820/390, sáng/tối, vi/en với 15 model — chứng minh bằng ảnh render → ảnh trong `openspec/changes/archive/2026-12-30-separate-api-key-image-models/screenshots/`, đo không tràn ngang
- [x] AC-9: `openspec validate --specs`, change validate strict, lint, typecheck, build frontend đạt — chứng minh bằng lệnh → lint, typecheck, eslint, build, OpenSpec 67/67
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(key-dashboard): show assigned text and image models as separate panels`
## Progress Log
- 2026-12-29: AgentLegion: 0729e41b-4d18-4ee5-8598-338700408aba
- 2026-12-29: Decision: user — "all" áp dụng cho mọi key chưa cấu hình model ảnh (32 key đang chạy được mở thêm).
- 2026-12-29: Decision: auto — Cổng A chốt theo `/review-think` CONSENSUS (2 vòng).
- 2026-12-29: Decision: auto — "tắt" chỉ áp dụng cho Images API, nhãn ghi đúng như vậy; reviewer đồng ý.
- 2026-12-29: Decision: auto — không có ô ghim model ảnh riêng (0/192 key đang ghim model).
- 2026-12-29: review-plan vòng 1: 7 finding, nhận 6 và phần lớn ISSUE-7 (thêm lệnh, giữ một lượt review cuối).
- 2026-12-29: review-plan vòng 2: 7 finding cũ đã xong; nhận thêm ISSUE-8 (toast cảnh báo bị che) và ISSUE-9 (khóa phải nằm trong vòng thử lại SQLite).
- 2026-12-29: Decision: auto — Cổng B chốt theo `/review-plan` APPROVE (3 vòng).
- 2026-12-29: Worker implement: tự implement (mặc định auto).
- 2026-12-29: Tài nguyên test: container PostgreSQL tạm, context desktop-linux, id 9e9990a5868c, label run=mav-1798561416, có volume ẩn danh (xóa bằng docker rm -f -v).
- 2026-12-29: Phase 1 và 2 — xong code và test; ponytail-review `Ship`.
- 2026-12-30: review-impl `review-impl-20261229-001`: APPROVE sau 4 vòng (16 finding, sửa hết; riêng phần 11 test migration cũ ghi cứng head của ISSUE-12 được reviewer chấp nhận giữ).
- 2026-12-30: Decision: auto — key ghim model ảnh: khung model thường ghi "Không có model thường"; không đổi luật ghim (0/192 key đang ghim).
- 2026-12-30: Accepted (user, 30/12/2026); chọn commit và merge vào `feature/multi-file-account-import`, chưa push, chưa dọn.
- 2026-12-30: OpenSpec change đã lưu trữ thành `2026-12-30-separate-api-key-image-models`, spec chính đã cập nhật (67/67 đạt).
