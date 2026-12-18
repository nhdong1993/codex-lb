# Overview: stream slot đang giữ theo API key
## Plan schema
loop-plan/v1
## Target
Người dùng hỏi Overview có thống kê được "số session đang treo hiện tại hoặc số task song song" của từng API key không, rồi chọn làm. Sau khi thêm, card **API keys in use** trên `/dashboard/overview` cho thấy với mỗi key: số **stream slot** của account mà key đang giữ (WebSocket, HTTP bridge, HTTP stream, realtime) và slot giữ lâu nhất đã được bao lâu. Số này cộng trên mọi replica (prod chạy 3); ở trạng thái khỏe, độ trễ danh nghĩa khoảng 70 s (heartbeat 10 s + Overview poll 60 s ở foreground). Đây không phải giới hạn tối đa. Mọi key đang giữ slot đều hiện được, kể cả key nằm ngoài danh sách hoạt động top-25. Khi không đọc được số liệu, UI phải nói rõ là "không có số liệu" thay vì hiện 0.

## Hướng làm đã duyệt
Phương án A sau `/review-think` (đồng thuận 2 vòng, `.cross-review/sessions/review-think-20261218-001/summary.md`). Cổng A: `Decision: auto`.
- Đơn vị đếm là **stream lease**: chỉ lease có `kind == "stream"` **và** có `api_key_id`. Selection có thể gắn key cho cả lease `response_create`, nên phải lọc rõ theo kind. Nhãn trung thực là "stream slot / giữ lâu nhất", không gọi là "session đang chạy" hay "treo", và không tô cảnh báo theo tuổi.
- Mỗi replica tạo snapshot đọc-chỉ, đã loại lease hết hạn (`_detached_runtime_snapshot` dưới `_runtime_lock`), rồi ghi vào cột mới nullable `bridge_ring_members.inflight_json` ở mỗi vòng heartbeat 10 s.
- `get_overview`, chỉ trong nhánh được phép `include_api_key_usage`, đọc payload của các member còn tươi và gộp theo bảng trạng thái bên dưới.

### Bảng trạng thái (writer)
| Tình huống | `inflight_json` ghi vào |
|---|---|
| `register()` (khởi động, cả hai nhánh có/không endpoint) | `NULL` (xóa payload cũ của instance id) |
| Heartbeat lúc đăng ký (`_complete_bridge_registration`, không truyền payload) | `NULL` (giữ nguyên chữ ký gọi mà `test_otel` assert) |
| Vòng heartbeat, `app.state.proxy_service` chưa tạo (lazy) | payload hợp lệ rỗng `{"v":1,"sampled_at":t,"keys":{}}` |
| Vòng heartbeat, snapshot OK | payload hợp lệ có key |
| Vòng heartbeat, snapshot ném lỗi | `NULL`, log warning; `last_heartbeat_at` vẫn được cập nhật (heartbeat không bị chặn) |

### Bảng trạng thái (reader)
`fresh` = member có `last_heartbeat_at >= now - RING_STALE_THRESHOLD_SECONDS` (cùng mốc với `list_active`; không lọc `require_endpoint`). Sample hợp lệ khi: JSON object `v == 1`; `sampled_at` là số hữu hạn (`math.isfinite`); `now - 30 <= sampled_at <= now + 30` (biên inclusive; tương lai quá 30 s là sai clock → không hợp lệ); mọi entry `keys[id] = [count, acquired_at]` với `count` là int ≥ 1 (không nhận `bool`) và `acquired_at` là số (không nhận `bool`) hữu hạn và đổi được thành `datetime` UTC (`datetime.fromtimestamp(x, UTC)`). Mọi phép kiểm và đổi kiểu của một sample nằm trong một `try` bắt `TypeError/ValueError/OverflowError/OSError`, nên một sample hỏng (vd. `-1e20`, `10**400`, `true`) chỉ làm sample đó không hợp lệ, không làm hỏng cả request Overview. Chỉ cần một entry sai là cả sample không hợp lệ.
| Fresh members | Sample hợp lệ | `streamSlots.status` | Số liệu |
|---|---|---|---|
| 0 | — | `unavailable` | không có (UI hiện "—") |
| ≥1 | 0 | `unavailable` | không có |
| ≥1 | một phần | `partial` | cộng các sample hợp lệ, UI ghi "partial" |
| ≥1 | tất cả | `ok` | cộng đầy đủ |
Member đã cũ bị loại khỏi phép tính, không làm kết quả thành partial.

## Phạm vi
- Migration thêm cột `inflight_json TEXT NULL` cho `bridge_ring_members` + ORM model.
- Module mới `app/modules/proxy/api_key_stream_slots.py`: build/parse/merge payload (pure) + `collect_api_key_stream_slots(load_balancer)`.
- `RingMembershipService.register` (ghi NULL) và `heartbeat(..., inflight_json: str | None = None)`; `app/main.py` vòng heartbeat tạo payload theo bảng writer.
- Dashboard: repository đọc payload của member còn tươi + tên key theo lô; service gộp; schema thêm field.
- Frontend: schema zod, badge slot cạnh tên key, tổng slot ở tiêu đề card, trạng thái partial/unavailable, danh sách "đang giữ slot, ngoài danh sách trên" (cuộn trong khung giới hạn chiều cao, không cắt bớt), i18n en/ko/zh-CN.
- OpenSpec change `api-keys-in-use-stream-slots` (proposal, tasks, delta spec `frontend-architecture`, context.md); sync main spec/context; `docs/usage-reporting.md`; verify + archive change sau nghiệm thu.

## Ngoài phạm vi
- Port sang nhánh fork để deploy prod (task riêng).
- Biểu đồ lịch sử, cảnh báo/notify khi treo, đếm theo account.

## Cố ý không làm
- **Registry theo turn logic** (đếm request đang xử lý, tuổi từng turn): cần hook ở ≥5 bề mặt proxy và thêm một bất biến vòng đời mới trên đường nóng. Nâng cấp khi có yêu cầu rõ về số request logic, tuổi từng turn, hoặc độ phủ model-source. Ghi `shortcut:` trong `api_key_stream_slots.py`.
- **Model-source stream** không chiếm account slot (bulkhead riêng `app/modules/proxy/source_admission.py:108–125`) nên không được đếm; ghi trong tooltip và context.
- Lease `response_create` bị lọc theo kind (chỉ sống tới event upstream đầu tiên).
- Không thêm timeout idle-release chỉ để phục vụ báo cáo.

## Feasibility evidence
- Lease theo key và đường release/stale đã được kiểm bằng spike ở `/review-think` (summary trên) và ở review plan vòng 1: TTL stale hiệu dụng khoảng 7.260 s; snapshot detached loại lease hết hạn mà không đụng runtime thật.
- Head Alembic hiện tại là `20261031_000000_add_account_reserved_api_key` (reviewer đã xác nhận). Trước khi viết revision phải fetch `main` và kiểm lại.
- Một instance một worker (`settings.py:802–818`) và `instance_id` là duy nhất (`models.py:2447–2455`), nên cộng theo dòng ring là chính xác.
- Ratchet `load_balancer.py`: hiện 3.018/3.021 dòng (spec `proxy-architecture/spec.md:17`), chỉ còn chỗ cho +3 dòng.

## Invariants
- Snapshot không thay đổi runtime thật: không reclaim live, không đổi bộ đếm fair-share/cap. Lock chỉ bao quanh phần copy detached; gộp và serialize làm ngoài lock.
- `metadata_json` và `list_active(require_endpoint=...)` giữ nguyên ngữ nghĩa.
- Principal thiếu `api_keys:read:all` → `apiKeyUsage: null`, không query ring và không query tên key; `/api/dashboard/projections` không query ring.
- Đường dẫn dashboard-data vẫn đúng hai endpoint `{/api/dashboard/overview, /api/request-logs}`.
- `rows`, thứ tự, `limits`, `usedKeyCount` và parity rollup của phần lịch sử không đổi. Các field live mới không phụ thuộc request log.
- Heartbeat ring không bao giờ bị bỏ qua vì snapshot lỗi.

## Capacity
- Mỗi 10 s mỗi replica: copy detached O(accounts + leases), đúng phép copy selection đang làm; gộp O(leases).
- Payload khoảng 60 B/key đang giữ slot; số key ≤ tổng stream slot đang giữ (bị chặn bởi cap stream × số account).
- Mỗi lần Overview (chỉ khi có quyền): 1 query đọc ring (≤ số replica dòng); lấy tên cho các key live ngoài `rows` bằng query `IN` theo lô tuần tự, mỗi lô tối đa `_NAME_LOOKUP_BATCH = 500` id (dưới giới hạn tham số của asyncpg 32.767 và SQLite). Rỗng thì 0 query, thông thường 1 query. Gộp mọi lô, bỏ key đã xóa **trước** khi tính tổng và sắp xếp. Stream cap có thể tắt (≤0 = không giới hạn, `cap_partitioning.py:47–52`), nên không giả định số key bị chặn.
- UI: danh sách unlisted nằm trong khung cuộn `max-h-[min(50dvh,24rem)]` giống danh sách chính, không cắt bớt.

## Tệp và symbol
- `app/db/alembic/versions/20261218_000000_add_bridge_ring_inflight_json.py` (mới; idempotent kiểm cột; downgrade drop cột bằng `batch_alter_table`).
- `app/db/models.py` · `BridgeRingMember.inflight_json`.
- `app/modules/proxy/api_key_stream_slots.py` (mới): `build_stream_slot_payload(leases_by_key, *, wall_now, mono_now) -> str`, `parse_stream_slot_payload(raw, *, now) -> dict[str, tuple[int, float]] | None`, `merge_stream_slot_samples(raws, *, now) -> StreamSlotAggregate` (status + per-key count/min acquired), `collect_api_key_stream_slots(load_balancer) -> str` (dùng clock của load balancer: `time()`/`monotonic()` lấy một cặp mỗi snapshot; `acquired_wall = wall_now - (mono_now - acquired_at)`).
- `app/modules/proxy/load_balancer.py`: thêm method delegating ≤3 dòng `async def detached_runtime(self)` (khóa `_runtime_lock`, trả `_detached_runtime_snapshot(routing_tunables=self._resolve_routing_tunables(None))`). Nếu gate vượt thì gộp import để bù dòng; chạy `make lint` ngay sau khi sửa.
- `app/modules/proxy/ring_membership.py` · `register` (set `inflight_json=None` trong insert và `set_`), `heartbeat(instance_id, *, endpoint_base_url=None, inflight_json: str | None = None)` (ghi cột trong cả ba nhánh dialect).
- `app/main.py` · `_heartbeat_only`: tạo payload qua helper `_ring_inflight_json(app)` (try/except → None), truyền `inflight_json=`.
- `app/modules/dashboard/repository.py` · `fresh_ring_inflight_payloads(cutoff) -> list[str | None]`, `api_key_names_for(ids, *, batch_size=_NAME_LOOKUP_BATCH) -> dict[str, str]` (lô tuần tự trên cùng session của request).
- `app/modules/dashboard/schemas.py` · row thêm `stream_slots: int = 0`, `oldest_slot_acquired_at: datetime | None = None`; summary thêm `stream_slots: DashboardApiKeyStreamSlots` (`status: Literal["ok","partial","unavailable"]`, `slot_count`, `key_count`, `unlisted_keys: list[DashboardApiKeyStreamSlotKey]` gồm `api_key_id, name, stream_slots, oldest_slot_acquired_at`, sắp xếp `oldest_slot_acquired_at ASC, api_key_id ASC`, không cắt bớt). Khi `unavailable`: số đếm 0 và `unlisted_keys` rỗng; UI không hiện số.
- `app/modules/dashboard/service.py` · nhánh `include_api_key_usage` của `get_overview`; `oldest_slot_acquired_at` được kẹp `≤ now` (chống skew).
- `frontend/src/features/dashboard/schemas.ts` (field `.optional()`, UI coi thiếu là unavailable để tương thích backend cũ), `components/dashboard-overview-page.tsx`, `frontend/src/i18n/locales/{en,ko,zh-CN}.json`.
- Test mới/sửa: xem mục Kiểm thử.

## Thay đổi dữ liệu
- Thêm cột nullable, không backfill (NULL = chưa có sample). Migration idempotent theo mẫu repo, chạy lại an toàn. Downgrade: drop cột.
- Rolling deploy: replica cũ không ghi cột → kết quả `partial` tới khi thay xong.
- Không cần sao lưu: chỉ thêm cột trên bảng runtime, không đụng dữ liệu nghiệp vụ.

## Phân công song song
Làm tuần tự trong phiên này.

## Kiểm thử và kiểm chứng
Chuẩn bị worktree: `uv sync --frozen`; `cd frontend && bun install --frozen-lockfile`.
**Cô lập ring trong test tích hợp:** fixture `isolated_ring` phải setup **sau** khi reset DB và **trước** khi lifespan của client khởi động (một fixture client riêng `isolated_ring_client` phụ thuộc `isolated_ring` rồi mới mở `async_client`/lifespan; patch được giữ tới khi lifespan thoát). Fixture giữ tham chiếu hàm thật `real_heartbeat = RingMembershipService.heartbeat`, monkeypatch `RingMembershipService.heartbeat` và `register` thành no-op (tra thuộc tính lớp lúc gọi, nên chặn được producer nền của lifespan), xóa mọi dòng `bridge_ring_members`, rồi test tự dựng đúng trạng thái cần (rỗng, NULL, A+B) và gọi writer thật qua `real_heartbeat(svc, ...)`. Các test exact-shape/parity dùng fixture này nên ring rỗng ổn định và luôn ra `unavailable`. Test và build nặng chạy qua `~/.agents/bin/test-slot`.
- Unit mới `tests/unit/test_api_key_stream_slots.py`: payload round-trip; LoadBalancer thật + clock giả để kiểm: lease quá TTL bị loại, stream không key bị bỏ, **`response_create` có key** bị bỏ, nhiều account cùng key cộng dồn + min, runtime thật không đổi sau snapshot; parser từ chối: JSON hỏng, `v` sai, `1e999`/NaN, `acquired_at = -1e20`, `10**400`, `true` cho count/timestamp, `sampled_at` cũ 30,001 s (nhận 30 s), tương lai >30 s, count ≤0/không phải int; bảng trạng thái reader (0 member, 0 hợp lệ, một phần, đủ); `collect` khi proxy_service vắng → payload rỗng hợp lệ.
- Unit `tests/unit/test_ring_membership.py`: heartbeat ghi/thay payload; register xóa payload; heartbeat không truyền payload → NULL; `list_active(require_endpoint=True)` giữ hành vi.
- Unit `tests/unit/test_otel.py` (registration heartbeat assert hiện có): giữ xanh, không đổi.
- Unit heartbeat loop: helper `_ring_inflight_json` ném lỗi → heartbeat vẫn được gọi với `inflight_json=None`.
- Integration `tests/integration/test_dashboard_overview.py`: cập nhật các assert JSON chính xác (khoảng dòng 1634, 1875–1914, 2037–2054, 2249–2289) với field mới; test mới: 2 member còn tươi + 1 member cũ; partial; unavailable (không member / tất cả NULL); 0, 25 và 26 key live ngoài rows; key có lịch sử xếp hạng #26 vẫn hiện trong unlisted; key đã xóa bị bỏ trước khi tính tổng; tra tên theo lô với `batch_size=2` cho 5 key (biên lô + phần dư), 0 key → 0 query.
- Integration `tests/integration/test_request_usage_rollup_parity.py`: cập nhật shape; ring rỗng → `unavailable` cố định nên before/after vẫn y hệt.
- Integration `tests/integration/test_dashboard_permission_gates.py` (test khoảng dòng 449): thêm assert không query ring/tên khi thiếu quyền và ở projections.
- Integration E2E mới (Completion Criteria) trong `tests/integration/test_dashboard_overview.py`.
- Migration: test mới trong `tests/integration/test_migrations.py`: parent → upgrade → downgrade → upgrade với một dòng ring có sẵn (NULL sau upgrade, giữ `metadata_json`, instance id vẫn duy nhất); `git fetch` + `make lint` (topology + ratchet).
- Frontend vitest: badge hiện khi `streamSlots > 0`, ẩn khi 0; tổng ở tiêu đề; nhãn partial; unavailable hiện "—"; danh sách unlisted cuộn được; schema parse khi thiếu field; cập nhật `schemas.test.ts` cho shape mới.
- Typecheck: `make typecheck` (ty), `cd frontend && npm run typecheck && npm run lint`.
- UI: ảnh render thật 320/375/768/1440, light + dark, từ JSON backend thật; đo không tràn ngang (`document.documentElement.scrollWidth <= innerWidth`).
- OpenSpec: `npx --yes @fission-ai/openspec@1.11.0 validate --specs` và `npx --yes @fission-ai/openspec@1.11.0 validate --type change --strict --no-interactive -- api-keys-in-use-stream-slots` (script `validate_changed_openspec.py` chỉ chạy trong CI).

## Rollback
Roll-forward là đường được hỗ trợ: revert phần code tính năng, **giữ** migration và cột ORM, vì image cũ từ chối revision lạ (`test_migration_serialization.py:251–286`). Chỉ khi buộc phải chạy image cũ: trong container của build **mới** (biết revision), trỏ đúng DB deploy rồi chạy `python -c "from alembic import command; from app.db.migrate import _build_alembic_config; command.downgrade(_build_alembic_config('<db_url>'), '20261031_000000_add_account_reserved_api_key')"` (cùng cách `tests/integration/test_migrations.py:3455` dùng; repo không có `alembic.ini`), sau đó mới khởi động image cũ.

## Tài liệu chức năng
Repo dùng OpenSpec làm SSOT (không có `docs/chuc-nang/`): cập nhật `openspec/specs/frontend-architecture/spec.md` + `context.md` qua change, và `docs/usage-reporting.md`.

## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: schema/migration (single head, downgrade), hợp đồng overview (field mới, quyền `api_keys:read:all`), snapshot không đổi trạng thái admission/fair-share, heartbeat không bị chặn khi snapshot lỗi, không dùng chung `AsyncSession` giữa các task, bảng trạng thái writer/reader.

## Completion Criteria
Một test tích hợp xác định, chạy qua wiring thật:
Chạy dưới `isolated_ring_client`. Một dòng thời gian UTC điều khiển được chi phối cả ba nguồn giờ: clock của load balancer, `app.modules.dashboard.service.utcnow` và `app.modules.proxy.ring_membership.utcnow` (monkeypatch cùng một hàm). Ngưỡng freshness production giữ nguyên.
1. Khởi tạo proxy lười bằng `get_proxy_service_for_app(app_instance)`, lấy load balancer thật của nó, lấy một stream lease có key K tại `t0`.
2. Gọi đúng writer production (`_ring_inflight_json(app)` + `real_heartbeat`) cho instance A; ghi member B còn tươi có payload hợp lệ (K: 1 slot tại `t0 − 60`).
3. `GET /api/dashboard/overview` đã xác thực: K có `streamSlots == 2`, `oldestSlotAcquiredAt == t0 − 60` (của B), `status == "ok"`.
4. Release lease của A, ghi lại A: K còn 1 (của B).
5. Tiến cả dòng thời gian tới `t1 = t0 + 120`; tại `t1` ghi B thành payload hợp lệ **rỗng** (heartbeat tươi), lấy lease mới cho K, ghi lại A: K có `streamSlots == 1`, `oldestSlotAcquiredAt == t1` (tuổi đặt lại, không dùng lại `t0`).
6. Ghi lại B có K với payload tươi tại thời điểm hiện tại; cho `_ring_inflight_json` ném lỗi (monkeypatch snapshot) → A ghi NULL → `status == "partial"`, vẫn có số của B. Lượt ghi sau thành công → `status == "ok"`.
7. JSON response của bước 3 được lưu làm fixture và render qua card thật trong vitest.

## Plan Review
APPROVE (review-plan review-plan-20261218-001, 2026-12-18)

## Phase 1: Backend — snapshot, heartbeat, overview
### Goal
Overview API trả số stream slot theo key, cộng qua replica, đúng quyền và đúng bảng trạng thái.
### Các bước
1. OpenSpec change `api-keys-in-use-stream-slots` (proposal, tasks, delta spec, context).
2. `git fetch` và kiểm lại head Alembic.
3. Test đỏ: unit slots/ring/heartbeat, integration overview/parity/permission/E2E, migration.
4. Migration + model; `api_key_stream_slots.py`; method delegating trên LoadBalancer + `make lint`; ring; `main.py`; dashboard repo/service/schema.
5. Chạy test khoanh vùng + test bị ảnh hưởng.
### Acceptance criteria
- [x] AC-1: Snapshot chỉ đếm stream lease có key (kể cả loại `response_create` có key), loại lease quá TTL, không đổi runtime thật; parser và bảng trạng thái reader đúng mọi biên — chứng minh bằng `~/.agents/bin/test-slot uv run pytest -q tests/unit/test_api_key_stream_slots.py`. — đạt: 30/30 unit, 18/12
- [x] AC-2: Heartbeat ghi theo bảng writer, register xóa payload, lỗi snapshot không chặn heartbeat, registration call không đổi — chứng minh bằng `~/.agents/bin/test-slot uv run pytest -q tests/unit/test_ring_membership.py tests/unit/test_otel.py tests/unit/test_api_key_stream_slots.py`. — đạt: ring+otel+slots xanh, 18/12
- [x] AC-3: Overview cộng slot từ member còn tươi, đúng `ok/partial/unavailable`, unlisted đầy đủ (0/25/26, #26, key đã xóa), cập nhật exact-shape và parity, không query ring/tên khi thiếu quyền — chứng minh bằng `~/.agents/bin/test-slot uv run pytest -q tests/integration/test_dashboard_overview.py tests/integration/test_request_usage_rollup_parity.py tests/integration/test_dashboard_permission_gates.py`. — đạt: 3 tệp integration 60+ test xanh, 18/12
- [x] AC-4: Migration single head, upgrade/downgrade/upgrade sạch với dòng có sẵn; ratchet và lint đạt — chứng minh bằng `~/.agents/bin/test-slot uv run pytest -q tests/integration/test_migrations.py -k bridge_ring_inflight`, `make lint`, `make typecheck`. — đạt: migration 50 passed; ruff/architecture/ty đạt; topology lỗi nền có sẵn trên main, 18/12
- [x] AC-5: Completion Criteria bước 1–6 chạy xanh — chứng minh bằng `~/.agents/bin/test-slot uv run pytest -q tests/integration/test_dashboard_overview.py -k stream_slots_end_to_end`. — đạt: test end_to_end xanh, 18/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(dashboard): show held stream slots per API key on Overview`

## Phase 2: Frontend + tài liệu
### Goal
Card API keys in use hiển thị slot gọn, đúng mọi kích thước, tài liệu đồng bộ.
### Các bước
1. Test đỏ vitest; schema zod.
2. Badge `⇄ N · tuổi` cạnh tên key (tooltip giải thích đơn vị đo, model-source bị loại trừ, độ trễ danh nghĩa khoảng 70 s); tổng slot ở tiêu đề; partial/unavailable; danh sách unlisted cuộn; i18n.
3. Ảnh render 320/375/768/1440 light/dark + đo tràn ngang; sync spec/context/docs; validate OpenSpec.
4. Sau nghiệm thu: verify + archive change.
### Acceptance criteria
- [x] AC-6: UI hiện badge khi có slot, ẩn khi 0; tổng, partial, unavailable và danh sách unlisted đúng; fixture E2E render được — chứng minh bằng `cd frontend && ~/.agents/bin/test-slot npx vitest run src/features/dashboard/components/dashboard-overview-page.test.tsx src/features/dashboard/schemas.test.ts`, `npm run typecheck`, `npm run lint`. — đạt: vitest 81/81 (overview page, schemas, i18n), typecheck + eslint sạch, 18/12
- [x] AC-7: Không tràn ngang ở 320/375/768/1440, light/dark — chứng minh bằng ảnh render thật + `scrollWidth <= innerWidth`. — đạt: JSON backend thật, 8 ảnh 320/375/768/1440 light/dark + 1 ảnh partial, overflow=0, 18/12
- [x] AC-8: OpenSpec change + main spec hợp lệ — chứng minh bằng `npx --yes @fission-ai/openspec@1.11.0 validate --specs` và `npx --yes @fission-ai/openspec@1.11.0 validate --type change --strict --no-interactive -- api-keys-in-use-stream-slots`. — đạt: change strict valid + specs 67/67, 18/12
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(dashboard): render stream slot badges in API keys in use`

## Progress Log
- 2026-12-18: Bước 1 phân tích xong; worktree `.claude/worktrees/apikey-inflight`, nhánh `claude/apikey-inflight` từ `e25d5363a`.
- 2026-12-18: `/review-think` đồng thuận 2 vòng; Decision: auto — Cổng A chốt phương án A sửa đổi (đếm stream slot, nhãn trung thực, không registry turn), lý do: reviewer đồng thuận, nằm trong yêu cầu "session hoặc task song song" của người dùng.
- 2026-12-18: `/review-plan` vòng 1 REVISE, 8 issue, chấp nhận cả 8: unlisted không cắt bớt; bảng trạng thái writer/reader; biên freshness; mở rộng test exact-shape/parity/permission/otel; test migration + rollback roll-forward; ratchet; thêm Feasibility/Invariants/Capacity/Completion Criteria + E2E; lệnh chạy cụ thể.
- 2026-12-18: `/review-plan` vòng 2 REVISE: sửa validate timestamp (bool/overflow/không đổi được datetime), fixture `isolated_ring`, lệnh downgrade theo `_build_alembic_config`, kịch bản E2E đặt lại tuổi, lệnh bun/openspec local, tra tên key theo lô 500.
- 2026-12-18: `/review-plan` vòng 3 REVISE: thứ tự fixture `isolated_ring` trước lifespan; E2E dùng chung một dòng thời gian cho LB/dashboard/ring.
- 2026-12-18: `/review-plan` APPROVE vòng 4. Decision: auto — Cổng B tự chốt (reviewer APPROVE, migration chỉ thêm cột nullable có downgrade, không chạm điểm quan trọng). Worker implement: tự implement (mặc định auto).
- 2026-12-18: Phase 1 — backend xong: AC-1..AC-5 đạt. Lệch: `make lint` dừng ở `check_migration_topology` do revision 20261027 của main local tách khỏi origin/main (lỗi nền, có sẵn trên main). Decision: auto — gộp review checkpoint của 2 phase thành một lượt `/ponytail-review` → `/review-impl` trên toàn diff (chưa commit giữa các phase).
- 2026-12-18: Phase 2 — frontend + OpenSpec + docs xong: AC-6..AC-8 đạt. Lệch: Completion Criteria bước 7 (fixture vitest từ JSON E2E) được thay bằng việc render JSON thật lấy từ backend qua trang thật bằng Playwright (Chrome hệ thống) — Decision: auto, cùng mục đích (hợp đồng backend→card), không thêm fixture JSON xuyên ngôn ngữ. Lỗi nền: `use-request-logs.test.ts` đỏ cả trên main gốc. Tài nguyên test: file tạm `tests/integration/test_zz_tmp_capture_stream_slots.py`, `frontend/screenshots/_tmp_slots.*` đã xóa; Vite :5199 do Playwright tự bật/tắt; ảnh ở scratchpad.
- 2026-12-18: `/ponytail-review` lượt 1: Should fix số nhiều "stream slot" → đã sửa theo lời người dùng; người dùng bảo chạy thẳng `/review-impl` (không chạy lại ponytail).
- 2026-12-18: `/review-impl` APPROVE sau 3 vòng (review-impl-20261218-001): sửa 7 issue — badge xuống dòng thay vì bóp tên ở 640px; giữ trạng thái partial/unavailable khi đổi cửa sổ; key lỗi (surrogate, NUL) chỉ làm hỏng sample đó; sắp xếp theo giờ đã kẹp; test vòng heartbeat thật (đã thử đột biến); giới hạn count 1..2^53−1 và tổng tràn → unavailable; tooltip riêng cho dòng tổng. Spec chính + delta cập nhật.
- 2026-12-18: Accepted (user, 2026-12-18).
