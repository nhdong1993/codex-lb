# Effort Persistent cho gpt-6.3-astra qua catalog Codex của codex-lb
## Plan schema
loop-plan/v1
## Target
Codex CLI kết nối qua codex-lb phải chọn được reasoning effort `persistent` cho `gpt-6.3-astra` như khi kết nối trực tiếp ChatGPT. Hiện upstream registry (snapshot prod 2026-12-21) và catalog đi kèm Codex 0.179.0 đều khai báo `persistent` ("Keep working on long-running tasks") cho gpt-6.3-astra, nhưng catalog codex-lb lọc mất vì allowlist `_CODEX_WIRE_REASONING_EFFORTS` (`app/modules/proxy/api.py`) không có `persistent`.

## Loại plan
Plan gọn của `quy-trinh-task` (mang khung `loop-plan/v1` chỉ để dashboard đọc tiến độ); thực thi theo mục Plan gọn của skill, không chạy `/loop-implement`.

## Bằng chứng khả thi
- Nguyên nhân gốc và bằng chứng upstream: `.cross-review/spikes/effort-persistent-astra/direction.md` (snapshot prod có `persistent` cho gpt-6.3-astra; `app/modules/proxy/api.py` `_CODEX_WIRE_REASONING_EFFORTS` lọc mất; openai/codex `reasoning_effort.rs` map Persistent -> `"disabled"`).
- Tương thích client (thay cho `direction.md` dòng 8, đã lỗi thời): Codex 0.143.0 đã có fallback `Custom` (https://github.com/openai/codex/blob/rust-v0.143.0/codex-rs/protocol/src/openai_models.rs#L109-L135), Codex 0.153.0 đã map Persistent -> `"disabled"` ở client (https://github.com/openai/codex/blob/rust-v0.153.0/codex-rs/core/src/client.rs#L216-L218), 0.179.0 vẫn vậy (`reasoning_effort.rs#L36-L38`). Bảo đảm của change này giới hạn ở client Codex ≥0.177 (minimal_client_version của gpt-6.3-astra).
- Spike end-to-end của reviewer trong `/review-think` (`.cross-review/sessions/review-think-20261221-001`, raw output): catalog chính thức Codex 0.179.0 -> fetch parser -> snapshot codec -> registry -> 2 route codex-lb -> `codex app-server` thật: HEAD trả 6 effort, khi thêm allowlist trả 7 effort gồm `persistent`; chọn Persistent thì CLI gửi `reasoning.effort="disabled"` kèm persistent instructions + deadline; đổi effort giữa turn qua `configuration_update` (high, disabled, high) được giữ nguyên.

## Hướng làm đã duyệt
Phương án B (đồng thuận `/review-think`, session `review-think-20261221-001`): chỉ thêm `"persistent"` vào `_CODEX_WIRE_REASONING_EFFORTS`. Codex ≥0.153 tự đổi Persistent thành `reasoning.effort="disabled"` ở client, kèm `persistent_instructions` + deadline (đã đi qua catalog qua `model_messages` passthrough), nên phía request không cần đổi; `"disabled"` đi qua codex-lb nguyên vẹn (effort là str tự do, không bị normalize). Cổng A: `Decision: auto`.

## Phạm vi
- Thêm `"persistent"` vào `_CODEX_WIRE_REASONING_EFFORTS` (áp cho cả `/backend-api/codex/models` và `/v1/models?client_version=`, cả `supported_reasoning_levels` lẫn `default_reasoning_level`).
- Test integration cho catalog và cho Responses giữ nguyên `disabled`.
- OpenSpec change `advertise-persistent-reasoning-effort` (delta `model-catalog-compat`, ADDED requirement).

## Ngoài phạm vi
- API key `enforcedReasoningEffort`/`allowedReasoningEfforts`, dashboard `/api/models`, automations, chat-completions `thinking` alias, frontend enum.
- Giới hạn đã biết: API key có `allowedReasoningEfforts` trả 403 `reasoning_effort_not_allowed` cho `disabled` (có từ trước, không do change này); policy effort chỉ xét top-level, không xét `configuration_update`. Cần change riêng nếu muốn hỗ trợ.

## Cố ý không làm
- Wire alias `persistent -> disabled` trong `_REASONING_EFFORT_WIRE_ALIASES`: không client thật nào gửi literal `persistent` (Codex 0.153 đã map), và alias sẽ đổi request tới model source khai báo `persistent`.
- Cho API key enforce `persistent`: Persistent là chế độ phía client (developer instructions + deadline 24h); server chỉ đổi được effort, sẽ sai nghĩa.

## Tệp và symbol
- `app/modules/proxy/api.py` · `_CODEX_WIRE_REASONING_EFFORTS` (dùng bởi `_codex_wire_reasoning_levels`, `_codex_wire_default_reasoning_level` ← `_to_codex_model_entry`).
- `tests/integration/test_v1_models.py` · test mới cạnh `test_backend_codex_models_filters_unknown_reasoning_efforts`.
- `tests/integration/test_proxy_responses.py` (hoặc tệp test Responses có sẵn helper capture payload) · test `reasoning.effort="disabled"` tới upstream nguyên vẹn.
- `openspec/changes/advertise-persistent-reasoning-effort/{proposal.md,tasks.md,context.md,specs/model-catalog-compat/spec.md}`.

## Thay đổi dữ liệu
N/A

## Phân công song song
Làm tuần tự trong phiên này.

## Kiểm thử và kiểm chứng
- TDD: test catalog viết trước, chạy thấy đỏ (persistent bị lọc) rồi mới sửa allowlist.
- Test catalog: model `gpt-6.3-astra` với levels low..ultra, persistent, `default_reasoning_level=low`, raw `model_messages` có `persistent_instructions`, `persistent_turn_budget` → cả `/backend-api/codex/models` và `/v1/models?client_version=0.179.0` trả đủ 7 effort đúng thứ tự + description, default `low`, `model_messages` giữ nguyên; model khác không khai báo thì không có `persistent`. Test cũ `provider-specific` vẫn bị lọc.
- Test Responses (chỉ là regression tương thích, KHÔNG phải oracle của thay đổi — oracle phân biệt là AC-1): request kiểu Codex Persistent với `reasoning.effort="disabled"` và một message developer `<persistent_mode>` → payload upstream giữ nguyên `disabled` và message đó.
- Lệnh chính xác (chạy trong worktree; venv: `uv sync --frozen` nếu chưa có `.venv`):
  - Tên test mới cố định: `test_backend_codex_models_advertises_upstream_persistent_effort` (tests/integration/test_v1_models.py, kiểm cả `/backend-api/codex/models` và `/v1/models?client_version=0.179.0`) và `test_backend_codex_responses_forwards_persistent_mode_request_unchanged` (tests/integration/test_proxy_responses.py).
  - AC-1/AC-2: `~/.agents/bin/test-slot uv run pytest "tests/integration/test_v1_models.py::test_backend_codex_models_advertises_upstream_persistent_effort" "tests/integration/test_v1_models.py::test_backend_codex_models_filters_unknown_reasoning_efforts" -q` (kỳ vọng 2 passed).
  - AC-3: `~/.agents/bin/test-slot uv run pytest "tests/integration/test_proxy_responses.py::test_backend_codex_responses_forwards_persistent_mode_request_unchanged" -q` (kỳ vọng 1 passed).
  - AC-4: `npx --yes @fission-ai/openspec@1.11.0 validate --type change --strict --no-interactive -- advertise-persistent-reasoning-effort` (lệnh local tương đương script CI `.github/scripts/validate_changed_openspec.py`, vốn cần `GITHUB_EVENT_*`) và `npx --yes @fission-ai/openspec@1.11.0 validate --specs` (ci.yml:93).
  - AC-5: `uv run ruff check app/modules/proxy/api.py tests/integration/test_v1_models.py tests/integration/test_proxy_responses.py` và `uv run ruff format --check` cùng các tệp đó.
  - Phạm vi: index GitNexus nằm ở checkout chính (worktree không có `.gitnexus`), chạy `node /Users/nhdong1993/Coding/Projects/codex-lb/.gitnexus/run.cjs detect-changes` từ worktree; kỳ vọng symbol code chạm tới chỉ `_CODEX_WIRE_REASONING_EFFORTS` cùng 2 test mới, cộng các tệp tài liệu `openspec/changes/advertise-persistent-reasoning-effort/**` (không phải symbol). Không chạy được thì ghi lý do và soát tay `git diff --stat` + `git diff app/` (chỉ được đúng một dòng allowlist).

## Rollback
Revert commit (một phần tử trong allowlist); không có dữ liệu.

## Tài liệu chức năng
N/A — repo dùng OpenSpec (change folder + delta spec), flow nghiệp vụ không đổi.

## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: tương thích catalog Codex (catalog parse cả khối; client ≥0.143 có `Custom` fallback), không đổi request policy.

## Plan Review
APPROVE (review-plan review-plan-20261221-001, 2026-12-21)

## Phase 1: Quảng bá effort persistent trong catalog Codex
### Goal
Catalog Codex của codex-lb giữ `persistent` khi upstream khai báo, request Persistent của Codex đi qua nguyên vẹn.
### Các bước
1. Tạo OpenSpec change `advertise-persistent-reasoning-effort` (proposal, tasks, context, delta spec ADDED requirement + scenario).
2. Viết test catalog (đỏ) trong `tests/integration/test_v1_models.py`.
3. Thêm `"persistent"` vào `_CODEX_WIRE_REASONING_EFFORTS`; chạy test thấy xanh, chạy lại test lọc effort lạ.
4. Viết test Responses giữ `disabled`.
5. Chạy đúng các lệnh ở mục Kiểm thử và kiểm chứng (ruff, openspec, detect-changes).
### Acceptance criteria
- [x] AC-1: `/backend-api/codex/models` và `/v1/models?client_version=0.179.0` trả `persistent` cho model upstream khai báo (đúng thứ tự, description, default, `model_messages` giữ nguyên) và không thêm cho model không khai báo — chứng minh bằng test integration mới (đỏ trước khi sửa, xanh sau). — đạt: đỏ (thiếu persistent) → xanh sau sửa, 21/12
- [x] AC-2: effort lạ (`provider-specific`) vẫn bị lọc — chứng minh bằng `test_backend_codex_models_filters_unknown_reasoning_efforts` xanh. — đạt: 2 passed, 21/12
- [x] AC-3: (regression tương thích) request Responses kiểu Codex Persistent (`reasoning.effort="disabled"` + developer message persistent) tới upstream giữ nguyên cả hai — chứng minh bằng test integration Responses mới xanh. — đạt: 1 passed (request Lite như Codex thật), 21/12
- [x] AC-4: OpenSpec change hợp lệ — chứng minh bằng `npx --yes @fission-ai/openspec@1.11.0 validate --type change --strict --no-interactive -- advertise-persistent-reasoning-effort` và `npx --yes @fission-ai/openspec@1.11.0 validate --specs` pass. — đạt: change valid, 67/67 specs, 21/12
- [x] AC-5: ruff check/format sạch trên tệp đổi — chứng minh bằng `uv run ruff check` và `uv run ruff format --check`. — đạt: All checks passed, 3 files formatted, 21/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(models): advertise the persistent reasoning effort in the Codex catalog`
## Progress Log
- 2026-12-21: Decision: auto — Cổng A tự chốt phương án B (chỉ allowlist, bỏ alias), `/review-think` CONSENSUS; bằng chứng Codex 0.153 đã map Persistent->disabled ở client.
- 2026-12-21: review-plan vòng 1 REVISE: ISSUE-2 (AC-3 không phân biệt) và ISSUE-3 (lệnh không tái lập được) đã sửa; ISSUE-1 sửa một phần (thêm Loại plan + Bằng chứng khả thi), phần còn lại phản bác vì đây là plan gọn.
- 2026-12-21: review-plan vòng 2 REVISE: ISSUE-3 (lệnh/tên test/đường GitNexus) và ISSUE-4 (mâu thuẫn phiên bản client) đã sửa.
- 2026-12-21: review-plan vòng 3 REVISE: AC-4 đổi sang lệnh openspec strict chạy được ở local.
- 2026-12-21: review-plan vòng 4 APPROVE.
- 2026-12-21: Decision: auto — Cổng B tự chốt sau APPROVE, không chạm điểm quan trọng. Worker implement: tự implement (mặc định auto).
- 2026-12-21: Phase 1 — allowlist thêm `persistent`; test catalog đỏ→xanh; test Responses lúc đầu đỏ vì fixture không phải Lite (message developer bị gộp vào `instructions` — hành vi có sẵn cho request không Lite); gpt-6.3-astra là model Lite nên đổi fixture sang dạng Lite như Codex thật, scenario OpenSpec chỉnh theo. tests/integration/test_v1_models.py + tests/unit/test_model_sources_catalog.py: 111 passed. detect-changes: low, 0 process (index cũ, hằng số không có trong index; `git diff app/` một dòng).
- 2026-12-21: /ponytail-review lượt 1: Ship, 0 finding.
- 2026-12-21: /review-impl review-impl-20261221-001: vòng 1 REVISE (2 finding tài liệu delta spec: bỏ câu lọc vocabulary mâu thuẫn hợp đồng model source; giới hạn chuyển tiếp `disabled` ở request không chịu chính sách effort của API key) → đã sửa; vòng 2 APPROVE. Code/test không đổi.
- 2026-12-21: Accepted (user, 2026-12-21).
- 2026-12-21: Worktree `.claude/worktrees/effort-persistent-astra`, nhánh `claude/effort-persistent-astra`, từ main f9239cae8.
