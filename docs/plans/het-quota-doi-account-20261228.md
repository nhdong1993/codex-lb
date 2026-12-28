# Hết quota thì đổi account thay vì báo lỗi "Previous response owner account is unavailable"

## Plan schema
loop-plan/v1

## Target
Khi account Free đang phục vụ một lượt Codex hết quota, proxy tự chuyển lượt đó sang account khác (tối đa 3 account cho một lượt), người dùng không thấy lỗi "Previous response owner account is unavailable; retry later.". Session không bám lại vào account đã cạn. Không cần cấu hình gì thêm.

Base: `6b241d8e4` (nhánh production `feature/multi-file-account-import` của fork). Nhánh task: `claude/het-quota-doi-account`.

## Hướng làm đã duyệt
Bằng chứng production (chỉ đọc, 6 ngày): 452 lỗi, tất cả qua WebSocket. 300/301 dòng "Proxy preferred account unavailable" là `reattach` ngay sau lượt đầu. 305/305 replay là affinity `prompt_cache` theo thread, có API key. Sau lỗi, request kế tiếp của cùng session thành công trên account khác 252 lần, 0 lần `invalid_encrypted_content`.

Nguyên nhân gốc:
1. **Ghim sai.** Upstream báo hết quota trước `response.created`. Nhánh replay có sẵn dựa vào penalty để đổi account, nhưng lúc gửi request `_bind_websocket_request_dispatch_owner` đã ghim lượt vào chính account vừa cạn, nên reconnect chắc chắn thất bại. `_select_websocket_connect_account` còn ghim ngay khi chọn, trước khi gửi byte nào (handshake 429, 8 lỗi).
2. **Mất thời điểm reset.** Nhánh replay chỉ chuyển `message` cho penalty, bỏ `resets_at`/`resets_in_seconds`. Account cạn cả tháng chỉ bị khóa ~31 giây rồi được chọn lại.
3. **Kẹt sticky.** Có một account `burn_first` đang bị khóa thì `burn_first_reallocate` tắt việc rời khỏi account đã vượt ngưỡng quota.

Cách sửa (đồng thuận với reviewer sau 2 vòng `/review-think`):
- **S1** Lượt bị từ chối vì quota trước khi upstream nhận, và chỉ bị ghim do chính proxy đã gửi nó, thì bỏ ghim, trả lease tạo response của account cũ, đặt `reallocate_sticky=True` cho lần nối lại (không có cờ này, affinity theo thread có thể trả lại đúng account sắp reset trong 10 giây và giữ mapping cũ), rồi để lần chọn bình thường chọn account khác. Hard owner thật vẫn được selector giữ.
- **S2** Cho thêm một replay quota nữa (tổng 3 lần gửi body), chỉ khi mọi replay trước đó đều do quota và trên account khác nhau.
- **S3** Terminal quota có output hoặc output token thì không replay.
- **S4** Giữ reset hint khi ghi penalty, cả ở nhánh replay lẫn khi kết thúc lượt với frame lỗi dạng phẳng/không có `type`.
- **S5** Bỏ khối ghim lúc chọn account; ghim ở điểm gửi vẫn giữ.
- **S6** Bỏ điều kiện `burn_first` chặn việc rời account cạn.
- **S7** Khi nối lại, chọn account theo policy API key đã làm mới của lượt (`request_state.api_key`) thay vì policy lúc handshake, để không ra ngoài phạm vi account hiện hành của key.

Thang nhỏ nhất: cần tồn tại (lỗi thật); dùng lại nhánh replay, `_terminal_payload_reports_output`, `_upstream_error_from_openai`, `_WEBSOCKET_MAX_ACCOUNT_ATTEMPTS`; S5 và S6 là xóa code; không dependency, setting hay migration.

## Phạm vi
- WebSocket trực tiếp của Codex (`/backend-api/codex/responses` và `/v1/responses` dạng WS).
- Chọn account sticky dùng chung (S6).
- OpenSpec và test tương ứng.

## Ngoài phạm vi
- HTTP streaming và HTTP bridge (0 lỗi trong 6 ngày, code riêng).
- Port sang `main` local; deploy production (hỏi ở Cổng C).

## Cố ý không làm
- Không thêm setting: 3 account là hằng số có sẵn.
- Không thêm bộ lọc loại payload: lượt đầu vốn đã được gửi tới account bất kỳ, và client gửi lại cũng vậy, nên lọc không bảo vệ gì thêm.
- Không đếm chung handshake với số lần gửi body: handshake không mang body, vẫn bị chặn bởi 3 lần chọn account mỗi vòng và deadline gốc.
- Không hoãn penalty: mỗi lần từ chối ghi ngay như nhánh replay WebSocket hiện có. Hoãn tới khi settle sẽ để account cạn tiếp tục được chọn cho request khác suốt thời gian C trả lời (đúng lỗi đang sửa), tính sai thời điểm reset và có thể đè trạng thái mới hơn (ISSUE-4, ISSUE-5). Lần từ chối cuối cùng vẫn settle trước rồi mới ghi, như hiện tại.
- Không thêm `excluded_account_ids`: penalty ghi ngay đã loại account khỏi lần chọn kế tiếp; loại tường minh sẽ làm kẹt lượt nếu có hard owner.
- Từ chối vì quá tải (`server_is_overloaded`) giữ nguyên hành vi.
- Cả 3 account đều cạn: trả lỗi quota thật của upstream như hiện nay.

## Tệp và symbol
- `app/modules/proxy/_service/support.py`: `_WebSocketRequestState` thêm `quota_rejected_account_ids: set[str]`.
- `app/modules/proxy/_service/websocket/helpers.py`:
  - hằng `_WEBSOCKET_QUOTA_REJECTION_CODES` (5 mã đang liệt kê sẵn trong classifier, dùng lại ở đó);
  - `_websocket_event_upstream_error(event_type, payload) -> UpstreamError` (S4);
  - `_release_websocket_quota_rejected_dispatch_owner(request_state) -> bool` (S1);
  - `_websocket_precreated_retry_error_code` thêm kwarg `account_id: str | None = None` (HTTP bridge không truyền nên S2 và S3 không áp cho bridge). Khi đã replay: chỉ đi tiếp nếu mã là quota, `replay_count == len(quota_rejected_account_ids)`, account hiện tại chưa nằm trong tập đó và còn dưới 3 lần gửi.
- `app/modules/proxy/_service/websocket/mixin.py`: `_process_upstream_websocket_text` (nhánh `capacity_error`, 2 lệnh gọi classifier, 3 chỗ ghi penalty chỉ có message); `_finalize_websocket_request_state` (S4: dùng cùng helper khi không có lỗi typed); lệnh gọi `_connect_proxy_websocket` (S7, một dòng); `_select_websocket_connect_account` (xóa khối ghim).
- `app/modules/proxy/_load_balancer/sticky_selection.py`: `_run_select_with_stickiness`, bỏ phép dò `burn_first_candidates`, giữ `pinned.routing_policy != ROUTING_POLICY_BURN_FIRST`.
- OpenSpec: change `openspec/changes/fail-over-quota-rejected-websocket-turns/` (proposal, tasks, delta `responses-api-compat` và `account-routing`); `openspec/specs/responses-api-compat/context.md` mục owner fencing.
- Test: `tests/unit/test_proxy_utils.py`, `tests/unit/test_select_with_stickiness.py`, `tests/integration/test_websocket_quota_failover.py` (mới).

## Thay đổi dữ liệu
N/A

## Phân công song song
Làm tuần tự trong phiên này (cùng tệp, logic đan nhau).

## Kiểm thử và kiểm chứng
Test đỏ trước, xanh sau. Test nặng chạy qua `~/.agents/bin/test-slot`. Không chạy cả bộ (xdist hay treo, xem ghi chú dự án); chạy các tệp test bị ảnh hưởng, rồi so lỗi còn lại với base.

## Rollback
Không migration, không đổi schema hay API: revert commit và deploy lại bản `6b241d8e4`.

## Tài liệu chức năng
Repo dùng OpenSpec làm SSOT: cập nhật delta spec và `context.md` nêu ở trên. Không có `docs/chuc-nang/`; `docs/` không mô tả hành vi này nên không đổi.

## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: không gửi trùng lượt đã chạy; các pin thật (previous_response_id của client, file, turn-state, conversation, hard affinity) vẫn chặn; trả lease tạo response; phạm vi account của API key.
Security: việc chọn account khác vẫn qua cùng bộ lọc scope/reserved/plan, và dùng policy API key đã làm mới của lượt (S7, AC-7). Không đổi xác thực hay phân quyền.

## Plan Review
APPROVE (review-plan review-plan-20261228-001, 2026-12-28)

## Phase 1: Đổi account khi hết quota

### Goal
Lượt Codex bị từ chối vì hết quota được phục vụ bởi account khác trong cùng request, và account cạn không được chọn lại trước khi reset.

### Các bước
1. Viết OpenSpec change. Sửa requirement "Account-bound retries remain on their dispatch owner": thêm ngoại lệ cho từ chối quota trước khi nhận trên WebSocket trực tiếp, giới hạn 3 lần gửi, giữ reset hint, phạm vi API key của lượt; scenario tương ứng. Thêm requirement ở `account-routing` cho việc rời account vượt ngưỡng không phụ thuộc account `burn_first` khác.
2. S6: test ba account (A ghim 100%, X `burn_first` đang khóa, B khỏe) đỏ → bỏ phép dò → xanh. Thêm ca pool không có account nào tốt hơn thì vẫn giữ A.
3. S5: đổi `test_connect_proxy_websocket_account_bound_replay_stays_on_owner` thành hai test: handshake 429 trước khi gửi thì mở được B; body đã gửi (có `replay_required_account_id`) thì vẫn ở lại owner.
4. S4: test đơn vị cho helper với frame lồng, phẳng, `response.failed`, không có hint; test integration xem `_handle_stream_error` nhận hint ở lần 1, lần 2, lần cuối và ở terminal có output (không replay).
5. S1 + S3 + S7: test integration qua route WebSocket thật, load balancer và DB thật, chỉ giả socket upstream (`_open_upstream_websocket`). Affinity giống production: `/backend-api/codex/responses` với header `session_id` + `thread-id` (dấu gạch nối; `thread_id` sẽ rơi vào affinity khác), có reasoning mã hóa. Kiểm affinity thu được là `prompt_cache`/`thread_header` và mapping thread đã lưu trỏ sang B.
6. S2: A cạn → B cạn → C thành công; cả ba cạn → client nhận mã quota thật sau đúng 3 body.
7. Các pin phải giữ và chuỗi hỗn hợp: `previous_response_id` của client, file pin, turn-state, conversation; stale-anchor rồi quota: terminal quota không stage thêm replay và giữ owner gốc; quota → auth và quota → quota → auth với body trung tính, refresh token giả lập thành công: lượt vẫn hồi phục trên cùng account sau refresh như hiện nay.
8. **Checkpoint trạng thái** trước review: soát diff nhánh replay theo bảng bất biến bên dưới, chạy lại các test AC-1..AC-7 một lượt.
9. Kiểm chứng AC-8.

Bất biến phải giữ (đối chiếu ở bước 8):
- Chỉ replay khi upstream chưa nhận lượt: chưa có `response.created`, chưa gửi sự kiện nào của response cho client (telemetry kết nối như `codex.rate_limits` không tính), không có request khác chung socket, terminal không có output.
- Từ chối quota đưa một lượt tới tối đa 3 account; phục hồi lỗi auth giữ giới hạn riêng theo account như hiện nay; mỗi vòng nối lại tối đa 3 lần **chọn account** (refresh 401 và phục hồi mạng có sẵn có thể mở thêm socket, không đổi); deadline gốc của request không được làm mới.
- Lease tạo response của account cũ được trả trước khi chọn account mới; account mới lấy lease riêng; lease và reservation đều được trả khi không chọn được account thay thế.
- HTTP bridge và lượt chỉ có lỗi auth không đổi hành vi.

Bằng chứng khả thi: các spike của reviewer trong hai phiên review (selector thật với `reallocate_sticky`, xóa khối ghim mở được B, 3 account với `burn_first` khóa).

### Acceptance criteria
Lệnh: `cd <worktree> && TEST_SLOT_NAME="quota replay" TEST_SLOT_WEIGHT=light ~/.agents/bin/test-slot .venv/bin/python -m pytest -q <tệp> -k <tên>`. IT = `tests/integration/test_websocket_quota_failover.py` (mới), UP = `tests/unit/test_proxy_utils.py`, US = `tests/unit/test_select_with_stickiness.py`.
- [x] AC-1: Lượt có reasoning mã hóa bị A từ chối `usage_limit_reached` trước `response.created` được B phục vụ, client không thấy lỗi, sticky chuyển sang B, kể cả khi A reset sau 5 giây — `IT -k "moves_to_another_account"` (đỏ trên base). — đạt: trong lượt 2345 test pass, 28/12
- [x] AC-2: A, B cạn thì C phục vụ; cả ba cạn thì client nhận `usage_limit_reached` và upstream nhận đúng 3 body; không còn account thay thế thì client nhận lỗi chọn account thật, lease và reservation được trả — `IT -k "third_account or all_exhausted or no_replacement"`. — đạt: trong lượt 2345 test pass, 28/12
- [x] AC-3: Handshake 429 trước khi gửi không ghim account, B được mở; body đã gửi mà còn pin thật thì không sang B — `UP -k "account_bound"` (đỏ trên base). — đạt: trong lượt 2345 test pass, 28/12
- [x] AC-4: Penalty mang đúng `resets_at`/`resets_in_seconds` ở mọi dạng frame, ở lần 1, lần 2, lần cuối và terminal không replay; `accounts.reset_at` của A khớp hint — `IT -k "reset_hint"` (đỏ trên base). — đạt: trong lượt 2345 test pass, 28/12
- [x] AC-5: Session ghim vào account 100% chuyển sang account khỏe dù có `burn_first` khác đang khóa; không có account tốt hơn thì giữ nguyên — `US -k "burn_first"` (đỏ trên base). — đạt: trong lượt 2345 test pass, 28/12
- [x] AC-6: `previous_response_id` của client, file pin, turn-state, conversation, hard owner cũ vẫn không sang account khác; terminal có output không replay; stale-anchor → quota không replay thêm; phục hồi auth sau từ chối quota vẫn hoạt động — `IT -k "stays or output or auth_recovery"`. — đạt: trong lượt 2345 test pass, 28/12
- [x] AC-7: Key bị thu hẹp phạm vi account trong lúc socket đang mở: lần chọn thay thế chỉ dùng phạm vi mới — `IT -k "refreshed_scope"` (đỏ trên base). — đạt: trong lượt 2345 test pass, 28/12
- [x] AC-8: Không có lỗi mới so với base ở `UP`, `US`, `tests/unit/test_load_balancer*.py`, `tests/integration/test_proxy_websocket_responses.py`, `tests/integration/test_http_responses_bridge.py`; `make lint`, `uv run ty check`; `npx --yes @fission-ai/openspec@1.11.0 validate fail-over-quota-rejected-websocket-turns --strict` và `validate --specs`. — đạt: 2345 test (WebSocket, selector, sticky) + 1257 test HTTP bridge pass, `make lint` đạt, `ty` 188 cảnh báo giống hệt base, openspec 67/67, 28/12

### Review
Checkpoint: `/ponytail-review` → `/review-impl`

### Commit
`fix(proxy): move quota-rejected WebSocket turns to another account`

## Progress Log
- 2026-12-28: AgentLegion: f22a93f0-5116-4665-8a95-668aa9a4bd24
- 2026-12-28: `/review-think` đồng thuận sau 2 vòng (`.cross-review/sessions/review-think-20261228-001`).
- 2026-12-28: Decision: auto — Cổng A tự chốt; reviewer đồng thuận, thay đổi nội bộ, đảo ngược được, không đổi API/schema/dữ liệu. Có sửa một requirement OpenSpec nội bộ (fail closed cho mọi retry) vì trái với yêu cầu "đừng để lỗi" và với hành vi thật của client.
- 2026-12-28: Decision: auto — làm trên nhánh production (fork) thay vì `main`, vì lỗi xảy ra và được đo ở đó.
- 2026-12-28: Tài nguyên: worktree `/Users/nhdong1993/Coding/worktrees/codex-lb/het-quota-doi-account`, nhánh `claude/het-quota-doi-account`.
- 2026-12-28: `/review-plan` vòng 1 REVISE, 7 góp ý đều nhận. Decision: auto — ISSUE-4/5 xử lý bằng cách bỏ hẳn việc hoãn penalty (thay kết luận của review-think), vì hoãn làm account cạn tiếp tục được chọn cho request khác.
- 2026-12-28: `/review-plan` vòng 2: 7 góp ý cũ đã xong, 3 góp ý mới (header test, độ nhạy test, câu chữ handshake) đều nhận.
- 2026-12-28: Decision: auto — Cổng B tự chốt sau APPROVE vòng 3. Worker implement: tự implement (mặc định auto).
- 2026-12-28: Decision: auto — bỏ guard chặn lần gửi thứ tư do lỗi auth (ISSUE-3 của review-plan). Test trên base cho thấy quota → auth → auth hiện tự hồi phục ở account kế tiếp; guard sẽ biến lượt thành công thành lỗi, trái mục tiêu.
- 2026-12-28: Phase 1 — `/ponytail-review` Ship sau 2 lượt (1 mục Nên sửa đã sửa). `/review-impl` vòng 1 REVISE 6 góp ý: nhận 5 (lease khi chuyển account do lỗi auth, thứ tự settle → penalty khi lượt có chủ bị từ chối, giữ mapping khi không có account thay thế, `response.failed` có trường phụ sai định dạng, test lease), sửa trong `mixin.py`, `helpers.py`, `sticky_selection.py`.
- 2026-12-28: Decision: auto — bác phần đổi hành vi của góp ý 5 (telemetry chặn chuyển account): upstream gửi `codex.rate_limits` ngay trước lỗi, chặn sẽ làm lỗi quay lại. Làm rõ câu chữ trong spec và thêm test.
- 2026-12-28: Phase 1 — `/review-impl` APPROVE sau 4 vòng (review-impl-20261228-001): 10 góp ý, nhận 8 và sửa có test đỏ trước, bác 2 (góp ý 5: telemetry; góp ý 7: thứ tự penalty/trả reservation ở handshake có sẵn trên base, ngoài phạm vi). Reviewer đồng ý cả hai.
- 2026-12-28: Phase 1 — đủ AC-1..AC-8. Tài nguyên tạm: thư mục scratchpad của phiên (bản giải nén base để so `ty`); không có container, server hay DB. Chưa commit, chưa merge, chưa deploy.
- 2026-12-28: Accepted (user, 2026-12-28).
