# Key hết quota thì không ghi request log lỗi

## Plan schema
loop-plan/v1

## Target
Khi API key đã hết hạn mức (rate limit của chính key), mỗi lần khách gọi tiếp vẫn nhận 429 như cũ nhưng không sinh dòng `request_logs`, nên không bị đếm là request lỗi. Báo cáo gốc: một key ngày 28/12/2026 sinh 3.423 dòng `rate_limit_exceeded` trong 51 phút.

Base: `7f7603df6` (nhánh production `feature/multi-file-account-import` của fork). Nhánh task: `claude/log-rate-limit-key`.

## Hướng làm đã duyệt
Bằng chứng production (chỉ đọc): 3.417/3.423 dòng đến từ `codex_exec`, mỗi dòng một request_id và session_id riêng, cùng một IP. Script của khách mở phiên mới khoảng mỗi giây một lần; codex-lb không nhân bản dòng. Cả 4.180 dòng loại này từ 16/10/2026 đều đi đường model source qua WebSocket.

Nguyên nhân gốc: đường này tạo `SourceDispatch` rồi mới xin quota (`_reserve`). Quota từ chối thì `_worker` gọi `finish_with_forwarding_error`, hàm này ghi một dòng `error` và một metric dispatch lỗi. HTTP và WebSocket tới account từ chối trước khi có dispatch nên không ghi.

Cách sửa (đồng thuận với reviewer sau 1 vòng `/review-think`): trong `SourceWebSocketSession._reserve`, gặp `ModelSourceForwardingError` có status 429 thì gọi `turn.owner.discard()` (có sẵn: chỉ nhả admission, không ghi dòng, không ghi metric) rồi `raise` lại. Trong `_reserve` chưa liên hệ source nào, nên 429 ở đây chỉ có thể do bước kiểm hạn mức của key (gồm cả ca hiếm: admin xóa/reset hạn mức đúng lúc đang giữ chỗ).

Thang nhỏ nhất: cần tồn tại (lỗi thật); dùng lại `discard()`; không code mới ngoài một nhánh `except`.

## Feasibility evidence
- Thử nghiệm cô lập của reviewer trên `7f7603df6` (review-think-20261228-001): 17 ca đạt với bản sửa; bỏ riêng bản sửa thì cả 8 ca có khẳng định mới đều đỏ.
- Lượt thử lại sang source khác bị hạn mức key từ chối (review-plan-20261228-001): giữ đúng một dòng lỗi của source đầu, một reservation `released`, không gọi source thứ hai. Dùng chung một điểm `_reserve` nên không thêm test riêng.

## Invariants
- Hạn mức vẫn chặn y như cũ; phản hồi 429 không đổi.
- Admission nhả đúng một lần; lượt bị từ chối không tạo reservation.
- Lần gọi source đã xảy ra trước đó vẫn giữ dòng log của nó. 429 của provider vẫn ghi `error`.

## Capacity
Không thêm truy vấn, bộ nhớ hay fan-out; bớt một lần ghi DB cho mỗi lượt bị từ chối.

## Phạm vi
- Mọi loại hạn mức của key (token, chi phí; ngày/tuần/lifetime) trên đường model source WebSocket: lượt đầu, lượt sau trên cùng socket, lượt thử lại sang source khác.
- OpenSpec, tài liệu, test tương ứng.

## Ngoài phạm vi
- Dọn 3.423 dòng cũ và số đã cộng vào bảng tổng hợp theo giờ trên production (hỏi ở Cổng C).
- Chặn hoặc làm chậm khách gọi dồn; deploy; port sang `main` (`main` chỉ phục vụ source qua HTTP nên không có lỗi này).

## Cố ý không làm
- Không gộp hay giới hạn số dòng, không thêm status hay setting: HTTP đã không ghi, làm giống HTTP là đủ.
- Không đổi cách đếm lỗi trên dashboard: 429 do nhà cung cấp trả về vẫn là lỗi thật và vẫn được ghi.
- Lỗi khác ở bước xin quota (401 key bị thu hồi, 502 lỗi DB, 504 hết giờ) vẫn ghi dòng lỗi.
- Không phân biệt ca 429 do admin xóa/reset hạn mức đúng lúc đang giữ chỗ (cửa sổ vài mili giây): cũng không ghi dòng, giống HTTP.
- Hệ quả chấp nhận: Request Logs không còn cho thấy key đang bị chặn; thanh hạn mức của key vẫn hiện đầy 100%.

## Tệp và symbol
- `app/modules/proxy/source_websocket.py` · `_reserve`
- `tests/integration/test_model_source_websocket_error_contract.py` · `test_source_quota_errors_match_http_without_new_reservations`
- `openspec/changes/skip-request-log-for-key-quota-refusals/` (proposal, tasks, delta `model-source-websocket`)
- `docs/model-source-websocket.md`

## Thay đổi dữ liệu
N/A

## Phân công song song
Làm tuần tự trong phiên này.

## Kiểm thử và kiểm chứng
- Đỏ trước khi sửa: thêm khẳng định các dòng `request_logs` của key và kết quả `model_source_dispatch_total` vào test 8 ca có sẵn (4 route × socket mới/dùng lại): cả hai là `[]` khi socket mới, `["success"]` khi dùng lại.
- Hồi quy: `test_model_source_websocket_error_contract.py` (trừ ca đỏ nền đã biết), `test_model_source_websocket_http_bridge.py` (có ca 429 do provider vẫn ghi dòng), `test_model_source_websocket.py`, `tests/unit/test_source_dispatch.py`.
- Đỏ nền đã biết: `test_unavailable_source_owner_preserves_http_error_envelope` (16 ca), `test_source_websocket_bridge.py::test_interrupt_acknowledgement_write_failure_ends_the_reader`.
- Lệnh (chạy trong worktree, test qua `~/.agents/bin/test-slot`), với `T=tests/integration/test_model_source_websocket`:
  - L1: `uv run pytest ${T}_error_contract.py -k test_source_quota_errors_match_http_without_new_reservations`
  - L2: `uv run pytest ${T}_http_bridge.py::test_bridge_source_rejection_returns_http_envelope`
  - L3: `uv run pytest ${T}_error_contract.py ${T}_http_bridge.py ${T}.py tests/unit/test_source_dispatch.py --deselect ${T}_error_contract.py::test_unavailable_source_owner_preserves_http_error_envelope`
  - L4: `uv run ruff check` + `uv run ruff format --check` + `uv run ty check` trên hai tệp Python đã sửa; `npx --yes @fission-ai/openspec@1.11.0 validate skip-request-log-for-key-quota-refusals --strict --no-interactive`; sau khi archive: `... validate model-source-websocket --type spec --strict --no-interactive`

## Rollback
Revert commit và deploy lại; không có dữ liệu hay schema phải hoàn tác.

## Tài liệu chức năng
Repo dùng OpenSpec làm nguồn chuẩn; cập nhật delta spec và `docs/model-source-websocket.md` thay cho `docs/chuc-nang/`.

## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: 429 của provider không bị nuốt mất dòng log; admission nhả đúng một lần.
Security: không đổi ranh giới bảo mật (hạn mức vẫn chặn y như cũ, phản hồi không đổi).

## Plan Review
APPROVE (review-plan review-plan-20261228-001, 2026-12-29)

## Phase 1: Không ghi dòng lỗi khi key hết quota
### Goal
Lượt bị hạn mức của key từ chối không để lại dòng log hay metric dispatch; mọi lỗi khác giữ nguyên.
### Các bước
1. Viết delta OpenSpec: yêu cầu mới "Turns refused by the key's own limits are not dispatched attempts", nêu rõ lượt bị từ chối không phải một attempt (kể cả lượt thay thế), attempt trước đó giữ dòng log, lỗi vận hành và 429 của provider vẫn ghi.
2. Thêm khẳng định vào test, chạy và thấy đỏ vì thừa dòng `error`.
3. Sửa `_reserve`, chạy lại thấy xanh.
4. Thêm một câu vào `docs/model-source-websocket.md`.
5. Chạy hồi quy, lint, type check, validate spec.
6. Sau khi review đạt: đồng bộ delta vào `openspec/specs/model-source-websocket/spec.md` và archive change bằng `openspec archive`, validate lại spec chính.
### Acceptance criteria
- [x] AC-1: Key hết quota gọi qua source WebSocket nhận 429 giống HTTP và không có dòng `request_logs` hay `model_source_dispatch_total` cho lượt đó, ở cả 4 route, socket mới lẫn dùng lại — chứng minh bằng L1 (8 ca), đỏ khi bỏ bản sửa — đạt: 8/8, đỏ 8/8 khi chưa sửa, 29/12
- [x] AC-2: 429 do provider trả về vẫn ghi dòng `error` — chứng minh bằng L2 — đạt: 1/1, 29/12
- [x] AC-3: Không có test nào đỏ thêm so với nền ở các tệp hồi quy đã nêu — chứng minh bằng L3 — đạt: 282 đạt, 16 ca đỏ nền bỏ ra, 29/12
- [x] AC-4: Lint, format, type check và validate spec sạch cho phần thay đổi — chứng minh bằng L4 — đạt: make lint, ty, openspec sạch, 29/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`fix(model-sources): stop logging API-key limit refusals as failed requests`

## Completion Criteria
AC-1 đến AC-4 đạt trên bản code cuối; `/ponytail-review` và `/review-impl` đạt; OpenSpec đã đồng bộ và archive.

## Progress Log
AgentLegion: 59492c32-e49a-4152-bc81-cb6c59ce71db
- 2026-12-29: `/review-think` đồng thuận sau 1 vòng (phiên review-think-20261228-001).
- 2026-12-29: Decision: auto — Cổng A tự chốt: dùng `discard()` cho 429 trong `_reserve`; reviewer đồng thuận, khớp hành vi HTTP hiện có.
- 2026-12-29: `/review-plan` APPROVE sau 2 vòng, 3 issue đã sửa trong plan.
- 2026-12-29: Decision: auto — Cổng B tự chốt; reviewer APPROVE, không chạm điểm quan trọng.
- 2026-12-29: Worker implement: tự implement (mặc định auto).
- 2026-12-29: GitNexus `impact`: không dùng được (index dựng từ `main`, không có `_reserve`); thay bằng grep: 2 nơi gọi, cùng trong `_worker`.
- 2026-12-29: Phase 1 — đỏ trước khi sửa 8/8 ca (thừa dòng `error`), sửa xong 8/8 xanh; L3 282 đạt; lint, ty, openspec sạch. `/ponytail-review` đạt lượt 1.
- 2026-12-29: Decision: auto — `/review-impl` ISSUE-1: 429 do admin xóa/reset hạn mức đúng lúc giữ chỗ cũng không ghi dòng; giữ code, sửa câu chữ spec. Lý do: khớp HTTP, tránh thêm kiểu lỗi nội bộ cho một cửa sổ vài mili giây.
- 2026-12-29: Phase 1 — `/review-impl` APPROVE sau 2 vòng; OpenSpec đã đồng bộ và archive; L3 chạy lại trên bản cuối 282 đạt. GitNexus `detect_changes` không chạy (index của `main`). Chờ nghiệm thu.
- 2026-12-29: Accepted (user, 2026-12-29); giữ nguyên log cũ trên production.
- 2026-12-29: người dùng chọn commit, merge, push, dọn và deploy production.
