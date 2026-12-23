# Tab Install của key-dashboard: thân thiện hơn và tự nhận diện hệ điều hành

## Plan schema
loop-plan/v1

## Target
Người giữ API key mở `/key-dashboard` → Install thấy sẵn đúng hệ điều hành của máy mình, và được dẫn từng bước đến khi Codex chạy được (sao chép lệnh, mở terminal ở đâu, dán thế nào, dấu hiệu thành công, khởi động lại), không phải tự đoán. Yêu cầu gốc: "Design lại key-dashboard => tab install cho thân thiện với người dùng hơn. Tự động nhận diện hệ điều hành của người dùng".

Phản hồi của người dùng 23/12/2026 sau bản đầu: "t kêu design lại nhưng sao vẫn y như cũ v. nhất là màu sắc darkmode". Vậy mục tiêu gồm cả **đổi hẳn phần nhìn** (bố cục, màu, phân cấp), ưu tiên dark mode; thêm chữ và nhận diện OS là chưa đủ.

## Hướng làm đã duyệt
**Phần nhìn — bản C, người dùng chốt 23/12/2026** (bố cục A + màu B; nháp: `.cross-review/spikes/tab-install/`):
- Nguyên nhân dark mode xỉn: nền đen tuyền, thẻ xám gần đen, chữ phụ xám mờ, khối cảnh báo đỏ nổi hơn nút chính, nút Copy ở y≈940px.
- Một mặt bằng `.install-surface`. Từ `lg` (1024px): cột trái bước 1–2, cột phải bước 3 rồi bước 4–5 cạnh nhau; hàng dưới "cách khác" | "cần biết". Dưới `lg`: xếp dọc 1→5, bước 4–5 cũng xếp dọc (quy tắc này thắng mọi chỗ khác trong plan).
- Cửa sổ lệnh có thanh tiêu đề giống terminal của OS đang chọn. Chỉ các nút trang trí có `aria-hidden`; tên shell vẫn đọc được.
- Màu: token ghi đè trong `.install-surface` ở `index.css`, không đổi token toàn cục. Dark: than `oklch(0.225 0.012 185)`, nhấn xanh ngọc `oklch(0.83 0.12 172)`. Light: nhấn `oklch(0.46 0.09 172)`. Chỉ ô OS đang chọn, ô tick và nút Copy được tô đặc; ô OS đang chọn có viền và nền `primary`, tách khỏi viền trung tính. `--destructive` cũng ghi đè trong phạm vi này để thông báo lỗi đủ tương phản.
- `KeepLoginWarning` tự mang class màu cam đất (không dùng token của `.install-surface`), vì bản trong hộp xác nhận nằm ở portal ngoài phạm vi đó.
- Header, Overview, Group giữ màu cũ.

**Ngôn ngữ và sáng/tối — người dùng yêu cầu 23/12/2026** ("Thêm hỗ trợ 2 ngôn ngữ Tiếng Việt và English. Không để 1 giao diện 2 ngôn ngữ. Thêm nút chuyển chế độ sáng tối"):
- `/key-dashboard` (nhập key + 3 tab) có đúng hai ngôn ngữ `vi` và `en`. Mặc định theo trình duyệt: subtag chính đúng bằng `vi` (`vi`, `VI-vn`) → vi; còn lại (kể cả `vic`, `viv`, trống) → en. Lưu ở khóa riêng `codex-lb-key-dashboard-language`. Trang này không nhận diện ngôn ngữ từ URL (`order: ["localStorage", "navigator"]`): `?lang=` chưa từng được ghi trong tài liệu cho trang này, và bỏ nó thì lựa chọn của người dùng không bao giờ bị URL ghi đè. Trang quản trị vẫn giữ `?lang=`.
- Dùng chung instance i18next toàn cục, vì `formatters.ts`, `dashboard/utils.ts`, `confirm-dialog.tsx` gọi thẳng instance đó; tách instance riêng sẽ gây lẫn tiếng. `i18n/index.ts` có một quyết định duy nhất `matchRoutes([{ path: "/key-dashboard" }], window.location)` (cùng luật khớp với `App.tsx`: dấu `/` cuối, hoa thường, mã hóa), dùng cho cả bốn thứ: `supportedLngs` (`[en, vi]` hoặc danh sách quản trị), hàm chuẩn hóa, khóa lưu, `<html lang>`. App không có liên kết nội bộ giữa trang quản trị và `/key-dashboard`, nên luôn là tải trang mới.
- Trang quản trị giữ en/zh-CN/ko: `SUPPORTED_LANGUAGES` và `normalizeSupportedLanguage` không đổi.
- `vi.json` chỉ chứa khóa mà `/key-dashboard` hiển thị (đã dò phụ thuộc: khoảng 200 trong 1967 khóa). Test bảo đảm vi có đủ mọi khóa en thuộc các nhóm: `keyDashboard.`, `dashboard.requests.`, `dashboard.requestDetails.`, `dashboard.requestStatus.`, `dashboard.requestKind.`, `dashboard.pagination.`, `components.copyButton.`, `formatters.` và các khóa `common.*` được dùng (gồm cả các họ khóa ghép động).
- Nhãn tiếng Anh viết cứng được đưa vào bản dịch: loại/chu kỳ giới hạn (`formatSlug` ở `key-profile-card.tsx`) và loại yêu cầu (`REQUEST_KIND_LABELS`), cùng tooltip `persistent (sent as disabled)` ở cột mức suy luận (giữ nguyên hai mã kỹ thuật). Dùng `defaultValue` là chữ cũ cho giá trị lạ. Dịch đủ en/ko/zh-CN nên trang quản trị tiếng Anh không đổi chữ.
- Cảnh báo và hộp xác nhận giữ đăng nhập hiện theo ngôn ngữ đang chọn (thay quyết định cũ "luôn tiếng Việt"); dịch cả bản en/ko/zh-CN. Nội dung, mặc định bật, và việc phải xác nhận không đổi.
- `caught.message` (tiếng Anh từ server/trình duyệt) ở trang và Group được thay bằng `keyDashboard.errors.loadFailed`. State lỗi lưu **khóa dịch**, dịch lúc render, nên lỗi đang hiện đổi theo ngôn ngữ. Đổi ngôn ngữ thì gọi `toast.dismiss()`. `CopyButton` lấy chữ toast bằng `i18n.t` lúc thao tác xong (không dùng `t` bắt từ trước khi chờ clipboard), nên sao chép xong sau khi đổi ngôn ngữ vẫn hiện đúng tiếng.
- Nhờ vậy `load`, `handleInstallUnauthorized` và effect của Group không còn phụ thuộc `t`: đổi ngôn ngữ không gửi thêm, không hủy request nào.
- Header có nhóm hai nút `VI`/`EN` (`aria-pressed`) và nút sáng/tối dùng `useThemeStore.setTheme` sẵn có; hiện cả ở màn nhập key. Dưới `sm`, Refresh và Disconnect chỉ còn icon (tên truy cập giữ nguyên) để header không tràn ở 320px.

**Luồng và nhận diện:**
`/review-think` đồng thuận sau 2 vòng (`.cross-review/sessions/review-think-20261222-001/summary.md`); Cổng A tự chốt (auto).
- Một trang, 5 bước đánh số; không wizard; không nhận diện phía server.
- Nhận diện đồng bộ trong initializer của `useState`, chỉ dùng `navigator.userAgent`, cộng `maxTouchPoints` (iPadOS) và `platform` (Android ở chế độ desktop). Chỉ là gợi ý, radio luôn đổi được, không lưu.
- Một câu dưới nhóm radio thay cho badge (badge làm cụt chữ "Windows" ở 390px).

Thang thay đổi nhỏ nhất: (1) cần tồn tại vì người dùng yêu cầu; (2) codebase chưa có hàm nhận diện OS, tái dùng `StepNumber`, `CopyButton`, `<details>` sẵn có; (3) API trình duyệt đủ dùng; (4) không thêm dependency; (5)–(6) một hàm khoảng 8 dòng và sắp xếp lại JSX.

## Phạm vi
- `frontend/`: panel Install, token phạm vi hẹp trong `src/index.css`, `install.ts`, locale en/ko/zh-CN, test, spec chụp ảnh.
- OpenSpec change `friendlier-key-dashboard-install` + sync spec/context; một câu trong `docs/client-setup.md`.
- Nền: nhánh fork `feature/multi-file-account-import` (9baefd292); `main` không có key-dashboard.

## Ngoài phạm vi
- Đổi bảng màu dark mode toàn dashboard hay tab Overview/Group.
- Tiếng Việt cho trang quản trị (thiếu hơn 1.700 chuỗi, sẽ lẫn tiếng); chữ do script in ra trong terminal; dữ liệu do client gửi (tên model, app, mã lỗi).
- ko/zh-CN trên `/key-dashboard`: khách dùng các ngôn ngữ này sẽ thấy English.
- Backend, API, nội dung script cài; mặc định bật và bước xác nhận giữ phiên đăng nhập (người dùng đã chốt); deploy.

## Cố ý không làm
- Không dùng `userAgentData`: thiếu trên HTTP, Firefox, Safari; UA vẫn giữ tên OS.
- Máy tính bảng Android ở chế độ desktop báo `X11; Linux x86_64` kèm platform `Linux x86_64` thì không phân biệt được với máy Linux thật, sẽ ra Linux; UA bị người dùng đổi cũng vậy. Có câu hướng dẫn và radio để đổi.
- Không ghi nhớ lựa chọn OS: máy nào mở thì nhận diện máy đó.
- Không gộp hai `<details>` thành component dùng chung: chỉ hai chỗ.

## Tệp và symbol
| Tệp | Symbol | Thay đổi |
|---|---|---|
| `frontend/src/features/key-dashboard/install.ts` | `detectInstallPlatform` (mới) | nhận `Pick<Navigator, "userAgent" \| "platform" \| "maxTouchPoints">`, trả `InstallPlatform \| null` |
| `.../components/key-install-panel.tsx` | `KeyInstallPanel`, `RestoreSetup`, `InstallerActions`, `GUIDANCE` | xem Các bước |
| `frontend/src/index.css` | `.install-surface` (mới) | ghi đè token sáng/tối trong phạm vi tab |
| `frontend/src/i18n/index.ts` | `normalizeKeyDashboardLanguage`, `KEY_DASHBOARD_LANGUAGE_STORAGE_KEY` (mới), init, `applyHtmlLang` | thêm `vi`; chọn detector theo đường dẫn; `<html lang>` theo ngôn ngữ thật |
| `frontend/src/i18n/locales/vi.json` | mới | bản dịch cho `/key-dashboard` |
| `.../components/key-dashboard-page.tsx`, `key-group-panel.tsx` | header, thông báo lỗi | nút ngôn ngữ, sáng/tối; lỗi đã dịch |
| `frontend/src/i18n/locales/{en,ko,zh-CN}.json` | `keyDashboard.install.*` | chuỗi mới/sửa, đủ 3 locale |
| `frontend/src/features/key-dashboard/install.test.ts` | | bảng UA |
| `frontend/src/__integration__/key-dashboard-flow.test.tsx` | | ca nhận diện; mở `<details>` trước khi kiểm hiển thị |
| `frontend/screenshots/key-install-keep-login.spec.ts` | | mở `<details>`; kiểm chữ radio không cụt; thêm khổ tablet 768 |

Nơi gọi `KeyInstallPanel`: chỉ `key-dashboard-page.tsx:356` (grep; index GitNexus là của `main`, không có symbol này).

## Thay đổi dữ liệu
N/A

## Phân công song song
Làm tuần tự trong phiên này (mọi thay đổi xoay quanh một component).

## Kiểm thử và kiểm chứng
Chạy trong `frontend/` của worktree, `S` là thư mục scratchpad của phiên:
- Test: `~/.agents/bin/test-slot env TZ=UTC npx vitest run src/features/key-dashboard src/__integration__/key-dashboard-flow.test.tsx src/i18n`. `TZ=UTC` như CI; thiếu nó ca `bypasses administrator auth…` đỏ sẵn do múi giờ (nền: 41/42).
- Lint: `npx eslint src/features/key-dashboard src/__integration__/key-dashboard-flow.test.tsx screenshots/key-install-keep-login.spec.ts`; kiểu: `~/.agents/bin/test-slot bun run typecheck`.
- Build: `~/.agents/bin/test-slot npx vite build --outDir "$S/dist" --emptyOutDir` (không đụng `app/static`).
- Trình duyệt thật: Chromium của Playwright chưa cài, nên tạo tạm `screenshots/tmp-chrome.config.ts` (`export default { ...base, use: { ...base.use, channel: "chrome" } }` từ `./key-install-keep-login.config`), chạy `~/.agents/bin/test-slot env SCREENSHOT_PHASE=after SCREENSHOT_DIR="$S/after" npx playwright test --config screenshots/tmp-chrome.config.ts`, xóa khi xong. Ma trận: 320/390/768/1024/1440 × sáng/tối × vi/en; Windows mở preview ở 390. Mỗi ca kiểm: trang không tràn ngang; khung chữ của từng nhãn OS nằm trong ô của nó (chứng minh phép kiểm đỏ khi ép ô hẹp); không có chữ của ngôn ngữ kia ngoài tên riêng, lệnh và chuỗi `Codex configured.`.
- Kịch bản lưu lựa chọn chạy riêng, không gài sẵn preference: trình duyệt `vi-VN` → tiếng Việt; trên chính trình duyệt đó bấm EN → tải lại vẫn English, và khóa lưu riêng có giá trị `en` (khác mặc định của trình duyệt nên chứng minh được có lưu); URL có `?lang=vi` không đổi được lựa chọn đã lưu; bật tối → tải lại vẫn tối; vào trang quản trị (giữ `ko` lưu sẵn) vẫn `ko`.
- Tương phản: script tạm đọc màu Chrome render (đã trộn alpha), sáng/tối, gồm trạng thái lỗi 500 và cảnh báo trong hộp xác nhận.
- Ảnh trước: layout cũ đã lưu; layout 5 bước đầu tiên ở `$S/after`. Nút Copy ở layout cũ có đáy y=957 nên phép kiểm vị trí đỏ trên bản cũ.
- OpenSpec (ở gốc worktree): `npx --yes @fission-ai/openspec@1.11.0 validate friendlier-key-dashboard-install --strict` trước khi code; sau khi hành vi đã kiểm chứng thì `archive friendlier-key-dashboard-install --yes` (tự áp delta một lần vào spec chính), rồi `validate --specs`.

## Bất biến
- Chỉ tải script của OS đang chọn; giữ nguyên huỷ request khi đổi OS/rời tab.
- Key luôn bị che ở mọi preview; export khi giữ đăng nhập luôn qua hộp xác nhận, bằng ngôn ngữ đang chọn.
- Lựa chọn tay không bị nhận diện ghi đè.
- Khôi phục cấu hình cũ dùng được cả khi tải script lỗi.
- Đổi ngôn ngữ hay sáng/tối không gửi hay hủy request, không đổi OS đã chọn, không làm mất key đang kết nối.
- Không đổi API, nội dung script, mặc định giữ đăng nhập.

## Tính khả thi
Bằng chứng nhận diện (Chrome/Edge thật trên HTTP và HTTPS, 207 profile Playwright, mã nguồn Chromium/Gecko/WebKit): `.cross-review/sessions/review-think-20261222-001`. Tải và dung lượng: N/A, chỉ đổi phía client, không thêm request.

## Rollback
Revert commit. Khóa localStorage `codex-lb-key-dashboard-language` còn lại thì không ai đọc, vô hại.

## Tài liệu chức năng
`openspec/specs/api-key-dashboard/{spec,context}.md` (SSOT của repo) và `docs/client-setup.md`.

## Review checkpoint
`/ponytail-review` (tới khi đạt) → `/review-impl`. Trọng tâm: thứ tự luật nhận diện; chỉ tải script của OS nhận ra; không đổi luồng xác nhận/che key; chữ hướng dẫn khớp script thật.

## Plan Review
APPROVE (review-plan review-plan-20261222-002, 2026-12-23)

## Phase 1: Nhận diện OS và luồng 5 bước

### Goal
Tab Install chọn sẵn OS đúng và dẫn người dùng tới khi chạy xong.

### Các bước
1. OpenSpec change: `proposal.md`, `tasks.md`, delta MODIFIED "Clear and responsive installer presentation" (bước, hint, disclosure) và ADDED "Install preselects the visitor's operating system" (scenario: nhận ra, không nhận ra, đổi tay).
2. Test đỏ trước: bảng UA cho `detectInstallPlatform`; test integration với UA Windows: radio Windows được chọn, request đầu tiên là `platform=windows` và không có request `macos`, câu gợi ý nêu Windows, đổi sang Linux vẫn giữ sau khi bật/tắt giữ đăng nhập; UA lạ → macOS + câu "không nhận ra".
3. `detectInstallPlatform`, theo thứ tự: `/Android|iPhone|iPad|iPod|CrOS/` → null; `/Windows NT/` → windows; `/Macintosh/` → `maxTouchPoints > 1 ? null : macos`; `/X11.*Linux/` và `platform !== "Linux armv81"` → linux; còn lại null.
4. `KeyInstallPanel`: `const [detected] = useState(() => detectInstallPlatform(navigator))`; `platform` khởi tạo `detected ?? "macos"`; câu gợi ý dưới radio, nối `aria-describedby` của fieldset.
5. Bước 1 OS, 2 tùy chọn (giữ nguyên), 3 "Copy the setup command" (nút chính + lệnh đã che), 4 "Paste it in your terminal" (chữ theo OS: cách mở, phím dán, Enter), 5 "Restart Codex" (khi thấy `Codex configured.`; chuỗi này có ở `install.py:138,217`). Bước 4–5 cạnh nhau từ `lg`. Bước 4–5 hiện cả khi tải script lỗi.
6. "Other ways to set up": hai `<details>` đóng sẵn — tệp script (tên tệp nằm ở `summary`, giữ preview lồng bên trong) và khôi phục cấu hình cũ (vẫn dùng được khi tải script lỗi).
7. Cột "Good to know": bỏ mục restart (đã thành bước 5); sửa chữ sao lưu (auth.json chỉ bị thay khi tắt giữ đăng nhập) và bỏ câu restart lặp ở mục WSL. Khối giữ kín key vẫn hiện.
8. Mở rộng test lỗi 500 (bước 4–5, khôi phục, thử lại); cập nhật test cũ và spec chụp ảnh; chạy kiểm chứng hành vi.
9. Phần nhìn: thêm `.install-surface`; dựng lại JSX của `KeyInstallPanel`, `InstallerActions`, `RestoreSetup`, `KeepLoginWarning` theo bố cục trên; giữ thứ tự DOM 1→5, thứ tự Tab, vai trò và tên truy cập. Playwright thêm kiểm vị trí nút ở 1440×900 (đỏ trên layout cũ trước). Đo tương phản bằng script tạm.
10. Ngôn ngữ: test đỏ trước (đủ khóa vi; chọn detector theo đường dẫn; đổi VI/EN ở UI; cảnh báo English khi EN; lỗi đã dịch; đổi ngôn ngữ khi đang có lỗi, có toast, đang tải và tải lỗi mà không sinh request), sửa các test cũ còn chờ chữ tiếng Việt trên trang English và các assert `Group unavailable`/`Usage unavailable` (đổi thành: **hiện** thông báo chung đã dịch, **và** không lộ chữ của server; giữ nguyên các kiểm thông báo biến mất sau khi tải lại được hoặc ngắt kết nối), thêm ca sao chép hoàn tất/thất bại sau khi đổi ngôn ngữ, rồi `vi.json`, `i18n/index.ts`, header.
11. Sáng/tối: test đỏ trước, rồi nút dùng `useThemeStore`.
12. Cập nhật `context.md` (gồm đoạn cũ nói cảnh báo chỉ có tiếng Việt), `docs/client-setup.md`; sau review thì archive change (áp delta) và chạy `validate --specs`.

### Acceptance criteria
- [x] AC-1: Với tín hiệu trình duyệt nhận biết được: Windows/macOS/Linux desktop (gồm Linux ARM, Mac có 0–1 điểm chạm) ra đúng OS; iPhone, iPad (cả dạng Macintosh nhiều điểm chạm), Android có token, Android báo `Linux armv81`, Kindle, ChromeOS và UA lạ ra null — chứng minh bằng bảng UA trong `install.test.ts`. — đạt: 14 dòng UA trong install.test.ts xanh, 23/12
- [x] AC-2: Ở UI, UA Windows làm request script đầu tiên là `platform=windows`, không có request `macos`; đổi tay không bị ghi đè — chứng minh bằng `key-dashboard-flow.test.tsx`. — đạt: key-dashboard-flow xanh, 23/12
- [x] AC-3: Có 5 bước theo thứ tự, chữ bước 4 đổi theo OS, bước 5 nêu `Codex configured.`; khi tải script lỗi 500 thì bước 4–5 vẫn hiện, mở được phần khôi phục và copy được lệnh gỡ không chứa key, thử lại thì export trở lại — chứng minh bằng `key-dashboard-flow.test.tsx`. — đạt: key-dashboard-flow xanh, 23/12
- [x] AC-4: Cảnh báo (theo ngôn ngữ đang chọn), hộp xác nhận, che key, copy/tải script, 401 không đổi — chứng minh bằng các test Install có sẵn trong `key-dashboard-flow.test.tsx`. — đạt: key-dashboard-flow xanh, 23/12
- [x] AC-5: Không tràn ngang, chữ radio không cụt ở 320/390/768/1024/1440, sáng và tối, vi và en — chứng minh bằng Playwright `key-install-keep-login` và ảnh đã xem. — đạt: Playwright 20/20 tổ hợp vi/en × sáng/tối × 5 bề rộng; có ca âm cho chữ cụt, 23/12
- [x] AC-7: Phần nhìn khác hẳn bản cũ ở cả sáng và tối: bố cục hai cột trên desktop, một mặt bằng, bảng màu mới; nút Copy command nằm trọn trong khung 1440×900 khi chưa cuộn — chứng minh bằng ảnh trước/sau đã xem và kiểm vị trí nút trong Playwright. — đạt: ảnh đã xem; nút Copy trong 900px ở cả vi/en, sáng/tối, 23/12
- [x] AC-8: Độ tương phản WCAG ở sáng và tối: chữ thường, chữ phụ, chữ nút, chữ cảnh báo ≥ 4.5:1; viền ô OS đang chọn ≥ 3:1 với nền — chứng minh bằng phép tính trên màu trình duyệt render thật. — đạt: thấp nhất 5.18:1 (sáng), 5.92:1 (tối); viền 6.77:1 và 10.6:1; test hover, 23/12
- [x] AC-9: Chọn VI thì cả trang (nhập key, 3 tab có dữ liệu, chi tiết yêu cầu, biểu đồ nhóm, cảnh báo, hộp xác nhận, toast, lỗi đang hiện, `<html lang>`) là tiếng Việt, chọn EN thì là English; giữ sau khi tải lại; ngôn ngữ trang quản trị không bị ảnh hưởng — chứng minh bằng test i18n, `key-dashboard-flow.test.tsx` và ảnh. — đạt: test i18n + key-dashboard-flow + ảnh; bỏ một chuỗi dịch thì test đỏ, 23/12
- [x] AC-10: Nút sáng/tối đổi giao diện ngay, giữ sau khi tải lại, có ở cả màn nhập key — chứng minh bằng `key-dashboard-flow.test.tsx`. — đạt: key-dashboard-flow + Playwright tải lại, 23/12
- [x] AC-6: lint, typecheck, build đạt; OpenSpec delta strict đạt và spec chính sau khi archive đạt `validate --specs` — chứng minh bằng các lệnh ở mục Kiểm thử. — đạt: lint, typecheck, build đạt; validate --specs 67/67, 23/12

### Điều kiện hoàn tất
Chạy thật bằng Chrome với UA Linux desktop (khác mặc định macOS, để chứng minh có nhận diện; cấp quyền clipboard) từ `/key-dashboard`: nhập key mẫu → Install → Linux được chọn sẵn và câu gợi ý nêu Linux → đổi tay sang Windows → Copy command → xác nhận (hộp English khi trang English) → clipboard là lệnh `platform=windows` → thấy chữ dán lệnh cho PowerShell và bước khởi động lại. Kịch bản nằm trong spec Playwright.

### Review
Checkpoint: `/ponytail-review` → `/review-impl`

### Commit
`feat(key-dashboard): detect the operating system and guide setup step by step`

## Progress Log
- 2026-12-23: Decision: auto — Cổng A: hướng một trang 5 bước, nhận diện bằng User-Agent; reviewer đồng thuận 2 vòng.
- 2026-12-23: Tài nguyên: worktree `~/Coding/worktrees/codex-lb/tab-install-than-thien`, nhánh `claude/tab-install-than-thien`; tệp tạm `frontend/screenshots/tmp-chrome.config.ts` (xóa trước khi bàn giao).
- 2026-12-23: Decision: auto — Cổng B: review-plan APPROVE sau 3 vòng, 7 finding đã sửa. Worker implement: tự implement (mặc định auto).
- 2026-12-23: Phase 1 — nhận diện OS + luồng 5 bước đã code, 58/58 test, 9/9 Playwright; ponytail-review Ship.
- 2026-12-23: Decision: user — bản đầu "vẫn y như cũ, nhất là màu sắc darkmode"; dừng review-impl, mở rộng plan sang đổi hẳn phần nhìn, chạy lại review-plan.
- 2026-12-23: review-plan-20261222-002 vòng 1: REVISE, 7 finding hợp lệ (config Chrome tạm, tương phản trạng thái lỗi, màu cảnh báo trong hộp thoại, aria-hidden tên shell, breakpoint tablet, kiểm chữ trong ô OS, header tràn sẵn ở 320px); sẽ sửa vào plan sau khi chọn bản.
- 2026-12-23: Decision: user — yêu cầu thêm bản mới để chọn. Đã dựng spike A (hai cột, xanh mực) và B (một cột, than + xanh ngọc) trong .cross-review/spikes/tab-install; chờ chọn. Tài nguyên tạm: /private/tmp/claude-501/s/830225636194/scratchpad/va, /private/tmp/claude-501/s/830225636194/scratchpad/vb, /private/tmp/claude-501/s/830225636194/scratchpad/chon.
- 2026-12-23: user nhận xét màu bản B dễ tập trung hơn; dựng thêm spike C (bố cục A + màu B) ở /private/tmp/claude-501/s/830225636194/scratchpad/vc, chờ chọn.
- 2026-12-23: Decision: user — chốt bản mới nhất (hiểu là bản C: bố cục A + màu B); thêm vi/en không lẫn tiếng cho /key-dashboard và nút sáng/tối. Cảnh báo giữ đăng nhập theo ngôn ngữ đang chọn thay vì luôn tiếng Việt.
- 2026-12-23: Decision: auto — phạm vi ngôn ngữ là cả trang /key-dashboard, lưu riêng, trang quản trị không đổi.
- 2026-12-23: review-plan-20261222-002 vòng 2: 7 finding mới (8–14) về ngôn ngữ, nhận cả 7, đã sửa plan.
- 2026-12-23: review-plan vòng 3: 5 finding (8, 9, 12, 15, 16), nhận cả 5; bỏ hẳn `?lang=` trên trang này thay vì xử lý ưu tiên URL.
- 2026-12-23: Decision: auto — Cổng B (bản mở rộng): review-plan APPROVE sau 4 vòng, 16 finding đã sửa. Worker: tự implement.
- 2026-12-23: Phase 1 — đã làm bản C, vi/en, sáng/tối. Vitest toàn bộ frontend 1642/1644; 2 test đỏ có sẵn trên commit gốc (dashboard-overview-error: 2/2 lần đỏ; use-accounts: đỏ 4/14 lần). Playwright key-install 24/24; tương phản thấp nhất 5.18:1; typecheck, eslint, build đạt.
- 2026-12-23: Decision: auto — `supportedLngs` dùng chung `[en, zh-CN, ko, vi]`; hàm chuẩn hóa theo route bảo đảm quản trị không nhận vi và key-dashboard chỉ nhận vi/en (có test).
- 2026-12-23: Decision: auto — số trên trang key-dashboard luôn viết kiểu en-US như formatter chung; nhãn vùng toast cũng được dịch.
- 2026-12-23: ponytail-review bản mới: Ship, 0 mục.
- 2026-12-23: Tài nguyên tạm: scratchpad `base`, `final`, `dist`, `res-*`, `va`, `vb`, `vc`.
- 2026-12-23: review-impl vòng 1: 5 finding, nhận cả 5, đã sửa (hover ô OS, hộp xác nhận màn thấp, nhãn loại yêu cầu/ứng dụng/transport, test đủ bản dịch, test chữ cụt). Test liên quan xanh, Playwright 30/30.
- 2026-12-23: Phase 1 — review-impl APPROVE sau 3 vòng, 6 finding đã sửa. OpenSpec đã archive, validate --specs 67/67. Chờ Cổng C.
- 2026-12-23: Accepted (user, 2026-12-23).
- 2026-12-23: Decision: user — commit, merge vào feature/multi-file-account-import, push, dọn worktree/nhánh và tệp tạm.
