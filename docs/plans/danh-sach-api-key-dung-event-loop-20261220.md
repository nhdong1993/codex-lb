# Danh sách API key không còn làm đứng event loop
## Plan schema
loop-plan/v1
## Target
Mở trang API key không làm node codex-lb đứng 7–8 giây và bị HAProxy đánh dấu DOWN. Dữ liệu trả về giữ nguyên.
## Hướng làm đã duyệt
`ApiKeysService.list_keys` tính pooled credits một lần cho mỗi phạm vi tài khoản khác nhau trong một lần gọi, rồi dùng lại cho các key cùng phạm vi. Khóa: `(frozenset(assigned account ids), account_assignment_scope_enabled)`. Dict chỉ sống trong lời gọi đó; chỉ tính khi chưa có khóa (không dùng `setdefault` vì nó luôn tính trước).

Khác biệt chấp nhận được: nếu một cửa sổ hạn mức hết hạn đúng giữa vòng lặp, trước đây hai key giống nhau có thể ra hai kết quả; giờ chúng dùng chung một ảnh chụp, lần gọi sau là đúng.

Bằng chứng: 23/23 lần DOWN (00:56–03:34 UTC 20/12/2026) trùng một `GET /api/api-keys/` trên đúng node, `event_loop_lag` 7–8 s. Production có 162 key, 0 key gán tài khoản, 3.087 tài khoản chọn được. Trên máy: 1 lần tính 15 ms, 162 lần 2,22 s không nhả event loop, kết quả giống hệt nhau.
## Phạm vi
Cùng một bản sửa trên `main` (worktree `key-list-main`) và `feature/multi-file-account-import` (worktree `key-list-fork`).
## Ngoài phạm vi
`/api/accounts` (~5 s), `/api/dashboard/overview` (~2,6 s), `/v1/usage` (~1,2 s): chậm nhưng mỗi lần chặn dưới 2 s nên không làm node DOWN. Bản sửa 524 ở worktree `chat-live-*`.
## Bất biến
- Phản hồi của `GET /api/api-keys/` giữ nguyên trường và giá trị (trừ ca hết hạn giữa vòng lặp nêu trên).
- Hai key chỉ dùng chung kết quả khi cùng tập tài khoản **và** cùng cờ phạm vi.
- Không giữ gì giữa các request.
## Cố ý không làm
- Không cache giữa các request: dữ liệu sẽ cũ và cần vô hiệu hóa cache.
- Không đẩy sang thread: vẫn đốt nguyên phần CPU tính thừa và phải đưa đối tượng ORM qua thread.
- Không tăng timeout của HAProxy: chỉ che triệu chứng, mọi request trên node vẫn đứng.
- Nhiều key có tập tài khoản khác nhau thì vẫn tính một lần cho mỗi tập; production hiện có 0 key như vậy. Đo: 161 tập một tài khoản chặn ~141 ms; chỉ khi nhiều key cùng gán hàng nghìn tài khoản khác nhau thì mới chậm lại.
## Tệp và symbol
- `app/modules/api_keys/service.py`: `ApiKeysService.list_keys`
- `tests/integration/test_api_keys_api.py`: test mới qua route `GET /api/api-keys/`
- `openspec/changes/pool-key-list-credits-once-per-scope/` (proposal, tasks, specs/api-keys/spec.md)
## Thay đổi dữ liệu
N/A
## Phân công song song
Làm tuần tự trong phiên này.
## Kiểm thử và kiểm chứng
Test trước, thấy đỏ vì số lần tính bằng số key; rồi sửa. Đo lại bằng benchmark cùng kích thước production.
## Rollback
Revert commit; không có trạng thái lưu trữ.
## Tài liệu chức năng
N/A — flow không đổi.
## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: hai key chỉ dùng chung kết quả khi đầu vào thật sự giống nhau.
## Plan Review
APPROVE (review-plan review-plan-20261220-001, 2026-12-20)
## Phase 1: Tính pooled credits một lần cho mỗi phạm vi
### Goal
`GET /api/api-keys/` không lặp phép tính giống nhau theo số key.
### Các bước
1. Viết OpenSpec change (proposal, tasks, delta `specs/api-keys/spec.md`) và validate strict, trước khi sửa code.
2. Viết test route: 3 key không gán, 2 key gán cùng tập tài khoản theo thứ tự khác nhau, 1 key gán tập khác, 1 key bật phạm vi nhưng mất hết tài khoản gán. Đếm số lần gọi `_compute_pooled_credits`; so cả ba trường pooled từng key. Đổi usage rồi gọi lại để chắc không giữ kết quả cũ. Chạy, thấy đỏ.
3. Sửa `list_keys`, chạy lại cho xanh.
4. Chép sang nhánh còn lại, chạy cùng bộ kiểm.
### Acceptance criteria
Lệnh chạy trong từng worktree `key-list-<b>` (`<b>` = `main`, `fork`), với `PY=../chat-live-<b>/.venv/bin/python` và `V=../chat-live-<b>/.venv/bin`.
- [x] AC-1: Với các key ở bước 2, số lần tính bằng số phạm vi khác nhau (4) và từng key đúng giá trị của phạm vi mình; test đỏ khi bỏ bản sửa — chứng minh bằng `~/.agents/bin/test-slot $PY -m pytest tests/integration/test_api_keys_api.py -k "pooled" -q -n auto` — đạt: đỏ trước (7 thay vì 4), xanh sau trên cả hai nhánh, 20/12
- [x] AC-2: Qua chính `ApiKeysService.list_keys` với 162 key và 3.087 tài khoản, nhịp tim chạy song song không bị chặn quá 500 ms trong cả 3 lượt, và giá trị pooled y như trước — chứng minh bằng `$PY .cross-review/spikes/key-list/bench_list.py` thoát mã 0. Mốc 500 ms là ngưỡng cảnh báo của chính ứng dụng (`app/core/config/settings.py:536`). Trước khi sửa: 2.315–2.378 ms, thoát mã 1 — đạt: 11–20 ms, mã 0 trên cả hai nhánh, 20/12
- [x] AC-3: Ba tệp test liên quan không có lỗi và số test bằng số gốc cộng 1 test mới: main 224 + 1 = 225, fork 281 + 1 = 282 — chứng minh bằng `~/.agents/bin/test-slot $PY -m pytest tests/unit/test_api_keys_service.py tests/unit/test_pooled_credits.py tests/integration/test_api_keys_api.py -q -n auto` (`auto` lấy số worker `test-slot` cấp qua `PYTEST_XDIST_AUTO_NUM_WORKERS`) — đạt: main 225 passed, fork 282 passed, 20/12
- [x] AC-4: Lint, kiểu và spec đạt — chứng minh bằng `$V/ruff check app tests`, `$V/ruff format --check app/modules/api_keys tests/integration/test_api_keys_api.py`, `$V/ty check app/modules/api_keys/service.py tests/integration/test_api_keys_api.py`, `npx -y @fission-ai/openspec@1.11.0 validate pool-key-list-credits-once-per-scope --strict`, `npx -y @fission-ai/openspec@1.11.0 validate --specs`, mỗi lệnh thoát mã 0 — đạt: mọi lệnh mã 0 trên cả hai nhánh, 20/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`fix(api-keys): pool key-list credits once per account scope`
## Progress Log
2026-12-20: Tạo worktree `.agents/worktrees/key-list-main` (nhánh `claude/key-list-main`, gốc 5b507df4d) và `.agents/worktrees/key-list-fork` (nhánh `claude/key-list-fork`, gốc 429b17b21).
2026-12-20: `/review-think` đồng thuận sau 1 vòng (session review-think-20261220-001 trong worktree chat-live-fork): giữ hướng làm, thêm phép thử dữ liệu mới và cảnh báo `setdefault`.
2026-12-20: Decision: auto — Cổng A, chốt tính một lần cho mỗi phạm vi; reviewer đồng thuận, không đổi hợp đồng hay dữ liệu.
2026-12-20: `/review-plan` vòng 1: nhận ISSUE-2, 3, 4 (thứ tự OpenSpec, cách đo, lệnh chính xác); bác ISSUE-1 vì đây là plan gọn của quy trình, chỉ dùng khung tiêu đề.
2026-12-20: `/review-plan` vòng 2: nhận ISSUE-5, 6 (không tự đặt số worker; validate cả cây spec như CI).
2026-12-20: Số gốc ba tệp AC-3 trước khi sửa, mã thoát 0: main 224 passed, fork 281 passed.
2026-12-20: `/review-plan` vòng 3: nhận ISSUE-7 (ghi số gốc của fork).
2026-12-20: `/review-plan` APPROVE sau 4 vòng (session review-plan-20261220-001).
2026-12-20: Decision: auto — Cổng B, plan đã được reviewer duyệt, không chạm hợp đồng hay dữ liệu. Worker implement: tự implement (mặc định auto).
2026-12-20: Phase 1 — xong trên cả hai nhánh, chưa commit. `/ponytail-review` đạt lượt 1, `/review-impl` APPROVE vòng 1 (session review-impl-20261220-001). Tài liệu chức năng: không cần (flow không đổi).
2026-12-20: GitNexus `impact` báo CRITICAL với 406 nơi gọi là báo nhầm (có cả `queryFn` của frontend); trong `app/` chỉ có `app/modules/api_keys/api.py` gọi `list_keys`.
2026-12-20: Accepted (user, 2026-12-20). Người dùng chọn commit, gộp vào hai nhánh, push nhánh fork và deploy; main không push, chưa dọn worktree.
2026-12-20: Commit c69e0ebd3 (main) và 78e036b95 (fork); fork đã push và deploy xong trên production. `GET /api/api-keys/` còn 0,3–0,7 s (trước 7,4–8,8 s), không lần DOWN nào từ 04:46 đến 04:55 UTC.
