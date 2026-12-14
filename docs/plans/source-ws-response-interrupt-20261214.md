# Source WebSocket chấp nhận response.interrupt
## Plan schema
loop-plan/v1
## Target
Phiên chính Codex 0.177.3 tiếp tục được khi subagent trả kết quả (hoặc người dùng steer) giữa lượt trên model đi qua source session của codex-lb (native và bridged HTTP/SSE). Hiện codex-lb trả `error 400 unsupported_operation` cho frame `response.interrupt` (`{"type":"response.interrupt","response_id":<id>,"mode":"discard_partial_items"}`), Codex coi lượt hỏng và bỏ stream. Sau sửa: interrupt khớp lượt đang chạy được xác nhận bằng `response.interrupt.accepted`, lượt chạy hết và ghi usage đúng một lần; lệnh trễ/sai ID bị bỏ qua không lỗi và không chạm lượt mới; hàng đợi đầy vẫn `429 websocket_queue_full`.

## Hướng làm đã duyệt
Phương án A (người dùng chọn; `/review-think` CONSENSUS 1 vòng, `.cross-review/sessions/review-think-20261214-001/summary.md`):
- `SourceWebSocketTurn` thêm `interrupt_response_id: str | None = None` và `interrupt_acknowledged: bool = False`. Trong `SourceWebSocketSession.send()` (dưới `send_lock`, cùng chỗ đánh dấu handoff), khi event `response.created` được giao cho client và `not turn.interrupt_acknowledged`, thay `interrupt_response_id` bằng `response.id` nếu là chuỗi không rỗng, ngược lại `None` (created mới nhất trước ACK đầu tiên thắng, khớp Codex `responses_websocket.rs:1274-1275` cập nhật id theo mỗi Created; sau ACK, `interrupt_acknowledged` là chốt không mở lại). Đây là id client thật sự thấy (bridged giữ prefix tới visible output; replay là turn mới với id attempt thay thế).
- `_receive`: frame có `type == "response.interrupt"` và không có `stream_id` đi nhánh riêng trước kiểm tra cũ: không dùng hàng đợi, gọi `_acknowledge_interrupt(self.turn, response_id)`. Hàm trả `False` khi ghi ACK lỗi transport (`TimeoutError`, `OSError`, `RuntimeError`, `WebSocketDisconnect`) → `_receive` `return` như client ngắt (đường teardown có giới hạn hiện có: `observe_end` → `"closed"`, cleanup hủy worker, `_finish_interrupted`/settlement như disconnect), không ném exception chung (tránh `502 model_source_websocket_failed` sau terminal).
- `_acknowledge_interrupt`: lấy `send_lock`, kiểm tra lại: `turn is not None and self.turn is turn`, `not turn.owner.warmup`, `not turn.interrupt_acknowledged`, `response_id` là chuỗi bằng `turn.interrupt_response_id`, `not turn.terminal_handed_off`, `not turn.owner.finished`, `not self.deadline_expired` và chưa tới `self.deadline` theo đồng hồ (cờ lifecycle chỉ poll 250 ms). Ghi ACK lỗi đặt `self.transport_failed = True` dưới lock; `send()` kiểm cờ này ngay sau khi lấy lock và raise `WebSocketDisconnect` trước mọi cập nhật handoff/accounting, nên terminal đang chờ lock không bị tính là đã giao. Đạt thì đặt `interrupt_acknowledged = True` và ghi `{"type":"response.interrupt.accepted","response_id":id}` qua cùng đường ghi transport có timeout của `send()`, KHÔNG truyền turn (không chạm accounting/ownership/trace/`content_delivered`). Không đạt: bỏ qua, không gửi gì.
- Bất biến giữ nguyên: một active + một queued, interrupt không thêm attempt, không đổi deadline/ngân sách timeout, một settlement mỗi attempt (ngoại lệ replay có usage giữ theo spec hiện hành).
- Tách phần ghi transport của `send()` thành helper dùng chung để không lặp `wait_for(send_text)` và không lồng lock.

## Phạm vi
- `app/modules/proxy/source_websocket.py`: field, `send()`, `_receive`, helper ACK.
- OpenSpec change `openspec/changes/accept-source-websocket-interrupt/` (proposal, tasks, context, delta spec `model-source-websocket`).
- `docs/model-source-websocket.md` dòng mô tả các control không hỗ trợ.
- Test hồi quy tích hợp mới `tests/integration/test_model_source_websocket_interrupt.py` (thay file repro tạm) và unit test trong `tests/unit/test_source_websocket_bridge.py`.

## Ngoài phạm vi
- Frame đầu tiên của socket (router chung `_prepare_source_websocket_turn`, `api.py:1630`) và subscription WebSocket.
- Cắt upstream / dừng sinh token, chuyển tiếp interrupt tới native upstream, `response.interrupt.failed`.
- Port sang `main` (production chạy nhánh fork).

## Cố ý không làm
- Không dừng inference: Drain chờ hết lượt (tốn token như khi không preempt). Lý do: giữ usage thật, người dùng chọn A.
- Cancel của Codex có deadline ngắn: không bảo đảm giữ socket; hết hạn client đóng → `cancelled/client_disconnected` theo hợp đồng disconnect hiện có.
- Không lưu lịch sử id để chống provider tái dùng `response.id` giữa các lượt: lệnh trễ có thể được ACK ở lượt sau nhưng không đổi generation. Gắn `shortcut:` comment.

## Tệp và symbol
- `app/modules/proxy/source_websocket.py`: `SourceWebSocketTurn` (field mới), `SourceWebSocketSession.send`, `SourceWebSocketSession._receive`, helper mới `_write` / `_acknowledge_interrupt`.
- `tests/unit/test_source_websocket_bridge.py`: unit test mới cho guard ACK.
- `openspec/changes/accept-source-websocket-interrupt/**`, `docs/model-source-websocket.md`.
- `tests/integration/test_model_source_websocket_interrupt.py` (mới); xóa `tests/integration/test_source_ws_interrupt_repro.py`.

## Thay đổi dữ liệu
N/A

## Phân công song song
Làm tuần tự trong phiên này.

## Kiểm thử và kiểm chứng
Fixture upstream trả usage xác định `11/5` cho generation hoàn tất (warmup native dùng `11/0`, vì warmup có output > 0 bị từ chối ở `source_websocket.py:720-727`); disconnect trước terminal assert theo chính sách release/estimate hiện hữu. Mọi ca accounting assert `input_tokens/output_tokens` trên request log và reservation (không chỉ `success`/`finalized`).
- Integration `tests/integration/test_model_source_websocket_interrupt.py` (bridged dùng `stub_source_upstreams`; native dùng upstream WS thật cục bộ như `test_model_source_websocket.py`):
  1. `test_interrupt_ack_then_continuation[bridged|native]`: interrupt khớp → đúng một `response.interrupt.accepted` với id → `response.completed` → cùng socket gửi continuation `previous_response_id`=id vừa xong + tool output → `response.completed` lần hai; kiểm payload upstream lần hai (native giữ `previous_response_id`; bridged dựng lại input đầy đủ), 2 log `success` 11/5, 2 reservation finalized 11/5, upstream không nhận frame interrupt.
  2. `test_interrupt_wrong_or_late_id_is_ignored`: sai ID → không frame trước terminal; interrupt mang id lượt 1 gửi khi lượt 2 đang chạy → không ACK, lượt 2 hoàn tất bình thường.
  3. `test_interrupt_acknowledged_once`: hai interrupt cùng id → một ACK.
  4. `test_interrupt_queue_full_still_429`: lượt chạy + create chờ + interrupt hợp lệ + create thứ ba → ACK và `429 websocket_queue_full`; đúng hai request dispatch, accounting 11/5 mỗi lượt.
  5. `test_unsupported_controls_still_rejected`: `response.interrupt` kèm `stream_id`, `response.cancel` → `400 unsupported_operation`, lượt không đổi.
  6. `test_native_warmup_interrupt_not_acknowledged`: native `generate:false` + interrupt id của nó → không ACK, accounting warmup như cũ.
  7. `test_native_disconnect_after_ack`: native, ACK trước content rồi client đóng → log `cancelled/client_disconnected`, reservation released, admission về 0; đối chứng đóng sau content → settlement theo chính sách hiện có.
- Unit `tests/unit/test_source_websocket_bridge.py` (dùng `_session()`/`_RecordingWebSocket`):
  8. `created` cùng id xen giữa hai interrupt → chỉ một ACK; `created(resp_1)` → `created(resp_2)` trước interrupt → interrupt `resp_1` bị bỏ qua, `resp_2` được ACK; `created(resp_1)` → `created` thiếu id/rỗng → interrupt `resp_1` bị bỏ qua; thiếu id → `created(resp_2)` → `resp_2` được ACK; ACK không làm `content_delivered` đổi.
  9. Hai thứ tự tranh `send_lock`: terminal giữ lock trước → không ACK; ACK trước terminal → ACK rồi terminal.
  10. Chạy chính task `_receive` (bề mặt lỗi là reader task) với input buffer cấp một interrupt hợp lệ và websocket có `send_text` treo tới timeout: `_receive` kết thúc bình thường (không exception, không frame `error`) — đây là tín hiệu `observe_end` dùng để trả `"closed"` và chạy cleanup/settlement; đột biến bỏ xử lý `False` làm test đỏ (reader vẫn chờ frame tiếp theo).
- Thấy đỏ trước khi sửa (ca 1, 3, 4, 7, 8, 9, 10 đỏ với mã hiện tại).
- Lệnh: `~/.agents/bin/test-slot uv run pytest tests/integration/test_model_source_websocket_interrupt.py tests/unit/test_source_websocket_bridge.py -q`; rồi `~/.agents/bin/test-slot uv run pytest tests/integration/test_model_source_websocket.py tests/integration/test_model_source_websocket_http_bridge.py tests/integration/test_model_source_websocket_review.py tests/integration/test_model_source_websocket_lifecycle_review.py -q`; kiểm số test chạy khác 0.
- `uv run ruff check` / `uv run ruff format --check` trên tệp đổi.
- OpenSpec theo CI: `npx --yes @fission-ai/openspec@1.11.0 validate accept-source-websocket-interrupt --strict` ngay sau khi tạo delta và `npx --yes @fission-ai/openspec@1.11.0 validate --specs` ở checkpoint cuối.

## Rollback
Revert commit; không có dữ liệu/migration.

## Tài liệu chức năng
`docs/model-source-websocket.md` (trang docs gắn OpenSpec) cập nhật một câu; repo không có `docs/chuc-nang/`.

## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: race ACK với terminal dưới `send_lock`, ACK không chạm accounting (`content_delivered`), không đổi queue/429, lệnh trễ không chạm lượt mới, bridged replay chỉ ACK id đã giao.

## Plan Review
APPROVE (review-plan review-plan-20261214-001, 2026-12-14) — 4 vòng, 9 issue đã sửa, 0 bác

## Phase 1: ACK response.interrupt trong source session
### Goal
Codex không còn nhận `unsupported_operation` khi Drain/Cancel; lượt và usage không đổi.
### Các bước
1. Tạo OpenSpec change (proposal, tasks, context, delta MODIFIED requirement "Source sessions implement a bounded sequential Responses profile" + scenario mới; scenario "An unsupported control does not interrupt a turn" giữ cho stream_id/steering/cancel khác). `npx --yes @fission-ai/openspec@1.11.0 validate accept-source-websocket-interrupt --strict`.
2. Viết test hồi quy (mục Kiểm thử), chạy thấy đỏ đúng lý do.
3. Sửa `source_websocket.py` theo Hướng làm.
4. Chạy test xanh + test source WS liên quan + ruff.
5. Cập nhật `docs/model-source-websocket.md`; xóa file repro tạm.
### Acceptance criteria
- [x] AC-1: Interrupt khớp lượt đang chạy (bridged và native) nhận đúng một `response.interrupt.accepted` có đúng `response_id`, lượt tới `response.completed`, rồi continuation bằng id đó trên cùng socket hoàn tất; mỗi lượt đúng 1 log `success` và 1 reservation finalized với usage thực 11/5 — chứng minh bằng `pytest tests/integration/test_model_source_websocket_interrupt.py -k "ack_then_continuation"`. — đạt: 2/2 (bridged, native), 14/12
- [x] AC-2: Interrupt sai ID, lặp lại, `created` trùng hoặc đổi id, trễ (khi lượt sau chạy), hoặc cho native warmup không sinh ACK/lỗi và không đổi lượt; race với terminal dưới `send_lock` không ACK sau terminal; ghi ACK lỗi làm reader kết thúc (đường đóng socket) không phát 502 — chứng minh bằng hai lệnh `pytest tests/integration/test_model_source_websocket_interrupt.py -k "ignored or once or warmup"` và `pytest tests/unit/test_source_websocket_bridge.py -k interrupt`. — đạt: integration 3/3, unit 4/4; đột biến bỏ xử lý False làm test 10 đỏ, 14/12
- [x] AC-3: Hàng đợi đầy vẫn `429 websocket_queue_full` khi có interrupt hợp lệ xen giữa; `stream_id`/`response.cancel` vẫn `400 unsupported_operation`; disconnect sau ACK trước content giải phóng reservation và admission — chứng minh bằng `pytest tests/integration/test_model_source_websocket_interrupt.py -k "429 or unsupported or disconnect"`. — đạt: 6/6, 14/12
- [x] AC-4: Các test source WebSocket hiện có vẫn xanh; `openspec@1.11.0 validate accept-source-websocket-interrupt --strict` và `validate --specs` đạt — chứng minh bằng lệnh pytest qua test-slot (mục Kiểm thử) và hai lệnh npx. — đạt: 206 passed (6 file chính) + 129 passed ở 5 file còn lại; 16 lỗi `test_model_source_websocket_error_contract.py::test_unavailable_source_owner_preserves_http_error_envelope` có sẵn trên mã gốc af3ac0cd5 (lỗi nền); openspec change valid, --specs 67/67, 14/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`fix(proxy): acknowledge response.interrupt on source WebSocket sessions`

## Progress Log
- 2026-12-14: Accepted (user, 2026-12-14).
- 2026-12-14: Phase 1 — /review-impl APPROVE sau 2 vòng: sửa 4 issue (transport_failed chặn handoff sau ACK lỗi; guard deadline theo đồng hồ; test warmup có gate + hàng rào; assert token ở test disconnect). Đột biến từng guard → đúng test đỏ. Chạy lại 11 file test source WS + unit: 337 passed, 16 fail lỗi nền error_contract (cũng fail trên HEAD). Plan đã cập nhật mục Hướng làm theo các sửa này.
- 2026-12-14: Phase 1 — /ponytail-review lượt 1: Verdict Ship, 0 Phải sửa / 0 Nên sửa / 0 Có thì tốt.
- 2026-12-14: Phase 1 — OpenSpec change `accept-source-websocket-interrupt` (valid --strict); 11 integration + 4 unit test mới đỏ đúng lý do (`unsupported_operation` / thiếu `_acknowledge_interrupt`) rồi xanh; `source_websocket.py` thêm field turn, `_write`, `_acknowledge_interrupt`, nhánh `_receive`; docs cập nhật; repro tạm đã xóa. Lỗi nền: 16 ca error_contract fail cả trên base. GitNexus: index chỉ có nhánh main (không có source_websocket.py) — dùng grep: `send()` chỉ gọi nội bộ, `SourceWebSocketTurn(` dựng ở api.py:1696 (field mới có default). Tài liệu chức năng: docs/model-source-websocket.md.
- 2026-12-14: Decision: auto — Cổng B tự chốt sau /review-plan APPROVE (4 vòng). Worker implement: tự implement (mặc định auto).
- 2026-12-14: /review-plan vòng 3 REVISE — chấp nhận: mỗi created trước ACK thay id (chuỗi hợp lệ hoặc None).
- 2026-12-14: /review-plan vòng 2 REVISE — chấp nhận: test 10 chạy chính `_receive`, tách lệnh -k AC-2; id theo created mới nhất trước ACK; fixture warmup 11/0.
- 2026-12-14: /review-plan vòng 1 REVISE — chấp nhận 6 issue: ACK lỗi transport đi đường đóng socket; ACK một lần bằng cờ riêng + created đầu thắng; loại warmup; assert usage 11/5 + disconnect sau ACK; continuation end-to-end; lệnh OpenSpec theo CI + unit test.
- 2026-12-14: Tái hiện: interrupt và create kèm stream_id → `400 unsupported_operation`; hai create liên tiếp OK (tests/integration/test_source_ws_interrupt_repro.py).
- 2026-12-14: Decision: auto — Cổng A tự chốt sau `/review-think` CONSENSUS (1 vòng), hướng A do người dùng chọn.
- 2026-12-14: Worktree `.claude/worktrees/ws-interrupt`, nhánh `claude/ws-interrupt` từ `af3ac0cd5` (nhánh fork production).
