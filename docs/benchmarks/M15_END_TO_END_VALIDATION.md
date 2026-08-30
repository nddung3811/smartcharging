# M15 — End-to-end validation và demo closeout

Ngày đo: 2026-08-30
Branch/base: `feature/m0-m3-foundations` / `35b6938f6c3896dac5a8761078f108549c2e1e7e`

## Kết luận

Trạng thái là `M15_PARTIAL — LIVE_OPERATOR_AND_REQUEST_FORM_EVIDENCE_PENDING — M13_PRODUCTION_PENDING`.

Backend AWS, regression, frontend production build, desktop/mobile fixture E2E và AWS live Driver smoke đều đạt. Không đánh dấu release candidate ready vì frontend hiện không có form tạo `ChargingRequest`, chưa có tài khoản Operator staging được phép dùng, và routing provider live không được phê duyệt. Không dùng fixture để thay thế các bằng chứng live còn thiếu.

## Runtime preflight

- AWS backend image index digest: `sha256:213a8c23a89da9a21665f32f814ed594cbc903dc68f1a8d7389cc6e1fb9672a9`.
- Database: `smartcharging-db`; Alembic: `f03600000011`.
- `/health`: đạt; `/readiness`: `ready`.
- Readiness: 19.206 operational station, 43.258 connector và 43.258 verified-engine-supported connector.
- LLM presence-only: provider `deepseek`, model `deepseek-v4-flash`, corresponding key present. Không đọc hoặc ghi giá trị key.
- Không đổi provider, không deploy frontend Amplify, không gọi routing/geocoding provider live.

Baseline trước import có 25 station/278 connector. Delta discovery demo là 19.181 station/42.980 connector, nên tổng readiness là 25 + 19.181 = 19.206 station và 278 + 42.980 = 43.258 connector. Dataset này vẫn là dữ liệu demo có provenance nội bộ; W-009 chưa cho phép gọi là dữ liệu production/chính thức.

## Regression và gate

| Gate | Kết quả |
|---|---:|
| Backend focused auth/conversation/discovery/verified/reservation/session/notification/optimization | 335 passed, 3 skipped, 1 warning |
| Backend full | 695 passed, 9 skipped, 1 warning |
| Ruff `src tests` | pass |
| Alembic heads/offline SQL | một head, `f03600000011`, pass |
| Frontend Vitest | 26 passed / 6 files |
| ESLint | pass |
| Next.js production build | pass, 18 pages |
| Playwright fixture desktop/mobile | 12 passed, 4 intentionally skipped |
| AWS live Driver desktop | 1 passed (15,8 giây) |
| `git diff --check` | pass |
| Secret scan ngoài `.env` | pass |

Bốn Playwright skip là hai screenshot-only scenario trên mobile và AWS-live spec bị opt-in trong default suite cho cả hai project. AWS-live desktop được chạy riêng với gate opt-in và exit code 0.

## E2E evidence

### AWS live Driver

- Đăng ký, đăng nhập, tạo xe qua UI; viewport discovery trả tối đa 250 projection nhẹ, không tải toàn bộ 19.181 record và không nested equipment.
- Hội thoại gửi câu an toàn `Xe VF 7 Plus pin 18%, trước 5 rưỡi chiều nay`. Assistant giữ deadline và hỏi field vị trí còn thiếu, không hỏi lại deadline.
- Đăng xuất, đăng nhập lại và reload giữ đúng auth/vehicle state.
- Không gửi `quanh Hoàng Mai` lên live backend để tránh kích hoạt geocoder/routing chưa được phê duyệt. Câu đầy đủ được kiểm tra bằng backend deterministic tests và provider-isolated browser fixture.
- Các tài khoản E2E resident tạo qua public registration được giữ lại trong staging; không dùng SQL để xóa hoặc sửa dữ liệu.

### Provider-isolated Driver/Operator/failure

- Recommendation chỉ cho chọn `VerifiedOffer`; detail lazy-load và map/card dùng cùng station.
- Reservation hiển thị hold/check-in semantics; no-show/session persistence được kiểm tra ở backend state-machine tests.
- Operator hiển thị network summary, verified schedule, OptimizationRun và KPI do backend cung cấp; primary copy đã chuyển sang tiếng Việt.
- Provider unavailable hiển thị lỗi có cấu trúc; fixture không tạo road distance/ETA giả.
- Fixture intercept Mapbox/API đúng contract; không chứa full registry và không gọi provider live.

## Screenshot

1. [Driver nhập nhu cầu](m15-screenshots/01-driver-request.png)
2. [Modal đề xuất trạm](m15-screenshots/02-recommendation-overlay.png)
3. [Station detail và map](m15-screenshots/03-station-detail-map.png)
4. [Giữ chỗ và phiên sạc](m15-screenshots/04-reservation-session.png)
5. [Operator thấy kết quả tối ưu](m15-screenshots/05-operator-optimization.png)
6. [Provider unavailable](m15-screenshots/06-provider-unavailable.png)

Các ảnh là deterministic browser fixtures phục vụ UI validation, không phải bằng chứng mutation live trên AWS.

## Benchmark staging được giữ nguyên

| Query | p95 gốc | Dạng dễ đọc |
|---|---:|---:|
| bbox | 19,971 ms | khoảng 20 ms |
| radius | 90,314 ms | khoảng 90 ms |
| connector filter | 108,193 ms | khoảng 108 ms |
| summary | 63,493 ms | khoảng 63 ms |
| detail | 3,568 ms | khoảng 3,6 ms |

Đây là evidence M13B trên AWS staging, provider-isolated; không phải SLA hoặc claim production.

## Lỗi sửa trong M15

- Next proxy từng forward Chromium `Accept-Encoding` gồm `zstd` nhưng bỏ `Content-Encoding` response, khiến body registration hợp lệ bị đọc như JSON nhị phân. Proxy nay để upstream trả identity encoding và lọc hop-by-hop/encoding headers; có unit regression và AWS live registration pass.
- Operator primary UI từng lộ raw English enum/technical labels. Backend-owned status/trigger/method nay được map sang copy tiếng Việt tại presentation boundary; không chuyển KPI computation sang frontend.

## Evidence còn thiếu và rủi ro

- W-045: không có form tạo charging request; không thể chứng minh form/chat cùng dùng một request source of truth mà không bổ sung interaction sản phẩm mới.
- W-049: chưa có staging Operator account được phép dùng; Driver → Operator live chưa được chứng minh.
- Không chạy full live recommendation/accept/hold/check-in/no-show vì routing provider live chưa được phê duyệt và staging là môi trường dùng chung.
- W-009 license chưa giải quyết; 19.181 record không được gọi là official/production data.
- W-044 rollback RDS/snapshot/image cũ tiếp tục phát sinh retention cost cho tới khi owner phê duyệt cleanup.
- W-047 abort viewport tạo `ResponseAborted` noise trong Next dev proxy dù stale response protection pass.

## Điều kiện để close M15

1. Bổ sung hoặc quyết định loại bỏ request form; nếu giữ yêu cầu, form và chat phải tạo cùng canonical `ChargingRequest`.
2. Cấp Operator staging credential chuyên E2E hoặc quy trình bootstrap role được phê duyệt, không dùng SQL bypass.
3. Phê duyệt routing provider live với cost/fan-out cap, hoặc chấp nhận rõ provider-isolated evidence cho demo.
4. Chạy lại live Driver → Operator → verified offer → reservation/check-in/no-show/fault và lưu evidence.
5. Sau khi M15 đạt mới xem xét merge/deploy frontend; M13 production và W-009 vẫn là gate riêng.
