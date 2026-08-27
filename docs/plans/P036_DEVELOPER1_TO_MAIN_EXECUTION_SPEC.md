# P-036 — Đặc tả tích hợp chọn lọc từ `developer1` vào kiến trúc `main`

## 0. Cách sử dụng tài liệu này

Đây là tài liệu điều hành và lưu trạng thái cho toàn bộ quá trình tích hợp. Mọi AI hoặc kỹ sư thực hiện công việc liên quan phải đọc toàn bộ file này trước khi sửa code.

Tài liệu có bốn mục đích:

1. Giữ nguyên các điểm mạnh và source of truth của kiến trúc `main`.
2. Chỉ đưa sang những capability đã chứng minh giá trị ở `developer1`.
3. Ngăn việc merge/copy làm xuất hiện hai domain, hai API hoặc hai nguồn dữ liệu song song.
4. Cho phép phiên làm việc sau tiếp tục đúng chỗ khi mất context.

### Trạng thái tổng thể

`PLANNING_COMPLETE — IMPLEMENTATION_NOT_STARTED`

### Baseline khi lập tài liệu

- Kiến trúc đích: `main`.
- Nhánh lưu tài liệu và tích hợp trung gian: `final`.
- `origin/main`: `8c949de`.
- `origin/final`: `9112287`.
- Nguồn capability tham khảo: `developer1` tại `4490ae4`.

Commit chỉ là mốc đối chiếu ban đầu. Trước mỗi phase phải fetch và ghi lại commit base thực tế vào nhật ký thực hiện.

---

## 1. Mục tiêu sản phẩm sau tích hợp

Một tài xế có thể:

1. Đăng nhập và quản lý xe.
2. Nhập nhu cầu sạc bằng biểu mẫu hoặc hội thoại tiếng Việt nhiều lượt.
3. Dùng vị trí trình duyệt hoặc địa chỉ do người dùng xác nhận.
4. Xem nhiều trạm dạng candidate trên bản đồ.
5. Phân biệt candidate với verified offer.
6. Chỉ chọn phương án đã được backend kiểm tra tính khả thi.
7. Giữ chỗ có thời hạn, check-in và bị giải phóng chỗ nếu no-show.
8. Theo dõi phiên sạc sau khi tải lại trang hoặc đăng nhập lại.
9. Nhận thông báo có căn cứ khi lịch, ETA, công suất hoặc trạng thái thay đổi.

Đơn vị vận hành có thể:

1. Quan sát cùng một trạng thái với tài xế.
2. Theo dõi hàng chờ, tải trạm, phiên sạc và sự cố.
3. Xem lý do một lần tối ưu được kích hoạt, dữ liệu đầu vào, kết quả và KPI.
4. So sánh thời gian chờ, tải và chi phí trước–sau.
5. Phê duyệt các thao tác nhạy cảm và truy vết lịch sử thay đổi.

Giá trị cần chứng minh là tối ưu đồng thời:

- thời gian chờ;
- tải trạm;
- chi phí;
- khả năng hoàn thành trước thời hạn.

---

## 2. Kiến trúc và source of truth bắt buộc giữ

### 2.1. Kiến trúc đích

```text
Next.js / React
        ↓ REST + SSE
FastAPI async
        ↓
Service layer
        ↓
Async repository
        ↓
PostgreSQL + Alembic

LangGraph → hiểu hội thoại và gọi typed tools
Verified optimizer → quyết định tính khả thi/ranking
Domain services → transaction, state transition và mutation
```

### 2.2. Source of truth theo domain

| Domain | Source of truth phải dùng |
|---|---|
| Tài khoản và phân quyền | `User`, JWT, Argon2, RBAC của `main` |
| Xe và cấu hình xe | `Vehicle`, `VehicleModel` |
| Trạm và thiết bị | `ChargingStation → Charger → ChargerConnector` |
| Nhu cầu sạc | `ChargingRequest` |
| Lịch và giữ chỗ | `ChargingSchedule` + `ScheduleSlot` |
| Check-in và phiên sạc | `ChargingSession` |
| Dữ liệu đo | `ChargerTelemetry`, `GridTelemetry` |
| Phương án đã xác minh | `VerifiedOffer` |
| Phê duyệt | `ApprovalRequest` và `VerifiedActionProposal` |
| Hội thoại | `Conversation`, `Message`, LangGraph PostgreSQL checkpoint |
| Thông báo | `Notification` |
| Audit | `AuditLog` |

Không được tạo model thứ hai có cùng trách nhiệm với các model trên.

### 2.3. Ranh giới quyền quyết định

| Quyết định | Thành phần có quyền | Vai trò của LLM |
|---|---|---|
| Chuẩn hóa câu người dùng | Agent + deterministic normalizer | Trích xuất có cấu trúc |
| Chọn kết quả địa chỉ | Người dùng | Giải thích các lựa chọn |
| Candidate station | Discovery service | Tóm tắt điều kiện tìm kiếm |
| Feasibility và ranking | Solver + verifier | Không được tự quyết định |
| Tạo giữ chỗ | Domain service sau fresh verification | Xin xác nhận và giải thích |
| Hết hạn/no-show | Backend clock + state machine | Viết lại thông báo từ facts |
| Charging transition | Telemetry + charging service | Tóm tắt trạng thái |
| Chi phí và ETA | Canonical backend calculation | So sánh, diễn giải |
| Operator override | Authenticated command + audit | Nêu tác động trước xác nhận |

---

## 3. Dữ liệu đã đối chiếu

Các file dữ liệu nền của `main` và `developer1` giống nhau:

- 10 cấu hình xe;
- 3 hồ sơ biểu giá;
- phân bổ biểu giá theo trạm;
- 5.850 trạm trong `data/runtime/vgreen_station_registry.jsonl`;
- manifest về nguồn, độ tin cậy và sự cố.

Không copy lại các file này. Phần cần tích hợp là pipeline nhập, validation, provenance và cách khai thác dữ liệu.

`developer1` có thêm fixture ACN, OSRM và telemetry fault/recovery. Chỉ được đưa chúng vào test; không seed vào production.

Database SQLite local của `developer1` chứa dữ liệu demo/tài khoản thử nghiệm và không được migrate sang PostgreSQL của hệ thống đích.

---

## 4. Danh sách capability sẽ tích hợp

### 4.1. Nhập registry trạm có snapshot và provenance

Lấy từ `developer1`:

- validation station ID, tọa độ, công suất và connector;
- checksum và dataset version;
- báo cáo dòng hợp lệ/bị loại;
- import idempotent;
- spatial preselection;
- provenance cấp bản ghi và cấp trường.

Tích hợp theo `main`:

- `ChargingStation` vẫn là station source of truth;
- thêm model chung `DataImportSnapshot`, không thêm `StationCatalogRow` song song;
- map `station_id` vào `ChargingStation.code`;
- lưu provenance trong `metadata_json`;
- không ghi đè trường do operator quản lý;
- mặc định import trạm ở trạng thái candidate/DRAFT;
- connector có provenance mô phỏng không được coi là thiết bị thật.

### 4.2. Candidate discovery và verified offer

Lấy semantics/UI contract từ `developer1`:

- candidate chỉ chứng minh proximity và compatibility tối thiểu;
- candidate không được chọn giữ chỗ;
- verified offer phải có source version, evidence, TTL và `selectable=true`;
- frontend không tự suy luận feasibility từ màu, khoảng cách hoặc công suất.

Giữ `VerifiedOffer`, verifier và accept flow của `main`.

### 4.3. Telemetry idempotent và đúng thứ tự

Giữ `ChargerTelemetry` của `main`, bổ sung:

- `source`;
- `source_event_id`;
- unique constraint `(source, source_event_id)` khi có event ID;
- lưu sự kiện đến muộn nhưng không cho ghi đè current state;
- kiểm tra meter energy đơn điệu trong cùng session;
- provenance chi tiết trong `raw_payload`.

Không tạo `ChargingObservationRow` thứ hai.

### 4.4. Giữ chỗ, check-in và no-show

Giữ `ChargingSchedule` làm reservation source of truth. Bổ sung:

- `arrival_due_at`;
- `hold_until`;
- `released_at`;
- `release_reason`.

Quy tắc:

- accept verified offer phải re-read/re-solve/re-verify;
- accept thành công tạo schedule `CONFIRMED` với thời hạn giữ chỗ;
- `ChargingSession.plugged_at` là check-in thực tế;
- worker không được tự điền `plugged_at` nếu chưa có tín hiệu cắm sạc;
- quá `hold_until` chưa check-in thì giải phóng slot và ghi `no_show`;
- không xóa request, schedule hoặc lịch sử;
- không tự giữ một trạm mới khi người dùng chưa xác nhận.

Không tạo bảng `reservations` riêng.

### 4.5. Dấu vết từng lần tối ưu

Thêm `OptimizationRun` tối giản:

- request/user;
- trigger reason;
- input snapshot + hash;
- network snapshot version;
- objective version;
- status, duration và error code;
- solver metadata;
- result summary.

Liên kết `VerifiedOffer.optimization_run_id`.

KPI tối thiểu trong summary:

- số candidate;
- số verified offer;
- thời gian chờ dự kiến;
- tải trước/sau;
- chi phí và mức tiết kiệm so với baseline;
- lý do không khả thi.

Không tạo `RecommendationOfferRow` vì `VerifiedOffer` đã có. Chưa tạo job queue khi request path vẫn chạy đồng bộ.

### 4.6. Notification policy có bằng chứng

Giữ `Notification` và API hiện tại. Port behavior:

- deduplication;
- nhắc giờ đến;
- cảnh báo sắp hết hạn giữ chỗ;
- no-show;
- sắp sạc xong;
- ETA thay đổi;
- trạm/bộ sạc gặp sự cố;
- facts và evidence reference trong payload.

Trigger và dữ kiện do backend xác định. LLM chỉ viết nội dung từ fact bundle; phải có deterministic fallback.

### 4.7. Hội thoại tiếng Việt nhiều lượt

Giữ LangGraph, SSE và PostgreSQL checkpoint của `main`. Port behavior:

- hiểu giờ tương đối như “5 rưỡi chiều nay” theo timezone hiện tại;
- nhớ xe, mức pin, deadline và vị trí qua nhiều lượt;
- hiểu địa danh/khu vực nhưng yêu cầu người dùng xác nhận kết quả geocode;
- chỉ hỏi trường còn thiếu;
- không lặp lại câu trả lời khi context đã có;
- không dùng LLM để quyết định feasibility hoặc mutation vật lý.

Không copy `product.py`, `product_v2.py` hoặc agent/persistence sync của `developer1`.

### 4.8. UX Driver và Operator

Port theo component sau UI parity audit:

- recommendation overlay sau khi tìm xong;
- card trạm ngắn để quét nhanh;
- modal chi tiết;
- marker và card đồng bộ hai chiều;
- nút Google Maps có origin và destination;
- tiền, khoảng cách, năng lượng và thời lượng theo chuẩn Việt Nam;
- deadline luôn có ngày và giờ;
- candidate khác verified offer;
- Driver và Operator hiển thị cùng trạng thái;
- Operator xem optimization run, hàng chờ, tải và event có ý nghĩa nghiệp vụ.

Không thay toàn bộ frontend `main` bằng frontend `developer1`.

### 4.9. Test assets và test behavior

Port hoặc viết lại:

- ACN session fixtures;
- OSRM matrix fixture;
- telemetry fault/recovery fixture;
- reservation/check-in/no-show tests;
- duplicate/out-of-order telemetry tests;
- multi-turn Vietnamese tests;
- candidate/verified contract tests;
- desktop/mobile/accessibility/keyboard/network-failure E2E.

---

## 5. Capability chưa triển khai ngay

### Transactional outbox, worker queue và heartbeat

Chỉ triển khai khi:

- worker/scheduler được tách khỏi FastAPI;
- có nhiều backend instance;
- có email, push, SMS hoặc external delivery;
- optimization chuyển thành asynchronous job.

Khi điều kiện xuất hiện:

- dùng PostgreSQL `FOR UPDATE SKIP LOCKED`;
- có retry/backoff và dead-letter policy;
- heartbeat tham gia readiness;
- outbox được ghi cùng transaction với domain event.

Không thêm sớm chỉ để sao chép kiến trúc `developer1`.

### Map provider

Giữ provider hiện tại hoạt động trong từng phase. Thiết kế interface cho geocoding/routing để OSRM/Nominatim có thể dùng cho demo và Mapbox là adapter tùy chọn. Không thay map stack cùng lúc với migration dữ liệu trạm nếu chưa có UI parity test.

---

## 6. Những phần cấm mang sang

- Auth Driver/Operator riêng.
- SQLite làm production path.
- `DriverSessionRow`, `UserAccountRow`, `ProductRequestRow`.
- `StationCatalogRow` làm source of truth thứ hai.
- `ChargingSessionRow`, `UserNotificationRow` trùng domain.
- `RecommendationOfferRow` trùng `VerifiedOffer`.
- `src/product/demo.py`.
- `/api/product` và `/api/product/v2` nguyên trạng.
- Persistence synchronous dưới `src/product/persistence`.
- Bản sao optimizer/economics/runtime đã có trong `src/verified_charging`.
- Dữ liệu tài khoản, request, offer và hội thoại local.
- Technical clutter hoặc nhãn “verified” cho dữ liệu mô phỏng.
- Một route/service/file mới ôm nhiều domain chỉ để code nhanh.

---

## 7. Kế hoạch triển khai

## Phase M0 — Baseline và khóa contract

**Trạng thái:** `NOT_STARTED`

### Công việc

- Fetch `origin/main` và `origin/final`; ghi commit base.
- Tạo feature branch riêng từ integration head đã chọn.
- Chạy backend tests, Ruff, frontend tests và build.
- Chốt Alembic head và OpenAPI/API contract liên quan.
- Bổ sung regression tests cho request → offer → accept → session nếu thiếu.

### Tiêu chí hoàn thành

- Có baseline test được ghi trong nhật ký.
- Worktree sạch trước thay đổi.
- Không có Alembic multiple heads.
- Không đổi hành vi sản phẩm.

## Phase M1 — Station registry và provenance

**Trạng thái:** `NOT_STARTED`

### Công việc

- Thêm `DataImportSnapshot` và migration additive.
- Port validator/loader theo async conventions của `main`.
- Viết importer có `--dry-run`.
- Upsert station nhưng bảo vệ dữ liệu operator-owned.
- Phân loại candidate/DRAFT và verified equipment.
- Thêm API/contract đọc candidate nếu cần.

### Tiêu chí hoàn thành

- Đọc đủ 5.850 dòng và báo cáo kết quả.
- Chạy hai lần không tạo duplicate.
- Trạm thủ công không bị ghi đè.
- Provenance/checksum truy vết được.
- Trạm chưa đủ bằng chứng không vào verified solver.

## Phase M2 — Candidate discovery và provider boundary

**Trạng thái:** `NOT_STARTED`

### Công việc

- Chuẩn hóa contract candidate/verified offer.
- Spatial preselect trước road matrix.
- Tìm bằng browser location hoặc địa chỉ đã xác nhận.
- Tách `GeocodingProvider` và `RoutingProvider` nếu chưa có boundary rõ.
- Không fabricate road distance khi provider lỗi.

### Tiêu chí hoàn thành

- Candidate không thể được chọn giữ chỗ.
- Verified offer có TTL/source/evidence.
- Provider lỗi trả trạng thái trung thực.
- Không gửi toàn bộ registry vào routing provider.

## Phase M3 — Telemetry integrity

**Trạng thái:** `NOT_STARTED`

### Công việc

- Migration `source` và `source_event_id`.
- Idempotent ingest.
- Guard dữ liệu out-of-order và meter regression.
- Port fault/recovery fixtures.

### Tiêu chí hoàn thành

- Retry tạo một row và một domain transition.
- Sự kiện cũ không làm lùi trạng thái hiện hành.
- Fault/recovery giữ đúng audit trail.

## Phase M4 — Reservation/check-in/no-show

**Trạng thái:** `NOT_STARTED`

### Công việc

- Mở rộng `ChargingSchedule` bằng các trường giữ chỗ.
- Tính `hold_until` theo policy cấu hình.
- Ngừng auto plug-in khi chưa có tín hiệu thực.
- Worker giải phóng no-show idempotently.
- Thông báo reminder/expiring/no-show.
- Đồng bộ Driver và Operator UI.

### Tiêu chí hoàn thành

- Restart không làm mất thời hạn.
- Check-in đúng hạn không bị giải phóng.
- No-show giải phóng tài nguyên đúng một lần.
- Không xóa lịch sử.
- Không tự tạo reservation mới ngoài quyền người dùng.

## Phase M5 — Optimization observability

**Trạng thái:** `NOT_STARTED`

### Công việc

- Thêm `OptimizationRun` và link từ `VerifiedOffer`.
- Instrument success/failure path.
- Lưu input hash, version, duration và summary.
- API read-only cho Operator.
- UI so sánh KPI và giải thích trigger.

### Tiêu chí hoàn thành

- Mỗi recommend có đúng một run.
- Offer truy về đúng run/snapshot.
- Failure vẫn có error code mà không phá transaction nghiệp vụ.
- KPI được tính ở backend, frontend không tự suy diễn.

## Phase M6 — Notification và LLM rendering

**Trạng thái:** `NOT_STARTED`

### Công việc

- Chuẩn hóa fact bundle/evidence payload.
- Deduplicate notification.
- LLM renderer bounded + deterministic fallback.
- Thông báo ETA, completion, fault và reservation.

### Tiêu chí hoàn thành

- Tắt LLM vẫn có thông báo đúng.
- Nội dung LLM không thêm fact ngoài bundle.
- Cùng event không tạo nhiều thông báo.

## Phase M7 — Hội thoại tiếng Việt

**Trạng thái:** `NOT_STARTED`

### Công việc

- Structured extraction cho xe, SoC, ngày/giờ và vị trí.
- Temporal normalization theo timezone.
- Geocode confirmation.
- Multi-turn memory tests.
- Chia nhỏ agent node nếu file hiện tại tiếp tục phình to.

### Tiêu chí hoàn thành

- Các câu “5 rưỡi chiều nay”, “quanh Hoàng Mai”, “gần VinUni” được hiểu hoặc hỏi lại đúng.
- Không hỏi lại dữ kiện đã có.
- LLM không tạo offer hoặc reservation trực tiếp.

## Phase M8 — Driver/Operator UX parity

**Trạng thái:** `NOT_STARTED`

### Công việc

- Port từng interaction đã được audit.
- Recommendation overlay, compact cards và detail modal.
- Map/card synchronization và Google Maps direction.
- Vietnamese formatting/copy.
- Operator run/queue/load/event views.

### Tiêu chí hoàn thành

- Desktop và mobile không chồng layout.
- Keyboard/accessibility đạt regression test.
- Không mất chức năng hiện có của `main`.
- Screenshot trước/sau và E2E happy/failure paths.

## Phase M9 — Tách worker/outbox khi có điều kiện

**Trạng thái:** `DEFERRED`

Không chuyển sang `IN_PROGRESS` nếu chưa ghi rõ điều kiện kích hoạt tại Mục 5 đã xuất hiện.

## Phase M10 — Chứng minh giá trị và đóng tích hợp

**Trạng thái:** `NOT_STARTED`

### Công việc

- Chạy regression/full suite.
- Chạy benchmark có baseline và nguồn dữ liệu rõ.
- Demo end-to-end Driver → Operator → fault/re-evaluation.
- Kiểm tra migration upgrade/downgrade trên staging.
- Rà soát security, backup và failure recovery.

### Tiêu chí hoàn thành

- Không còn hai source of truth.
- KPI có nguồn và có thể tái lập.
- Demo không cần dữ liệu giả không được gắn nhãn.
- Tài liệu vận hành và trạng thái phase đã cập nhật.

---

## 8. Quy trình bắt buộc cho AI/kỹ sư thực hiện

### Trước khi sửa

1. Đọc `AGENTS.md` và toàn bộ file này.
2. Fetch remote và xác nhận branch/worktree.
3. Chạy `git status --short`; không đụng thay đổi không thuộc phase.
4. Đọc code `main` liên quan trước khi đọc implementation `developer1`.
5. Xác định source of truth và integration point.
6. Cập nhật phase từ `NOT_STARTED` sang `IN_PROGRESS`.
7. Thêm một mục vào Nhật ký thực hiện với mục tiêu, base commit và test dự kiến.

### Trong khi sửa

1. Thay đổi nhỏ nhất đáp ứng phase.
2. Viết test cùng capability, không để cuối dự án mới bổ sung.
3. Không copy nguyên file nếu conventions hai nhánh khác nhau.
4. Không thêm fallback giả để che lỗi provider hoặc thiếu dữ liệu.
5. Không để frontend quyết định feasibility, utilization, chi phí hoặc state transition.
6. Không đổi API contract ngoài phase mà không ghi vào Decision Log.
7. Nếu phát hiện vấn đề mới, ghi vào Discovered Work trước khi xử lý.
8. Nếu vấn đề làm thay đổi kiến trúc/source of truth, dừng phase và cập nhật quyết định trước khi code tiếp.

### Sau khi sửa

1. Chạy test đúng mức rủi ro.
2. Chạy `git diff --check` và rà secret.
3. Cập nhật danh sách file đã sửa và lệnh test thực tế.
4. Chỉ chuyển phase sang `COMPLETED` khi toàn bộ tiêu chí hoàn thành đạt.
5. Nếu chưa đạt, dùng `PARTIAL` hoặc `BLOCKED` và ghi nguyên nhân cụ thể.
6. Commit theo phase; không trộn refactor không liên quan.
7. Không push, merge, chạy production migration hoặc deploy nếu yêu cầu hiện tại chưa cho phép rõ.

### Quy tắc migration

- Một migration cho một thay đổi domain có thể review độc lập.
- Nối đúng Alembic head; không tạo multiple heads.
- Additive trước, backfill sau, constraint cuối.
- Có downgrade hợp lý.
- Không xóa/đổi nghĩa cột đang dùng trong cùng phase.
- Migration production cần backup và rehearsal trên staging.

### Quy tắc Git

- Không commit product code trực tiếp vào `main`.
- Mặc định dùng feature branch từ integration head mới nhất.
- Delivery flow ưu tiên: `feature/* → final → main`.
- Không force push.
- Không dùng `reset --hard` hoặc xóa thay đổi người dùng.
- Mỗi commit phải mô tả đúng capability và test đã chạy.

---

## 9. Definition of Done chung

Một phase chỉ được coi là hoàn thành khi:

- schema và source of truth không bị nhân đôi;
- migration upgrade hoạt động;
- test mới và regression test liên quan đều qua;
- error/failure path được kiểm tra;
- UI không tự suy diễn dữ liệu backend;
- dữ liệu mô phỏng được gắn nhãn;
- tài liệu này đã cập nhật trạng thái, file, test và quyết định;
- rủi ro còn lại được ghi rõ;
- commit của phase có thể review độc lập.

---

## 10. Decision Log

Không sửa hoặc xóa quyết định cũ. Nếu thay đổi, thêm quyết định mới ghi rõ quyết định nào bị thay thế.

| ID | Ngày | Quyết định | Lý do | Trạng thái |
|---|---|---|---|---|
| D-001 | 2026-08-25 | Giữ kiến trúc/domain của `main`; không merge nguyên `developer1` | Tránh hai API, hai persistence và hai source of truth | ACTIVE |
| D-002 | 2026-08-25 | `ChargingSchedule` đại diện giữ chỗ; không thêm bảng reservation | `main` đã dùng confirmed schedule để khóa slot | ACTIVE |
| D-003 | 2026-08-25 | `VerifiedOffer` tiếp tục là offer source of truth | Đã có evidence, source version, TTL và accept flow | ACTIVE |
| D-004 | 2026-08-25 | Import registry vào canonical station với provenance | Có 5.850 trạm nhưng thiếu pipeline import | ACTIVE |
| D-005 | 2026-08-25 | Hoãn outbox/job queue/heartbeat đến khi tách worker | Tránh hạ tầng thừa khi worker còn nằm trong FastAPI | ACTIVE |
| D-006 | 2026-08-25 | LLM không quyết định feasibility hoặc mutation vật lý | Giữ tính đúng và khả năng audit | ACTIVE |

---

## 11. Discovered Work

Mọi phát hiện mới phải thêm vào bảng này trước khi mở rộng scope.

| ID | Phát hiện | Ảnh hưởng | Phase đề xuất | Trạng thái |
|---|---|---|---|---|
| W-001 | Worker hiện có thể tự điền `plugged_at` khi slot đến hạn | Có thể coi no-show là đã cắm sạc | M4 | OPEN |
| W-002 | Confirmed schedule có session tạo trước nên expiry theo “không có session” không bắt được no-show | Giữ tài nguyên quá lâu | M4 | OPEN |
| W-003 | Registry có connector provenance mô phỏng ở một số dòng | Không được gắn nhãn verified equipment | M1/M2 | OPEN |
| W-004 | Background loop nằm trong FastAPI lifespan | Có thể chạy trùng khi scale nhiều process | M9 | DEFERRED |

---

## 12. Nhật ký thực hiện

Mỗi lượt làm việc thêm một mục mới ở cuối, không viết đè lịch sử.

### Mẫu

```markdown
### YYYY-MM-DD — Phase MX — <mục tiêu>

- Base commit:
- Branch/worktree:
- Trạng thái đầu phiên:
- Phạm vi thực hiện:
- File đã sửa:
- Migration:
- Test đã chạy:
- Kết quả:
- Phát hiện mới:
- Quyết định mới/thay đổi:
- Rủi ro còn lại:
- Commit:
- Trạng thái cuối phiên:
```

### 2026-08-25 — Planning — Khóa scope tích hợp

- Base commit: `origin/main 8c949de`, `origin/final 9112287`.
- Phạm vi: phân tích `main` và `developer1`; chưa sửa product code.
- Kết quả: chốt capability, source of truth, phase và quy định thực hiện.
- Migration: không.
- Test: kiểm tra Markdown bằng `git diff --check`.
- Trạng thái cuối phiên: `PLANNING_COMPLETE — IMPLEMENTATION_NOT_STARTED`.

---

## 13. Hướng dẫn khôi phục context

Khi một AI bắt đầu phiên mới:

1. Đọc Mục 0–8 để hiểu mục tiêu và giới hạn.
2. Đọc Decision Log để không lặp lại tranh luận đã chốt.
3. Đọc Discovered Work để biết lỗi/rủi ro chưa xử lý.
4. Đọc mục Nhật ký mới nhất để biết phase và commit đang dở.
5. Kiểm tra code và Git thực tế; không mặc định tài liệu luôn đúng hơn repository.
6. Nếu code khác tài liệu, ghi discrepancy rồi xác minh trước khi sửa.
7. Tiếp tục đúng phase đang `IN_PROGRESS`; không tự nhảy sang phase khác.

Mục tiêu không phải mang càng nhiều code từ `developer1` càng tốt. Mục tiêu là bổ sung đúng capability còn thiếu mà vẫn giữ `main` sạch, nhất quán, kiểm chứng được và có thể triển khai lâu dài.
