# Thêm app và style tag cho request log ngay trên dashboard
## Plan schema
loop-plan/v1
## Target
Người vận hành thêm nhận diện và màu tag cho một app mới ở cột App ngay trên dashboard, không sửa code và không deploy. Lưu xong, log mới lẫn log cũ hiện tag mới ở request log, Overview "API keys in use" và key-dashboard.
## Hướng làm đã duyệt
Decision: auto — /review-think đồng thuận sau 2 vòng (review-think-20261226-001).
- Lưu danh sách `{match, label, color}` trong cột mới `dashboard_settings.client_app_tags_json` (Text, NOT NULL, mặc định `'[]'`), theo mẫu `model_plan_routing_policies_json`: dùng lại version, audit, cache liên node. Danh sách rỗng giữ nguyên hành vi hiện tại.
- Mỗi user agent có một tên nhận diện: với sản phẩm `codex desktop` và `codex_vscode` là client ghi ở ngoặc cuối nếu có; còn lại là phần trước `/` hoặc `(` đầu tiên, bỏ khoảng trắng hai đầu, chữ thường. Quy tắc khớp nguyên tên, xét trước bảng có sẵn nên đổi được tên và màu app có sẵn. Không khớp thì chạy bộ phân loại hiện tại, không đổi.
- `match` được chuẩn hóa bằng chính hàm đó khi lưu, nên dán được nguyên user agent chép từ Details.
- `clientApp` vẫn là một chuỗi: mã có sẵn, hoặc `custom:<màu>:<nhãn>`. Không thêm field vì key-dashboard dùng Zod `strictObject`, tab đang mở sẽ lỗi; frontend cũ hiện mã lạ là Other.
- Màu chọn từ bảng màu có tên, class Tailwind tĩnh, tương phản tối thiểu 4,5:1 ở nền sáng và tối.
- Khách nhận `clientAppTags: null`. Field vắng hoặc null thì không hiện thẻ cài đặt; nhờ vậy dữ liệu từ node cũ trong lúc rollout không bị hiểu là danh sách rỗng rồi lưu đè.
- Thang nhỏ nhất: cần tồn tại (yêu cầu); dùng lại cài đặt dashboard, `Badge`, `Dialog`, `scroll-frame`, `usePagedRows`, `buildSettingsUpdateRequest`; không dependency mới; phần còn lại là một hàm tên nhận diện, một bảng tra và một thẻ cài đặt.
### Căn cứ của từng điểm quyết định
| Điểm quyết định | Nguồn | Phải nhận | Phải từ chối / không khớp |
|---|---|---|---|
| Tên là phần trước `/` hoặc `(` | user agent production (nêu ở Target của lượt phân tích: 221 dòng Khác trong 7 ngày) và `tests/unit/test_request_log_client_app.py`; tên sản phẩm có khoảng trắng (`Android Studio`) | `Android Studio/N (…)`, `omp/N`, `node`, `pi (win32 …)`, chữ hoa/thường | `codex-tui2/1.0` với quy tắc `codex-tui`; `/1.0`, chuỗi trắng (tên rỗng) |
| Client ở ngoặc cuối, chỉ cho `codex desktop` và `codex_vscode` | `_hosted_client` có sẵn và fixture của nó | `(nep_studio; 1.0)`, `(Antigravity IDE; …)` | `curl/8.7.1 (x; y) (codex_exec; 1)`; ngoặc cuối sai dạng thì dùng tên sản phẩm; client lạ không khớp quy tắc của host |
| `match` khi lưu: rỗng, trùng sau chuẩn hóa, hoặc đổi khi chuẩn hóa lần nữa thì 422 | một tên chỉ được một tag; tên phải lưu và sửa lại được mà không đổi | dán nguyên user agent dài hơn 200 ký tự; tên Unicode | `""`, `Omp` cạnh `omp`, client tên `openai/python` trong Codex Desktop |
| Nhãn 1–32 ký tự sau khi bỏ khoảng trắng hai đầu, không có ký tự điều khiển | tag nằm trong ô bảng một dòng; nhãn có sẵn dài nhất 17 ký tự (`Codex Antigravity`) | `Studio: β`, đúng 32 ký tự, emoji | rỗng, 33 ký tự, xuống dòng |
| Màu là một tên trong bảng màu | spec tương phản 4,5:1 của tag, class Tailwind phải tĩnh | mọi màu trong bảng, đo trong trình duyệt ở hai nền, kể cả dòng đang rê chuột | `#ff0000`, tên lạ |
| Đọc `custom:<màu>:<nhãn>`: tách ở hai dấu `:` đầu | mã do chính backend tạo từ dữ liệu đã kiểm | nhãn chứa `:` | thiếu phần, màu lạ, nhãn rỗng: hiện Other |
| JSON lưu bị hỏng | nhãn hiển thị không được làm hỏng trang log | `[]`, danh sách hợp lệ | JSON hỏng hoặc sai kiểu: coi như không có quy tắc và ghi log; lưu cài đặt khác không ghi đè giá trị này; lưu lại quy tắc là sửa được |
Không giới hạn số quy tắc hay độ dài `match`: chỉ admin ghi được, bảng tra là dict nên chi phí mỗi dòng log không đổi.
## Phạm vi
Backend: cột cài đặt và migration, API settings, bộ phân loại, ba nơi đọc. Frontend: bảng màu, đọc mã `custom:`, thẻ cài đặt trong Settings › General, i18n en/ko/zh-CN. OpenSpec và docs.
## Ngoài phạm vi
Thống kê hay lọc theo app; đổi `useragentGroup`; deploy; đưa sang `main`.
## Cố ý không làm
- Không có màu tự do (hex): không bảo đảm được tương phản ở hai nền.
- Không khớp theo regex hay chuỗi con: khó đoán, và là rủi ro với user agent dài.
- Không liệt kê app có sẵn trong bảng; ghi đè bằng cách thêm quy tắc trùng tên.
- Quy tắc `pi` gộp mọi hệ điều hành thành một tag; hai quy tắc cùng nhãn và màu gộp thành một tag ở Overview.
- Không báo lỗi riêng khi lần lưu rơi vào node cũ trong lúc rollout (một lần, 15–25 phút): không mất dữ liệu, bảng tải lại sẽ thiếu quy tắc vừa thêm, lưu lại là xong.
## Tệp và symbol
- `app/modules/request_logs/client_app.py`: `client_app_name`, `ClientAppTag`, `parse_client_app_tags`, `load_custom_client_apps`, `classify_client_app(useragent, custom)`
- `app/modules/request_logs/{mappers,service}.py`, `app/modules/key_dashboard/service.py`, `app/modules/dashboard/service.py`
- `app/db/models.py`, migration mới sau `20261218_000000_add_bridge_ring_inflight_json`
- `app/modules/settings/{schemas,service,repository,api}.py`: `_dashboard_settings_response(settings, principal)` nhận principal từ `validate_dashboard_session` (GET) và `require_dashboard_write_access` (PUT); chỉ người có quyền ghi nhận danh sách, còn lại nhận null. Chỉ che ở response, không đụng dữ liệu trong cache.
- `frontend/src/features/dashboard/request-log-tags.ts`; `components/{recent-requests-table,dashboard-overview-page}.tsx` chỉ sửa khi nhãn dài làm vỡ layout
- mới `frontend/src/features/settings/components/client-app-tag-settings.tsx`; `frontend/src/features/settings/components/settings-page.tsx`, `frontend/src/features/settings/schemas.ts`, `frontend/src/features/settings/hooks/use-settings.ts`. `payload.ts` không đổi: payload chung không chứa `clientAppTags`, chỉ thẻ này thêm vào qua patch
- `frontend/src/i18n/locales/{en,ko,zh-CN}.json`, `frontend/src/test/mocks/{factories,handlers}.ts`
- `openspec/changes/configure-client-app-tags/**`, `docs/usage-reporting.md`
- test ở mục Kiểm thử; các test ghi cứng head migration
## Thay đổi dữ liệu
Migration chỉ thêm một cột có mặc định; không sửa dòng nào, chạy lại an toàn. `request_logs` không đổi. Downgrade bỏ cột (mất quy tắc đã lưu). Image cũ từ chối revision mới hơn, nên quay lui trên production phải build bản tiến có giữ migration này, như các lần trước.
## Phân công song song
Làm tuần tự trong phiên này.
## Kiểm thử và kiểm chứng
Test trước, đỏ rồi xanh; chạy qua `~/.agents/bin/test-slot`, DB test riêng của repo (SQLite tạm).
- PY: `.venv/bin/python -m pytest tests/unit/test_request_log_client_app.py tests/integration/test_client_app_tags.py tests/integration/test_client_app_tags_migration.py -q`
- PY-LIÊN QUAN: `.venv/bin/python -m pytest tests/unit/test_request_logs_service.py tests/unit/test_key_dashboard_service.py tests/unit/test_settings_service.py tests/unit/test_settings_repository_seed.py tests/integration/test_request_logs_api.py tests/integration/test_key_dashboard_api.py tests/integration/test_admin_key_dashboard.py tests/integration/test_dashboard_overview.py tests/integration/test_settings_api.py tests/integration/test_settings_audit_changed_fields.py tests/integration/test_model_plan_settings.py -q` và mọi tệp ghi cứng head migration (`grep -rl 20261218_000000 tests`)
- WEB (trong `frontend/`): `npx vitest run` cho `request-log-tags.test.ts`, `client-app-tag-settings.test.tsx`, `settings-page.test.tsx`, `payload.test.ts`, `recent-requests-table.test.tsx`, `dashboard-overview-page.test.tsx`, `key-dashboard-flow.test.tsx`, `i18n/index.test.ts`
- LINT: ruff check và format, `ty check app`, eslint, `bun run build`
- SPEC: `npx --yes @fission-ai/openspec@1.11.0 validate configure-client-app-tags --strict --no-interactive` và `… validate --specs` (bắt buộc cả hai)
- Kịch bản hoàn tất: trên app chạy thật với DB tạm, seed một log `Android Studio/…` đang hiện Other; thêm quy tắc trong Settings; không khởi động lại, tag mới hiện ở request log, Overview và key-dashboard; xóa quy tắc thì về Other
- Ảnh render thật thẻ cài đặt và hộp thoại ở desktop, tablet, mobile, sáng và tối; tương phản cả bảng màu đo trong trình duyệt
## Rollback
Trước deploy: revert commit. Sau deploy: xóa hết quy tắc là về hành vi cũ mà không cần deploy.
## Tài liệu chức năng
Repo dùng OpenSpec thay `docs/chuc-nang`: change folder `configure-client-app-tags` sửa spec `frontend-architecture`, và ghi chú vận hành trong `docs/usage-reporting.md`.
## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: migration, version và mất dữ liệu khi lưu, ba nơi đọc dùng cùng quy tắc.
Security: chỉ người có quyền ghi được đổi quy tắc (`require_dashboard_write_access`); khách không nhận `match`; chủ API key chỉ nhận nhãn và màu; không trả user agent gốc; nhãn hiện dạng text; user agent dài vẫn chạy tuyến tính; `clientApp` không ảnh hưởng định tuyến, xác thực hay tính phí.
## Plan Review
APPROVE (review-plan review-plan-20261226-001, 2026-12-26)
## Phase 1: Quy tắc app cấu hình được
### Goal
Thêm, sửa, xóa app trên dashboard và thấy tag đổi ở cả ba nơi mà không deploy.
### Các bước
1. OpenSpec change (proposal, tasks, context, delta spec). Delta sửa requirement `API keys in use` ở `frontend-architecture` (đang ghi "same closed classification"): `clientApp`/`clientApps` là mã có sẵn hoặc mã `custom:` do admin đặt; giữ nguyên phần không lộ user agent, thứ tự, một truy vấn, tương thích backend cũ. Delta của change `show-client-app-in-request-logs` (chưa archive) cũng ghi tập đóng, sửa cùng lúc.
2. Test rồi viết `client_app_name`, `ClientAppTag`, `classify_client_app(useragent, custom)`; điều kiện từ chối theo bảng Căn cứ.
3. Test rồi viết migration, cột model, bốn lớp settings; audit ghi tên field, không ghi nội dung.
4. Test rồi nối ba nơi đọc qua `load_custom_client_apps` (một lần mỗi response, từ settings cache). Dữ liệu lưu bị hỏng thì ghi log và dùng bảng có sẵn.
5. Test rồi viết frontend: tách bảng màu, đọc `custom:<màu>:<nhãn>` (tách hai dấu `:` đầu, sai dạng thì Other), thẻ cài đặt dạng bảng một dòng một app, hộp thoại thêm/sửa có xem trước. Form ghi rõ nhãn hiện cho cả chủ API key. Lưu xong làm mới truy vấn `dashboard`.
6. Kiểm chứng, chụp ảnh, docs.
### Acceptance criteria
- [x] AC-1: Lưu quy tắc `Android Studio` qua API settings thì dòng log có sẵn trả `clientApp` mới ở request log, key-dashboard (chủ key và admin) và Overview khi `weeklyPace=false`, không khởi động lại — chứng minh bằng `test_client_app_tags.py` — đạt: pytest và chạy thật trên DB tạm, 26/12
- [x] AC-2: Danh sách rỗng hoặc không liên quan thì mọi mẫu user agent hiện có giữ nguyên kết quả — chứng minh bằng `test_request_log_client_app.py` — đạt: mọi mẫu cũ giữ nguyên với bảng rỗng và bảng không liên quan, 26/12
- [x] AC-3: Dán nguyên user agent lưu đúng tên nhận diện; client trong Codex Desktop khớp theo tên client, không theo Codex Desktop — chứng minh bằng `test_request_log_client_app.py` — đạt: pytest và dán user agent trên trình duyệt, 26/12
- [x] AC-4: Dữ liệu sai bị từ chối 422 và không ghi gì; version cũ trả 409; PUT không có field hoặc null, và lưu thẻ khác, đều giữ nguyên quy tắc đang có; `[]` xóa hết; audit có tên field — chứng minh bằng `test_client_app_tags.py` — đạt: pytest, 26/12
- [x] AC-5: Khách không sửa được và nhận `clientAppTags: null`; admin nhận đủ; response cho chủ key không chứa user agent gốc — chứng minh bằng `test_client_app_tags.py` — đạt: pytest; response chủ key kiểm trên app chạy thật, 26/12
- [x] AC-6: Giá trị lưu bị hỏng không làm lỗi request log hay settings — chứng minh bằng `test_client_app_tags.py` — đạt: pytest, 26/12
- [x] AC-7: Migration nâng, hạ, nâng lại đúng, một head, không lệch schema — chứng minh bằng `test_client_app_tags_migration.py` (nhánh fork không có `check_migration_topology.py`) — đạt: pytest; một head, 26/12
- [x] AC-8: Trên giao diện thêm, sửa, xóa được app; trùng tên báo lỗi tại form; thẻ không hiện khi field vắng hoặc null; lưu thẻ khác không gửi quy tắc — chứng minh bằng vitest — đạt: vitest, 26/12
- [x] AC-9: Tag `custom:` hiện đúng nhãn và màu ở bảng log và Overview; mã sai dạng hiện Other; mọi màu đạt 4,5:1 ở nền sáng và tối — chứng minh bằng vitest và phép đo trong trình duyệt — đạt: vitest; đo trong trình duyệt: thấp nhất 5,85:1 nền sáng, 8,04:1 nền tối, 26/12
- [x] AC-10: Thẻ và hộp thoại gọn, không tràn ngang ở desktop, tablet, mobile, sáng và tối; đóng bằng Escape, trả focus — chứng minh bằng ảnh render và vitest — đạt: ảnh 1440/768/375, không tràn ngang; Escape và focus kiểm trên trình duyệt, 26/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(dashboard): configure request-log app tags without a deploy`
## Progress Log
- 2026-12-26: AgentLegion: a7475acf-a68e-4810-80a3-97ef1fb132a8
- 2026-12-26: Decision: auto — Cổng A tự chốt sau /review-think đồng thuận 2 vòng; migration chỉ thêm cột có mặc định.
- 2026-12-26: Decision: auto — Cổng B tự chốt sau /review-plan APPROVE vòng 3. Worker implement: tự implement (mặc định auto).
- 2026-12-26: Tài nguyên test: worktree gốc để đối chiếu /private/tmp/claude-501/s/483603636025/scratchpad/base (detached 1cc47fd74), xóa khi xong.
- 2026-12-26: Tài nguyên test: backend PID 56759 (Sat Dec 26 21:25:04 2026    ), vite PID 56797 (Sat Dec 26 21:25:04 2026    ), dữ liệu tạm /private/tmp/claude-501/s/483603636025/scratchpad/lb-data; dừng và xóa khi xong.
- 2026-12-26: Backend thử khởi động lại (tắt telemetry): PID 56762 (Sat Dec 26 21:25:04 2026    ).
- 2026-12-26: Backend thử (tắt telemetry) đang chạy: PID 58385 (Sat Dec 26 21:25:34 2026    ); các PID trước đã dừng.
- 2026-12-26: Phase 1 — xong code. pytest 339 đạt, 7 hỏng nền trong test_migrations.py (hỏng y hệt trên 1cc47fd74). vitest 394 đạt, 1 hỏng nền key-dashboard-flow (hỏng y hệt trên gốc). Build, ruff, eslint, openspec đạt. Tự tìm và sửa: thẻ so quy tắc theo tham chiếu, sau khi danh sách tải lại thì sửa/xóa không có tác dụng.
- 2026-12-26: /ponytail-review lượt 1: 1 Phải sửa (lưu thẻ khác ghi đè danh sách không đọc được), 1 Nên sửa (test khớp bảng màu hai phía), đã sửa cả hai; lượt 2 Ship. pytest phần settings và request log 221 đạt.
- 2026-12-26: Phase 1 — /review-impl APPROVE vòng 4 (review-impl-20261226-001): 11 điểm nêu, 10 đã sửa, 1 rút lại (ISSUE-2, lỗi có sẵn trên 1cc47fd74: lưu cài đặt bất kỳ ghi lại chính sách định tuyến không đọc được; tách task riêng). Bản cuối: pytest liên quan 695 đạt, 7 hỏng nền; vitest liên quan 401 đạt, 1 hỏng nền; settings-sections-flow 3 đạt; build, eslint, ruff, openspec đạt.
- 2026-12-26: Decision: auto — sửa thêm alert-dialog.tsx (ngắt từ dài) và dashboard-overview-page.tsx (tag không tràn ô); chấp nhận: request của khách còn treo qua lúc đăng nhập thì thẻ hiện sau khi tải lại trang.
- 2026-12-26: Backend thử khởi động lại trên bản cuối (tắt telemetry): PID 20859 (Sat Dec 26 22:18:35 2026    ); PID 58385 đã dừng. vite PID 56797 còn chạy.
- 2026-12-26: Accepted (user, 26/12/2026).
