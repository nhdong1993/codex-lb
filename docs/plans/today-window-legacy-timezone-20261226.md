# Sửa cửa sổ Today dùng nhầm UTC khi trình duyệt gửi Asia/Saigon
## Plan schema
loop-plan/v1
## Target
Trên `/dashboard/overview?apiKeyWindow=today` (người dùng gõ `/overview`), "API keys in use" phải đếm từ 00:00 giờ Việt Nam. Lúc 07:10 VN, Today phải bao trùm 7 giờ, không ít hơn 4H.

Nguyên nhân gốc: Chrome gửi `timezone=Asia/Saigon`. Image production (`python:3.14-slim`, Debian 13) chỉ có `tzdata`; Debian 13 chuyển các tên cũ sang `tzdata-legacy`, gói này không được cài. `resolve_timezone()` không dựng được tên nên trả UTC, và Today bắt đầu lúc 00:00Z = 07:00 VN. Đã xác nhận trên cả 3 node (chỉ đọc) và trong log HAProxy (43 request `timezone=Asia%2FSaigon` trong 24 giờ).

Hoàn thành khi image build từ `Dockerfile` tính Today của `Asia/Saigon` từ nửa đêm VN. Bất biến: tên không hợp lệ vẫn về UTC (Overview, Reports) hoặc 400 (Automations, quota planner); cửa sổ 30m/1h/4h/8h không đổi; không đổi code hay truy vấn của ứng dụng (Capacity: N/A).
## Hướng làm đã duyệt
Decision: auto. Cài gói Debian `tzdata-legacy` trong stage `runtime` của `Dockerfile`, đúng chỗ base image làm mất các tên cũ.

`/review-think` ban đầu chọn gói PyPI `tzdata`. `/review-plan` vòng 1 chứng minh gói đó đổi hành vi với tên sai: tên từ 256 ký tự ném `OSError` (HTTP 500), và `America.Argentina/Buenos_Aires` được nhận là hợp lệ; muốn dùng phải bọc lại ở 4 module. Đo trên container (`docker run --rm`), cùng một probe:

| Image | Asia/Saigon, Asia/Calcutta, Europe/Kiev, US/Pacific | 256 ký tự | tên có dấu chấm | Not/AZone |
|---|---|---|---|---|
| `python:3.14-slim` | ZoneInfoNotFoundError | NotFound | NotFound | NotFound |
| `python:3.14-slim` + `tzdata-legacy` (187 kB) | OK | NotFound | NotFound | NotFound |
| `python:3.14-slim-bookworm` | OK | NotFound | NotFound | NotFound |

`Dockerfile.distroless` chạy trên `distroless/base-debian12`, đã có sẵn liên kết `Asia/Saigon -> Ho_Chi_Minh` (kiểm bằng `docker export`), nên không cần sửa.

Đã loại thêm: ánh xạ tên trong code hay trình duyệt (phải tự bảo trì, còn sót Reports, Automations).
## Phạm vi
- `Dockerfile`: thêm `tzdata-legacy`.
- Test giữ cho dòng cài gói không bị xóa.
- OpenSpec change `install-legacy-timezone-names` (ADDED requirement trong `deployment-installation`).
## Ngoài phạm vi
- Port sang nhánh fork và deploy production (người dùng quyết sau Cổng C).
- Cài đặt không dùng container trên Debian 13: người vận hành tự cài `tzdata-legacy`.
## Cố ý không làm
- Không đổi hành vi lặng lẽ rơi về UTC khi tên múi giờ thật sự không hợp lệ: spec hiện hành quy định như vậy.
- Không sửa frontend.
## Tệp và symbol
- `Dockerfile`: thêm `tzdata-legacy` vào danh sách `apt-get install` cạnh `openssl-provider-legacy`.
- `tests/unit/test_time_utils_timezone.py`: test stage runtime của `Dockerfile` cài `tzdata-legacy`.
- `openspec/changes/install-legacy-timezone-names/{proposal.md,tasks.md,specs/deployment-installation/spec.md}`.
- Không sửa hàm nào của app, nên không cần `impact` cho symbol.
## Thay đổi dữ liệu
N/A
## Phân công song song
Làm tuần tự trong phiên này.
## Kiểm thử và kiểm chứng
Code ứng dụng vốn đúng; lỗi nằm ở image. Vì vậy bằng chứng chính là chạy code ứng dụng trong image build từ `Dockerfile`, không phải thêm test route (test route trên máy dev và CI xanh cả trước lẫn sau, vì hệ thống ở đó có đủ tên). Test route nửa đêm VN đã có sẵn ở `test_dashboard_overview_api_key_usage_today_window_uses_viewer_local_midnight`.

Lệnh, chạy trong worktree:
- Đỏ/xanh: `~/.agents/bin/test-slot uv run pytest tests/unit/test_time_utils_timezone.py tests/unit/test_native_egress_packaging.py tests/integration/test_dashboard_overview.py -k "timezone or today or container" -q`
- Image: `~/.agents/bin/test-slot docker build -t codex-lb:today-asia-saigon .`, rồi chạy nguyên khối sau (sai một mốc là thoát khác 0):

```bash
docker run --rm -i -w /app -e PYTHONPATH=/app --entrypoint python codex-lb:today-asia-saigon - <<'PY'
from datetime import datetime
from app.modules.dashboard.service import api_key_usage_since as since
now = datetime(2026, 12, 26, 0, 10)  # 07:10 VN
vn, utc = datetime(2026, 12, 25, 17), datetime(2026, 12, 26)
assert since("4h", now, "Asia/Saigon") == datetime(2026, 12, 25, 20, 10)
for tz in ("Asia/Saigon", "Asia/Ho_Chi_Minh"):
    assert since("today", now, tz) == vn, tz
for tz in ("Not/AZone", "A" * 256, "America.Argentina/Buenos_Aires"):
    assert since("today", now, tz) == utc, tz
print("probe ok")
PY
```
- `uv run ruff check tests/unit/test_time_utils_timezone.py && uv run ruff format --check tests/unit/test_time_utils_timezone.py`
- `npx --yes @fission-ai/openspec@1.11.0 validate --type change --strict --no-interactive -- install-legacy-timezone-names` và `npx --yes @fission-ai/openspec@1.11.0 validate --specs`
## Rollback
Revert commit và build lại image; không có schema hay migration. Điều kiện trước khi quay về image cũ: từ bản này Automations và quota planner nhận và lưu tên cũ như `Asia/Saigon`, image cũ không đọc được. Kiểm các tên đã lưu trước; còn tên cũ thì đổi sang tên chuẩn (`Asia/Ho_Chi_Minh`) hoặc giữ `tzdata-legacy` trong image rollback. Lúc rollout lẫn hai phiên bản, một job vừa lưu tên cũ cũng gặp vấn đề này cho tới khi node cuối cùng lên bản mới.
## Tài liệu chức năng
N/A — flow không đổi, code trở về đúng spec; `docs/usage-reporting.md` vẫn đúng.
## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: đúng stage runtime; spec khớp hành vi đo được.
## Plan Review
APPROVE (review-plan review-plan-20261226-001, 2026-12-26)
## Phase 1: Cài tên múi giờ cũ trong image
### Goal
Image chính thức phân giải được tên múi giờ cũ mà trình duyệt gửi.
### Các bước
1. Tạo OpenSpec change.
2. Thêm test, chạy và thấy đỏ.
3. Thêm `tzdata-legacy`, thấy xanh.
4. Build image, chạy probe, lint, validate OpenSpec.
5. Sau khi người dùng nghiệm thu: archive OpenSpec change (đưa requirement vào `openspec/specs/deployment-installation/spec.md`), chạy lại `validate --specs`.
### Acceptance criteria
- [x] AC-1: Trong image build từ `Dockerfile`, tại 07:10 VN, Today với `Asia/Saigon` bắt đầu `2026-12-25 17:00Z`, trùng `Asia/Ho_Chi_Minh` và sớm hơn mốc 4H `20:10Z` — chứng minh bằng probe trong image — đạt: probe trong image d65e401a2d2a, exit 0, 26/12
- [x] AC-2: Trong cùng image, `Not/AZone`, tên 256 ký tự và `America.Argentina/Buenos_Aires` vẫn về nửa đêm UTC, không ném lỗi — chứng minh bằng cùng probe — đạt: cùng probe, 26/12
- [x] AC-3: Test đỏ khi `Dockerfile` thiếu `tzdata-legacy`, xanh khi có; các test múi giờ và Today hiện có xanh — chứng minh bằng lệnh pytest ở trên — đạt: đỏ 1 failed/15 passed trước khi sửa, 19 passed sau khi sửa, 5 biến thể Dockerfile đúng kết quả, 26/12
- [x] AC-4: ruff và hai lệnh validate OpenSpec đạt — chứng minh bằng lệnh ở trên — đạt: ruff sạch, change valid, 67/67 specs, 26/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`fix(docker): install legacy timezone names in the runtime image`
## Progress Log
- 2026-12-26: AgentLegion: d9641a22-1c60-43bc-a203-5c8a27495fa8
- 2026-12-26: Decision: auto — Cổng A, thêm dependency tzdata; review-think đồng thuận sau 1 vòng, reviewer thêm yêu cầu xóa cache ZoneInfo và test ở route.
- 2026-12-26: Decision: auto — làm trong worktree riêng vì checkout chính có WIP của phiên khác.
- 2026-12-26: Decision: auto — đổi từ PyPI `tzdata` sang Debian `tzdata-legacy` sau review-plan vòng 1; cùng mục tiêu, nhỏ hơn, không đổi hành vi với tên sai (bảng đo ở Hướng làm).
- 2026-12-26: Decision: auto — Cổng B, review-plan APPROVE sau 3 vòng (5 issue đã sửa). Worker implement: tự implement (mặc định auto).
- 2026-12-26: Tài nguyên test: Docker context desktop-linux, image codex-lb:today-asia-saigon (sha256:d65e401a2d2a, label run=today-asia-saigon-20261226); base image kéo về: python:3.14-slim, python:3.14-slim-bookworm, gcr.io/distroless/base-debian12:nonroot. Không còn container (--rm).
- 2026-12-26: Phase 1 — implement xong, 4/4 AC đạt; ponytail-review Ship ở lượt 1, không có finding. GitNexus detect_changes: không có công cụ trong phiên, diff không sửa symbol nào của app.
- 2026-12-26: Phase 1 — review-impl vòng 1: sửa test (bỏ dòng comment, gộp dòng nối) và câu spec 'malformed or unknown name'; tên `right/…` được nhận giống image distroless chính thức hiện nay (Debian 12).
- 2026-12-26: Phase 1 — review-impl APPROVE sau 3 vòng (review-impl-20261226-001): 2 issue; ISSUE-2 đã sửa, ISSUE-1 thu hẹp câu spec và bác phần xóa right/, reviewer đồng ý.
- 2026-12-26: Accepted (user, 2026-12-26)
- 2026-12-26: Decision: user — commit, merge main, push fork, dọn; port sang nhánh fork và deploy; xóa 4 image test.
