# Tắt code mode trong lệnh install Codex (tạm thời)
## Plan schema
loop-plan/v1
## Target
Codex cài bằng lệnh install mới không chạy code mode nữa, để tránh vòng lặp gọi `exec` rỗng (phiên 25/12: 208 lần `text("")` liên tiếp trong ~14 phút, mỗi lần một request). Đây là thay đổi tạm, phải dễ bật lại.
## Hướng làm đã duyệt
Installer ghi `model_catalog_url = "<base>/models?tool_mode=direct"`. `GET /backend-api/codex/models` nhận tham số đó và trả mọi model với `tool_mode: "direct"`. Không có tham số hoặc giá trị khác thì response giữ nguyên.
Bằng chứng: Codex 0.179 `requested_tool_mode` (codex-rs/core/src/tools/mod.rs:82) lấy `tool_mode` của model trước cờ config; thử thật thì `[features] code_mode=false` vẫn chạy `exec`, còn catalog `direct` chạy `exec_command` (vip1/gpt-6.3-astra và gpt-5.6-luna). Codex giữ nguyên query có sẵn khi nối `client_version`.
Bật lại: bỏ xử lý tham số ở server; ở lần làm mới catalog thành công kế tiếp, mỗi model của client đã cài trở về `tool_mode` gốc của nó (model vốn không khai báo thì vẫn không khai báo), không cần cài lại.
Bất biến: response không tham số, `/v1/models`, metadata lưu trữ và snapshot installer không đổi. Tải: chỉ khi có tham số, thêm một lượt duyệt catalog đã dump (39 model), không thêm I/O.
## Phạm vi
Nhánh production `feature/multi-file-account-import` (installer không có trên `main`); installer macOS/Linux/Windows, cả hai kiểu đăng nhập.
## Ngoài phạm vi
Client đã cài và chưa chạy lại lệnh; sửa nguồn gốc của vòng lặp phía model/relay `vip1`; deploy (người dùng quyết định).
## Cố ý không làm
- Không thêm setting hay nút trên giao diện: thay đổi tạm.
- Không tăng `CURRENT_CLIENT_INSTALL_VERSION`: số này gắn với cổng ép nâng cấp client.
- Không đổi `/v1/models`, `/api/key-dashboard/models` và snapshot `codex-lb-models.json`: Codex không đọc snapshot này.
- Không thêm field `tool_mode` vào `CodexModelEntry`: sẽ thêm `null` vào response của mọi client khác.
## Tệp và symbol
- `app/modules/key_dashboard/install.py` · `build_install_script`
- `app/modules/proxy/api.py` · route `models`, `_build_codex_models_response`, `_build_codex_models_response_body`
- `tests/unit/test_key_dashboard_install.py`, `tests/integration/test_key_dashboard_install_catalog.py`
- `openspec/changes/install-direct-tool-mode/` (proposal, tasks, context): delta `api-key-dashboard` (URL của installer) và delta `model-catalog-compat` (ngoại lệ opt-in: chỉ request có `tool_mode=direct` được ghi đè; response thường, `/v1/models`, metadata lưu trữ, snapshot giữ `tool_mode` gốc)
- Câu quy định URL trong `openspec/specs/api-key-dashboard/spec.md` và các delta đang mở có cùng requirement (theo cách `install-live-model-catalog` đã làm)
- Archive change sau khi deploy và kiểm chứng, tách khỏi task này
## Thay đổi dữ liệu
N/A
## Phân công song song
Làm tuần tự trong phiên này
## Kiểm thử và kiểm chứng
Test đỏ trước, xanh sau. Lệnh (chạy trong worktree, pytest qua `~/.agents/bin/test-slot`):
- T1: `~/.agents/bin/test-slot .venv/bin/python -m pytest tests/unit/test_key_dashboard_install.py -q`
- T2: `~/.agents/bin/test-slot .venv/bin/python -m pytest tests/integration/test_key_dashboard_install_catalog.py -q`
- T3 (Codex 0.179 thật, hoàn toàn local): installer do app xuất ra chạy trong home tạm; bridge chuyển nguyên path và query của catalog vào route đã sửa, model fixture là `code_mode_only`; endpoint Responses giả ghi lại request. Kiểm danh sách tool gửi lên (gồm tool lồng của Responses Lite): có `exec_command`, không có `exec`. Đối chứng: bỏ `?tool_mode=direct` thì phải ngược lại. Không gọi inference thật.
- T4: `npx --yes @fission-ai/openspec@1.11.0 validate install-direct-tool-mode --strict` và `validate --specs`
- T5: `.venv/bin/ruff check` và `ruff format --check` trên 4 tệp Python; `.venv/bin/ty check` trên 2 tệp app không có lỗi mới (lỗi nền: `unsupported-operator` ở `app/modules/proxy/api.py:4731`)
Hoàn tất khi AC-1..5 đạt và hai lượt review code đạt. Deploy và archive OpenSpec là bước sau, do người dùng quyết định.
## Rollback
Revert commit và deploy lại; server cũ bỏ qua tham số nên client đã cài vẫn chạy, mỗi model theo `tool_mode` gốc của nó (xem mục Hướng làm).
## Tài liệu chức năng
OpenSpec là SSOT của repo: delta spec và `context.md` của change; không tạo thêm `docs/chuc-nang`.
## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: response không tham số không đổi; URL trong TOML đúng ở bash và PowerShell.
## Plan Review
APPROVE (review-plan review-plan-20261225-001, 2026-12-25)
## Phase 1: Installer dùng catalog direct
### Goal
Lệnh install mới tạo client Codex không dùng code mode; client khác không đổi.
### Các bước
1. Tạo OpenSpec change với hai delta ở trên, đồng bộ vào spec chính.
2. Sửa kỳ vọng URL trong test installer; thêm test route cho ba trường hợp: `direct`, không tham số, giá trị lạ. Chạy, thấy đỏ.
3. Sửa route: `tool_mode: str | None = None`; chỉ khi bằng `"direct"` thì ghi đè trên nội dung đã dump. Sửa URL ở `install.py` kèm comment nói rõ là tạm.
4. Chạy lại test, lint, type check, rồi chạy T3.
### Acceptance criteria
- [x] AC-1: Installer bash và PowerShell, cả hai kiểu đăng nhập, ghi `model_catalog_url` kết thúc bằng `/models?tool_mode=direct` — chứng minh bằng T1 — đạt: T1 trong lượt 223 test đạt, 25/12; PowerShell chỉ kiểm nội dung script
- [x] AC-2: `GET /backend-api/codex/models?tool_mode=direct` trả mọi model có `tool_mode: "direct"`, các field khác không đổi — chứng minh bằng T2 — đạt: T2, 25/12
- [x] AC-3: Không tham số hoặc giá trị lạ thì trả 200 với nội dung y như trước, gồm `code_mode_only` — chứng minh bằng T2 — đạt: T2, 25/12
- [x] AC-4: Codex 0.179 thật, dùng config do installer mới sinh ra, gửi danh sách tool có `exec_command` và không có `exec`; đối chứng không tham số thì ngược lại — chứng minh bằng T3 — đạt: T3 4/4, 25/12
- [x] AC-5: OpenSpec, ruff đạt và không có lỗi type mới — chứng minh bằng T4, T5 — đạt: T4, T5, 25/12; chỉ còn lỗi type nền
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`fix(key-dashboard): install Codex with direct tool calls instead of code mode`
## Progress Log
- 2026-12-25: AgentLegion: de17f94f-b4fb-4eea-bdb1-8c527dd21d0d
- 2026-12-25: review-think đồng thuận sau 1 vòng.
- 2026-12-25: Decision: auto — Cổng A, chọn catalog `?tool_mode=direct`; cờ config đã thử và không có tác dụng.
- 2026-12-25: Decision: auto — Worker implement: tự implement (mặc định auto).
- 2026-12-25: review-plan APPROVE sau 3 vòng, 3 issue đã sửa, 0 bác.
- 2026-12-25: Decision: auto — Cổng B, plan đạt review và không chạm điểm quan trọng.
- 2026-12-25: Phase 1 — code, test, OpenSpec xong; T3 4/4 (có tham số: exec_command, không exec; đối chứng ngược lại). ponytail-review: Ship sau 1 lượt.
- 2026-12-25: review-impl APPROVE vòng 1, 0 issue. Chờ nghiệm thu (Cổng C).
- 2026-12-25: Accepted (user, 2026-12-25); duyệt commit, merge vào nhánh production, push, deploy dong01; chưa dọn worktree.
