# Sửa luồng tạo ảnh và đổi host model sang gpt-6-luna
## Plan schema
loop-plan/v1
## Target
Xử lý các lỗi đã tìm thấy trong luồng `/v1/images/*` (mask bị ngược, chi phí ảnh trên request log sai, alias Codex không giới hạn 16 ảnh, quota bị giữ khi request non-stream hỏng giữa chừng, spec ghi sai tên sự kiện edits) và đổi model nội bộ tạo ảnh sang `gpt-6-luna`.
## Hướng làm đã duyệt
Decision: auto, sau `/review-think` đồng thuận 2 vòng (session review-think-20261219-001).
1. Thứ tự host: `gpt-6-luna`, `gpt-5.6-luna`, `gpt-5.5` (khớp fork production). Fallback khi không ứng viên nào hợp lệ là `gpt-6-luna`. Probe tài khoản mặc định dùng chung resolver nên đổi theo.
2. Câu hướng dẫn mask: ảnh cuối là mask cho ảnh nguồn đầu tiên; chỉ sửa vùng trong suốt hoàn toàn (alpha = 0), giữ nguyên vùng khác.
3. Khi bắt được token ảnh (có input hoặc output), bước đổi tên model trên log cũng thay input/output/cached bằng token ảnh (phần thiếu = 0), xóa `reasoning_tokens`, rồi tính lại chi phí. Không có token ảnh thì giữ hành vi cũ.
4. Alias Codex từ chối hơn 16 ảnh bằng 400 `param=images` trước khi giải mã.
5. Một helper chung thay 4 bản sao "đọc captured → đổi log → quyết toán quota". Lỗi bất kỳ hoặc hủy khi đang gom stream đều đi qua helper: đã có token ảnh thì quyết toán, chưa có thì trả quota. Lỗi lạ ở khung đầu tiên cũng trả quota.
6. Spec sửa tên sự kiện edits thành `image_edit.*`; code không đổi.

Thang nhỏ nhất: dùng lại `_finalize_image_reservation`, khóa fold và cơ chế retry có sẵn; không setting, dependency hay migration mới.
## Phạm vi
Nhánh `claude/sua-luong-tao-anh`, từ `main` local `adb8a0943`. Code, test, OpenSpec change, docs liên quan.
## Ngoài phạm vi
- Deploy, port sang nhánh fork production, sửa log cũ đã ghi sai.
- Gọi upstream thật.
- Model công khai `gpt-image-*`, bootstrap catalog, retry sang host khác.
## Cố ý không làm
- Không gửi mask qua `input_image_mask`: chưa xác nhận backend ChatGPT Codex nhận trường này; nếu không nhận thì mọi lần sửa ảnh có mask sẽ lỗi. Ghi ở context, cần thử thật.
- Không ràng buộc log theo archive id/API key: response id do upstream cấp, duy nhất (reviewer đã rút ý này).
- Log của ảnh thất bại (không có token ảnh) vẫn dùng token host như cũ.
## Tệp và symbol
- `app/core/openai/host_models.py`: `_HOST_MODEL_CANDIDATES`
- `app/modules/proxy/images_service.py`: `_IMAGE_EDIT_MASK_HINT` và comment
- `app/modules/proxy/api.py`: `_prime_upstream_stream`, `_proxy_images_generation_request`, `_proxy_images_edit_request`, `codex_images_edits`, helper mới `_settle_captured_image_usage`
- `app/modules/proxy/_service/request_log.py`: `rewrite_request_log_model`, `_rewrite_request_log_model_once`
- `app/modules/request_logs/repository.py`: `update_model_for_request`
- Test: `tests/integration/test_proxy_images.py`, `test_accounts_api_probe.py`, `test_request_usage_time_rollup.py`; `tests/unit/test_images_translation.py`, `test_request_log_virtual_time.py`
- Docs: `openspec/changes/fix-images-flow-accounting-and-mask/`, `openspec/specs/{images-api-compat,usage-refresh-policy}/spec.md`, `openspec/specs/{images-api-compat,deployment-installation}/context.md`, `docs/reference/settings.md`

GitNexus: `rewrite_request_log_model` báo CRITICAL (406 direct) nhưng grep chỉ có 4 nơi gọi thật, đều trong route ảnh; các symbol khác không có trong index nên dùng grep.
## Thay đổi dữ liệu
N/A — không migration, không sửa dòng cũ.
Giới hạn có sẵn (giữ nguyên): tác vụ sửa log chạy nền, thử lại tối đa 30 giây kể từ lúc tác vụ bắt đầu, mỗi lần chờ ≤ 0,8 giây; hết hạn hoặc lỗi DB thì ghi cảnh báo và dòng log giữ model/token host. Đây là nỗ lực tối đa, không phải bảo đảm. Khóa fold và ba mốc rollup giữ nguyên.
Bất biến: một request ảnh có đúng một chủ quyết toán; "không có token" khác "token bằng 0"; log không phụ thuộc reservation, quyết toán không phụ thuộc response id. Căn cứ khả thi: các spike của reviewer trong phiên review-think-20261219-001 và review-plan-20261219-001.
## Phân công song song
Làm tuần tự trong phiên này.
## Kiểm thử và kiểm chứng
Đỏ → xanh cho từng hành vi. DB test là SQLite tạm của fixture, upstream giả, không credential thật. Chạy qua `~/.agents/bin/test-slot` bằng `.venv` của checkout chính. Không chạy cả bộ: phạm vi khoanh được theo nơi gọi.
Tập nơi gọi: 5 tệp test trên, cùng `test_detached_persistence.py`, `test_accounts_service_probe.py`, `test_images_schemas.py`, `test_report_rollup.py`; ruff check/format, `openspec validate`, type check của repo trên tệp đổi.
## Rollback
Revert commit: dừng hành vi mới cho request sau đó, không viết lại log/quota đã ghi. Không có schema cần khôi phục.
## Tài liệu chức năng
Repo dùng OpenSpec làm tài liệu chức năng: OpenSpec change và `context.md` nêu ở mục Tệp.
## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`.
Security: quota của API key được quyết toán đúng một lần — đã có token ảnh thì tính đúng số đó, chưa có thì trả lại; không được dùng miễn phí bằng cách hủy sau khi ảnh xong. Giới hạn 16 ảnh chặn trước khi giải mã, giữ quota hay chọn tài khoản.
## Plan Review
APPROVE (review-plan 2026-12-19, 2 vòng, session review-plan-20261219-001)
## Phase 1: Sửa luồng ảnh và đổi host model
### Goal
Sáu thay đổi ở Hướng làm có test hồi quy và spec khớp code.
### Các bước
1. Viết OpenSpec change (proposal, tasks, delta cho `images-api-compat` và `usage-refresh-policy`).
2. Viết test, chạy và thấy đỏ đúng lý do.
3. Sửa host, mask, giới hạn ảnh.
4. Thêm tham số token vào `rewrite_request_log_model` → `update_model_for_request`.
5. Tạo helper chung, thay 4 bản sao, nối vào nhánh lỗi/hủy; mở rộng nhánh lỗi của `_prime_upstream_stream` (giữ `ProxyResponseError` đứng trước).
6. Đồng bộ delta vào hai main spec, cập nhật context/docs, chạy kiểm chứng, review hai lượt.
7. Dừng ở Cổng C. Archive OpenSpec change, commit, merge, push chỉ làm khi người dùng nghiệm thu và chọn.
### Acceptance criteria
`PT` = `~/.agents/bin/test-slot ../../../.venv/bin/python -m pytest -q`; `IMG` = `tests/integration/test_proxy_images.py`.
- [x] AC-1: catalog có đủ ba host thì ảnh và probe mặc định chọn `gpt-6-luna` (model dựng riêng trong test bằng `dataclasses.replace`, không thêm vào bootstrap); catalog nguội chọn `gpt-5.6-luna`; không ứng viên thì `gpt-6-luna`; probe chỉ định model giữ nguyên — `PT tests/integration/test_accounts_api_probe.py::test_probe_active_account_returns_snapshot IMG::test_images_generations_returns_envelope_on_success IMG::test_images_generations_prefers_gpt_6_luna_host` — đạt, 2026-12-19
- [x] AC-2: prompt có mask nói rõ chỉ sửa vùng `alpha = 0` của ảnh nguồn đầu tiên và giữ vùng khác, không còn câu "mask is non-transparent"; không mask thì prompt giữ nguyên — `PT tests/unit/test_images_translation.py::TestImagesEditToResponsesRequest` — đạt, 2026-12-19
- [x] AC-3: gọi qua HTTP, token host khác token ảnh: dòng log trong DB mang `gpt-image-2`, token ảnh, `reasoning_tokens` rỗng, chi phí theo token ảnh — `PT IMG::test_images_request_log_records_image_tokens_and_cost` — đạt, 2026-12-19
- [x] AC-4: chỉ có một bộ đếm thì phần thiếu là 0; không có bộ đếm thì token cũ giữ nguyên; gọi kèm token lên dòng đã gộp không đổi model, token hay chi phí của dòng đó — `PT tests/integration/test_request_usage_time_rollup.py -k model_rewrite` — đạt, 2026-12-19
- [x] AC-5: alias Codex nhận 16 ảnh; 17 ảnh bị 400 `param=images`, không giải mã, không gọi upstream — `PT IMG -k codex_images_edits_image_count` — đạt, 2026-12-19
- [x] AC-6: hai route non-stream, sau khi lỗi gốc nổi lên và `drain_persistence_tasks` xong: hủy hoặc lỗi trước khi có token → reservation `released`, quota 0; hủy, `RuntimeError` hoặc `ProxyResponseError` sau khi có token → `finalized` đúng số token ảnh — `PT IMG -k non_streaming_failure_settles_captured_usage` — đạt, 2026-12-19
- [x] AC-7: lỗi lạ ở khung đầu tiên gọi dọn quota đúng một lần và giữ lỗi gốc; `ProxyResponseError` vẫn trả envelope — `PT IMG -k prime_upstream_stream` — đạt, 2026-12-19
- [x] AC-8: change hợp lệ, main spec hợp lệ, và nội dung yêu cầu streaming nêu đúng cả `image_generation.*` lẫn `image_edit.*` — `npx --yes @fission-ai/openspec@1.11.0 validate fix-images-flow-accounting-and-mask --strict`, `npx --yes @fission-ai/openspec@1.11.0 validate --specs`, `grep -n 'image_edit\.' openspec/specs/images-api-compat/spec.md`, `PT tests/unit/test_images_translation.py::TestStreamingEditEventNames` — đạt, 2026-12-19
- [x] AC-9: nơi gọi và kiểm tĩnh sạch trên tệp đổi — `PT IMG tests/unit/test_images_translation.py tests/unit/test_images_schemas.py tests/unit/test_request_log_virtual_time.py tests/unit/test_accounts_service_probe.py tests/integration/test_accounts_api_probe.py tests/integration/test_detached_persistence.py tests/integration/test_request_usage_time_rollup.py tests/integration/test_report_rollup.py`; `ruff check`, `ruff format --check`, `ty check` trên tệp đổi — đạt, 2026-12-19
- Hoàn tất khi AC-1…AC-9 đạt và hai lượt review đạt trên diff cuối.
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
Đề xuất, chỉ dùng khi người dùng chọn Commit ở Cổng C: `fix(images): correct mask polarity, image-token accounting and host model`
## Progress Log
- 2026-12-19: Decision: auto — chế độ đủ (theo quy-trinh-task-auto).
- 2026-12-19: Decision: auto — Cổng A, review-think đồng thuận sau 2 vòng; không đổi hợp đồng ngoài giới hạn 16 ảnh đã có ở `/v1`.
- 2026-12-19: Decision: auto — thứ tự host giữ 5.6-luna và 5.5 làm dự phòng, theo lựa chọn của người dùng trên fork production (43ca73ee5).
- 2026-12-19: Decision: auto — Cổng B, review-plan APPROVE sau 2 vòng, 5 issue đã sửa trong plan. Worker implement: tự implement (mặc định auto).
- 2026-12-19: Phase 1 — implement xong. Test mới đỏ đúng lý do trước khi sửa. 9 tệp test: 309 đạt, 6 đỏ do stub của test mới (không ghi log nên rewrite chờ 30 giây); sửa stub, test_proxy_images 81/81 đạt trên cùng code app. ruff, ty, 3 script kiến trúc, openspec strict và 67/67 spec đạt.
- 2026-12-19: Phase 1 — lệch nhỏ: bỏ `_finalize_image_reservation`, gộp vào helper `_record_image_usage` (plan gọi là `_settle_captured_image_usage`).
- 2026-12-19: Phase 1 — ponytail-review đạt lượt 1; review-impl APPROVE vòng 1, 0 finding. Chờ nghiệm thu Cổng C.
- 2026-12-19: Accepted (user, 2026-12-19).
- 2026-12-19: Người dùng chọn commit, merge, push, dọn. OpenSpec change đã archive (2026-12-19-fix-images-flow-accounting-and-mask).
