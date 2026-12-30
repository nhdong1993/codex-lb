# Tự chuyển model source khi một bên gặp sự cố
## Plan schema
loop-plan/v1
## Target
Hai hay nhiều model source khai cùng một tên model thì được chia tải. Khi một source lỗi hoặc treo, request và cả hội thoại Codex đang dở tự chạy tiếp trên source khác có cùng model, người dùng không phải tắt source bằng tay. Chat, Embeddings và Audio cũng được chia tải và tự chuyển.

Lời người dùng: "Xử lý trường hợp 2 model source cùng hỗ trợ chung 1 model name. Cần hỗ trợ load balancer hoặc chuyển modelsource khi một bên gặp sự cố." Người dùng xác nhận lỗi xảy ra **khi Codex đang chạy**, và chọn phương án "tự chuyển sang source khác có cùng model, kể cả khi source treo và với hội thoại đang dở, và chia tải thêm cho Chat/Embeddings/Audio", làm trên nhánh production.

## Hướng làm đã duyệt
Mở rộng pool, bảng ownership và projection đang có. Chi tiết và bằng chứng: `.cross-review/sessions/review-think-20261229-001/summary.md`.

Nguyên nhân gốc (nền `66e9789c5`):
- `_resolve_source_response_candidates` (`app/modules/proxy/api.py`) coi mọi source còn bật là vẫn giữ hội thoại, kể cả khi nó đang hỏng. Phần làm sạch hội thoại (`_project_stale_source_input`) chỉ chạy khi người vận hành tắt source.
- `_balanced_source_responses_response` dừng ngay nếu request có trạng thái riêng của source (`portable` sai). Hầu hết lượt Codex sau lượt đầu đều như vậy.
- `retryable_source_error` (`source_pool.py`) không tính source treo (timeout) và `model_not_found`.
- `SourceWebSocketSession._worker` (`source_websocket.py`) không bao giờ đổi source sau lượt đầu.
- Chat/Embeddings/Audio luôn lấy source đầu tiên theo tên.

### Quyết định thiết kế
| # | Quyết định |
|---|---|
| D1 | Trạng thái pool theo cặp (source, model công khai), hai mức. **Nghỉ cứng**: bị từ chối rõ ràng (401/403: 300 giây, 429: 60 giây, 5xx và mất kết nối: 5 giây, tôn trọng `Retry-After`), giữ đúng quy tắc hiện nay, cả pool nghỉ cứng thì 503 kèm `Retry-After`. **Tránh tạm**: timeout và `model_not_found`, 60 giây, chỉ hạ thứ tự ưu tiên; mọi source còn lại đều bị tránh tạm thì vẫn dùng. Source mở được response thành công thì xóa "tránh tạm" của đúng (source, model, revision) đó. Model chỉ có một source được phép (không phải pool) thì bỏ qua cả hai mức, kể cả qua WebSocket. |
| D2 | Thử lại thêm: `timeout_phase` là `header`/`first_frame`; `model_not_found` với upstream status 400/404. `ModelSourceForwardingError.retry_safe=False` chặn thử lại: lỗi HTTP nhận sau redirect, hoặc trả reservation thất bại. |
| D3 | Thứ tự xác định chủ hội thoại: (1) source sở hữu tham chiếu không nằm trong `input` (`previous_response_id`, `conversation`, `prompt`, container, vector store), dù đang nghỉ, vì không chuyển được; (2) source mà phiên WebSocket bridge đang gắn; (3) source của item `input` cuối cùng có tham chiếu cần kiểm. Mục 2 và 3 chỉ tính source còn bật, không nghỉ cứng, không bị tránh tạm và chưa thất bại trong lượt này (`failed`). Chủ chặn source khác; trạng thái của source khác chủ được projection bỏ đi. Không còn chủ thì mọi ứng viên đều được projection. Nhiều chủ ở mục 1 thì 409 như cũ. |
| D4 | Sau timeout, mọi lượt còn lại của request chỉ dùng ứng viên có body đã projection đạt `transcript_is_source_free`, kể cả khi lượt sau gặp lỗi loại khác. Sau khi bị từ chối rõ ràng hoặc không kết nối được thì projection là đủ. |
| D5 | HTTP có ngân sách chuyển 115 giây tính từ đầu vòng (dưới mức đọc 120–125 giây của Cloudflare). Hết ngân sách thì không mở lượt mới; lượt **thay thế** dạng stream bị cắt khi hết phần còn lại và trả 504 `model_source_timeout`. Lượt đầu không bị rút ngắn. WebSocket giữ hạn chót sẵn có của lượt. Tối đa 5 source như cũ. |
| D6 | Phiên WebSocket bridge được đổi source khi source đang gắn bị nghỉ/tránh hoặc nằm trong `failed`. Chọn bằng cùng hàm `choose` trên source đang gắn cộng các ứng viên khác. Phiên WebSocket native, đổi credential, đổi model hay source bị tắt vẫn phải kết nối lại như cũ. |
| D7 | Phát lại trước nội dung: thử source khác trước, với `failed` là **toàn bộ** source đã hỏng trong lượt (gồm cả các lỗi mở trước đó), body đạt D4, và chưa đủ 5 source. Không có thì phát lại đúng source vừa mở được, như hiện nay; không quay lại source đã hỏng trước đó. |
| D8 | Chat mang hoặc sẽ tạo trạng thái riêng của provider thì chỉ dùng source đầu, không chuyển: top-level `previous_response_id`, `conversation`, `input`, `audio`; message có `encrypted_content` hoặc `audio`. |
| D9 | Một source **giữ nguyên thao tác** khi override của nó không làm đổi `generate` so với client, và không thay `input` (override `input` không có hiệu lực ở lượt compaction thì không tính). Đổi source giữa một lượt hoặc giữa phiên bridge chỉ được phép khi **cả source rời đi lẫn source đến** đều giữ nguyên thao tác; không thì trả lỗi của source đang dùng. Áp cho cả ba đường: phiên bridge đổi vì source đã nghỉ sẵn, lỗi mở, và phát lại. Lượt đầu của một request mới vẫn chọn như hiện nay. |
| D10 | Trước mỗi lượt thay thế trên HTTP: đọc lại API key và danh sách source được phép từ DB. Key bị thu hồi hay source bị gỡ thì không gửi. WebSocket đã làm sẵn trong `prepare`. |

## Phạm vi
Nhánh `claude/source-tu-chuyen-khi-su-co`, xuất phát từ nhánh production `feature/multi-file-account-import` tại `66e9789c5`.

## Ngoài phạm vi
- Đưa sang `main`.
- Deploy và bật source thứ hai trên production (cần người dùng cho phép riêng).
- Trọng số, thứ tự ưu tiên, kiểm tra sức khỏe chủ động, màn hình dashboard mới.

## Cố ý không làm
- **Hội thoại đã compact, hoặc dùng `previous_response_id`, container, vector store:** không chuyển. Source khác không đọc được trạng thái đó; client nhận lỗi thật của source.
- **Source im lặng sau khi đã gửi `response.created`:** không chuyển. Chỉ có 2 ca trong 45 ngày, và phải chờ 300 giây mới phát hiện.
- **Stream HTTP lỗi sau khi đã trả 200:** không chuyển.
- **Cooldown dùng chung giữa các replica:** mỗi replica tự nhớ, như hiện nay.
- **Kết nối thất bại tới đích của redirect (Chat/Embeddings/Audio):** vẫn thử lại. Hậu quả tối đa là một lượt suy luận thừa ở endpoint cấu hình sai.
- **Chat không giữ chỗ `max_concurrency`:** như hiện nay; pool chỉ luân phiên.

## Tệp và symbol
| Tệp | Thay đổi |
|---|---|
| `app/modules/proxy/source_pool.py` | `retryable_source_error`; trạng thái theo (source, model) với hai mức; `choose`, `failed`, `retry_after` nhận `model`; thêm `resting` và `recovered` |
| `app/modules/model_sources/forwarding.py` | `ModelSourceForwardingError.retry_safe` (mặc định đúng), sai khi `_upstream_status_error` thấy `response.history` |
| `app/modules/model_sources/repository.py` | Hàm liệt kê source cho Chat, Embeddings, Audio; các hàm `find_*` gọi lại nó hoặc bỏ nếu hết nơi dùng |
| `app/modules/proxy/api.py` | `_resolve_source_response_candidates`, `_project_stale_source_input`, `_owned_by_replaced_owner`, `_balanced_source_responses_response`, `prepare` của WebSocket, chọn source và đường lỗi của Chat/Embeddings/Audio, một vòng chuyển và một hàm kết thúc lượt lỗi dùng chung |
| `app/modules/proxy/source_websocket.py` | `_worker`, `_bridged_replacement` |
| `openspec/changes/fail-over-model-source-incidents/` | proposal, context, tasks, delta cho `model-source-routing` và `model-source-websocket` |
| `docs/routing.md`, `docs/model-source-websocket.md` | Mô tả hành vi mới và giới hạn |
| `tests/unit/test_source_pool.py`, `tests/integration/test_model_source_failover.py` (mới), các test đang chốt hành vi cũ | Xem Kiểm thử |

## Thay đổi dữ liệu
N/A. Không migration, không backfill. Bảng `model_source_ownership` giữ nguyên cách ghi: tham chiếu của source cũ không được ghi lại dưới tên source mới.

## Phân công song song
Làm tuần tự trong phiên này: các phần đều sửa `api.py` và phụ thuộc D1–D3.

## Kiểm thử và kiểm chứng
Test tích hợp chạy qua route thật với upstream HTTP giả trên máy (`stub_source_upstreams`), SQLite tạm của bộ test. Không gọi production. Chạy qua `~/.agents/bin/test-slot`. Mỗi hành vi mới có test đỏ trước.

Test cũ phải đổi vì hành vi được người dùng yêu cầu đổi:
- `test_source_stale_revision_projection.py::test_a_live_owner_is_never_switched_away[cooling]`: tách thành "owner lỗi thì chuyển". `saturated`, `http-only`, `blocks-subagents` giữ nguyên.
- `test_source_stale_revision_projection.py::test_pool_projection_stays_on_the_owner_without_failover`.
- `test_model_source_pool_safety.py::test_encrypted_history_survives_backend_change_and_rejects_mixed_owners`: phần trộn hai chủ chuyển sang chủ cuối. Phần khác API key và đổi credential giữ nguyên.
- `tests/unit/test_source_pool.py`: gọi theo chữ ký mới. Hành vi 503 khi cả pool nghỉ cứng giữ nguyên, nên `test_pool_unavailable_and_bounded_exhaustion_preserve_errors` và `test_spawned_subagent_in_mixed_pool_respects_cooldown` không được đổi.
- Các chỗ giả lập `SourcePool.choose` cần thêm tham số `model`.

Test khác đổi kỳ vọng thì ghi lý do vào `tasks.md` của change; không sửa test để che lỗi.

Lệnh (chạy từ worktree; `T` = `~/.agents/bin/test-slot .venv/bin/python -m pytest -q --timeout=300`):
| Nhóm | Lệnh |
|---|---|
| Pool (AC-2) | `TEST_SLOT_NAME="source pool unit" T tests/unit/test_source_pool.py` |
| Chuyển source (AC-1, 3, 4, 5, 6, 7, 8, 9, 10) | `TEST_SLOT_NAME="source failover" T tests/integration/test_model_source_failover.py` |
| Hồi quy (AC-7, 11), nền 556 pass và 1 fail | `TEST_SLOT_NAME="source pool baseline" T tests/unit/test_source_pool.py tests/unit/test_source_websocket_bridge.py tests/unit/test_source_dispatch.py tests/integration/test_model_source_pool.py tests/integration/test_model_source_pool_safety.py tests/integration/test_source_stale_revision_projection.py tests/integration/test_model_source_websocket_http_bridge.py tests/integration/test_model_source_websocket.py tests/integration/test_model_source_routing.py tests/integration/test_model_source_chat_live.py tests/integration/test_proxy_transcriptions.py` |
| Hồi quy rộng (AC-11) | `TEST_SLOT_NAME="source regression" T` trên mọi tệp `tests/unit` và `tests/integration` có tên chứa `source`; test đỏ thì chạy lại trên `66e9789c5` để phân biệt lỗi nền |
| Tĩnh | `.venv/bin/ruff check app tests`, `.venv/bin/ruff format --check app tests`, `.venv/bin/ty check` |
| OpenSpec | `npx --yes @fission-ai/openspec@1.11.0 validate fail-over-model-source-incidents --strict` và `validate --specs` |

Phạm vi ảnh hưởng: chỉ mục GitNexus hiện có thuộc `main`, không có symbol của nhánh này. Lập chỉ mục worktree bằng `npx gitnexus analyze --index-only` rồi chạy `impact` và `detect-changes`; không chạy được thì tìm nơi gọi bằng `git grep` và đối chiếu `git diff --stat`, ghi rõ là đã thay thế.

## Tiêu chí hoàn tất
- Cả 11 AC có bằng chứng trên bản code cuối, không có lỗi mới so với nền.
- Kịch bản xuyên suốt đạt: model có một source → thêm source thứ hai → A hỏng → hội thoại sang B → A hồi phục, hội thoại ở lại B → cả hai hỏng thì client nhận lỗi thật.
- `/ponytail-review` đạt và `/review-impl` APPROVE.
- Tài liệu nêu: deploy đủ ba replica rồi mới bật source thứ hai. Task này không deploy.

## Rollback
Revert commit và deploy lại image trước. Không có schema mới. Hội thoại đã chuyển source trong lúc chạy bản mới có trạng thái của hai source: bản cũ trả 409 nếu cả hai còn bật; tắt một source là chạy tiếp.

## Tài liệu chức năng
Repo không có `docs/chuc-nang`; theo quy ước repo thì tài liệu hành vi là OpenSpec cộng `docs/routing.md` và `docs/model-source-websocket.md`.

## Review checkpoint
`/ponytail-review` tới khi đạt, rồi `/review-impl` (`review_rules: private-full`).

Một checkpoint trên bản hoàn chỉnh: resolver, vòng chuyển và quyết toán chỉ có nghĩa khi đi cùng nhau, và chỉ có một commit.

Trọng tâm: quyết toán reservation đúng một lần mỗi lượt; hủy giữa chừng; không gửi trạng thái mã hóa sang source khác; model chỉ có một source không kém đi.

Security: ranh giới là phạm vi source của API key, trạng thái riêng của từng credential, và quyết toán hạn mức không lặp. Bất biến có AC cho ca hợp lệ và ca bị từ chối: AC-3/AC-4 (chuyển được, không kèm `encrypted_content` và ID của source cũ), AC-5 (source ngoài phạm vi key không bao giờ nhận request), AC-9 (reservation).

## Plan Review
APPROVE (review-plan review-plan-20261229-001, 2026-12-30)
## Phase 1: Tự chuyển source cho Responses, WebSocket bridge, Chat, Embeddings và Audio
### Goal
Khi một source hỏng hoặc treo, request được phục vụ bởi source khác cùng model mà client không thấy lỗi, trong giới hạn an toàn đã nêu.
### Các bước
1. **OpenSpec.** Tạo change `fail-over-model-source-incidents` với delta là bản mở rộng của các requirement hiện hành:
   - `model-source-routing`: "Responses balance authorized equivalent model sources", "Source failover owns and settles each attempt", "Source response continuity preserves credential ownership" (lấy bản trong `project-retired-source-state` làm nền, vì change đó chưa archive); "The source header deadline grows with the request body" (504 là kết quả của một lượt, chỉ tới client khi không có source thay thế); thêm requirement cho Chat/Embeddings/Audio.
   - `model-source-websocket`: "Source ownership is durable before event delivery" (nền như trên), "Source WebSocket attempts preserve settlement and safe retry boundaries", "Reused connections preserve source identity and recheck permission" (phân biệt rebind của bridge với đổi credential/model), "HTTP-only streaming sources are served…", "Bridged turns replay one pre-content source failure".
2. **Pool (D1, D2).** Sửa `source_pool.py` và trường `retry_safe`. `resting(source, model)` đúng khi đang nghỉ cứng hoặc bị tránh tạm ở revision hiện tại. `recovered` được gọi khi một lượt mở response thành công (HTTP và WebSocket bridge).
3. **Resolver (D3, D4, D9).** `_resolve_source_response_candidates` nhận thêm `failed: Set[str]` và `preferred_owner: str | None`.
   - Source còn bật nhưng không phải ứng viên (lọc theo streaming hay sub-agent) vẫn chặn như cũ.
   - Ứng viên có xung đột chỉ bị loại khi có chủ và chủ khác nó; còn lại đi qua projection.
   - `_owned_by_replaced_owner` coi mọi owner khác (source, revision) của ứng viên là đã thay thế, nên bỏ tham số `live_ids`.
   - `portable` của body đã projection tính bằng đúng `transcript_is_source_free` đang dùng.
   - Trả thêm cho mỗi ứng viên cờ giữ nguyên thao tác (D9), tính từ body client và override; nơi gọi dùng cờ này khi đổi source.
   - Các bước kiểm lại cuối của projection (anchor, tệp, override) giữ nguyên và vẫn trả 409.
4. **Vòng HTTP Responses (D4, D5, D10).** Đọc lại API key trước lượt thay thế, truyền `failed`, áp D4, D9 và ngân sách. Ở lượt sau, 409 về ownership hoặc hết ứng viên thì trả lỗi upstream cuối; từ chối do chính sách của key (401/403/429) và lỗi tra cứu 502 vẫn được trả.
5. **WebSocket bridge (D6, D7, D9).** `prepare` nhận `bound` như cũ, truyền `preferred_owner` và `failed`. `_worker` cho phiên bridge thử source khác khi lỗi mở, giữ D4 trong cả lượt; `_bridged_replacement` nhận tập source đã hỏng của cả lượt và thử source khác trước. So sánh body chỉ áp cho cùng source. Lượt bị bỏ phải trả lại chỗ đã giữ.
6. **Chat/Embeddings/Audio (D8, D10).** Hàm chọn trả danh sách. Mỗi lượt tự giữ reservation. Một hàm kết thúc lượt lỗi dùng chung cho bốn nhánh: trả reservation (hoãn hủy), nếu trả lỗi thì hẹn dọn lại bằng cơ chế sẵn có và đặt `retry_safe=False`, luôn ghi một dòng log, rồi ném `ModelSourceForwardingError`. Một vòng chuyển dùng chung chọn source kế tiếp và dựng phản hồi lỗi. Chỉ có một source thì gọi thẳng, không qua `choose`.
7. **Tài liệu** `docs/routing.md`, `docs/model-source-websocket.md`.
8. Chạy test khoanh vùng, `ruff`, `ty`, validate OpenSpec, `detect_changes`.
### Acceptance criteria
- [x] AC-1: Request Responses mới gặp source trả 503, 429, 401, `model_not_found` hoặc không gửi header trong hạn thì được source kia trả 200, cả stream lẫn không stream (timeout: chỉ stream) — chứng minh bằng `test_model_source_failover.py` qua `/v1/responses` và `/backend-api/codex/responses`
- [x] AC-2: Pool: model X lỗi trên source A không làm model Y của A bị tránh; hai timeout đơn lẻ trên hai source không làm request kế tiếp bị 503; cả pool bị 429 thì vẫn 503 kèm `Retry-After` và không gọi upstream thêm; thử thành công thì hết bị tránh; đổi credential xóa trạng thái cũ; model chỉ có một source không bao giờ nhận `model_source_busy` do nghỉ, kể cả qua WebSocket — nhóm lệnh Pool và Chuyển source
- [x] AC-3: Hội thoại HTTP có reasoning mã hóa của A: A lỗi thì B trả 200 ngay trong request đó; body gửi B không có `encrypted_content` hay ID item của A; `call_id` và nội dung còn đủ — test tích hợp
- [x] AC-4: Sau khi chuyển, A sống lại: lượt kế tiếp ở lại B, không 409, không gửi trạng thái của A cho B hay của B cho A; B hỏng tiếp thì chuyển về A được; HTTP với `previous_response_id` của B và reasoning cũ của A vẫn tới B — test A→B→B, A→B→A và ca anchor
- [x] AC-5: Không vượt ranh giới: source ngoài phạm vi API key không nhận request khi mọi source được phép đều lỗi; gỡ B khỏi key hoặc tắt B trong lúc A đang xử lý thì B không nhận gì; `previous_response_id`, compaction và container thuộc A không được gửi sang B; client nhận lỗi của A — test ca từ chối, đếm số lần B được gọi bằng 0
- [x] AC-6: Phiên WebSocket đang gắn với A: A lỗi lúc mở hoặc đang cooldown thì cùng socket đó nhận `response.completed` từ B; lượt sau (kể cả khi B chỉ trả lời gọi hàm và A đã sống lại) vẫn ở B — test qua `websocket_client`
- [x] AC-7: Lỗi trước nội dung trên WebSocket (EOF, `server_is_overloaded`, trả lời rỗng) với lịch sử mã hóa của A được phát lại ở source khác nếu có, nếu không thì cùng source như cũ; đã có nội dung thì không phát lại; chuỗi A lỗi mở → B mở rồi EOF không quay lại A dù A hết nghỉ; sáu source không vượt 5 source mỗi lượt; override đổi thao tác ở source rời đi hoặc source đến đều chặn việc đổi, kể cả khi source đang gắn đã nghỉ sẵn trước lượt; override không đổi thao tác thì không chặn — test mới cộng nhóm `test_bridge_*` hiện có
- [x] AC-8: Chat (stream, không stream), Embeddings và Audio luân phiên giữa hai source, tự chuyển khi 503 hoặc mất kết nối; Chat có trạng thái riêng của provider, kể cả hai lượt sinh rồi tham chiếu audio, chỉ tới source đầu; lỗi sau redirect không gửi lại; một source thì hành vi như cũ — test tích hợp
- [x] AC-9: Mỗi lượt quyết toán đúng một lần: lượt lỗi `released`, lượt thành công `finalized`, mỗi lượt một dòng log đúng source; trả reservation lỗi thì không chuyển, vẫn có dòng log và client nhận lỗi của source thay vì 500; client ngắt thì không gọi source tiếp theo — test tích hợp
- [x] AC-10: Hội thoại đã ghi nhận thuộc A và khai `code_interpreter`: A nhận request, hết hạn đúng pha `header` hoặc `first_frame`, B không nhận gì; cùng ca với body portable thì B trả 200; chuỗi A timeout → B 503 → C không portable vẫn bị chặn. Ngân sách 115 giây: body lớn timeout ở giây 80 vẫn chuyển được; lượt thay thế bị cắt đúng hạn và trả reservation — test với đồng hồ ảo
- [x] AC-11: Bộ test source và WebSocket liên quan không có lỗi mới so với nền; `ruff`, `ty` và `openspec validate --strict` cho change mới đạt — chạy lệnh, so với danh sách lỗi nền
### Review
Checkpoint: `/ponytail-review` → `/review-impl`
### Commit
`feat(model-sources): move requests and conversations to another source when one fails`
## Progress Log
- 2026-12-30: AgentLegion: 948c9078-252d-4cbd-9d9a-e245d412e968
- 2026-12-30: Decision: user, 2026-12-30 — lỗi xảy ra khi Codex đang chạy; chọn phương án tự chuyển source (kể cả khi treo, hội thoại đang dở) và chia tải Chat/Embeddings/Audio, trên nhánh production.
- 2026-12-30: `/review-think` đồng thuận sau 2 vòng (review-think-20261229-001).
- 2026-12-30: Decision: auto — Cổng A tự chốt: hướng đúng phương án người dùng đã chọn, reviewer đồng thuận, không migration, không đổi API công khai.
- 2026-12-30: Worker implement: tự implement (mặc định auto).
- 2026-12-30: Nền test tại 66e9789c5: 556 pass, 1 fail có sẵn (`tests/unit/test_source_websocket_bridge.py::test_interrupt_acknowledgement_write_failure_ends_the_reader`).
- 2026-12-30: Tài nguyên đã tạo: worktree `<worktrees>/source-tu-chuyen-khi-su-co`, nhánh `claude/source-tu-chuyen-khi-su-co`.
- 2026-12-30: `/review-plan` vòng 1 (review-plan-20261229-001): REVISE, 12 góp ý. Nhận 1–11 và phần lớn 12; bác việc tách hai checkpoint review.
- 2026-12-30: Tài nguyên đã tạo: chỉ mục GitNexus của worktree (thư mục `.gitnexus/` trong worktree và mục đăng ký theo đường dẫn worktree). Impact HIGH cho `_resolve_source_response_candidates`, `_balanced_source_responses_response`, `retryable_source_error`: 5–10 symbol, đều thuộc các route trong plan.
- 2026-12-30: `/review-plan` vòng 2: REVISE, 3 góp ý (D7 giữ tập source hỏng cả lượt; D9 xét cả hai source và cả lúc đổi do nghỉ sẵn). Nhận cả 3.
- 2026-12-30: `/review-plan` vòng 3: APPROVE.
- 2026-12-30: Decision: auto — Cổng B tự chốt: reviewer APPROVE, không migration, không ghi production, phạm vi đúng lựa chọn của người dùng. Impact HIGH nằm trong phạm vi plan.
- 2026-12-30: Tự đọc diff bắt một lỗi: nhánh phát lại cùng source có thể chọn source khác cho yêu cầu không an toàn để lặp; đã sửa, có test đỏ–xanh. `/ponytail-review`: Ship, một góp ý câu chữ đã sửa.
- 2026-12-30: Lệch so với plan: ngân sách 115 giây được kiểm bằng ngân sách rút ngắn trên đồng hồ thật (0,5 và 1,6 giây) thay vì đồng hồ ảo. Ca `foreign-owner` bị bỏ, lý do ở tasks.md của change.
- 2026-12-30: `/review-impl` vòng 1 (review-impl-20261229-001): REVISE, 13 góp ý, nhận cả 13. Mỗi chỗ chặn được gỡ thử: 11/11 làm test đỏ.
- 2026-12-30: Decision: auto — D4 và AC-10 mâu thuẫn khi source thay thế tự bỏ công cụ: theo AC-10 (source đã nhận công cụ thì không chuyển sau timeout). D10 làm rõ: chính sách key đổi giữa chừng thì ngừng chuyển, trả lỗi của source.
- 2026-12-30: Ngân sách 115 giây nay đã kiểm bằng đồng hồ ảo (80, 114, 115, 116 giây) cho Responses, compact, Chat, Embeddings, Audio; bỏ ghi chú lệch trước đó.
- 2026-12-30: Test đổi kỳ vọng ngoài danh sách plan: `test_replayed_output_item_resolves_owner_and_rejects_mixed_history[message]` (neo của A, tin nhắn thường của B: nay 200 ở A).
- 2026-12-30: `/review-impl` vòng 2: REVISE; 8 góp ý cũ đã xong, 5 góp ý cũ còn phần dư, 5 góp ý mới. Nhận hết, trừ phần dư "kiểm hạn ở tận lúc gửi" của ISSUE-6: soạn body 41 MB mất 0,08 giây, hạn 115 giây còn cách mức cắt ít nhất 5 giây. 12/12 chỗ chặn mới gỡ thử đều làm test đỏ.
- 2026-12-30: `/review-impl` vòng 3: REVISE, chỉ còn ISSUE-5 (ID của lệnh gọi công cụ đã xong, khi hội thoại HTTP luân phiên). Đã sửa hai vòng nên dừng hỏi người dùng.
- 2026-12-30: Decision: user — bỏ ID do source khác tạo ở mọi lượt khi model có nhiều source; chấp nhận thêm một truy vấn DB mỗi request Responses có lịch sử. Đổi câu "without changing the forwarded body" của spec.
- 2026-12-30: `/review-impl` vòng 4: APPROVE (review-impl-20261229-001). Sau đó chỉ thêm test cho ý còn thiếu của AC-5, 6, 8, 10; `app/` không đổi (checksum bfb583d6).
- 2026-12-30: Bằng chứng cuối: 239 ca (test_model_source_failover.py và test_source_pool.py) đạt; hồi quy rộng 2488 đạt, 18 đỏ đều có sẵn trên 66e9789c5. Chờ người dùng nghiệm thu.
- 2026-12-30: Accepted (user, 2026-12-30). Người dùng yêu cầu commit rồi merge vào nhánh production; chưa yêu cầu push hay deploy.
