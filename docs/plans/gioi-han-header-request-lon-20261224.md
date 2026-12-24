# Nới giới hạn chờ header theo dung lượng body gửi tới model source

## Plan schema
loop-plan/v1

## Target
Request Responses streaming có body lớn gửi tới model source không bị cắt oan ở 20 giây. Request nhỏ giữ đúng 20 giây. Lỗi 504 và log ghi đúng giới hạn đã áp dụng.

Nguồn yêu cầu: `/Users/nhdong1993/Documents/ChatGPT/ch-relay/hole-d/docs/ban-giao-codex-lb-gioi-han-header-request-lon.md`.

## Hướng làm đã duyệt
Nguyên nhân gốc: `_open_source_stream` bọc `session.post(..., json=payload)` trong `_phase_deadline(20 s)`, nên thời gian upload body bị tính vào mốc chờ header. Production ghi `exceeded the header deadline (20s) after 20.0s`, trả 504; client gửi lại cùng body và lặp.

Giới hạn áp dụng khi pha header được bật:

`min(20 + len(body) // 1 MiB, 80, ngân sách tổng của source)` giây

- Nền 20 giây là thời gian chờ source trả lời; mỗi MiB nguyên cộng 1 giây. Số đo từ hole-d cho tổng khoảng 0,45 giây/MB ở 30–40 MB, nên hệ số này rộng khoảng gấp đôi. Đây là chính sách ban đầu, không phải tốc độ upload đã đo: mẫu bị chặn bởi chính mốc 20 giây.
- Làm tròn xuống theo MiB nên body dưới 1 MiB đúng 20 giây. Body 45.100.000 byte được 63 giây.
- Trần 80 giây: client HTTP streaming chưa nhận byte nào cho tới frame đầu, và pha first-frame cộng thêm tối đa 30 giây. 80 + 30 = 110 giây, dưới mốc khoảng 120 giây Cloudflare trả 524.
- Kẹp theo ngân sách source: aiohttp vốn đã cắt ở đó, nhưng thông báo hiện ghi sai là 20 giây. Đã đo: kẹp không đổi loại exception, kể cả khi pool đầy.
- Serialize một lần thành bytes rồi gửi `data=body`. Đã so byte trên socket: header và body giống hệt `json=payload`.

Thang thay đổi nhỏ nhất: phải tồn tại (đang gây 504 lặp); codebase chưa có mốc theo dung lượng; aiohttp không có timeout riêng cho pha sau upload dùng được; một biểu thức `min(...)` là đủ, không thêm dependency hay setting.

## Phạm vi
- `_open_source_stream`, `_timeout_error` và hằng số trong `app/modules/model_sources/forwarding.py`.
- Test unit và integration liên quan.
- OpenSpec change `scale-source-header-deadline` cho capability `model-source-routing`.

## Ngoài phạm vi
- Connect timeout, first-frame, idle, chat-completions, mã lỗi, failover, ngưỡng `STALL_EVIDENCE_SECONDS`.
- Cắt nội dung hoặc ảnh.
- Port sang nhánh fork đang chạy production, push, deploy.

## Cố ý không làm
- Không thêm setting: chưa có bằng chứng cần chỉnh theo từng nơi.
- Không tính riêng pha sau upload: aiohttp không có mốc "upload xong" đáng tin.
- Không mở sớm `200` cho Responses: sẽ đổi hợp đồng lỗi trước stream.
- Body trên 60 MiB không được nới thêm quá 80 giây.

## Tệp và symbol
| Tệp | Symbol | Thay đổi |
|---|---|---|
| `app/modules/model_sources/forwarding.py` | hằng số mới `SOURCE_HEADER_DEADLINE_CAP_SECONDS = 80.0` | trần |
| như trên | `_open_source_stream` | serialize một lần, tính giới hạn, gửi `data=body` |
| như trên | `_timeout_error` | nhận `deadline` thay vì đọc hằng số |
| `tests/unit/test_model_sources_forwarding.py` | `_FakeSession.post`, test mới | nhận `data`; ca biên |
| `tests/integration/test_model_source_forwarding_deadlines.py` | test mới | socket thật với body lớn |
| `tests/integration/test_model_source_dispatch.py` | test mới | route `/v1/responses` |
| `tests/conftest.py` | fixture `virtual_time` | hủy task nền kể cả khi test fail |
| `openspec/changes/scale-source-header-deadline/` | proposal, tasks, delta spec | yêu cầu mới |

Nơi gọi: `_open_source_stream` có hai nơi gọi (`stream_responses`, `_open_chat_completion_stream`); `_timeout_error` có hai nơi gọi, đều trong `_open_source_stream`. Index GitNexus cũ (20/10/2026) không tìm thấy hai symbol này, nên phạm vi ảnh hưởng xác định bằng grep.

## Thay đổi dữ liệu
N/A

## Phân công song song
Làm tuần tự trong phiên này.

## Kiểm thử và kiểm chứng
Test nặng chạy qua `~/.agents/bin/test-slot`, từ trong worktree. Thấy test mới đỏ trước khi sửa code.

```
~/.agents/bin/test-slot uv run pytest tests/unit/test_model_sources_forwarding.py tests/unit/test_model_source_request_headers.py tests/unit/test_source_dispatch.py -q
~/.agents/bin/test-slot uv run pytest tests/integration/test_model_source_forwarding_deadlines.py tests/integration/test_model_source_dispatch.py -q
```

Bất biến: serialize một lần; bytes và header gửi đi không đổi; không giữ bản body sau khi có header; lease và kết nối được trả khi timeout hoặc hủy.

## Rollback
Revert một commit. Không có schema, dữ liệu hay setting.

## Tài liệu chức năng
N/A — flow không đổi. Lý do và số đo ghi trong OpenSpec change.

## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: bytes gửi đi không đổi; chat không bị giới hạn mới; giải phóng lease khi timeout hoặc hủy.
Security: không đổi ranh giới bảo mật; không log nội dung payload.

## Plan Review
APPROVE (review-plan, 2 vòng, 2026-12-24)

## Phase 1: Giới hạn header theo dung lượng body
### Goal
Body lớn có thêm thời gian theo số byte gửi đi, có trần, và lỗi ghi đúng số.

### Các bước
1. Viết OpenSpec change `scale-source-header-deadline`: `proposal.md`, `tasks.md`, `specs/model-source-routing/spec.md` với một requirement ADDED và các scenario tương ứng AC-1 đến AC-6.
2. Viết test đỏ. Mỗi ca hết hạn đều kiểm request còn chờ ngay trước mốc và kết thúc đúng tại mốc.
   - Unit (thời gian ảo), độ dài body gửi đi chính xác → giới hạn: `1 MiB − 1` → 20; `1 MiB` → 21; 45.100.000 byte → 63; `61 MiB` → 80; 45.100.000 byte với ngân sách source 40 giây → 40; body nhỏ với ngân sách 7 giây → 7. Kiểm status, code, message, log và lease được trả.
   - Unit: 45.100.000 byte, header tới ở giây 62 → mở thành công; payload chỉ serialize một lần.
   - Unit: khi đã có header và đang chờ first frame, không còn giữ bytes của body.
   - Integration (socket thật, `test_model_source_forwarding_deadlines.py`): source đọc luồng body khoảng 45 MB rồi trả header sau mốc 20 giây ảo; bytes nhận bằng `json.dumps(payload).encode()`, header `Content-Type`, `Content-Length`, `Accept` như cũ.
   - Integration qua route `POST /v1/responses` (`test_model_source_dispatch.py`, khung `_AsgiStream`): body lớn có header sau 20 giây ảo → `200` và nhận đủ frame; body lớn bị treo → HTTP `504` với giới hạn đã áp dụng trong message. Stub đọc body theo luồng, vì `request.read()` của stub mặc định từ chối body trên 1 MiB.
3. Sửa `_open_source_stream`: `body = json.dumps(payload).encode()` bên trong khối `try` dọn tài nguyên, trước khi bật timer; khi `header_deadline_seconds is not None` thì tính `min(...)`; gửi `data=body`; `del body` ngay sau khi có header để không giữ thêm một bản body trong lúc chờ first frame.
4. Sửa `_timeout_error` nhận `deadline`; hai nơi gọi truyền giới hạn header đã tính và `first_frame_deadline_seconds`.
5. Cập nhật comment của hằng số và docstring `_open_source_stream`.
6. Chạy test liên quan, ruff, type check, kiểm OpenSpec strict, đối chiếu từng scenario với test đang xanh.
7. Sau khi người dùng nghiệm thu: sync delta vào spec chính và archive change, trước merge. Dừng ở Cổng C, không merge, push, deploy.

### Acceptance criteria
- [x] AC-1: Body `1 MiB − 1` và body nhỏ bị treo vẫn 504 `model_source_timeout` đúng ở 20 giây — chứng minh bằng test unit biên và hai test 20 giây sẵn có — đạt: ca below-one-mib và hai test 20 giây sẵn có xanh, 24/12
- [x] AC-2: Body khoảng 45 MB có header sau 20 giây nhưng trong giới hạn mới thì thành công, bytes và header gửi đi không đổi, serialize một lần, không giữ body sau khi có header — chứng minh bằng test unit và integration mới — đạt: 3 test xanh (unit, bộ nhớ, socket thật), 24/12
- [x] AC-3: Body bị treo bị cắt đúng ở 21, 63, 80 giây theo dung lượng và ở 40 hoặc 7 giây theo ngân sách source; lease được trả — chứng minh bằng test unit biên — đạt: 6 ca biên xanh, 24/12
- [x] AC-4: Message 504 và log ghi đúng giới hạn đã áp dụng — chứng minh bằng test unit biên và test route — đạt: ca biên và test route xanh, 24/12
- [x] AC-5: Qua `POST /v1/responses`, body lớn vượt mốc 20 giây trả `200`, body lớn bị treo trả `504` — chứng minh bằng test route mới — đạt: 2 ca route xanh, 24/12
- [x] AC-6: Chat-completions, connect, first-frame, idle giữ nguyên — chứng minh bằng các test sẵn có trong hai lệnh trên — đạt: 581 test source xanh, 24/12
- [x] AC-7: Spec khớp code — chứng minh bằng đối chiếu từng scenario với test đang xanh, cộng `npx --yes @fission-ai/openspec@1.11.0 validate scale-source-header-deadline --strict` và `validate --specs` — đạt: đối chiếu 5 scenario với test; strict valid, specs 67/67, 24/12

### Review
Checkpoint: `/ponytail-review` → `/review-impl`

### Commit
`fix(model-sources): scale the header deadline with the request body size`

## Progress Log
- 2026-12-24: Decision: auto — Cổng A: công thức `min(20 + MiB, 80, ngân sách source)`; `/review-think` đồng thuận sau 1 vòng.
- 2026-12-24: Đo thêm: kẹp timer theo ngân sách source khi pool đầy vẫn ra `TimeoutError` như cũ, nên không đổi mã lỗi.
- 2026-12-24: `/review-plan` vòng 1 REVISE, chấp nhận cả 4 góp ý: thả body sau khi có header, ca biên phân biệt công thức sai, test qua route, đối chiếu spec với test và bước archive.
- 2026-12-24: `/review-plan` vòng 2 APPROVE.
- 2026-12-24: Decision: auto — Cổng B tự chốt sau APPROVE. Worker implement: tự implement (mặc định auto).
- 2026-12-24: Phase 1 — test mới đỏ 10 ca trên code cũ, sau sửa xanh; `/ponytail-review` lượt 1: 1 mục Nên sửa (kiểu của payload trong test), đã sửa. Bộ nhớ lúc chờ header đo được bằng nhau trước và sau (45,1 MB).
- 2026-12-24: Phase 1 — `/review-impl` APPROVE sau 2 vòng; 2 góp ý về test đã sửa (đo bộ nhớ, dọn task khi fail, thêm fixture `virtual_time`). 581 test source xanh. Chờ Cổng C; chưa commit.
- 2026-12-24: Accepted (user, 2026-12-24). OpenSpec change đã sync vào spec chính và archive.
