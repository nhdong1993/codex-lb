# Ghi reasoning effort cho request log của model source (nhánh fork production)

## Plan schema
loop-plan/v1

## Target
Người dùng: "Overview grid log cột model cần bổ sung thêm effort". Cột Model của grid log trên Overview (production, nhánh fork `feature/multi-file-account-import`) phải hiện effort cho request đi qua model source, như đã hiện cho request subscription. UI đã render `model (effort, tier)` khi `reasoningEffort` có giá trị; lỗi nằm ở backend không ghi `reasoning_effort` cho log model source (16.217/16.242 dòng NULL trong 24h là của model source `openai_compatible`).

## Hướng làm đã duyệt
Port có chọn lọc phần `reasoning_effort` của commit main `7d4f3c4d3` sang nhánh fork, cộng gán effort cho đường WebSocket source mà main không có. `/review-think` đồng thuận (session `.cross-review/sessions/review-think-20261218-001`). Cổng A: `Decision: auto`.

Worktree: `/Users/nhdong1993/Coding/Projects/codex-lb/.agents/worktrees/fork-source-log-effort`, nhánh `claude/fork-source-log-effort`, base `nhdong1993/feature/multi-file-account-import` @ `801befb95` (đúng commit đang chạy trên dong01).

## Phạm vi
1. `extract_source_reasoning_effort(payload)` trong `app/modules/proxy/request_policy.py`, chép từ main 7d4f3c4d3 (read-only, chuẩn hóa alias qua `normalize_reasoning_aliases` trên bản probe, không mutate payload).
2. `SourceDispatch.reasoning_effort: str | None = None` và `write_row` truyền `reasoning_effort=self.reasoning_effort` (`app/modules/proxy/source_dispatch.py`).
3. HTTP Responses (`_source_responses_response`, api.py ~6270): ngay sau `_shape_source_responses_payload`, gán `owner.reasoning_effort = extract_source_reasoning_effort(source_payload)`.
4. WebSocket source turn (api.py ~1665, native WS và bridge WS→HTTP, gồm compaction trigger): truyền `reasoning_effort=extract_source_reasoning_effort(effective)` khi tạo `SourceDispatch`.
5. Chat Completions (`_source_chat_completion_response` ~6982, `_buffered_limited_source_chat_stream_response`, `_source_chat_stream_with_settlement`, `_abandon_source_chat_stream_before_body`, callback `partial`): extract sau `sanitize_source_chat_payload`, thêm tham số `reasoning_effort` vào `_log_source_chat_completion` (~10595) và truyền ở 18 call site Chat. Embeddings và audio (8 call site) giữ mặc định `None`.
6. OpenSpec change `record-source-reasoning-effort` (proposal, tasks, delta spec `model-source-routing` chỉ phần effort, context); validate strict; sau khi xác minh: sync vào spec/context chính và archive.

## Ngoài phạm vi
- Sửa frontend (đã hiện effort).
- Sửa `main` (đã có 7d4f3c4d3).
- Backfill dữ liệu cũ (payload không lưu, không có nguồn).
- Deploy production: chỉ khi người dùng chọn ở Cổng C.

## Cố ý không làm
- Phần `reasoning_tokens` của 7d4f3c4d3 (parser Chat, `reasoning_tokens=` ở nhánh settlement thất bại): không đụng `app/modules/model_sources/forwarding.py`. Lý do: ngoài yêu cầu, và theo reviewer (spike) parser Responses của main làm mất `output_tokens_details` trong compact JSON của fork, còn ghi reasoning_tokens riêng khi input/output NULL làm đổi số token tổng hiển thị. Fork Responses đã ghi reasoning_tokens sẵn.
- Không tự suy effort mặc định khi payload không có effort: log giữ NULL (đúng sự thật).

## Tệp và symbol
- `app/modules/proxy/request_policy.py`: thêm `_SOURCE_REASONING_EFFORT_KEYS`, `extract_source_reasoning_effort`.
- `app/modules/proxy/source_dispatch.py`: `SourceDispatch` (field), `SourceDispatch.write_row`.
- `app/modules/proxy/api.py`: import; `_source_responses_response`; hàm dựng WS turn chứa `SourceDispatch(` ~1665; `_source_chat_completion_response`; `_buffered_limited_source_chat_stream_response`; `_source_chat_stream_with_settlement`; `_abandon_source_chat_stream_before_body`; `_log_source_chat_completion`.
- Test: `tests/unit/test_source_dispatch.py`, `tests/integration/test_model_source_dispatch.py`, `tests/integration/test_model_source_websocket.py`, `tests/integration/test_model_source_websocket_http_bridge.py`, `tests/integration/test_model_source_compaction.py`, `tests/integration/test_model_source_routing.py` (chat); hồi quy thêm `tests/integration/test_model_source_websocket_compaction.py`.
- `openspec/changes/record-source-reasoning-effort/**`.

## Thay đổi dữ liệu
N/A — cột `request_logs.reasoning_effort` đã có; không migration, không backfill.

## Phân công song song
Làm tuần tự. Worker implement: Claude CLI qua `/delegate-impl` (`reviewer: "claude-cli"`) theo yêu cầu người dùng.

## Kiểm thử và kiểm chứng
Oracle effort: **effort chuẩn hóa của payload cuối thực gửi upstream** (sau shaping, override của source, enforcement và sanitize). NULL khi payload cuối không còn effort chuẩn hóa được. Không suy NULL từ capability của model; không đổi sanitizer. Mọi test tên chứa `effort` để chạy bằng `-k effort`.

- Unit (`tests/unit/test_source_dispatch.py`): bảng alias + không mutate của `extract_source_reasoning_effort` (port từ main); `SourceDispatch.write_row` truyền `reasoning_effort` (success, error không usage).
- Integration — assert payload upstream đã capture, đúng một row của request/attempt, `reasoning_effort` trong DB và `reasoningEffort` trong `GET /api/request-logs`:
  - HTTP `/v1/responses` (`tests/integration/test_model_source_dispatch.py`): stream effort `high` → row `high`; disconnect trước usage → row `cancelled`, `high` (port từ main); source override đổi effort client (`minimal` → `high`) → row `high`; payload không effort → NULL.
  - WS bridge WS→HTTP (`tests/integration/test_model_source_websocket_http_bridge.py`, dùng fixture bridge/override sẵn có ~388-430): source override khác effort client → row theo payload upstream.
  - WS native (`tests/integration/test_model_source_websocket.py`, fixture hai turn ~128-180): turn 1 `high`, turn 2 không effort → row 1 `high`, row 2 NULL (không giữ effort của turn trước).
  - Compaction (`tests/integration/test_model_source_compaction.py` ~447-459): thêm assertion effort của row log khớp reasoning trên wire.
  - Chat (`tests/integration/test_model_source_routing.py`): non-stream, streaming thường, buffered limited-key, abandon-before-body (fixture ~575-645) và usage_settlement_failed đều ghi effort; giữ nguyên assertion trạng thái, một row, reservation, token/cost baseline. Model không hỗ trợ reasoning: canonical `reasoning_effort` bị strip → NULL; alias provider còn forward (`reasoningEffort: "low"`) → `low`. Cập nhật hai expected dict kwargs (~1995-2004, ~2078-2087) thêm `reasoning_effort`.
- Lệnh (chạy từ worktree, qua slot):
  - `~/.agents/bin/test-slot uv run pytest -q tests/unit/test_source_dispatch.py -k effort`
  - `~/.agents/bin/test-slot uv run pytest -q tests/integration/test_model_source_dispatch.py tests/integration/test_model_source_websocket.py tests/integration/test_model_source_websocket_http_bridge.py tests/integration/test_model_source_compaction.py tests/integration/test_model_source_routing.py -k effort`
  - Hồi quy: `~/.agents/bin/test-slot uv run pytest -q tests/unit/test_source_dispatch.py tests/integration/test_model_source_dispatch.py tests/integration/test_model_source_websocket.py tests/integration/test_model_source_websocket_http_bridge.py tests/integration/test_model_source_websocket_compaction.py tests/integration/test_model_source_compaction.py tests/integration/test_model_source_routing.py`
  - `uv run ruff check <tệp đổi>` + `uv run ruff format --check <tệp đổi>` + `uv run ty check <tệp app đổi>`
  - OpenSpec (CLI pin của CI): `npx --yes @fission-ai/openspec@1.11.0 validate record-source-reasoning-effort --strict --no-interactive` và `npx --yes @fission-ai/openspec@1.11.0 validate --specs --strict --no-interactive`
- UI: không đổi code UI; formatter đã có test (`formatters.test.ts`, `recent-requests-table.test.tsx`). Chuỗi chứng minh: request qua source → upstream capture → DB → `GET /api/request-logs` → `formatModelLabel` hiện có.

## Feasibility evidence
- Spike của reviewer ở `/review-think` (session review-think-20261218-001) và `/review-plan` round 1: extractor main chạy được trên payload fork, không mutate; hai `SourceDispatch(` (api.py ~1665 WS, ~6249 HTTP) là hai writer Responses duy nhất cùng `_log_source_chat_completion`; Chat 18 call site, embeddings/audio 8.

## Invariants
- Đúng một row log cho mỗi attempt, như hiện tại.
- Không mutate wire payload; không đổi settlement, reservation, token, cost.
- Không bịa effort: chỉ ghi khi payload cuối có effort.
- Embeddings/audio giữ `reasoning_effort` NULL.

## Capacity
Mỗi request chỉ probe 5 key trong dict payload (O(1)); không thêm I/O, query, migration hay backfill.

## Rollback
Revert commit trên nhánh fork; không có dữ liệu/migration cần hoàn tác.

## Tài liệu chức năng
N/A — flow không đổi (chỉ ghi thêm metadata đã có cột). Ghi nhận ở OpenSpec change.

## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: không đổi wire payload/billing/settlement; đủ mọi call site Chat (18) và cả hai `SourceDispatch(`; embeddings/audio giữ NULL.

## Plan Review
APPROVE (review-plan review-plan-20261218-001, 2026-12-18)

## Completion Criteria
AC-1..AC-5 đạt; `/ponytail-review` Ship và `/review-impl` APPROVE; OpenSpec change đã sync + archive, `validate --specs --strict` pass; chuỗi request qua source → upstream → DB → API trả `reasoningEffort` được chứng minh cho HTTP, WS bridge, WS native, compaction và Chat, kể cả ca NULL.

## Phase 1: Ghi effort cho log model source
### Goal
Mọi request log mới của model source Responses (HTTP, WS native, WS bridge, compaction) và Chat Completions ghi `reasoning_effort` của payload thực gửi upstream.
### Các bước
1. Tạo OpenSpec change `record-source-reasoning-effort` (proposal, tasks, delta spec `model-source-routing` chỉ phần effort, context) trước khi code; validate change strict.
2. Viết test (đỏ đúng lý do) theo mục Kiểm thử.
3. Port code theo mục Phạm vi 1–5; test xanh.
4. Lint/format/ty; chạy hồi quy.
5. Sau review đạt: verify change, sync delta vào `openspec/specs/model-source-routing/spec.md` + `context.md`, archive change vào `openspec/changes/archive/2026-12-18-record-source-reasoning-effort/`, chạy lại `validate --specs --strict`.
### Acceptance criteria
- [x] AC-1: `extract_source_reasoning_effort` đúng bảng alias, không mutate; `write_row` truyền effort — chứng minh bằng `test-slot uv run pytest -q tests/unit/test_source_dispatch.py -k effort`. — đạt: unit -k effort xanh, 18/12
- [x] AC-2: HTTP `/v1/responses` qua source ghi effort của payload cuối (stream, cancelled trước usage, override đổi effort, không effort → NULL), API trả `reasoningEffort` — chứng minh bằng `test-slot uv run pytest -q tests/integration/test_model_source_dispatch.py tests/integration/test_model_source_compaction.py -k effort`. — đạt: -k effort 42 passed, 18/12
- [x] AC-3: WS bridge (override) và WS native hai turn (turn 2 không effort → NULL) ghi đúng effort theo từng turn — chứng minh bằng `test-slot uv run pytest -q tests/integration/test_model_source_websocket.py tests/integration/test_model_source_websocket_http_bridge.py -k effort`. — đạt: -k effort 42 passed, 18/12
- [x] AC-4: Chat non-stream, streaming, buffered limited-key, abandon-before-body, usage_settlement_failed ghi effort; canonical bị strip → NULL, alias provider còn forward → effort; billing/token không đổi — chứng minh bằng `test-slot uv run pytest -q tests/integration/test_model_source_routing.py -k effort`. — đạt: -k effort 42 passed, 18/12
- [x] AC-5: Lệnh hồi quy ở mục Kiểm thử xanh (trừ lỗi nền đã ghi), ruff check/format và `ty check` các tệp đổi sạch, hai lệnh OpenSpec strict pass — chứng minh bằng đầu ra các lệnh đó. — đạt: hồi quy 603 passed, ruff sạch, ty chỉ 1 lỗi nền api.py:4723 (có sẵn ở HEAD 4721), openspec change + specs strict pass, 18/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(model-sources): record reasoning effort on source request logs (port of main 7d4f3c4d3)`

## Progress Log
- 2026-12-18: Bước 1 phân tích — nguyên nhân gốc: log model source không truyền reasoning_effort (fork source_dispatch.write_row, _log_source_chat_completion); main đã sửa ở 7d4f3c4d3, fork chưa có.
- 2026-12-18: Decision: auto — Cổng A tự chốt hướng A (port chọn lọc phần effort), /review-think CONSENSUS.
- 2026-12-18: Worker implement: Claude CLI qua /delegate-impl (người dùng chỉ định).
- 2026-12-18: /review-plan round 1 REVISE — sửa oracle NULL theo payload cuối, thêm test bridge/override, native hai turn, compaction, lifecycle Chat; thêm Feasibility/Invariants/Capacity/Completion; lệnh AC cụ thể; OpenSpec strict + sync + archive.
- 2026-12-18: Tài nguyên test: worktree `.agents/worktrees/fork-source-log-effort` + nhánh `claude/fork-source-log-effort` do task tạo (base 801befb95).
- 2026-12-18: /review-plan APPROVE round 2 (5 issue đã sửa, 0 bác).
- 2026-12-18: Decision: auto — Cổng B tự chốt sau review-plan APPROVE; Worker implement: Claude CLI (`/delegate-impl`, reviewer `claude-cli`) theo yêu cầu người dùng.
- 2026-12-18: Phase 1 — Claude CLI (delegate-impl-20261218-001) DONE 1 vòng; phiên chính đọc diff (9 tệp + openspec change, không commit), tự chạy lại: hồi quy 7 tệp 603 passed, -k effort 42 passed, ruff check/format sạch, ty 1 lỗi nền ngoài diff, openspec change + --specs strict pass. Tài liệu chức năng: không cần (flow không đổi).
- 2026-12-18: /ponytail-review Ship sau 1 lượt (1 Có thì tốt: helper test `_effort_chat_completion_body` gần trùng `_chat_completion_body` — giữ, số token riêng giúp phân biệt mode).
- 2026-12-18: /review-impl vòng 1 REVISE 3 issue, phiên chính tự sửa: (1) null canonical che alias → probe bỏ `effort: null`; (2) effort chứa NUL/lone surrogate làm mất cả row Postgres → ghi None; (3) hai test disconnect dọn runner khi fail. Decision: auto — ISSUE-1 coi là sửa trong phạm vi (chỉ log, khớp oracle payload cuối). Vòng 2 APPROVE (reviewer ghi nhầm là "user-approved"; thực tế là Decision: auto).
- 2026-12-18: Phase 1 bước 5 — sync delta vào openspec/specs/model-source-routing/{spec,context}.md, archive vào openspec/changes/archive/2026-12-18-record-source-reasoning-effort/, validate --specs --strict 67/67. (Sự cố: script sync lỡ ghi đè context.md, đã khôi phục từ HEAD + nối lại; diff cuối chỉ thêm.)
- 2026-12-18: Hồi quy cuối trên code cuối: 7 tệp 603 passed; -k effort 42 passed; ruff/format sạch; ty chỉ lỗi nền api.py:4723.

- 2026-12-18: Tài nguyên test (ảnh): stub upstream PID 48203 (127.0.0.1:2467, start Fri Dec 18 21:36:57 2026    ), server codex-lb PID 48290 (127.0.0.1:2466, start Fri Dec 18 21:36:58 2026    ), data dir /private/tmp/claude-501/s/660967670078/scratchpad/shots/data (inode 267729107), frontend/node_modules + app/static (gitignored) trong worktree.
- 2026-12-18: Ảnh Overview (desktop/tablet/mobile, sáng/tối) lưu .cross-review/shots/; đã dừng PID 48203, 48290 và xóa data dir tạm. Còn lại trong worktree (gitignored): frontend/node_modules, app/static.
- 2026-12-18: Accepted (user, 2026-12-18).
