# M15 — End-to-end validation và demo closeout

Ngày xác minh: 2026-08-30
Branch/base: `feature/m0-m3-foundations` / `229308e73cd3c4059e5097c98aeadcf5bd70708f`

## Kết luận

Trạng thái: `M15_COMPLETED — RELEASE_CANDIDATE_READY`.

W-045 và W-049 đã đóng. Frontend feature có form Driver dùng đúng canonical `ChargingRequest`/verified recommendation contract; tài khoản Operator demo được tạo qua public registration rồi nâng role bằng `UserService.admin_update`, không dùng SQL. Một recommendation flow duy nhất đã gọi routing provider live với candidate cap hiện hữu không vượt 24. Các lần chạy tiếp theo chỉ tiếp tục request/reservation đã có và không gọi lại provider.

Release candidate này chưa phải production release: frontend Amplify chưa deploy, M13 production chưa thực hiện, W-009 chưa giải quyết quyền sử dụng dataset và rollback assets AWS vẫn được giữ.

## Runtime AWS staging

- Backend image index digest: `sha256:213a8c23a89da9a21665f32f814ed594cbc903dc68f1a8d7389cc6e1fb9672a9`.
- Database: `smartcharging-db`; Alembic: `f03600000011`.
- `/health`: `ok`; `/readiness`: `ready`.
- Readiness: 19.206 operational station, 43.258 connector, 43.258 verified-engine-supported connector.
- LLM presence-only: provider `deepseek`, model `deepseek-v4-flash`, key tương ứng hiện diện.
- Routing key presence-only: hiện diện. Không đọc/in giá trị key và không đổi provider/model.

Baseline trước import có 25 station/278 connector. Delta demo discovery là 19.181 station/42.980 connector, nên tổng là 19.206 station/43.258 connector. Dataset có provenance nội bộ nhưng W-009 chưa cho phép gọi là dữ liệu production/chính thức.

## W-045 — canonical Driver form

- `ChargingRequestForm` gồm xe, pin hiện tại, pin mục tiêu, hạn hoàn tất và vị trí xuất phát.
- Vị trí hỗ trợ browser geolocation hoặc địa chỉ/khu vực. Kết quả geocoder chỉ là đề xuất và phải được người dùng xác nhận; khi provider lỗi không tạo tọa độ giả.
- Submit gọi `POST /charging-requests` với `source=form`, idempotency key và contract validation backend hiện hữu, sau đó gọi canonical `POST /verified-decisions/requests/{id}/recommend`.
- Không thêm model, endpoint, optimizer hay source of truth thứ hai.
- Request durable được tải lại trong form sau reload/re-login; recommendation mở trong overlay hiện hữu, không đặt cuối trang.
- Manual browser phát hiện raw status `charging`; presentation boundary đã đổi sang nhãn “Đang sạc”.

## W-049 — Operator staging account

- Harness đăng ký resident demo bằng API công khai và nâng role bằng `UserService.admin_update` trong one-off container.
- Transaction owner được mở rõ bằng `session.begin()`; role được đọc lại bằng session mới trước khi chạy E2E. Điều này đóng lỗi harness trước đó chỉ thấy role trong memory rồi rollback khi session đóng.
- Email/password chỉ tồn tại trong process, không hard-code, không ghi report/artifact và không xuất log. Các demo account tạo trong các lần rehearsal được giữ lại; không xóa bằng SQL.

## Live Driver → Operator evidence

Flow staging thực tế đã đạt:

1. Driver đăng ký/đăng nhập và tạo xe qua UI.
2. Driver tạo durable request bằng form với SoC 18% → 35%, deadline và browser location.
3. Một live recommendation trả 5 candidate/3 verified offer; fan-out cap giữ tối đa 24.
4. Driver chọn verified offer, fresh accept tạo schedule/hold và notification nhắc lịch.
5. Reload, logout/login lại vẫn thấy request/schedule.
6. Operator đăng nhập đúng role, thấy request `7dfa1adb…`, OptimizationRun, KPI backend và schedule đã xác minh.
7. Driver bấm “Cắm sạc”; session chuyển sang `charging`, Operator thấy cùng active session.
8. Mobile reload thấy session, connector/power/cost và trạng thái đạt target đồng bộ.

Notification hold-expiring hiển thị backend-owned facts. Deterministic fallback, dedupe, no-show và provider-unavailable/failure path được xác minh bằng focused backend + provider-isolated browser tests; không tạo mutation fault/no-show live trên staging dùng chung vì không có rollback nghiệp vụ an toàn. Không có distance/ETA giả.

## Manual browser walkthrough

Walkthrough tách biệt với Playwright đã thực hiện bằng thao tác open/click/type/inspect thật:

- login Driver staging;
- chọn xe, mở form, xác minh semantic labels và durable latest request;
- keyboard `Enter` đóng form;
- viewport desktop và mobile;
- reload trang sạc và quan sát live SoC/power/cost/session state.

Operator cross-role được kiểm tra trên live Playwright vì credential Operator là ephemeral process-only và không được đưa sang browser/log.

## Screenshot live

1. [Driver nhập nhu cầu](m15-live-screenshots/01-live-driver-form-desktop.png)
2. [Recommendation overlay và map](m15-live-screenshots/02-live-recommendation-desktop.png)
3. [Reservation/hold trước check-in](m15-live-screenshots/03-live-reservation-desktop.png)
4. [Operator thấy request, run và schedule](m15-live-screenshots/04-live-operator-desktop.png)
5. [Operator thấy active session sau check-in](m15-live-screenshots/05-live-check-in-operator.png)
6. [Driver mobile sau check-in](m15-live-screenshots/06-live-driver-mobile.png)

Fixture failure screenshot vẫn nằm tại [provider unavailable](m15-screenshots/06-provider-unavailable.png) và không được trình bày như mutation live.

## Gate thực tế

| Gate | Kết quả |
|---|---:|
| Backend focused auth/conversation/discovery/verified/reservation/session/notification/optimization | 254 passed, 1 skipped, 1 warning |
| Backend full | 695 passed, 9 skipped, 1 warning |
| Frontend focused form/geocoding | 4 passed / 2 files |
| Frontend Vitest full | 30 passed / 8 files |
| ESLint | pass |
| Next.js production build | pass, 18 routes |
| Ruff `src tests` | pass |
| PowerShell harness parser | pass |
| Alembic heads/offline SQL | một head `f03600000011`, pass |
| Playwright default desktop/mobile | 14 passed, 8 live-opt-in skipped |
| Focused form E2E desktop/mobile | 2 passed |
| Live cross-role initial + downstream continuation | request/recommend/reservation evidence đạt; continuation cuối 1 passed (46,6 giây) |
| Manual browser desktop/mobile | pass |
| AWS health/readiness/provider presence-only | pass |

Các live specs bị skip trong default suite theo chủ đích và chỉ chạy khi có explicit env gate. Noise `ECONNREFUSED` trong default E2E đến từ provider/error fixtures; exit code tổng là 0. `ResponseAborted` noise vẫn được theo dõi ở W-047.

## Benchmark staging giữ nguyên

| Query | p95 gốc | Dạng dễ đọc |
|---|---:|---:|
| bbox | 19,971 ms | khoảng 20 ms |
| radius | 90,314 ms | khoảng 90 ms |
| connector filter | 108,193 ms | khoảng 108 ms |
| summary | 63,493 ms | khoảng 63 ms |
| detail | 3,568 ms | khoảng 3,6 ms |

Đây là evidence M13B provider-isolated, không phải SLA hay claim production.

## Rủi ro còn lại trước merge/deploy

- W-009: chưa giải quyết license/provenance để publish 19.181 record như dữ liệu chính thức.
- W-042: historical migration chưa có hai pricing check constraint đang khai báo trong ORM.
- W-044: rollback RDS/snapshot/image cũ tiếp tục phát sinh retention cost cho tới khi owner duyệt cleanup.
- W-047: abort viewport đúng contract nhưng Next dev proxy còn ghi `ResponseAborted` noise.
- Frontend feature chưa deploy Amplify; public UI hiện chưa có W-045/M15 UX.
- Staging có test Driver/Operator accounts do rehearsal; cần supported admin cleanup riêng nếu owner muốn dọn, không dùng SQL tùy tiện.

## Bước tiếp theo được đề xuất

1. Review commit M15 và screenshot/evidence.
2. Merge theo flow `feature → final → main` sau review; không bỏ qua W-009 cho production publication.
3. Deploy frontend staging/Amplify bằng commit đã review, rồi smoke lại form và cross-role flow không gọi routing lặp nếu không cần.
4. Chỉ cleanup rollback RDS/snapshot/image cũ và demo accounts sau owner approval cùng retention decision.
