# Verbosity và prefer_websockets của source model, cổng 1455 compose dev
## Plan schema
loop-plan/v1
## Target
Người dùng: "sửa prefer_websockets, OpenSpec verbosity và cổng 1455 luôn đi" (theo ponytail-review phần WIP chưa commit ở checkout chính). Catalog của model source: chỉ công bố verbosity hợp lệ với Codex, không bao giờ công bố `prefer_websockets: true`; có OpenSpec cho hành vi này; compose dev publish lại cổng OAuth callback 1455.
## Hướng làm đã duyệt
Hiện trạng (WIP 21/12, phiên cũ đã idle): `app/modules/model_sources/catalog.py` `_to_upstream_model` đọc `support_verbosity` (`is True`), `default_verbosity` (chuỗi trim bất kỳ, chỉ khi bật verbosity), `prefer_websockets` (`is True`) từ `raw_metadata_json`; test WIP kỳ vọng `prefer_websockets is True`; `docker-compose.yml` bỏ `"1455:1455"`. Baseline 125 test xanh.
Vấn đề: (a) spec `responses-api-compat` (dòng ~4978, 7989-7993) buộc source model trên websocket trả `model_source_requires_http_transport`, nên công bố `prefer_websockets: true` mâu thuẫn hợp đồng; (b) Codex 0.179.0 `default_verbosity: Option<Verbosity>` chỉ nhận `low|medium|high` — `xhigh`/`HIGH` làm parse hỏng cả catalog (reviewer spike bằng codex-cli 0.179.0); (c) không có OpenSpec cho verbosity; (d) không có cổng 1455 thì OAuth Sign in trong dev compose không nhận được redirect.
Hướng (review-think đồng thuận, 1 vòng): ép `prefer_websockets=False`; `default_verbosity` chỉ khi `support_verbosity is True` và giá trị sau trim thuộc `{"low","medium","high"}` (phân biệt hoa thường như Codex), còn lại `None`; OpenSpec `MODIFIED` requirement "Source-model Codex catalog entries are Codex-parseable"; trả lại 1455 (người dùng chọn ở Cổng A) + test khóa cổng.
Thang nhỏ nhất: (1) cần — người dùng yêu cầu; (2) dùng lại test và pattern có sẵn (`tests/unit/test_docker_networking.py` parametrize compose, `@pytest.mark.parametrize("path", ["/v1/models", "/backend-api/codex/models"])` trong `tests/integration/test_v1_models.py`); (3–4) không thêm thư viện; (5) prefer_websockets là xóa code; (6) một tập hợp hằng 3 giá trị cho verbosity.
## Phạm vi
- `app/modules/model_sources/catalog.py`, `tests/unit/test_model_sources_catalog.py`, `tests/integration/test_v1_models.py` (gồm WIP verbosity đang có), `docker-compose.yml` (trả về HEAD), `tests/unit/test_docker_networking.py`, OpenSpec change `advertise-source-model-verbosity`.
## Ngoài phạm vi
- Khối GitNexus trong `AGENTS.md`, `package-lock.json`, `frontend/package-lock.json`, `.agents/skills/gitnexus/`: giữ nguyên chưa commit.
- Source trùng slug với model subscription (catalog vẫn lấy entry bootstrap theo precedence có sẵn) — việc riêng.
- Đường websocket, registry, schema, API. Deploy production.
## Cố ý không làm
- Không chuẩn hóa hoa thường `default_verbosity` (`HIGH` → `high`): Codex phân biệt hoa thường; operator ghi sai thì entry không có default, không đoán thay.
- Không cảnh báo trên dashboard khi metadata có `prefer_websockets: true`: giá trị bị bỏ qua, spec ghi rõ.
## Tệp và symbol
GitNexus index cũ (không thấy symbol); dò tay: `_to_upstream_model` chỉ gọi từ `source_models_to_upstream_models` (`catalog.py:36`), mà hàm này gọi từ `app/modules/proxy/api.py:4077` (catalog `/backend-api/codex/models`, `/v1/models`) và `app/modules/dashboard/api.py:106` (bộ chọn model, chỉ đọc slug/tên). `prefer_websockets` ở `app/core/clients/proxy.py:2473` đọc registry subscription, không chứa source model.
- `catalog.py` `_to_upstream_model`: bỏ biến `prefer_websockets`, truyền `prefer_websockets=False` kèm comment một dòng; thêm hằng `_CODEX_VERBOSITY_LEVELS = frozenset({"low","medium","high"})` và điều kiện thuộc tập này.
- `tests/unit/test_model_sources_catalog.py`: bảng tham số bỏ cột `expected_ws`, assert `prefer_websockets is False` cho mọi hàng (kể cả hàng có `"prefer_websockets": True`); thêm hàng ` medium ` (trim → `medium`), `high` → `high`, `xhigh` → None, `HIGH` → None, `support_verbosity: 1` với `"low"` → (False, None); assert end-to-end dòng ~609, ~642 thành `False`.
- `tests/integration/test_v1_models.py`: test GPT-6.2 assert `prefer_websockets is False` (dòng ~833, ~838); parametrize path `/v1/models?client_version=0.144.1` và `/backend-api/codex/models` theo pattern có sẵn; thêm kiểm `/v1/models` (không client_version) trả metadata `prefer_websockets false`, `support_verbosity true`, `default_verbosity "low"`; thêm một source thứ hai khai báo `support_verbosity: true`, `default_verbosity: "xhigh"`, `prefer_websockets: true` và kiểm trên response thật của cả ba đường (`models[]` Codex, `data[].metadata`, `/v1/models` metadata) là `support_verbosity true`, `default_verbosity null`, `prefer_websockets false`.
- `docker-compose.yml`: trả về bản HEAD (có `"1455:1455"`).
- `tests/unit/test_docker_networking.py`: trong test parametrize compose, assert `"1455:1455" in compose["services"]["server"]["ports"]`.
- `openspec/changes/advertise-source-model-verbosity/{proposal,tasks}.md`, `specs/model-catalog-compat/spec.md` (MODIFIED, giữ nguyên hai scenario cũ, thêm scenario verbosity hợp lệ/không hợp lệ và prefer_websockets).
## Thay đổi dữ liệu
N/A. Không migration; `raw_metadata_json` đã lưu không đổi, chỉ cách đọc đổi.
## Bất biến
- Entry Codex của source model luôn Codex-parseable: không bao giờ phát `default_verbosity` ngoài enum.
- `prefer_websockets` của entry dựng từ source luôn `false`.
- Không ghi đè WIP ngoài phạm vi; commit chỉ đúng tệp task.
## Phân công song song
Làm tuần tự trong phiên này.
## Kiểm thử và kiểm chứng
Từ gốc repo:
- `TEST_SLOT_NAME="model source catalog verbosity" ~/.agents/bin/test-slot uv run pytest tests/unit/test_model_sources_catalog.py tests/integration/test_v1_models.py tests/unit/test_docker_networking.py -q -p no:cacheprovider`
- `uv run ruff check app/modules/model_sources/catalog.py tests/unit/test_model_sources_catalog.py tests/integration/test_v1_models.py tests/unit/test_docker_networking.py` và `uv run ruff format --check` cùng tệp.
- `npx --yes @fission-ai/openspec@1.11.0 validate advertise-source-model-verbosity --strict` và `validate --specs`.
- Kiểm đỏ: test mới phải đỏ trên bản WIP hiện tại (prefer_websockets True, xhigh lọt qua, thiếu 1455) trước khi sửa.
## Feasibility evidence
- review-think `review-think-20261228-002`: spike codex-cli 0.179.0 parse `low|medium|high|null` OK, `xhigh`/`HIGH` exit 1; spike catalog wire: ép `prefer_websockets=False` cho kết quả `false` trên cả ba đường catalog dù raw ghi `true` (`skip_keys` đã loại raw key).
## Capacity
N/A — một lượt duyệt danh sách source model mỗi request catalog, không đổi độ phức tạp.
## Completion Criteria
Mọi AC tick có bằng chứng; integration với source `xhigh` + `prefer_websockets: true` cho `default_verbosity null`, `prefer_websockets false` trên cả ba đường catalog thật; ba tệp test xanh; ruff sạch; OpenSpec strict valid và nội dung delta khớp AC-1/AC-2; sha256 tệp ngoài phạm vi không đổi; `/ponytail-review` Ship và `/review-impl` APPROVE. Commit/merge chỉ khi người dùng cho phép ở Cổng C.
## Rollback
- Trước commit (tới Cổng C): khôi phục 4 tệp từ bản sao lưu WIP trong scratchpad (giữ nguyên WIP có trước task), xóa thư mục OpenSpec change và hoàn tác riêng dòng thêm ở `tests/unit/test_docker_networking.py`; không `git checkout` từ HEAD vì làm mất WIP.
- Sau commit: revert đúng commit task. Dữ liệu không đổi ở cả hai trường hợp.
## Tích hợp
Làm tại chỗ trên checkout chính (WIP là đối tượng sửa), không tạo nhánh hay commit trước Cổng C: sao lưu 4 tệp WIP và ghi sha256 của các tệp ngoài phạm vi (`AGENTS.md`, `package-lock.json`, `frontend/package-lock.json`, từng tệp trong `.agents/skills/gitnexus/`) vào scratchpad trước khi sửa. Nhánh `claude/source-model-verbosity` (`git switch -c` từ HEAD, mang WIP theo), stage đúng tệp task, `npx gitnexus detect-changes --scope staged -r codex-lb`, kiểm `git diff --cached` rồi commit/merge/push chỉ khi người dùng cho phép ở Cổng C; không commit thẳng `main`.
## Tài liệu chức năng
N/A theo mẫu docs/chuc-nang: OpenSpec là SSOT; delta spec `model-catalog-compat`.
## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: entry Codex luôn parse được; prefer_websockets không lọt; không commit WIP ngoài phạm vi.
## Plan Review
APPROVE (review-plan review-plan-20261228-002, 2026-12-28)
## Phase 1: Sửa catalog, OpenSpec và compose
### Goal
Catalog source model chỉ công bố verbosity hợp lệ và không bao giờ prefer websockets; có spec; compose dev có cổng 1455.
### Các bước
1. Sao lưu WIP 4 tệp và sha256 tệp ngoài phạm vi; `npx gitnexus analyze --index-only` (không ghi AGENTS.md/skill) rồi `npx gitnexus impact _to_upstream_model --direction upstream -r codex-lb`; kiểm kết quả thật sự tìm thấy symbol (không phải `risk: UNKNOWN`/`not found`) và báo rủi ro trước khi sửa.
2. Viết OpenSpec change.
3. Sửa test trước, thấy đỏ đúng lý do trên WIP hiện tại.
4. Sửa `catalog.py`; trả `docker-compose.yml` về HEAD.
5. Chạy kiểm chứng.
### Acceptance criteria
- [x] AC-1: Source model có `"prefer_websockets": true` trong metadata vẫn được công bố `prefer_websockets: false` ở `_to_upstream_model`, `/backend-api/codex/models`, `/v1/models?client_version=…` và metadata `/v1/models` — chứng minh bằng test unit tham số và integration trên response thật — đạt: unit 3 hàng prefer_websockets + e2e, integration 3 đường catalog thật, 28/12
- [x] AC-2: `support_verbosity` chỉ bật khi đúng JSON `true` (không phải `1` hay `"true"`); `default_verbosity` là `low|medium|high` sau trim khi bật verbosity, còn lại (`xhigh`, `HIGH`, rỗng, số, khi tắt) là `null` — chứng minh bằng bảng tham số trong `tests/unit/test_model_sources_catalog.py` (có `high` và `1`) và integration source `xhigh` trên response thật — đạt: bảng 16 hàng (có high, xhigh, HIGH, 1) + integration source xhigh → null, 28/12
- [x] AC-3: `docker-compose.yml` và `docker-compose.prod.yml` đều publish `1455:1455` cho service server — chứng minh bằng `tests/unit/test_docker_networking.py` — đạt: test_stock_compose… 2/2 compose, 28/12
- [x] AC-4: OpenSpec change hợp lệ và nội dung delta nêu đủ: boolean đúng kiểu, enum sau trim, fallback `null`, `prefer_websockets` luôn `false`, áp cho cả Codex entry lẫn metadata `/v1/models`, giữ nguyên hai scenario cũ — chứng minh bằng `validate advertise-source-model-verbosity --strict`, `validate --specs` và đối chiếu từng ý trong delta — đạt: --strict valid, --specs 67/67; delta nêu boolean, enum sau trim, null, prefer_websockets false, cả Codex entry và /v1/models metadata, giữ 2 scenario cũ, 28/12
- [x] AC-5: Ba tệp test xanh và ruff sạch — chứng minh bằng lệnh ở mục Kiểm thử — đạt: 139 passed, ruff check/format sạch, 28/12
- [x] AC-6: WIP ngoài phạm vi còn nguyên nội dung — chứng minh bằng so sha256 trước/sau (`AGENTS.md`, hai lockfile, từng tệp `.agents/skills/gitnexus/`); khi commit được phép: `git diff --cached --stat` chỉ gồm tệp task — đạt (phần trước commit): sha256 9/9 tệp ngoài phạm vi không đổi; staged diff kiểm khi commit, 28/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`fix(model-sources): advertise only Codex-valid verbosity and never prefer websockets`
## Progress Log
- 2026-12-28: AgentLegion: 7e830325-4db4-44af-9d22-f19533d5e409
- 2026-12-28: review-think `review-think-20261228-002`: đồng thuận 1 vòng; thêm enum verbosity, không commit thẳng main, sửa đủ 4 assert, test /v1/models trực tiếp.
- 2026-12-28: Decision: user — Cổng A: trả lại cổng 1455 (bỏ thay đổi local).
- 2026-12-28: Decision: auto — Cổng A phần còn lại: ép prefer_websockets false, enum verbosity, OpenSpec MODIFIED; reviewer đồng thuận, không đổi API.
- 2026-12-28: review-plan vòng 1: REVISE, 6 issue đã sửa (integration xhigh trên wire, thêm hàng high/1, nội dung OpenSpec trong AC-4, nhánh/commit chờ Cổng C, GitNexus index-only + impact + detect_changes, sha256 WIP ngoài phạm vi); bác phần kiểm trailing slash vì không đổi routing.
- 2026-12-28: review-plan vòng 2: REVISE, 2 issue đã sửa (lệnh GitNexus có `-r codex-lb` và `--scope staged`; Rollback tách trước/sau commit).
- 2026-12-28: review-plan: APPROVE sau 3 vòng, 8 issue đã sửa, 1 phần nhỏ bác (trailing slash — reviewer chấp nhận).
- 2026-12-28: Decision: auto — Cổng B, plan APPROVE, không chạm điểm quan trọng mới.
- 2026-12-28: Worker implement: tự implement (mặc định auto).
- 2026-12-28: GitNexus analyze --index-only; impact _to_upstream_model upstream -r codex-lb: LOW, 5 symbol (catalog proxy + dashboard picker).
- 2026-12-28: Phase 1 — 7 test đỏ trên WIP trước khi sửa (xhigh/HIGH lọt, prefer_websockets true lọt ở unit/e2e/integration, thiếu 1455); sau sửa 139 passed. docker-compose.yml trả về HEAD (Decision: user).
- 2026-12-28: Tài liệu chức năng: OpenSpec change `advertise-source-model-verbosity`; sync và archive sau nghiệm thu.
- 2026-12-28: Tài nguyên test: DB SQLite tạm do pytest fixture tự dọn; bản sao lưu WIP ở scratchpad wip-verbosity/.
- 2026-12-28: ponytail-review: Ship ở lượt 1. review-impl `review-impl-20261228-002`: APPROVE ở vòng 1, không issue. Không có `shortcut:` mới.
- 2026-12-28: Accepted (user, 2026-12-28) — người dùng chọn làm hết: archive OpenSpec, lưu plan, commit, merge, push, dọn.
