# Giữ kết nối cho request tạo ảnh lâu
## Plan schema
loop-plan/v1
## Target
Request tạo ảnh lâu hơn ~2 phút phải tới được client qua Cloudflare Tunnel. Người dùng chốt 2026-12-22: sau 90 giây mở phản hồi HTTP 200, gửi khoảng trắng mỗi 10 giây (JSON vẫn hợp lệ), rồi gửi ảnh; lỗi sau 90 giây trả 200 kèm error envelope; trước 90 giây giữ nguyên mọi thứ.
## Hướng làm đã duyệt
- Bằng chứng: production 2026-12-22, 3 ảnh non-stream 133-143 s, server ghi success, HAProxy `CD--`; các ảnh ≤60 s đều xong bình thường. Cloudflare 524 là suy luận.
- Gộp hai đoạn sau `stream_responses` giống hệt nhau của generations và edits (prime, stream SSE, collect, settle, map lỗi, observability) thành một hàm `_images_upstream_response`.
- Non-stream: chạy hàm đó như một task. Mốc 90 s tính từ `IMAGE_ROUTE_STARTED_AT_STATE` (middleware ingress), không có thì `started_at`. Xong trước mốc thì trả Response nguyên trạng. Chưa xong thì trả `_ImageKeepaliveResponse` (con của `StreamingResponse`), body = `b" "` ngay, rồi mỗi `sse_keepalive_interval_seconds`, rồi body của Response thật.
- Client rời sau mốc 90 s: không hủy; `__call__` chờ task xong trong `finally` (shield) để settle đúng usage đã dùng, giống hành vi hiện tại, và request vẫn tính là in-flight khi shutdown. Khi chính task ASGI bị `Task.cancel()` (shutdown hết thời gian chờ), hoặc handler bị hủy trước mốc: hủy worker một lần, chờ nó settle/release bằng `_await_task_deferring_cancellation`, rồi ném tiếp cancellation.
- Vòng đời worker trong `_ImageKeepaliveResponse.__call__`: một `except asyncio.CancelledError` bao cả lúc gửi lẫn lúc chờ. Client rời thường (scope của Starlette tự hủy, hoặc `OSError` khi gửi) → chờ worker xong tự nhiên. `CancelledError` ra tới `__call__` (hủy thật) → `task.cancel()` đúng một lần, `_await_task_deferring_cancellation(task)` (hủy lần hai không ngắt được), rồi mới ném tiếp. Vì `__call__` chưa trả về, middleware in-flight chưa giảm số đếm trước khi worker xong.
- Header sau mốc: status 200, `Content-Type: application/json`, header rate-limit, `Cache-Control: no-cache, no-transform`. Không chép header của Response bên trong, nên không có `Content-Length`. Body = khoảng trắng + đúng byte body gốc. Trước mốc: trả nguyên Response gốc.
- Lỗi không lường trước sau mốc: envelope `server_error` chung chung, log + observability status 500.
- stream=true: bọc stream đã dịch bằng `inject_sse_keepalives` (comment SSE).
## Phạm vi
`/v1/images/generations`, `/v1/images/edits` và alias `/backend-api/codex`, trên `main`.
## Ngoài phạm vi
- Port sang nhánh fork production và deploy: hỏi người dùng sau nghiệm thu, vì cần quyền deploy. Kiểm qua domain công khai làm sau deploy.
- API job bất đồng bộ, giới hạn chất lượng ảnh, chống gửi trùng.
## Cố ý không làm
- Không sửa hai lỗ hổng có sẵn mà review-think nêu, vì thay đổi này không tạo ra chúng: release trong nhánh `ProxyResponseError` của `_prime_upstream_stream` có thể bị hủy giữa chừng; generator SSE bị bỏ khi đang kẹt ở lệnh gửi chỉ được đóng khi GC (mọi stream SSE dùng `StreamingResponse` thường đều vậy, vd. chat completions). Ghi lại để làm task riêng.
- Worker lỗi bất ngờ khi client đã rời: để asyncio log lỗi kèm traceback, không thêm đường xử lý riêng.
- Không thêm setting cho mốc 90 s (hằng số trong `api.py`).
- Không giữ kết nối SSE trong lúc chờ khung upstream đầu tiên: giữ hợp đồng lỗi trước khung đầu.
- `sse_keepalive_interval_seconds = 0` tắt nhịp định kỳ; chỉ còn khoảng trắng đầu tiên.
## Tệp và symbol
- `app/modules/proxy/api.py`: `_proxy_images_generation_request`, `_proxy_images_edit_request` (sửa), `_images_upstream_response`, `_image_response_with_keepalive`, `_ImageKeepaliveResponse` (mới)
- `app/modules/proxy/images_observability.py`: `image_route_elapsed_seconds` (tách từ code có sẵn để không thêm chỗ đọc đồng hồ)
- `openspec/specs/proxy-architecture/spec.md`: hạn mức timing của `api.py` 19 → 14 vì gộp code trùng
- `app/core/handlers/exceptions.py`: `_IMAGE_ROUTE_PATHS` thêm alias trùng tiền tố `/v1/` để có mốc ingress
- `tests/integration/test_proxy_images.py`
- `openspec/changes/keep-long-image-requests-alive/` (proposal, tasks, delta spec `images-api-compat`), `openspec/specs/images-api-compat/context.md`
## Thay đổi dữ liệu
N/A
## Phân công song song
Làm tuần tự trong phiên này
## Kiểm thử và kiểm chứng
Test tích hợp với mốc rút ngắn bằng monkeypatch; gọi ASGI trực tiếp cho ca client rời kết nối. Chạy toàn bộ `test_proxy_images.py`, test keepalive SSE, các gate kiến trúc/timing, ruff, ty, openspec (lệnh cụ thể ở từng AC).
## Rollback
Revert commit; không có dữ liệu hay setting.
## Tài liệu chức năng
Repo dùng OpenSpec: delta spec và `context.md` ở trên.
## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: quyền sở hữu task, settle đúng một lần, ca client rời kết nối, tương thích trước mốc.
## Plan Review
APPROVE (review-plan review-plan-20261222-001, 2026-12-22)
## Phase 1: Giữ kết nối ảnh lâu
### Goal
Ảnh lâu tới được client, quota vẫn settle đúng một lần.
### Các bước
1. OpenSpec change. 2. Test đỏ. 3. Gộp hàm chung (test cũ vẫn xanh). 4. Keepalive JSON và SSE. 5. Gate, review.
### Acceptance criteria
Lệnh test chung: `~/.agents/bin/test-slot .venv/bin/pytest tests/integration/test_proxy_images.py -k <tên>`; kỳ vọng: có chạy test đúng tên, exit 0. Test gọi route thật qua ASGI; mốc 90 s được rút ngắn bằng monkeypatch, giá trị hằng số 90.0 được assert riêng.
- [x] AC-1: Trước mốc giữ nguyên status, header, body — toàn bộ test cũ trong `test_proxy_images.py` xanh; `-k image_wait_budget` assert còn 1 s ở giây 89, 0 ở giây 90 và 91, tính từ ingress — đạt: test cũ + image_wait_budget xanh, 22/12
- [x] AC-2: Quá mốc, kể cả khi chưa có khung đầu: 200, không `Content-Length`, có header rate-limit khi có, body bắt đầu bằng khoảng trắng và parse ra ảnh, reservation finalize một lần, cả generations và edits; alias codex dùng chung handler — `-k slow_image_sends_whitespace`; interval 0 chỉ có một khoảng trắng — `-k slow_image_zero_interval` — đạt: slow_image_sends_whitespace, zero_interval, budget_starts_at_ingress xanh, 22/12
- [x] AC-3: Lỗi đã map và lỗi bất ngờ sau mốc: 200 kèm error envelope, log ghi status thật, không lộ nội dung exception — `-k slow_image_late_error` — đạt: late_error (3 ca), unserializable xanh, 22/12
- [x] AC-4: Client rời trước hoặc trong lúc gửi body, và `OSError` khi gửi: worker xong, finalize một lần — `-k slow_image_disconnect`; ASGI task bị `cancel()` hai lần khi đang chờ: worker đã xong và reservation đã release hoặc đã bàn giao cho tác vụ settlement có theo dõi (`drain_persistence_tasks`) trước khi ASGI task kết thúc — `-k slow_image_forced_cancel` — đạt: disconnect (3 ca), forced_cancel xanh, 22/12
- [x] AC-5: stream=true im lặng có `: keepalive`, sự kiện và `[DONE]` không đổi — `-k image_stream_keepalive` — đạt: image_stream_keepalive (2 ca) xanh, 22/12
- [x] AC-6: `make lint` , `make typecheck`, `npx --yes @fission-ai/openspec@1.11.0 validate keep-long-image-requests-alive --strict` và `validate --specs` — exit 0 — đạt cho phần thay đổi; `make lint`/`make typecheck` còn đỏ vì lỗi nền trên main (migration topology, 2 lỗi ty), 22/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`fix(images): keep long image requests alive past the edge timeout`
## Progress Log
- 2026-12-22: Decision: user — mốc 90 s, khoảng trắng 10 s, lỗi muộn trả 200 kèm envelope. Worker implement: tự implement.
- 2026-12-22: review-think 2 vòng, đồng thuận về JSON; nhận 2 điều kiện cuối (hủy khi shutdown, mốc từ ingress). Decision: auto — Cổng A theo hướng người dùng đã chốt.
- 2026-12-22: Decision: auto — Cổng B: /review-plan APPROVE sau 2 vòng, không chạm điểm quan trọng mới.
- 2026-12-22: Phase 1 — code xong; bỏ từng phần logic thì test tương ứng đỏ (429 thay vì 200, thiếu khoảng trắng, thiếu keepalive, reservation kẹt `reserved`, worker treo). Lỗi nền trên main: migration topology so với origin/main, 2 lỗi ty ở test model registry.
- 2026-12-22: review-impl vòng 1: 6 finding, nhận cả 6. Decision: auto — khi bị hủy, cam kết bàn giao reservation cho settlement có theo dõi thay vì chờ ghi DB xong; đúng hợp đồng kế toán hiện có trong spec images-api-compat, không đổi hành vi, chỉ làm rõ câu chữ.
- 2026-12-22: review-impl vòng 2: ISSUE-8 nhận (test dùng mốc dương thật); ISSUE-7 bác phần code, làm rõ spec: kết quả đã có khi hết chờ thì trả nguyên trạng. Decision: auto.
- 2026-12-22: Phase 1 — review-impl APPROVE sau 3 vòng (8 finding: sửa 7, bác phần code của 1 và làm rõ spec). ponytail-review đạt sau 1 lượt. Chờ nghiệm thu.
- 2026-12-22: Accepted (user, 2026-12-22).
