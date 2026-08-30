# P-036 — Đặc tả tích hợp chọn lọc từ `developer1` vào kiến trúc `main`

## 0. Cách sử dụng tài liệu này

Đây là tài liệu điều hành và lưu trạng thái cho toàn bộ quá trình tích hợp. Mọi AI hoặc kỹ sư thực hiện công việc liên quan phải đọc toàn bộ file này trước khi sửa code.

Tài liệu có bốn mục đích:

1. Giữ nguyên các điểm mạnh và source of truth của kiến trúc `main`.
2. Chỉ đưa sang những capability đã chứng minh giá trị ở `developer1`.
3. Ngăn việc merge/copy làm xuất hiện hai domain, hai API hoặc hai nguồn dữ liệu song song.
4. Cho phép phiên làm việc sau tiếp tục đúng chỗ khi mất context.

### Trạng thái tổng thể

`M15_COMPLETED — RELEASE_CANDIDATE_READY`

### Baseline khi lập tài liệu

- Kiến trúc đích: `main`.
- Nhánh lưu tài liệu và tích hợp trung gian: `final`.
- Baseline review mới nhất: `origin/final` tại `75c590f` (`fix(test): fix agent testcase`).
- Alembic head tại baseline: `f03600000004`.
- Backend baseline: `588 passed, 1 failed`; lỗi duy nhất là test phụ thuộc thời gian cố định trong `tests/test_agents/test_planning.py`, không phải lỗi connector/catalog/station.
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
| Dữ liệu khám phá trạm chưa vận hành | `StationDiscoveryRecord` + `DataImportSnapshot` |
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

## 3. Dữ liệu và hiện trạng đã đối chiếu

### 3.1. Registry trạm

- Raw source nằm ngoài repository tại `.cache/vgreen/source/clean_supply.csv`: **19.181 dòng**.
- SHA-256 đã ghi nhận: `703BAD238075C3620E3E368065B0721CF85ED1907F6CCCC77166211B420CE953`.
- Runtime subset hiện có: **5.850 dòng** trong `data/runtime/vgreen_station_registry.jsonl`.
- Phân bố raw source: 13.174 AC-only, 5.850 DC/mixed chưa đủ bằng chứng connector và 157 dòng thiếu site power.
- Toàn bộ runtime subset hiện được gắn `CCS2`, nhưng connector provenance là `P036_SIMULATED`; không được coi là thiết bị đã xác minh.
- Nếu bỏ simulated connector override, builder hiện giữ lại 0 dòng. Đây là bằng chứng rằng registry chưa đủ điều kiện đi thẳng vào verified solver.
- Raw source có ba ký tự Unicode `U+2028`. Loader phải đọc theo record/CSV streaming; không dùng `splitlines()` vì sẽ tạo sai số dòng.
- License/quyền sử dụng dataset hiện là `unknown`. Không publish production trước khi có quyết định pháp lý/provenance.

**Kết luận:** cả 19.181 dòng phải được import, hiển thị và có thể tham gia luồng demo. Raw fields vẫn nằm trong discovery read model; demo capability còn thiếu được bổ sung bằng profile xác định, có version và provenance nội bộ. Không ghi dữ liệu sinh thêm đè lên raw source. Production ngoài chế độ demo vẫn phải tuân theo equipment verification gate.

### 3.2. Catalog xe và bộ sạc

- Reference catalog có 10 cấu hình xe; migration hiện hành có tập model/version rộng hơn và dùng mã định danh khác.
- Importer hiện tra theo reference ID nên có thể tạo model trùng nghĩa thay vì cập nhật đúng canonical identity.
- Importer đang sửa row/version đã tồn tại tại chỗ; hành vi này có thể làm thay đổi ý nghĩa dữ liệu mà xe hiện hữu đang tham chiếu.
- Một số thông số VF7 Plus/VF9 giữa migration và reference catalog xung đột; nhiều trường reference mang provenance `P036_SIMULATED`.
- Charger templates hiện hỗ trợ Type 2 AC và CCS2 theo các mức công suất đã seed; không tự suy ra template CHAdeMO/GB-T/Other từ station registry.
- Station code được provisioning chuẩn hóa uppercase nhưng tariff override fixture dùng lowercase; lookup phải chuẩn hóa cùng một rule.

### 3.3. Connector contract

- Application/DB enum dùng giá trị lowercase: `type_2`, `ccs2`, `chademo`, `gb_t`, `other`.
- Verified engine dùng enum riêng và hiện chỉ hỗ trợ `CCS2`, `CHADEMO`.
- API/catalog vẫn nhận connector dưới dạng string tự do; mapping đang bị lặp ở nhiều service.
- Generic optimizer cũ dưới `src/optimization` đã bị loại khỏi kiến trúc. Không tạo lại module hoặc adapter không có consumer.

### 3.4. Bootstrap và readiness

- Deployment hiện chỉ chạy Alembic; reference importer và operational station seed không tự chạy.
- Fresh migration có thể tạo `LEGACY-SITE` active nhưng không có connector nếu bảng charger ban đầu trống.
- `/health` hiện chỉ phản ánh process liveness. Container có thể healthy trong khi mạng lưới không có connector mà verified engine hỗ trợ.
- Cần giữ `/health` làm liveness và bổ sung `/readiness` cho business readiness; không dùng thiếu operational station để kích hoạt container restart loop.

### 3.5. Hiệu năng hiện tại

- `GET /stations` không phân trang và trả nested `chargers/connectors` cho toàn bộ trạm.
- Driver tải toàn bộ trạm khi mở trang và polling lại mỗi 10 giây.
- Operator tải toàn bộ trạm, session và schedule mỗi 5 giây.
- `MapPicker` tạo một DOM marker cho mỗi trạm và dựng lại tập marker khi data thay đổi.
- `/stations/nearby` đọc toàn bộ active station vào Python, lọc Haversine rồi mới gọi routing matrix.

Với 19.181 dòng, thiết kế này gây khuếch đại tải ở database, backend, routing provider, network, React và Mapbox. Phải sửa query/API/render path trước khi import dataset lớn.

`developer1` có thêm fixture ACN, OSRM và telemetry fault/recovery. Chỉ được đưa chúng vào test; không seed production. Database SQLite local của `developer1` chứa dữ liệu demo/tài khoản thử nghiệm và không được migrate sang PostgreSQL đích.

---

## 4. Danh sách capability sẽ tích hợp

### 4.0. Các nền tảng phải hoàn thiện trước station registry

#### 4.0.1. Canonical connector boundary

- Đặt canonical `ConnectorType` tại module trung lập, không để enum DB hoặc verified engine trở thành contract cho toàn hệ thống.
- Chuẩn hóa connector tại biên API/reference/catalog; lưu một biểu diễn canonical nhất quán.
- Tạo typed adapter duy nhất từ application connector sang verified engine.
- Chỉ map `CCS2` và `CHADEMO` khi verified engine thực sự hỗ trợ; Type 2/GB-T/Other phải fail sớm bằng reason code có cấu trúc.
- Validate toàn bộ charger mix trước khi tạo station để transaction không thất bại giữa chừng.
- Không khôi phục generic optimizer hoặc thêm `to_generic_connector` không có consumer.

`Vehicle` hiện chỉ snapshot một connector và một mức công suất. Trong phạm vi tối thiểu, snapshot này đại diện capability ưu tiên cho verified fast-charge flow; capability AC/DC đầy đủ vẫn đọc từ `VehicleModel`. Không mở rộng schema xe trong cùng phase nếu chưa có use case và migration riêng.

#### 4.0.2. Catalog governance

- Giữ canonical identity đang được migration/main sử dụng để bảo toàn foreign key.
- Thêm bảng mapping reference ID → canonical code/version trong importer; không tạo model trùng nghĩa.
- Không sửa technical version đã publish tại chỗ.
- Cùng thông số thì no-op; khác thông số và đủ authority thì tạo version mới rồi retire version cũ theo transaction.
- Conflict có provenance mô phỏng hoặc chưa rõ authority phải `SKIPPED/CONFLICT`, không tự publish.
- Import report phải phân biệt `created`, `unchanged`, `versioned`, `conflict`, `skipped`.
- Tariff demo tiếp tục mang nhãn `P036_SIMULATED`; chuẩn hóa station code trước lookup.

#### 4.0.3. Truthful bootstrap và readiness

- Corrective migration chỉ chuyển `LEGACY-SITE` không có connector về inactive/draft; không tạo connector giả.
- Tạo demo seed command riêng, idempotent, opt-in và bị chặn trong production mặc định.
- `/health` chỉ kiểm tra process liveness.
- `/readiness` báo rõ: database unavailable, no operational station, no connector, hoặc no verified-engine-supported connector.
- Docker/ECS liveness không phụ thuộc business readiness để tránh restart loop khi hệ thống chưa provision trạm.

### 4.1. Nhập registry trạm có snapshot và provenance

Lấy từ `developer1`:

- validation station ID, tọa độ, công suất và connector;
- checksum và dataset version;
- báo cáo dòng hợp lệ/bị loại;
- import idempotent;
- spatial preselection;
- provenance cấp bản ghi và cấp trường.

Tích hợp theo `main`:

- `ChargingStation → Charger → ChargerConnector` tiếp tục là source of truth **chỉ cho mạng vận hành**.
- Thêm read model `StationDiscoveryRecord` và `DataImportSnapshot` cho registry chưa được xác minh.
- Trong demo environment, toàn bộ 19.181 record phải có demo capability profile để đủ điều kiện tìm kiếm, tối ưu, chọn trạm và tạo lịch.
- Capability profile phải được sinh bằng rule deterministic, versioned và idempotent theo dữ liệu nguồn: AC-only dùng AC profile; DC/mixed dùng DC/mixed profile; dòng thiếu công suất dùng fallback profile đã chốt trong config.
- Dữ liệu connector/công suất sinh thêm không được ghi đè raw source; phải lưu provenance nội bộ để audit và tái lập.
- Import vào discovery phải idempotent, streaming, có checksum, dataset version, provenance và report.
- Bulk demo provisioning là command riêng, explicit và chỉ bật trong demo/staging environment. Command phải materialize operational station/equipment cho toàn bộ record theo capability profile mà không tạo duplicate.
- Production promotion ngoài demo mode vẫn là command riêng và chỉ record đủ identity, tọa độ, equipment evidence và policy mới được chuyển sang operational station.
- Promotion không ghi đè trường operator-owned và phải có audit/idempotency key.
- Verified engine được phép kiểm tra tính khả thi toán học trên demo capability snapshot; kết quả này không được làm mất provenance hoặc biến equipment-generated data thành external verified equipment.
- Primary Driver UI dùng ngôn ngữ sản phẩm thông thường như “Chi phí ước tính”; provenance kỹ thuật được giữ trong backend/audit và technical detail thay vì hiển thị dày đặc.
- License gate phải qua trước production publication; staging có thể dùng dữ liệu gắn nhãn hạn chế để kiểm thử hiệu năng.

### 4.2. Candidate discovery và verified offer

Lấy semantics/UI contract từ `developer1`:

- candidate chỉ chứng minh proximity và compatibility tối thiểu;
- candidate không được chọn giữ chỗ;
- verified offer phải có source version, evidence, TTL và `selectable=true`;
- frontend không tự suy luận feasibility từ màu, khoảng cách hoặc công suất.

Giữ `VerifiedOffer`, verifier và accept flow của `main`.

Discovery API phải:

- yêu cầu `bbox` hoặc tâm/bán kính, có `cursor` và giới hạn server-side;
- trả projection nhẹ, không nested toàn bộ charger/connector;
- lấy chi tiết trạm theo ID khi người dùng chọn;
- spatial preselect trước, chỉ gửi top-N hợp lý sang routing provider;
- không gửi toàn bộ registry vào road matrix;
- phân biệt rõ discovery record, operational candidate và verified offer.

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

Quy tắc hiệu năng bắt buộc:

- map chỉ tải discovery/operational station trong viewport hoặc bán kính hiện tại;
- debounce pan/zoom và hủy request cũ bằng `AbortController`;
- dùng Mapbox GeoJSON source + clustering cho tập lớn, không tạo một DOM marker cho mỗi record;
- chỉ tạo marker nổi bật riêng cho trạm đang chọn hoặc verified offers;
- lazy-load station detail;
- không polling lại toàn bộ catalog; realtime chỉ tải delta/trạng thái nhỏ qua SSE/WebSocket hoặc polling endpoint chuyên biệt;
- Operator dùng summary/count endpoint, cursor pagination và filter; không tải toàn bộ network để tính KPI trong browser.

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

Các phase phải thực hiện theo thứ tự. Không import registry lớn trước khi hoàn thành M1–M3; không bật registry trên UI trước khi hoàn thành M4–M6.

## Phase M0 — Baseline và test debt xác định được

**Trạng thái:** `COMPLETED`

### Công việc

- Ghi base commit thực tế; baseline review hiện tại là `75c590f`.
- Chạy backend full suite, Ruff, frontend tests/build và kiểm tra Alembic head.
- Sửa test agent phụ thuộc deadline cố định bằng frozen/injected clock; không nới assertion để che lỗi.
- Chốt OpenAPI contract liên quan trước thay đổi.

### Tiêu chí hoàn thành

- Worktree sạch trước phase; Alembic có đúng một head.
- Baseline xanh hoặc mọi lỗi upstream còn lại được cô lập và có owner.
- Không đổi hành vi sản phẩm ngoài việc làm test thời gian deterministic.

## Phase M1 — Canonical connector boundary

**Trạng thái:** `COMPLETED`

### Công việc

- Tạo canonical connector module + normalizer.
- Chuẩn hóa API/catalog/reference input.
- Tạo typed adapter DB/application → verified engine.
- Loại mapping string lặp trong service; trả structured unsupported reason.
- Validate charger mix trước mutation; sửa snapshot capability xe theo contract đã chốt.

### Tiêu chí hoàn thành

- Mỗi connector hợp lệ có một biểu diễn canonical.
- CCS2/CHAdeMO map đúng; Type 2/GB-T/Other không bị map ngầm.
- Không xuất hiện generic optimizer mới.
- Test cover casing, alias, invalid và unsupported connector.

## Phase M2 — Catalog governance và importer an toàn

**Trạng thái:** `COMPLETED`

### Công việc

- Xây mapping reference identity → canonical model/version.
- Chuyển importer sang no-op/version/conflict semantics; không overwrite published version.
- Xử lý rõ VF7 Plus/VF9 conflicts và provenance mô phỏng.
- Chuẩn hóa connector/tariff station code tại boundary.
- Thêm dry-run và machine-readable import report.

### Tiêu chí hoàn thành

- Chạy importer hai lần không tạo duplicate hoặc thay đổi ngoài dự kiến.
- Vehicle hiện hữu giữ nguyên semantic reference.
- Conflict chưa đủ authority không được publish.
- Không sinh charger template bằng suy đoán công suất.

## Phase M3 — Truthful bootstrap và business readiness

**Trạng thái:** `COMPLETED`

### Công việc

- Corrective migration cho connectorless `LEGACY-SITE`.
- Demo seed command riêng, idempotent, opt-in và production-safe.
- Giữ `/health` liveness; thêm `/readiness` với reason codes.
- Test fresh database sau migration nhưng không chạy migration trên DB người dùng trong phiên code.

### Tiêu chí hoàn thành

- Fresh DB không tuyên bố có mạng vận hành khi chưa provision connector.
- Không tạo station/connector giả để làm readiness xanh.
- Container liveness không phụ thuộc operational readiness.
- Test đủ no station/no connector/unsupported/supported connector.

## Phase M4 — Discovery read model, provenance và import

**Trạng thái:** `COMPLETED`

### Công việc

- Thêm `DataImportSnapshot`, `StationDiscoveryRecord` và spatial indexes bằng migration additive.
- Viết streaming importer có `--dry-run`, checksum và Unicode-safe parsing.
- Import thử subset 5.850, sau đó raw 19.181 trên test/staging.
- Thêm versioned demo capability profiles cho AC-only, DC/mixed và missing-power records.
- Thêm bulk demo provisioning command cho toàn bộ 19.181 record; giữ production license/provenance gate và controlled promotion command riêng.

### Tiêu chí hoàn thành

- Import đủ số record kỳ vọng với report hợp lệ/rejected rõ ràng.
- Chạy hai lần không duplicate.
- Toàn bộ record có demo capability hợp lệ, có thể vào candidate/verified flow trong demo environment.
- Sinh demo equipment deterministic, tái lập được và không ghi đè raw fields.
- Demo provisioning bị chặn mặc định ngoài demo/staging environment.
- Operator-owned data không bị ghi đè.

## Phase M5 — Spatial discovery API và provider boundary

**Trạng thái:** `COMPLETED`

### Công việc

- API viewport/bbox hoặc radius có cursor pagination, filter và hard limit.
- Tách lightweight list projection khỏi station detail.
- Spatial preselect trong DB trước routing; chỉ route top-N candidates.
- Tách `GeocodingProvider`/`RoutingProvider`; không fabricate road distance.
- Thêm operator aggregate/summary endpoints.

### Tiêu chí hoàn thành

- Không endpoint/map flow nào cần tải toàn bộ registry.
- Query plan dùng spatial/indexed preselection.
- Provider failure trả trạng thái trung thực.
- Candidate không thể được chọn giữ chỗ; verified offer giữ TTL/source/evidence.

## Phase M6 — Frontend bản đồ chịu tải lớn

**Trạng thái:** `COMPLETED`

### Công việc

- Driver/Operator tải theo viewport, debounce và cancel stale requests.
- Mapbox GeoJSON clustering; bỏ DOM marker per station cho tập lớn.
- Lazy-load detail; marker/card/selected offer vẫn đồng bộ.
- Bỏ polling full station catalog mỗi 5–10 giây; dùng status delta chuyên biệt.
- Operator dùng filter/cursor/summary thay vì tính toàn network ở browser.

### Tiêu chí hoàn thành

- Không request `/stations` không giới hạn trong Driver/Operator network view.
- Pan/zoom nhanh không làm stale response ghi đè state mới.
- Số marker DOM không tăng tuyến tính theo 19.181 record.
- E2E giữ được select/detail/recommendation trên desktop và mobile.

## Phase M7 — Telemetry integrity

**Trạng thái:** `COMPLETED`

- Thêm `source`, `source_event_id`, idempotent ingest và out-of-order guards.
- Retry chỉ tạo một row/domain transition; meter regression không làm lùi state.
- Port fault/recovery fixtures và giữ audit trail.

## Phase M8 — Reservation/check-in/no-show

**Trạng thái:** `COMPLETED`

- Mở rộng schedule bằng hold/release fields; tính `hold_until` theo policy.
- Không auto plug-in khi chưa có tín hiệu thực.
- Release no-show idempotently, không xóa lịch sử và không tự giữ trạm mới.
- Driver/Operator cùng thấy reminder, expiry, check-in và release state.

## Phase M9 — Optimization observability

**Trạng thái:** `COMPLETED`

- Thêm `OptimizationRun`, input hash/version/duration/result/error summary.
- Link `VerifiedOffer`; KPI tính ở backend.
- Operator xem trigger, candidate, verified result và before/after metrics.

## Phase M10 — Notification và bounded LLM rendering

**Trạng thái:** `COMPLETED`

- Chuẩn hóa fact/evidence bundle, deduplication và deterministic fallback.
- LLM chỉ viết lại ETA/completion/fault/reservation notification từ facts.
- Tắt LLM vẫn phải có thông báo đúng; cùng event không tạo duplicate.

## Phase M11 — Hội thoại tiếng Việt nhiều lượt

**Trạng thái:** `COMPLETED`

- Structured extraction, timezone-aware temporal normalization và geocode confirmation.
- Test “5 rưỡi chiều nay”, “quanh Hoàng Mai”, “gần VinUni” và context nhiều lượt.
- LLM không trực tiếp tạo offer, reservation hoặc mutation vật lý.

## Phase M12 — Driver/Operator UX parity

**Trạng thái:** `COMPLETED`

- Port từng interaction đã audit: overlay, compact cards, detail modal, directions và Vietnamese formatting.
- Operator có queue/load/run/event views mang ý nghĩa nghiệp vụ.
- Desktop/mobile/accessibility/network-failure E2E và screenshot trước/sau.

## Phase M13 — Benchmark 5.850/19.181 và AWS staging rollout

**Trạng thái:** `PARTIAL — M13B AWS STAGING VALIDATED; PRODUCTION PENDING`

### M13A.1 — Bulk demo provisioning và benchmark reliability

**Trạng thái:** `COMPLETED`

- Giữ `StationService.provision()` làm canonical single-station API path; bulk demo path phải dùng chung validation/canonicalization nhưng ghi theo batch, không reload từng station.
- Profile trên PostgreSQL 16 fresh phải định lượng statement, thời gian theo phase/batch và memory trước khi tối ưu.
- First-run 19.181 record có engineering budget local tối đa 15 phút trên cùng máy/container; đây không phải SLA hoặc claim thương mại.
- Sửa W-041 bằng snapshot có dữ liệu thật; cursor benchmark phải chứng minh trang kế tiếp thực sự có dữ liệu, không duplicate/gap và dùng cùng limit khi so sánh hai quy mô.
- Chỉ chuyển sang `AWS_STAGING_READY` khi fresh import/provision, interrupt/resume, rerun idempotency và các gate regression đều đạt.

### M13B — AWS staging rollout

**Trạng thái:** `COMPLETED`

- Snapshot/rollback được tạo trước migration; public runtime được giữ ở known-good image/database trong toàn bộ offline data gate.
- Target image immutable tại commit `03048120d647bb63cbbbe8492821079ee8e24777`; RDS target migrate đến `f03600000011`.
- Import/provision đủ 19.181 record bằng bulk path, rerun idempotent, aggregate profile/provenance/link gate đạt trước cutover.
- Cutover target image/database thành công; health, readiness, Alembic và API smoke đạt.
- AWS benchmark dùng routing provider-isolated deterministic stub; không gọi provider live và unavailable distance/ETA vẫn là `null`.
- Rollback RDS, snapshot và image cũ được giữ; bucket S3 transfer tạm đã cleanup sau khi lưu evidence.
- Evidence: `docs/benchmarks/M13B_AWS_STAGING.md`. Production vẫn bị chặn bởi license/provenance và owner approval; vì vậy toàn Phase M13 còn `PARTIAL`.

### Công việc

- Benchmark DB query, API payload/latency, routing fan-out, frontend render và memory ở 5.850/19.181 record.
- Chốt performance budget từ baseline đo được; không tự tạo claim thương mại.
- Tạo import job riêng cho AWS staging; data nằm ở PostgreSQL/RDS, không bundle vào frontend/container.
- Rehearse migration/import/rollback/backup; kiểm tra observability và chi phí provider.
- Chỉ production rollout khi license/provenance gate, staging acceptance và backup đạt.

### Tiêu chí hoàn thành

- Initial map không tải toàn bộ dataset hoặc nested equipment.
- Kết quả benchmark tái lập được và có dataset checksum.
- Import job idempotent, restartable và có report.
- Production deployment có rollback, backup và owner phê duyệt.

## Phase M14 — Tách worker/outbox khi có điều kiện

**Trạng thái:** `DEFERRED`

Không chuyển sang `IN_PROGRESS` nếu chưa ghi rõ điều kiện kích hoạt tại Mục 5 đã xuất hiện.

## Phase M15 — Chứng minh giá trị và đóng tích hợp

**Trạng thái:** `COMPLETED`

- Chạy regression/full suite và demo Driver → Operator → fault/re-evaluation.
- Đối chiếu KPI chờ/tải/chi phí/đúng hạn bằng backend evidence.
- Xác nhận không còn source of truth trùng, dữ liệu giả không bị gắn nhãn thật và tài liệu vận hành đã cập nhật.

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
9. Không thêm endpoint trả toàn bộ discovery registry hoặc nested equipment không giới hạn.
10. Không tính KPI, feasibility, utilization hoặc aggregate network trong frontend nếu backend có trách nhiệm cung cấp.
11. Không gọi routing/geocoding cho toàn bộ candidate set; luôn spatial preselect và giới hạn fan-out.
12. Không import dữ liệu lớn trước khi query path, pagination và benchmark phase tương ứng đã hoàn tất.
13. Không đưa raw dataset, SQLite demo hoặc generated registry vào frontend bundle.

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
- Migration chỉ tạo schema/index/backfill xác định được; không tự động import 19.181 discovery records.
- Không tạo fake operational station/connector để làm test hoặc readiness xanh.

### Quy tắc dữ liệu và AWS

- Raw source → explicit import job → discovery table → controlled promotion; không đi tắt vào operational tables.
- Mọi import phải có dataset version, checksum, provenance, dry-run và report.
- License/provenance chưa rõ chỉ được dùng trong phạm vi kiểm thử được phép, không publish production.
- AWS staging phải chạy trước production; không chạy production migration/import/deploy nếu chưa có yêu cầu rõ và kế hoạch backup/rollback.
- Dữ liệu nằm ở PostgreSQL/RDS hoặc storage phục vụ import; không bake vào image/container/frontend.
- Không bật dịch vụ trả phí, tăng tài nguyên hoặc phát sinh chi phí cloud nếu chưa có phê duyệt rõ.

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

Các phase M4–M6 và M13 còn phải chứng minh:

- không có full-registry request trong network/map flow;
- query có hard limit và sử dụng index phù hợp;
- routing fan-out bị giới hạn;
- frontend không render DOM marker tuyến tính theo toàn dataset;
- kết quả benchmark gắn với dataset checksum và cấu hình chạy.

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
| D-007 | 2026-08-29 | Dùng canonical connector boundary và typed adapter chỉ cho verified engine hiện hữu | Generic optimizer đã bị loại; ngăn mapping string phân tán và unsupported connector bị map ngầm | ACTIVE |
| D-008 | 2026-08-29 | Registry đầy đủ đi vào `StationDiscoveryRecord`, chỉ record đủ bằng chứng mới được promote sang operational station | 19.181 dòng chưa phải trạm vận hành; connector runtime có provenance mô phỏng | ACTIVE — SUPERSEDES D-004 |
| D-009 | 2026-08-29 | Tách `/health` liveness khỏi `/readiness` nghiệp vụ | Không để empty-but-valid bootstrap tạo container restart loop hoặc báo sẵn sàng sai | ACTIVE |
| D-010 | 2026-08-29 | Network UI/API bắt buộc viewport query, cursor pagination, lightweight projection và clustering | Full-load/polling/DOM-marker hiện tại không chịu được 5.850–19.181 record | ACTIVE |
| D-011 | 2026-08-29 | Published catalog version là bất biến; conflict tạo version hoặc bị skip | Bảo toàn semantic reference và ngăn simulated data ghi đè canonical data | ACTIVE |
| D-012 | 2026-08-29 | Import dataset lên AWS bằng explicit staging job sau benchmark; không bundle hoặc startup seed | Rollout có thể kiểm soát, rollback và không làm bẩn production | ACTIVE |
| D-013 | 2026-08-29 | Trong demo environment, toàn bộ 19.181 trạm đều được hiển thị và tham gia luồng tối ưu bằng versioned deterministic capability profiles | Sản phẩm demo cần trải nghiệm toàn mạng lưới; vẫn phải giữ raw source và provenance nội bộ tách biệt | ACTIVE — DEMO EXCEPTION TO D-008 |
| D-014 | 2026-08-29 | Verified engine nhận chính xác `TYPE_2` để kiểm tra tính khả thi toán học cho demo AC capability snapshot; không map `TYPE_2` sang CCS2 | D-013 và rule AC-only → AC không thể cùng đạt khi engine chỉ nhận CCS2/CHADEMO; hỗ trợ chính xác Type 2 giữ đúng connector và provenance, còn GB/T/Other vẫn unsupported | ACTIVE — NARROW DEMO CAPABILITY EXTENSION TO D-007 |
| D-015 | 2026-08-29 | M5 dùng B-tree range indexes latitude/longitude và exact SQL Haversine sau bbox preselect; routing fan-out hard-limit 24, không thêm PostGIS | Deployment hiện không khai báo PostGIS; quy mô 19.181 record phù hợp indexed range preselect và tránh thêm extension chưa được vận hành hỗ trợ | ACTIVE |
| D-016 | 2026-08-29 | Driver/Operator network map dùng discovery viewport projection; operational nested design chỉ lazy-load theo `operational_station_id` khi xem/chỉnh sửa | Tách map scale khỏi CRUD/session detail, giữ operational domain là source of truth mà không tải toàn catalog | ACTIVE |
| D-017 | 2026-08-29 | M6 không tạo polling catalog hoặc suy diễn live availability từ discovery projection; Operator chỉ polling session/schedule hiện có, còn discovery được refresh theo viewport | Registry discovery là dữ liệu tĩnh/khả năng demo, không chứa connector telemetry đủ để dựng status delta trung thực; tránh mở rộng worker/outbox trước M14 | ACTIVE |
| D-018 | 2026-08-29 | Giữ CI workflow hiện tại chỉ trigger pull request vào `main`; bỏ yêu cầu thêm nhánh `final` | Quyết định trực tiếp của owner sau M6; không thay đổi các gate kiểm thử local hoặc nội dung M3 seed guard | ACTIVE — SUPERSEDES M3 CLOSEOUT CI TRIGGER |
| D-019 | 2026-08-29 | Mỗi `ChargingRequest` giữ immutable JSONB capability snapshot gồm nhiều canonical connector và công suất tương ứng; cột connector/power đơn trên `Vehicle` chỉ còn là legacy/preferred compatibility snapshot | Feasibility phải tái lập theo input tại thời điểm tạo request, không đổi theo catalog về sau; một request được đánh giá qua union capability nhưng chỉ tạo một offer tốt nhất mỗi station và một schedule/session | ACTIVE — EXTENDS D-014 |
| D-020 | 2026-08-29 | Discovery giữ nguyên tọa độ raw đến scale 7; khi materialize sang operational schema scale 6 thì dùng `ROUND_HALF_EVEN` và lưu coordinate projection provenance | Không làm mất raw/audit identity nhưng vẫn giữ contract tọa độ hiện hữu của `ChargingStation`; tránh importer conflict và provisioning failure | ACTIVE |
| D-021 | 2026-08-29 | `ChargerTelemetry` là immutable observation/audit log có identity `(source, source_event_id)`; `Charger` và `ChargingSession` tiếp tục là current-state source of truth và chỉ nhận observation mới hơn, hợp lệ | Retry/out-of-order phải được audit mà không nhân đôi transition hoặc làm lùi trạng thái; không tạo telemetry state machine song song | ACTIVE |
| D-022 | 2026-08-29 | `ChargingSchedule` tiếp tục là reservation source of truth và giữ immutable `arrival_due_at`/`hold_until` cùng release audit; session chờ chỉ là durable execution projection, không được tự ghi `plugged_at` hoặc chiếm connector trước check-in thật | Accept cần giữ lịch sử/reload được nhưng no-show phải dựa trên hold policy, không dựa vào việc session row có tồn tại; tránh tạo reservation table hoặc physical-state giả | ACTIVE |
| D-023 | 2026-08-29 | `OptimizationRun` là immutable audit/evidence record cho một lần gọi verified recommendation; `VerifiedOffer` liên kết run nhưng engine M3 và `VerifiedOffer` vẫn là source of truth cho feasibility/offer | Cần giải thích input, snapshot, solver outcome và KPI mà không dựng optimizer thứ hai hoặc để frontend tự suy luận utilization | ACTIVE |
| D-024 | 2026-08-29 | Notification mutation nhận fact/evidence bundle từ domain; optional LLM chỉ được render lại khi bảo toàn literal facts, nếu không deterministic fallback | Ngăn LLM tạo thời gian, giá, nguyên nhân hoặc state không có evidence; dedupe vẫn thuộc persistence service | ACTIVE |
| D-025 | 2026-08-29 | `OptimizationRun` chỉ được đánh dấu `succeeded` trong cùng transaction với `VerifiedOffer`; failure audit dùng transaction độc lập sau rollback | Ngăn audit báo thành công khi offer rollback, vẫn giữ evidence cho infeasible/unresolved/failure | ACTIVE |
| D-026 | 2026-08-29 | Thay phần free-form rendering của D-024 bằng template selection giới hạn; backend sở hữu toàn bộ title/content/fact interpolation, provider chỉ chọn presentation hợp lệ | Literal-presence không chứng minh absence của claim mới; contract mới loại bỏ khả năng LLM thêm giá, ETA, ưu đãi, trạm, nguyên nhân hoặc action | ACTIVE |
| D-027 | 2026-08-30 | Giữ `StationService.provision()` cho API đơn trạm; bulk demo path dùng chung canonical validation/row builders rồi prefetch và multi-row insert theo batch | Loại round-trip/reload tăng theo từng station mà không tạo service/domain/source of truth cạnh tranh; link discovery và operational equipment vẫn commit atomically | ACTIVE |
| D-028 | 2026-08-30 | M13B chỉ cutover sau offline aggregate data gate; public runtime giữ known-good image + rollback RDS và guarded cutover phải có rollback trap | Không để lỗi harness/import/provision làm gián đoạn demo đang phục vụ; success chỉ được công nhận sau health/readiness/Alembic/API smoke trên target | ACTIVE |
| D-029 | 2026-08-30 | Driver form và chat cùng tạo canonical `ChargingRequest`; form chỉ compose API hiện hữu và geocoder proposal phải được người dùng xác nhận | Đóng W-045 mà không tạo model/endpoint/optimizer thứ hai; backend tiếp tục sở hữu validation, feasibility và state transition | ACTIVE |
| D-030 | 2026-08-30 | Operator demo account được tạo qua public registration rồi nâng role bằng `UserService.admin_update` trong explicit committed transaction và đọc lại bằng session mới | Có live cross-role evidence mà không dùng SQL, hard-code credential hoặc assertion in-memory có thể rollback giả | ACTIVE |
| D-031 | 2026-08-30 | Driver form gọi authenticated `/geocoding/forward`; route chỉ điều phối `GeocodingService` hiện hữu và trả kết quả để người dùng xác nhận | Giữ Mapbox server credential ở backend, không tạo geocoder thứ hai hoặc để browser gọi provider trực tiếp; chat vẫn dùng cùng service | ACTIVE |

D-004 được giữ nguyên để bảo toàn lịch sử quyết định. Từ ngày 2026-08-29, D-008 có hiệu lực cao hơn và cấm import toàn bộ registry trực tiếp vào `ChargingStation`.
D-013 mở ngoại lệ có kiểm soát cho demo/staging: được bulk-materialize toàn bộ registry sang operational projection bằng profile deterministic. Ngoại lệ này không áp dụng cho production real-data mode.

---

## 11. Discovered Work

Mọi phát hiện mới phải thêm vào bảng này trước khi mở rộng scope.

| ID | Phát hiện | Ảnh hưởng | Phase đề xuất | Trạng thái |
|---|---|---|---|---|
| W-001 | Worker hiện có thể tự điền `plugged_at` khi slot đến hạn | Có thể coi no-show là đã cắm sạc | M8 | RESOLVED — D-022, worker chỉ activate session đã check-in |
| W-002 | Confirmed schedule có session tạo trước nên expiry theo “không có session” không bắt được no-show | Giữ tài nguyên quá lâu | M8 | RESOLVED — hold query xét `plugged_at`, không xét session existence |
| W-003 | Registry runtime gắn CCS2 bằng provenance mô phỏng | Demo solver chỉ được dùng qua versioned capability snapshot; không được làm mất provenance hoặc coi là external verified equipment | M4/M5 | RESOLVED_M4 |
| W-004 | Background loop nằm trong FastAPI lifespan | Có thể chạy trùng khi scale nhiều process | M14 | DEFERRED |
| W-005 | `GET /stations` trả toàn bộ nested station design, không limit/cursor | Payload và ORM load tăng tuyến tính theo mạng lưới | M5/M6 | MITIGATED_M5_M6 — network views không còn gọi endpoint này; endpoint legacy chỉ còn cho luồng CRUD không-network |
| W-006 | Driver polling full stations 10 giây; Operator polling full stations 5 giây | Tải lặp trên DB/API/browser | M6 | RESOLVED |
| W-007 | `MapPicker` tạo DOM marker cho từng station và rebuild tập marker | Main-thread/DOM lag mạnh với registry lớn | M6 | RESOLVED |
| W-008 | `/stations/nearby` đọc toàn bộ active station rồi route mọi candidate | DB/Python/routing fan-out không kiểm soát | M5 | RESOLVED |
| W-009 | Raw source 19.181 dòng có `U+2028` và license unknown | Parser có thể sai số dòng; production publication chưa đủ điều kiện | M4/M13 | OPEN |
| W-010 | Catalog reference và migration dùng identity/spec khác nhau | Duplicate model hoặc overwrite semantic version | M2 | RESOLVED |
| W-011 | `LEGACY-SITE` có thể active nhưng không connector trên fresh DB | Health xanh nhưng verified decision không thể phục vụ | M3 | RESOLVED |
| W-012 | Baseline agent test dùng deadline thời gian cố định | Full suite hỏng theo thời điểm chạy | M0 | RESOLVED |
| W-013 | `AGENTS.md` tham chiếu `CONTRIBUTING.md`, PRODUCT_SPEC/M1 và `.codex-local/*` nhưng các file này không tồn tại trong worktree `final` | Không thể đối chiếu milestone phụ theo hướng dẫn cũ; execution spec hiện tại phải là phạm vi điều hành trực tiếp của phiên | M0 | OPEN |
| W-014 | Baseline `mypy src` có 57 lỗi/25 file và `ruff format --check src tests` muốn format 95 file | Đã cô lập khỏi patch M0–M3; owner là repository maintenance backlog trước M15, không mở rộng refactor trong phiên này | M0/M15 | ACCEPTED_BASELINE |
| W-015 | `npm ci` báo 2 dependency vulnerability mức high | Cần security triage độc lập; không dùng `npm audit fix --force` trong phase nền tảng | M0/M13 | OPEN |
| W-016 | `data/reference/README.md` mô tả `VehicleCatalog`/`TariffProvider` không tồn tại trong `final`, còn importer cũ dùng reference ID làm identity PostgreSQL riêng | Tài liệu authority sai và importer có thể tạo semantic duplicate thay vì dùng canonical migration identity | M2 | RESOLVED |
| W-017 | CI áp dụng migration trên PostgreSQL fresh nhưng không assert trạng thái `LEGACY-SITE` hoặc business readiness sau bootstrap | Regression có thể làm fresh DB báo vận hành dù không có connector | M3 | RESOLVED |
| W-018 | `alembic upgrade head --sql` trên Windows console `cp1252` lỗi khi render literal tiếng Việt từ migration lịch sử | Offline chain check cần chạy với `PYTHONIOENCODING=utf-8`; không ảnh hưởng PostgreSQL online/CI Linux | M3 | ACCEPTED_ENVIRONMENT |
| W-019 | `ruff check scripts` có 7 lỗi baseline trong các logging helper ngoài product runtime | Không liên quan M0–M3; giữ lint phase ở `src`, `tests` và scripts/migration đã sửa để tránh refactor tooling ngoài phạm vi | M0/M15 | ACCEPTED_BASELINE |
| W-020 | `seed_demo_network()` tin tham số `environment` của caller trước `settings.app_env` | Caller có thể truyền `testing` để bypass production guard | M3 closeout | RESOLVED |
| W-021 | Raw source không nằm tại đường dẫn đã ghi `source/clean_supply.csv` mà nằm tại `source/interim/clean_supply.csv` | Import M4 sẽ fail nếu dùng path cũ; file thực tế vẫn có checksum kỳ vọng | M4 | RESOLVED_PATH |
| W-022 | 13.174 record AC-only phải dùng AC profile theo M4/D-013 nhưng verified engine M1 chỉ nhận CCS2/CHADEMO | Nếu giữ nguyên engine thì phần lớn registry không thể tham gia verified demo; nếu map sang CCS2 thì vi phạm canonical connector contract | M4/M5 | RESOLVED_BY_D014 |
| W-023 | `RoutingService` đổi Mapbox failure/null thành straight-line distance và giả định tốc độ 30 km/h | API/agent có thể trình bày khoảng cách đường bộ và ETA không có provider evidence | M5 | RESOLVED |
| W-024 | `PostgreSQLVerifiedStateAdapter` load và gửi toàn bộ operational station tương thích sang Mapbox trước khi áp dụng adaptive candidate limit | Routing fan-out tăng theo network và vi phạm top-N preselect khi bulk demo provisioning 19.181 record | M5 | RESOLVED |
| W-025 | Operator station page dùng cùng full nested `/stations` response cho cả network map và CRUD detail | Không thể bỏ full-load nếu không tách viewport discovery khỏi lazy operational detail | M6 | RESOLVED |
| W-026 | Discovery projection không có live connector telemetry và repository chưa có status-delta endpoint chuyên biệt | Không được tô marker như live availability hoặc reload static catalog để giả lập realtime; nếu cần status delta toàn mạng phải thiết kế cùng telemetry worker/outbox | M6/M14 | ACCEPTED_M6 — nhãn map trung thực, discovery refresh theo viewport; chỉ session/schedule hiện có được polling |
| W-027 | `Vehicle` và `ChargingRequest` runtime hiện chỉ truyền connector/power ưu tiên vào verified flow dù `VehicleModel` có nhiều connector | Xe Type 2 + CCS2 bị loại khỏi toàn bộ AC-only/fallback registry khi preferred snapshot là CCS2; kết quả không tái lập nếu đọc catalog mutable về sau | M4–M6 closeout | RESOLVED — D-019, migration `f03600000007` |
| W-028 | Alembic và import/provision CLI dùng `asyncio.run()` với psycopg async trên Windows nhưng không chọn selector event loop | Fresh PostgreSQL migration/import command lỗi `Psycopg cannot use the 'ProactorEventLoop'` dù Docker database hoạt động | M4–M6 closeout | RESOLVED — selector policy chỉ tại async CLI/migration boundaries |
| W-029 | Discovery schema lưu tọa độ ở scale 6 nhưng raw source có một record dùng scale 7 (`vn-c-dni10724`) | PostgreSQL làm tròn tọa độ, khiến lần import thứ hai báo `1 conflicted` dù checksum không đổi | M4–M6 closeout | RESOLVED — migration `f03600000008` khôi phục từ `raw_payload` |
| W-030 | Operational `ChargingStation` contract chỉ nhận tọa độ scale 6 trong khi discovery projection phải giữ scale 7 của raw source | Full provisioning dừng tại `vn-c-dni10724` sau 18.000 record; cần phép chiếu deterministic có provenance, không được sửa raw field | M4–M6 closeout | RESOLVED — D-020 |
| W-031 | Charger telemetry chỉ có `measured_at`/raw payload, chưa có source event identity/received time; ingest luôn cập nhật charger trước khi xét ordering và session tick rollback observation khi meter regression | Retry có thể lặp transition, event cũ làm lùi fault/recovery/current power, observation không hợp lệ mất audit | M7 | RESOLVED — D-021, migration `f03600000009` |
| W-032 | Fresh PostgreSQL 16 migration thất bại tại `f03600000005` vì `e9b1c3d5f7a9` thêm enum `station_status.busy` nhưng giá trị mới bị dùng trong cùng outer Alembic transaction | Release-candidate fresh schema không thể tạo dù database đã migrate từng giai đoạn có thể không gặp lỗi | M8 closeout | RESOLVED — enum DDL dùng Alembic autocommit block; fresh PostgreSQL 16 pass |
| W-033 | Alembic offline SQL trên Windows console mặc định `cp1252` không xuất được literal tiếng Việt từ migration legacy | Offline gate fail do output encoding dù online PostgreSQL migration hợp lệ | M8 closeout | RESOLVED_OPERATIONALLY — chạy gate với `PYTHONUTF8=1`; không sửa literal migration lịch sử |
| W-034 | M11 normalizer có thể lấy số model/SoC/kWh đứng trước biểu thức thời gian làm giờ | Deadline sai nhưng có vẻ hợp lệ | M11 review | RESOLVED — structured time grammar, regression và node test |
| W-035 | M10 renderer chỉ kiểm tra literal fact xuất hiện, không thể phát hiện claim nghiệp vụ được LLM thêm vào | Notification có thể bịa ưu đãi/nguyên nhân/hành động | M10 review | RESOLVED — LLM chỉ chọn backend template; không trả content tự do |
| W-036 | M9 finish durable `succeeded` trước commit transaction offer | Audit có thể báo thành công khi `VerifiedOffer` rollback | M9 review | RESOLVED — success finish dùng business transaction, failure giữ durable audit |
| W-037 | Password input và nút visibility cùng trong `label` | Accessible name của input bị mơ hồ, Playwright không chọn được duy nhất | M12 review | RESOLVED — markup tách label/input, E2E xác nhận một control được `getByLabel("Mật khẩu")` chọn |
| W-038 | `ruff check src tests migrations scripts` chạm migration/script lịch sử có 28 lỗi style/import từ trước M9–M12 | Full-repository Ruff không phản ánh chất lượng thay đổi M9–M12 và sẽ buộc sửa lịch sử ngoài scope | M12 closeout | OPEN — `ruff check src tests` pass; nợ lịch sử để xử lý trong maintenance riêng |
| W-039 | Spec ghi raw CSV tại `source/clean_supply.csv`, nhưng filesystem hiện có file tại `source/interim/clean_supply.csv` | Benchmark/import có thể dùng nhầm hoặc không tìm thấy source nếu hard-code đường dẫn tài liệu | M13A preflight | RESOLVED — harness nhận source path CLI, benchmark dùng file thực và checksum xác minh |
| W-040 | Chạy PostgreSQL async test trực tiếp bằng pytest trên Windows có thể dùng `ProactorEventLoop`, psycopg từ chối connection | PostgreSQL test fail trước query dù container/schema hợp lệ | M13A validation | RESOLVED_OPERATIONALLY — bootstrap `WindowsSelectorEventLoopPolicy` trước PostgreSQL test command; không đổi application behavior |
| W-041 | PostgreSQL query-plan test EXPLAIN một `snapshot_id` ngẫu nhiên không tồn tại; planner hợp lệ chọn scan rỗng thay vì range index | Gate index fail dù `EXPLAIN ANALYZE` trên snapshot import thật dùng `ix_discovery_snapshot_latitude_id` | M13A validation | RESOLVED — PostgreSQL test tạo snapshot 1.000 row thật, `ANALYZE` và EXPLAIN đúng fixture; benchmark full cũng lưu plan snapshot import thật |
| W-042 | Model `PricingPolicy` khai báo check constraint cho giá điện không âm và version dương nhưng migration lịch sử không có hai constraint này | ORM metadata và fresh PostgreSQL schema lệch nhau; bulk path vẫn chỉ sinh canonical pricing backend-owned nhưng database chưa tự chặn mọi writer ngoài luồng | M15/schema maintenance | OPEN — ghi nhận trong M13A.1, không mở corrective migration ngoài scope tối ưu provisioning |
| W-043 | M13B aggregate harness ban đầu assert typo `invalid_station_metata`; harness kế tiếp chưa bootstrap `/app` vào `sys.path` | Validation command fail dù dữ liệu đã import/provision đúng; nếu dùng `.get(..., 0)` có thể biến missing evidence thành pass giả | M13B | RESOLVED — dùng canonical key `invalid_station_metadata`, required-key hard fail và aggregate command `c514e045-e75f-4adb-83cc-92c6af4ad8ae` pass |
| W-044 | Rollback RDS, manual snapshot và image cũ được giữ sau successful cutover | Bảo toàn rollback nhưng tiếp tục phát sinh compute/storage cost cho đến khi owner phê duyệt cleanup | M13B operations | OPEN — deletion protection giữ nguyên; không cleanup trong phase này |
| W-045 | Frontend feature hiện không có form tạo `ChargingRequest`; chỉ `ChatWidget` có thể tạo yêu cầu qua hội thoại | Không thể chứng minh story “form và hội thoại cùng tạo một charging request thống nhất” hoặc screenshot Driver nhập nhu cầu bằng form mà không bổ sung interaction sản phẩm mới | M15 validation | RESOLVED — D-029; canonical form/component/API/E2E và live staging flow pass |
| W-046 | Next.js API proxy chuyển nguyên `Accept-Encoding` của Chromium (có `zstd`) sang Caddy nhưng xóa `Content-Encoding` ở response | Response đăng ký live có body zstd chưa decode nhưng bị trình duyệt hiểu là JSON thô, làm auth E2E hỏng dù backend trả hợp lệ | M15 validation | RESOLVED — proxy không forward browser encoding negotiation; unit regression và AWS live registration pass |
| W-047 | Viewport/stale request bị abort đúng contract nhưng Next dev proxy ghi `ResponseAborted` như error | Tạo noise trong local/staging observability dù UI giữ đúng state và E2E pass | Proxy observability follow-up | OPEN — không thay abort semantics trong M15 closeout |
| W-048 | Operator primary dashboard còn nhãn/kỹ thuật tiếng Anh như `LIVE OPERATIONS`, `OPTIMIZATION RUNS`, raw trigger/status/method | Demo không đạt tiêu chí copy tiếng Việt và làm lộ technical clutter ở màn hình chính | M15 validation | RESOLVED — primary copy, role, trigger, status và decision method đã dùng nhãn tiếng Việt; frontend regression/E2E pass |
| W-049 | Không có staging Operator credential được phép dùng trong phiên và không được đọc secret hay tạo role bằng SQL/service bypass | Không thể chứng minh live rằng request Driver vừa tạo xuất hiện trong Operator; evidence Operator/KPI hiện là provider-isolated fixture, dù API/domain regression pass | M15 validation | RESOLVED — D-030; ephemeral account, persisted role verification và live Driver → Operator flow pass |
| W-050 | One-off Operator harness đọc user trước `admin_update`, khiến SQLAlchemy mở transaction ngầm; assertion thấy role in-memory nhưng session close rollback | Có thể báo bootstrap thành công giả và login vẫn nhận role resident | M15 closeout | RESOLVED — explicit outer `session.begin()` và verify bằng session mới |
| W-051 | Durable latest request trong form hiển thị raw status `charging` | Primary Driver UI trộn enum tiếng Anh/kỹ thuật dù domain state đúng | M15 closeout | RESOLVED — dùng presentation status labels, component test và manual browser pass |
| W-052 | Driver form gọi trực tiếp Mapbox geocoding từ browser và modal chưa có lifecycle focus/scroll hoàn chỉnh; người dùng chưa có xe thấy select trống | Server credential boundary, accessibility và continuation sau tạo xe không đạt release-safety expectation | M15 release safety quick-fix | RESOLVED — authenticated `GeocodingService` boundary, vehicle continuation và modal focus/scroll lifecycle đã có regression coverage |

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

### 2026-08-29 — Planning review — Hiệu chỉnh theo kiến trúc `final` và data scale

- Base commit: `origin/final 75c590f`.
- Branch/worktree: `final` tại `D:\Vin\PRJ\P-036-final-plan`.
- Trạng thái đầu phiên: worktree sạch; có backup lịch sử tại `stash@{0}`.
- Phạm vi thực hiện: review read-only code connector/catalog/bootstrap/station API/frontend map; chỉ sửa execution spec, chưa sửa product code.
- Migration: không chạy; Alembic head quan sát được là `f03600000004`.
- Test đã chạy trên clean baseline: backend full suite với test environment cục bộ.
- Kết quả: `588 passed, 1 failed`; lỗi còn lại là test agent phụ thuộc deadline cố định.
- Phát hiện mới: full station load/polling/DOM marker, all-station nearby scan, registry 19.181 dòng, simulated connector provenance, catalog identity conflict và connectorless bootstrap.
- Quyết định mới/thay đổi: D-007 đến D-013; D-008 thay thế D-004 và D-013 mở ngoại lệ bulk provisioning riêng cho demo/staging.
- Rủi ro còn lại: license dataset chưa xác định; chưa benchmark frontend/API với 19.181 dòng; chưa triển khai code.
- Commit: chưa commit.
- Trạng thái cuối phiên: `PLAN_REVIEWED — IMPLEMENTATION_NOT_STARTED`.

### 2026-08-29 — Phase M0 — Baseline và deterministic time test

- Base commit: product baseline `final 75c590f`; execution-plan snapshot `e795317`.
- Branch/worktree: `feature/m0-m3-foundations` tại `D:\Vin\PRJ\P-036-final-plan`.
- Trạng thái đầu phiên: sạch sau khi bảo toàn execution spec review bằng commit riêng.
- Phạm vi thực hiện: cố định clock của test agent bị phụ thuộc ngày chạy; xác minh backend, Ruff, mypy, frontend test/build và Alembic head; không đổi production behavior.
- Test đã chạy: agent planning `39 passed`; backend full suite `589 passed`; Ruff lint toàn repo pass; Ruff format file thay đổi pass; frontend Vitest `13 passed`; Next.js production build pass; Alembic một head `f03600000004`; OpenAPI baseline chỉ có `/` và `/health` ở system surface trước M3.
- Baseline debt đã cô lập: Ruff format toàn repo muốn format 95 file; mypy 1.14.1 báo 57 lỗi trong 25 file; npm audit báo 2 vulnerability mức high. Các lỗi này không phát sinh từ patch M0 và được ghi W-014/W-015.
- Discrepancy trước sửa: W-013 đến W-015; backend baseline xác nhận đúng `588 passed, 1 failed`, lỗi duy nhất tại `test_pending_charging_follow_up_repairs_mismatched_capability`.
- Migration: không.
- Commit: `test(agent): freeze planner deadline regression clock`.
- Trạng thái cuối phiên: `COMPLETED`; đủ điều kiện chuyển M1 vì lỗi upstream format/type-check đã được cô lập và có follow-up owner tại W-014.

### 2026-08-29 — Phase M1 — Canonical connector boundary

- Base commit: `ba67bb6`.
- Branch/worktree: `feature/m0-m3-foundations`.
- Trạng thái đầu phiên: sạch; `src/optimization` không tồn tại.
- Phạm vi thực hiện: canonical enum/normalizer trung lập, typed verified adapter, API/catalog/reference normalization, pre-validation charger mix và vehicle fast-charge snapshot; không tạo generic optimizer.
- Code `final` đã audit trước `developer1`: DB enum nằm trong charger model; catalog dùng string tự do; mapping CCS2/CHADEMO lặp ở state/verified service; station provision tra charger type sau khi đã tạo station trong unit of work; vehicle snapshot hard-code CCS2.
- File đã sửa/thêm: `src/core/connectors.py`, `src/integrations/connectors.py`, DB models/schemas/catalog services, verified state/decision adapters, station/vehicle/session services, reference boundary và connector tests.
- Kết quả: canonical persistence/API values vẫn là lowercase; chỉ CCS2/CHADEMO map sang verified enum; Type 2/GB-T/Other trả `verified_connector_unsupported`; station mix được resolve/validate toàn bộ trước create; vehicle snapshot chọn capability verified thực sự được model khai báo.
- Test đã chạy: connector unit `25 passed`; verified/runtime/agent regression `409 passed`; backend full suite `614 passed`; Ruff lint toàn repo pass; mypy isolated cho hai module mới pass với `--follow-imports=skip`.
- Formatter: module/test mới đạt; 10 file legacy thuộc baseline format debt W-014 vẫn sẽ bị Ruff reformat toàn file nên không tạo diff cơ học.
- Migration: không; persistence enum name/value không đổi và Alembic vẫn một head.
- Commit: `feat(connectors): enforce canonical verified connector boundary`.
- Trạng thái cuối phiên: `COMPLETED`.

### 2026-08-29 — Phase M2 — Catalog governance và importer an toàn

- Base commit: `d312a57`.
- Branch/worktree: `feature/m0-m3-foundations`.
- Trạng thái đầu phiên: sạch.
- Phạm vi thực hiện: canonical reference-ID mapping, immutable published versions, authority/conflict policy, dry-run report, tariff station-code normalization và idempotency tests; không tạo charger template.
- Đối chiếu thực tế: `VF7_PLUS` migration `70/7.2/110` khác reference simulated `75.3/11/150`; `VF9_ECO` migration `106/11/250` và `VF9_PLUS` `123/11/300` khác reference simulated `92/11/150`; các conflict này phải skip/report. `VF8_ECO` reference có PUBLIC_SOURCE đầy đủ và khác DC 149 so với migration 150 nên đủ điều kiện tạo version mới.
- Discrepancy W-016: README cũ nói tới `VehicleCatalog`/`TariffProvider` không tồn tại; đã sửa để PostgreSQL `vehicle_models` là runtime authority duy nhất và JSON chỉ là governed import manifest.
- File đã sửa/thêm: `scripts/import_reference_data.py`, `tests/test_import_reference_data.py`, `data/reference/README.md` và execution spec.
- Kết quả: mọi reference ID map sang canonical migration code; technical values/connector được validate trước DB mutation; published spec không bị overwrite; authoritative change tạo version mới; conflict simulated/không đủ authority chỉ report; report có dataset checksum/provenance; tariff override dùng station code chuẩn hóa; importer không tạo charger template.
- Idempotency: lượt đầu `created=0, unchanged=4, versioned=1, conflict=5, skipped=0`; lượt hai `created=0, unchanged=5, versioned=0, conflict=5, skipped=0`; model count chỉ tăng một lần cho `VF8_ECO` version 2. `VF7_PLUS`, `VF9_ECO`, `VF9_PLUS` simulated conflicts không được publish.
- Test đã chạy: M2 importer `7 passed`; backend full suite `621 passed`; Ruff lint `src`, `tests` và importer pass; Ruff format hai file Python M2 pass; mypy isolated importer pass; `git diff --check` pass.
- Migration: không; dùng version/status và FK hiện có. Alembic vẫn một head `f03600000004`.
- Commit: `fix(catalog): govern canonical versioned reference imports`.
- Trạng thái cuối phiên: `COMPLETED`.

### 2026-08-29 — Phase M3 — Truthful bootstrap và business readiness

- Base commit: `1d80538`.
- Branch/worktree: `feature/m0-m3-foundations`.
- Trạng thái đầu phiên: sạch; Alembic có một head `f03600000004`.
- Phạm vi thực hiện: corrective migration connectorless `LEGACY-SITE`, readiness service/API, demo seed command riêng và bootstrap/readiness tests; giữ Docker/ECS liveness tại `/health`.
- Đối chiếu thực tế: `d4f6a8b1c2e3` luôn insert `LEGACY-SITE` với status `active`; trên fresh schema không có legacy `chargers`, nên câu `INSERT ... SELECT FROM chargers` tạo 0 connector. CI có PostgreSQL fresh nhưng chưa assert invariant này (W-017). Repository chưa có demo seed command hoặc `/readiness`.
- File đã sửa/thêm: migration `f03600000005`, readiness route/schema/service, verified connector support set, `scripts/seed_demo_network.py`, README, CI fresh-schema gate và ba nhóm test M3.
- Kết quả migration: chỉ chuyển `LEGACY-SITE` active/busy sang inactive khi không tồn tại physical connector; không insert station/charger/connector. Offline PostgreSQL chain tới một head `f03600000005` pass với UTF-8 console; không chạy migration trên database người dùng.
- Kết quả readiness: `/health` vẫn luôn là process liveness; `/readiness` trả `database_unavailable`, `no_operational_station`, `no_connector`, `no_verified_engine_supported_connector` hoặc `ready` cùng count/message rõ ràng. Dockerfile và deploy Compose vẫn probe `/health`.
- Kết quả demo seed: command opt-in, idempotent, chỉ chạy development/testing, gắn `P036_SIMULATED`, dùng chính xác published template `VF_DC_60_2` version 1 và không tạo/suy diễn charger template.
- Test đã chạy: M3 + connector focused `34 passed, 1 skipped`; backend full `630 passed, 1 skipped, 1 warning`; skip là PostgreSQL fresh assertion vì Docker daemon local không chạy, test đã được bật bằng `P036_TEST_MIGRATED_DATABASE=1` trên CI PostgreSQL cô lập. Ruff scope `src`, `tests`, importer/seed và migration M3 pass; mypy isolated 5 file pass; formatter file M3 pass; frontend `13 passed`, ESLint pass, production build pass; `git diff --check` pass.
- Baseline/debt mới: offline Alembic Windows cần `PYTHONIOENCODING=utf-8` (W-018); full `ruff check scripts` còn 7 lỗi ở logging helper ngoài scope (W-019).
- Ràng buộc môi trường: không kết nối/migrate database người dùng, không seed demo thật và không chạy CI remote.
- Commit: `feat(bootstrap): expose truthful network readiness`.
- Trạng thái cuối phiên: `COMPLETED`; dừng trước M4.

### 2026-08-29 — Phase M3 closeout — Production seed guard và CI trigger

- Base commit: `4835291`.
- Branch/worktree: `feature/m0-m3-foundations`.
- Trạng thái đầu phiên: sạch; Alembic có một head `f03600000005`.
- Discrepancy W-020: function seed ưu tiên caller-provided `environment`, trái invariant production phải block tuyệt đối.
- Discrepancy W-021: raw source thực tế tại `D:\Vin\PRJ\P-036-location\.cache\vgreen\source\interim\clean_supply.csv`; SHA-256 thực tế khớp `703BAD238075C3620E3E368065B0721CF85ED1907F6CCCC77166211B420CE953`.
- Phạm vi thực hiện: khóa guard theo runtime settings, thêm regression bypass test và mở CI pull request cho `main`/`final`; chưa bắt đầu implementation M4.
- File đã sửa: `scripts/seed_demo_network.py`, `tests/test_demo_seed.py`, `.github/workflows/ci.yml` và execution spec.
- Kết quả: runtime `settings.app_env=production` luôn chặn trước mọi DB query dù caller truyền `environment=testing`; CI pull request chạy cho cả `main` và `final`.
- Test đã chạy: demo seed focused `3 passed, 1 warning`; Ruff lint/format hai file Python pass; `git diff --check` pass.
- Commit: `fix(bootstrap): enforce production seed guard`.
- Trạng thái cuối phiên: `COMPLETED`; đủ gate để bắt đầu M4.

### 2026-08-29 — Phase M4 — Discovery read model và deterministic demo capability

- Base commit: `4e7c039`.
- Branch/worktree: `feature/m0-m3-foundations` tại `D:\Vin\PRJ\P-036-final-plan`.
- Trạng thái đầu phiên: sạch; Alembic có một head `f03600000005`.
- Đối chiếu raw: đường dẫn thực tế là `D:\Vin\PRJ\P-036-location\.cache\vgreen\source\interim\clean_supply.csv`; parser streaming với `newline=""` đọc 19.181 record, 19.181 identity duy nhất, 0 tọa độ lỗi, 13.174 AC, 3.541 DC, 2.309 mixed, 157 thiếu power và ba ký tự `U+2028`; checksum SHA-256 khớp `703BAD238075C3620E3E368065B0721CF85ED1907F6CCCC77166211B420CE953`.
- Discrepancy W-022: rule AC-only → AC và yêu cầu mọi record tham gia demo không thể đạt nếu verified engine tiếp tục chỉ nhận CCS2/CHADEMO.
- Quyết định mới/thay đổi: D-014 cho phép exact Type 2 mathematical verification trên demo capability snapshot; không suy diễn hoặc map sang CCS2, không thay đổi policy GB/T/Other.
- Phạm vi thực hiện: additive discovery schema, importer streaming/idempotent, profile versioned, bulk demo provisioning opt-in theo batch, exact Type 2 verified mathematical support và test parser/model/import/provision/migration; không chạy migration/import trên database người dùng.
- File đã sửa/thêm: `src/db/models/station_discovery.py`, migration `f03600000006`, discovery importer/provisioning services và commands, connector/vehicle/readiness integration, README, tests và execution spec.
- Capability profile `p036-demo-capability-v1`: AC-only dùng published `VF_AC_11_2`/Type 2/22 kW aggregate; DC dùng published `VF_DC_60_2`/CCS2/120 kW aggregate; mixed dùng cả hai/142 kW; missing-power dùng conservative configured AC fallback 22 kW. Raw power/connector labels không bị sửa và generated equipment luôn có `external_equipment_verified=false`.
- Kết quả raw dry-run: `total=19181`, `valid=19181`, `rejected=0`, checksum khớp; profile counts `ac_only=13174`, `dc=3541`, `mixed=2309`, `missing_power_fallback=157`.
- Import/provisioning: snapshot identity gồm dataset version, checksum và capability profile version; record ID deterministic; rerun cùng snapshot no-op; conflicting content không ghi đè; provisioning dùng idempotency key theo discovery/profile, validate template trước mutation, commit tối đa 500 record/batch và runtime production không thể bị caller bypass.
- Migration: offline PostgreSQL chain pass; một head `f03600000006`; không kết nối database người dùng. PostgreSQL JSONB/GIN/idempotency integration test được gắn vào isolated migrated CI database và skip local khi không có service.
- Test đã chạy: M4/connector/readiness/optimizer focused `76 passed`; backend full `642 passed, 2 skipped, 1 warning`; hai skip là isolated PostgreSQL fresh-schema tests chỉ bật trong CI. Ruff lint scope thay đổi pass; Ruff format file mới pass; mypy isolated 5 file pass; `git diff --check` pass.
- Rủi ro còn lại: license raw source vẫn chưa xác định (W-009/M13); chưa chạy import/provisioning mutation hoặc benchmark 19.181 record trên PostgreSQL thật; query path và query plan thuộc M5.
- Trạng thái cuối phiên: `COMPLETED`; đủ gate để bắt đầu M5.

### 2026-08-29 — Phase M5 — Spatial discovery API và routing limit

- Base commit: `2187cc8`.
- Branch/worktree: `feature/m0-m3-foundations`.
- Trạng thái đầu phiên: sạch; Alembic có một head `f03600000006`.
- Đối chiếu thực tế: chưa có discovery route/repository/schema; `/stations/nearby` dùng `list_all_designs`; verified state adapter route toàn bộ station tương thích trước adaptive limit; routing fallback dựng distance/ETA từ đường thẳng.
- Phát hiện mới: W-023 và W-024.
- Quyết định mới/thay đổi: D-015 chọn indexed bbox/range + exact SQL Haversine, không thêm PostGIS; hard routing shortlist tối đa 24.
- Phạm vi dự kiến: discovery viewport/radius list + cursor + detail + summary, DB spatial preselect, bounded operational/verified routing và truthful provider failure; chưa sửa frontend M6.
- File đã sửa/thêm: discovery route/schema/service/repository, reusable SQL spatial expressions, operational station spatial preselect, verified state/routing/agent failure handling, README, tests và execution spec; không thêm migration/PostGIS.
- API contract: `GET /station-discovery` bắt buộc bbox hoặc center/radius, hard limit 250, stable UUID cursor gắn snapshot+filter, filter connector/capability/status và projection nhẹ; `/{station_id}` lazy-load detail; `/summary` aggregate trong DB cho operator.
- Spatial/routing: B-tree latitude/longitude preselect chạy trong PostgreSQL, radius dùng exact SQL Haversine sau bbox; `/stations/nearby` và verified state không còn `list_all_designs`, chỉ route tối đa `routing_candidate_limit=24`; preferred station được ưu tiên trong bounded query.
- Provider failure: Mapbox null/error trả `source=unavailable`, `reason_code`, distance/ETA null; verified flow dừng với lỗi evidence rõ ràng và agent không trình bày khoảng cách giả.
- Query plan: PostgreSQL SQL compile xác nhận latitude/longitude `BETWEEN`, exact `asin/least`, JSONB `@>` và server limit; isolated migrated CI có `EXPLAIN` assertion cho một trong hai range index. Local không có Docker/PostgreSQL daemon nên query-plan test skip; không kết nối database người dùng.
- Test đã chạy: M5 focused `11 passed, 1 skipped`; agents affected `81 passed, 1 skipped`; backend full `650 passed, 3 skipped, 1 warning`; ba skip là fresh-schema/import/query-plan PostgreSQL tests chỉ bật trên isolated CI. Ruff toàn `src/tests` pass; mypy isolated 7 module pass; `git diff --check` pass; Alembic vẫn một head `f03600000006`.
- Rủi ro còn lại: chưa đo latency/query plan với registry đã import trên PostgreSQL thật (benchmark đầy đủ thuộc M13); legacy `/stations` full endpoint vẫn tồn tại cho CRUD nhưng M6 phải loại khỏi Driver/Operator network views.
- Trạng thái cuối phiên: `COMPLETED`; đủ gate để bắt đầu M6.

### 2026-08-29 — Phase M6 — Frontend viewport map và clustering

- Base commit: `ea986fa`.
- Branch/worktree: `feature/m0-m3-foundations`.
- Trạng thái đầu phiên: sạch; frontend baseline dùng Driver full `/stations` poll 10 giây, Operator full `/stations` poll 5 giây và `MapPicker` tạo một DOM `Marker` cho mỗi station.
- Phát hiện mới: W-025.
- Quyết định mới/thay đổi: D-016 tách discovery viewport projection khỏi operational detail/CRUD lazy-load.
- Phạm vi dự kiến: API client + viewport request coordinator/hook, debounce/abort/stale guard, Mapbox GeoJSON clustering, Driver/Operator migration, static summary/live-only polling và frontend component/helper tests; không mở rộng worker/outbox.
- Phát hiện bổ sung: W-026; discovery projection không chứa live connector telemetry, vì vậy map không được trình bày màu như availability realtime và không tạo polling catalog thay thế.
- Quyết định bổ sung: D-017 giữ realtime M6 ở session/schedule hiện hữu; discovery refresh theo viewport, summary chỉ tải khi vào trang hoặc làm mới thủ công.
- File đã sửa/thêm: API domain client; viewport coordinator và `useStationDiscovery`; Driver dashboard; Operator overview/station map; `MapPicker`; map legend CSS; frontend tests và execution spec.
- Frontend behavior: viewport request debounce 250 ms, abort request cũ và generation guard chống stale write; list page hard-limit 250 từ M5; detail/recommendation lazy-load theo operational ID; Mapbox dùng một clustered GeoJSON source, chỉ còn hai `Marker` riêng cho current location và selected station.
- Operator behavior: network KPI lấy từ `/station-discovery/summary`; map/cards dùng viewport projection; CRUD detail chỉ tải khi chọn station đã provision; discovery-only record ở chế độ read-only. Poll 5 giây chỉ còn sessions/schedules, không tải lại static catalog.
- Test đã chạy: focused station discovery `7 passed`; frontend full `3 files, 20 passed`; ESLint pass; production build pass; backend full `650 passed, 3 skipped, 1 warning`; Ruff chuẩn repository `src/tests` pass. `mypy src` không cho kết quả vì mypy 1.14.1 gặp internal error trong dependency `transformers.models.dia.processing_dia`, thuộc baseline W-014 và không phát sinh từ frontend patch.
- Kiểm tra scale: helper test dựng đủ 19.181 GeoJSON feature và static assertion xác nhận `MapPicker` chỉ có hai lệnh tạo DOM Marker; component-hook tests bao phủ rapid pan, debounce, abort, stale response, empty/error, lazy detail và recommendation highlight data.
- Rủi ro còn lại: chưa chạy browser E2E riêng cho thao tác Mapbox vì test hiện tại dùng component/helper boundary; query-plan/latency PostgreSQL với registry thật vẫn thuộc M13. Legacy `/stations` full endpoint còn tồn tại cho các màn CRUD ngoài network và cần được governance nếu phạm vi sử dụng mở rộng.
- Trạng thái cuối phiên: `COMPLETED`; dừng trước M7.

### 2026-08-29 — Post-M6 owner adjustment — Giữ nguyên CI trigger

- Quyết định owner: bỏ yêu cầu CI chạy pull request vào `final`; khôi phục workflow về trigger pull request chỉ trên `main` theo D-018.
- Phạm vi: chỉ `.github/workflows/ci.yml` và execution spec; không thay đổi seed guard hoặc implementation M4–M6.
- Kiểm tra: diff xác nhận workflow khớp trạng thái trước commit M3 closeout; `git diff --check` pass.
- Trạng thái: hoàn tất điều chỉnh, chưa commit; vẫn dừng trước M7.

### 2026-08-29 — M4–M6 closeout — Multi-connector và validation thật

- Base commit: `5e471b0`.
- Branch/worktree: `feature/m0-m3-foundations` tại `D:\Vin\PRJ\P-036-final-plan`.
- Trạng thái đầu phiên: sạch sau owner-adjustment commit; Docker server `29.7.2`; Alembic một head `f03600000006`.
- Discrepancy W-027: `VehicleModel.connector_types` có thể chứa Type 2 + CCS2 nhưng request/grounding/network evaluator chỉ dùng `Vehicle.connector_type` ưu tiên, nên phần AC của demo registry không vào solver.
- Quyết định mới: D-019 đặt immutable multi-connector capability snapshot tại `ChargingRequest`; existing rows backfill từ legacy vehicle snapshot, không đổi nghĩa cột cũ.
- Phạm vi dự kiến: additive migration/backfill, typed multi-capability verified contract, union connector spatial preselection, best valid offer per station, exact connector persistence/reverification, PostgreSQL isolated import/provision validation, truthful truncated viewport và Mapbox-boundary browser E2E.
- Test dự kiến: single/multi connector feasibility, deadline, mixed dedupe, accept/reverify, legacy fallback; fresh PostgreSQL migration/import rerun/provision resume; frontend truncation + desktop/mobile Playwright.
- Implementation: request snapshot lưu `{connector_type,max_power_kw}` bất biến; spatial preselection dùng union connector; evaluator thử từng capability và giữ đúng một best offer/station; schedule/session lấy exact physical connector đã verify, không đọc preferred connector legacy để thay thế.
- Migration: `f03600000007` thêm/backfill request capability; `f03600000008` nâng discovery coordinate scale lên 7 và phục hồi tọa độ từ raw payload. Alembic fresh PostgreSQL cô lập chạy đến một head `f03600000008`, fresh tables có `0` request/discovery record.
- PostgreSQL import: dry-run và import thực tế đều parse `19.181`, checksum `703BAD238075C3620E3E368065B0721CF85ED1907F6CCCC77166211B420CE953`, profile `13.174 ac_only`, `3.541 dc`, `2.309 mixed`, `157 missing_power_fallback`, `0 rejected`. Sau W-029, rerun trả `19.181 unchanged`, `0 conflicted`.
- PostgreSQL provisioning: run đầu commit `18.000` record rồi dừng trung thực tại W-030; resume trả `18.000 unchanged + 1.181 created`; rerun toàn phần trả `19.181 unchanged`, `0 created`, `0 conflicted`. Có `19.181` unique operational station, `31.280` Type 2 connector và `11.700` CCS2 connector; raw discovery không bị sửa.
- Frontend closeout: khi viewport `has_more=true`, UI báo dữ liệu đang rút gọn và ẩn cluster count cục bộ; vẫn cluster/zoom, không full fetch và không tăng DOM Marker. Mapbox có timeout/provider error rõ ràng.
- Test: backend full `659 passed, 3 skipped, 1 warning`; Ruff scope thay đổi pass; frontend full `3 files, 21 passed`; ESLint pass; Next.js production build pass; Playwright network fixture desktop/mobile `6 passed` bao phủ viewport, rapid pan, cluster expansion, lazy detail, recommendation reload/highlight và provider unavailable; `git diff --check` pass.
- Giới hạn kiểm chứng: Mapbox E2E dùng network fixture và fake public token, không gọi provider trả phí; số liệu provisioning là validation trên PostgreSQL Docker cô lập, không phải benchmark production/AWS.
- Trạng thái cuối phiên: `COMPLETED`; đủ gate để bắt đầu M7, chưa triển khai M7 trong commit closeout này.

### 2026-08-29 — Phase M7 — Telemetry integrity

- Base commit: `2074ea4`.
- Audit: `charger_telemetry` chưa có `(source, source_event_id)`, `received_at` hoặc processing outcome; `measured_at` đang đồng thời đóng vai event time nhưng tên chưa rõ; ingest cập nhật current charger state kể cả event cũ và duplicate chỉ bị chặn muộn bởi session timestamp.
- Discovered Work: W-031.
- Decision: D-021 giữ telemetry là observation log, không tạo current-state source of truth thứ hai; charger/session mutation phải monotonic và idempotent.
- Phạm vi dự kiến: additive/corrective migration, event identity + provenance contract, charger row locking, duplicate replay, audit outcome cho out-of-order/meter regression/invalid status, fault→recovery ordering và PostgreSQL concurrency test.
- Implementation: charger observation dùng `(source, source_event_id)` unique, `occurred_at`, DB `received_at`, raw payload non-null và processing outcome. Legacy `measured_at` vẫn được nhận tại API alias nhưng normalize thành `occurred_at`; Operator hiển thị event time mới.
- State rule: lock charger trước dedupe; duplicate trả observation cũ; event cũ, invalid status/power, meter regression và gap quá 300 giây được lưu audit nhưng không mutate charger/session. Newer fault đặt power 0 và recovery mới hơn được áp dụng theo thứ tự; current state vẫn nằm ở `Charger`/`ChargingSession`.
- PostgreSQL cô lập: fresh migration đến `f03600000009`; concurrent retry bằng hai async session trả cùng observation ID, chỉ một row `applied`. Downgrade về `f03600000008`, chèn legacy observation rồi upgrade giữ event time và backfill `source=legacy`, deterministic event ID, `received_at`, `applied_legacy`, raw `{}`.
- Test: focused telemetry/session/billing/overload `29 passed`; PostgreSQL M7 `4 passed`; backend full `667 passed, 4 skipped, 1 warning` (PostgreSQL case được chạy riêng với gate env); Ruff pass; frontend `21 passed`, ESLint pass, Next.js production build pass; `git diff --check` pass.
- Trạng thái cuối phiên: `COMPLETED`; đủ gate để bắt đầu M8.

### 2026-08-29 — Phase M8 — Reservation/check-in/no-show

- Base commit: `febd24b`.
- Audit xác nhận fresh accept đã lock offer/request và toàn network, chụp snapshot mới, re-solve/re-verify trước commit; không cần tạo reservation table hoặc luồng verifier thứ hai.
- Discrepancy hiện hữu: `create_from_schedule()` có thể tự chuyển sang charging và ghi `plugged_at` ngay khi accept; worker tiếp tục tự kích hoạt session đến hạn. No-show cũ chỉ xét confirmed schedule không có session trong khi accept luôn tạo session chờ (W-001, W-002).
- Decision D-022: schedule giữ hold/release audit; session chờ không phải bằng chứng physical plug-in và không chiếm connector. Check-in thật là transition duy nhất được phép ghi `plugged_at`.
- Phạm vi dự kiến: corrective/additive migration, hold/no-show state machine idempotent, reminder/hold-expiring/no-show notifications, API projection thống nhất và test migration/concurrency/restart.
- PostgreSQL fresh gate phát hiện W-032 trước khi chạy được migration M8: PostgreSQL 16 từ chối dùng enum `busy` vừa thêm trong cùng transaction. Sửa compatibility phải nằm tại migration tạo enum vì corrective migration phía sau không thể chạy tới.
- Implementation: migration `f03600000010` thêm immutable `arrival_due_at`/`hold_until`, release audit và terminal session status `released`; legacy schedule backfill theo `planned_start_time + 15 minutes`. Accept tạo session `starting` không chiếm connector; check-in sớm chỉ ghi physical plug rồi chờ slot; worker không còn tự điền `plugged_at`.
- No-show: query confirmed hold đã hết và không có physical plug, lock/transition idempotent sang schedule `cancelled` + session `released`, giữ request ở `waiting`, không tự chọn trạm khác. Reminder sắp đến giờ, sắp hết hold và no-show đều dùng persistent dedupe.
- PostgreSQL cô lập: fresh PostgreSQL 16 lên `f03600000010`; verified network lock chặn transaction accept thứ hai cho tới khi transaction thứ nhất kết thúc; no-show state còn nguyên qua worker session mới và replay trả `0`. Downgrade về `f03600000009` rồi upgrade lại backfill `1|true|true|true` cho row legacy.
- Test: focused `22 passed`; PostgreSQL M8 `4 passed`; backend full `674 passed, 6 skipped, 1 warning`; frontend `22 passed`; ESLint pass; Next.js production build pass; Ruff scope thay đổi pass; Alembic offline SQL pass với `PYTHONUTF8=1`; mypy scope báo 11 lỗi baseline hiện hữu trong `config.py`, `charging_session.py`, `verified_decision.py`, không phát sinh tại hunk M8.
- Trạng thái cuối phase: `COMPLETED`; W-001/W-002/W-032 đã đóng, đủ gate để bắt đầu M9.

### 2026-08-29 — Phase M9 — Optimization observability

- Base commit: `8184586`.
- Audit: `VerifiedOffer` đã giữ solver/evidence payload nhưng chưa có durable record cho input snapshot, trigger, duration, failure hoặc summary lần recommendation; Operator không có read-only run view.
- Decision D-023: thêm audit-only `OptimizationRun`, link nullable từ `VerifiedOffer`; không tạo optimizer, scheduler hoặc utilization calculator thứ hai.
- Phạm vi dự kiến: additive migration, stable input hash, backend-calculated KPI/summary, read-only Operator API và focused success/failure/link tests.
- Implementation: migration `f03600000011` thêm audit-only `optimization_runs` và link nullable `VerifiedOffer.optimization_run_id`. Audit dùng transaction độc lập để rollback transaction HTTP không xóa evidence solver; M3 verified engine vẫn là solver duy nhất. Backend lưu summary/KPI, còn load/baseline không có evidence được giữ `null`, không suy diễn.
- API: Operator chỉ đọc qua `GET /optimization-runs` (filter request/status, limit tối đa 100) và `GET /optimization-runs/{id}`; detail mới gồm input snapshot.
- Test: M9 migration/service/explainability focused `13 passed` (1 warning Torch/NumPy baseline); Ruff scope thay đổi pass; Alembic một head `f03600000011`.
- Trạng thái cuối phase: `COMPLETED`; đủ gate để bắt đầu M10.

### 2026-08-29 — Phase M10 — Notification và bounded LLM rendering

- Base commit: `baf7c5a`.
- Implementation: `NotificationFactBundle` carries event, entity identity, facts and evidence. `NotificationService.create_from_facts()` preserves existing recipient/event/entity deduplication and persists the fact bundle with renderer provenance. Hold-expiring notifications now use this boundary.
- Rendering: optional copy provider chỉ chọn template backend-owned (`default`/`brief`); backend tự interpolate toàn bộ facts vào Vietnamese fallback. Provider failure hoặc template không hợp lệ đều fallback, nên provider không thể thêm giá/ETA/trạm/ưu đãi/nguyên nhân/hành động. Renderer không có database/session/mutation capability.
- Decision: D-024.
- Test: notification/M8/telemetry focused `11 passed, 2 skipped` (isolated PostgreSQL), 1 Torch/NumPy baseline warning; changed-scope Ruff passed.
- Trạng thái cuối phase: `COMPLETED`; đủ gate để bắt đầu M11.

### 2026-08-29 — Phase M11 — Hội thoại tiếng Việt nhiều lượt

- Base commit: `b1234d4`.
- Audit: graph đã giữ `extracted_data` qua turn, chỉ hỏi missing fields, xác nhận station/location candidate trước khi dùng tọa độ, và policy chỉ gọi typed tools; D-006 vẫn chặn offer/reservation/mutation do LLM tự quyết.
- Implementation: bổ sung normalizer deterministic Asia/Ho_Chi_Minh cho các phrase deadline hỗ trợ: “5 giờ chiều nay”, “5 rưỡi chiều”, “trước 12 giờ đêm”, “sáng mai”. Node extraction chỉ dùng normalizer khi structured extraction chưa có deadline; text mơ hồ không tạo deadline.
- Test: agent temporal/planning/dialogue/schema focused `54 passed` (1 Torch/NumPy baseline warning); changed-scope Ruff passed.
- Trạng thái cuối phase: `COMPLETED`; đủ gate để bắt đầu M12.

### 2026-08-29 — Phase M12 — Driver/Operator UX parity

- Base commit: `6f83bef`.
- Audit: Driver map already uses viewport/cursor, clustered GeoJSON, lazy station detail, abort/stale guard and truthful truncated-state messaging; recommendations stay non-binding until fresh accept. Existing session/reload/no-show UI keeps reservation state visible.
- Implementation: Operator now shows backend-owned recent optimization-run KPI/evidence without polling it every five seconds. Driver charging history no longer fetches full `/stations`; it lazy-loads only the distinct station IDs referenced by the user’s sessions/history. This preserves equipment labels while avoiding a full network payload.
- Test: focused frontend Vitest `10 passed`; ESLint pass. Existing M6 Playwright fixture covers desktop/mobile viewport, rapid pan, cluster, lazy detail, recommendation reload/highlight and provider failure. This M12 change is covered by static bounded-fetch assertions; full release E2E is deferred to the single closeout gate.
- Closeout local: backend full `687 passed, 6 skipped, 1 warning`; frontend full `23 passed`, ESLint và production build pass; Ruff, offline Alembic và diff check pass. Browser E2E đa-project bị terminal giới hạn 30 giây trước khi có exit tổng (case desktop đầu đã pass), nên giữ `IN_PROGRESS` và không chuyển M13 cho đến khi desktop/mobile E2E hoàn tất có kết quả.

### 2026-08-29 — Review closeout M9–M12

- Base review là `d557b9b`; M10 và M11 được mở lại ở trạng thái partial để xử lý W-034/W-035, rồi chỉ đóng lại sau focused regression. M9, M10, M11 và M12 không tạo optimizer/domain/API source of truth thứ hai.
- M9 (W-036/D-025): `OptimizationRun.succeeded` hiện được cập nhật qua business session cùng lúc với `VerifiedOffer`; outer transaction rollback không thể để lại run thành công giả. Failure/infeasible audit vẫn dùng durable transaction độc lập. Focused M9/M10/M11/M8 ban đầu: `21 passed, 2 skipped, 1 warning`; regression bổ sung mô phỏng offer flush failure: `6 passed, 1 warning`, xác nhận success finisher không được gọi.
- M10 (W-035): provider không còn trả free-form notification copy; chỉ chọn `default` hoặc `brief` từ copy backend-owned. Regression provider cố thêm “miễn phí sạc” bị fallback. Reservation reminder, hold-expiry/no-show, target reached/full và charger fault/reroute đều đi qua fact/evidence boundary; dedupe persistence giữ nguyên.
- M11 (W-034): structured Vietnamese time grammar chỉ nhận số đứng trong cụm giờ (`5h`, `5 giờ`, `5 rưỡi`) và giữ Asia/Ho_Chi_Minh. Regression bảo vệ số model, SoC, kWh và giờ quá khứ hôm nay; node multi-turn test xác nhận deadline 17:30.
- M12 (W-037): `PasswordField` tách `label`/`input` bằng `htmlFor`/`id`; nút visibility có accessible name riêng không chứa “Mật khẩu”. E2E kiểm tra `getByLabel("Mật khẩu", { exact: true })` có đúng một control và scope alert nghiệp vụ, không đụng route announcer của Next.js. Playwright `desktop-chromium` + `mobile-chromium`: `10 passed (39.1s)` với fresh CI dev server.
- Final gate: backend `695 passed, 6 skipped, 1 warning`; frontend Vitest `23 passed`; ESLint và Next.js production build pass; `ruff check src tests` pass; Alembic một head `f03600000011` và `upgrade head --sql` pass với `PYTHONUTF8=1`; `git diff --check` pass. Full Ruff bao gồm `migrations scripts` vẫn có 28 style/import lỗi lịch sử (W-038), không sửa ngoài scope.
- Trạng thái cuối: `M12_COMPLETED — M13_READY`. Chưa bắt đầu M13, không push/merge/deploy/AWS và không chạy migration trên database người dùng.

### 2026-08-29 — Phase M13A — Local benchmark (IN_PROGRESS)

- Base commit: `af7c812`; branch `feature/m0-m3-foundations`, worktree sạch, tracking `origin/feature/m0-m3-foundations`, Alembic head `f03600000011`.
- Scope: chỉ benchmark local PostgreSQL 16 cô lập và frontend production; không AWS staging/production, không database người dùng, không live routing/geocoding provider và không commit raw dataset/dump/artifact lớn.
- Dataset candidate: `D:\Vin\PRJ\P-036-location\.cache\vgreen\source\interim\clean_supply.csv` (W-039; khác đường dẫn cũ trong spec). Sẽ tính lại checksum/row count bằng CSV streaming, dùng importer/provisioner hiện có, đo 5.850 và 19.181 record, rerun idempotency/restart và ghi JSON nhỏ + Markdown report tái lập được.
- Gate dự kiến: PostgreSQL fresh migration/import/provision, discovery query/API/routing stub benchmark, frontend clustered GeoJSON benchmark, backend/frontend full gates, Alembic offline, Ruff scope, diff/secret scan.

### 2026-08-29/30 — Phase M13A — Local benchmark closeout

- PostgreSQL 16.15 container cô lập `p036-m13a-postgres16` chạy hai fresh database đến `f03600000011`; không dùng `ev_charging_postgres` hoặc database người dùng. Raw source thực tế `source/interim/clean_supply.csv` có 19.181 CSV record, checksum `703BAD238075C3620E3E368065B0721CF85ED1907F6CCCC77166211B420CE953`; runtime registry có 5.850 ID, checksum `EEF0788CCDD01432FE91AA7E29893C55CA989BABEF61ECE14E5E48ED33052992`.
- Harness `scripts/benchmark_station_discovery.py` nhận path CLI, dùng importer/provisioner thật, cố ý interrupt sau hai batch commit (1.000 record), resume và rerun idempotency. 5.850: resume 2.919s/2.004,06 rows/s, rerun 5.850 unchanged; 19.181: resume 9.184s/2.088,55 rows/s, rerun 19.181 unchanged; cả hai 0 conflict/reject.
- Provision demo full là bottleneck thật: 5.850 first 226.849s/rerun 0.618s; 19.181 first 12.994,988s/rerun 1.753s. Không thay thế service/invariant bằng bulk SQL hay pipeline mới. Full DB có 19.181 discovery + 19.181 demo station, 42.980 connector; extra `LEGACY-SITE` inactive làm `charging_stations` count là 19.182.
- API/query 15 iteration, page projection nhẹ/cap 250; full 19.181 p95: bbox 12.848ms, radius 21.211ms, filter 10.096ms, cursor first 12.117ms, summary 23.897ms, detail 5.650ms; concurrent 12 bbox wall 198.953ms. `EXPLAIN (ANALYZE, BUFFERS)` snapshot thật dùng `ix_discovery_snapshot_latitude_id` (full) / `ix_discovery_snapshot_longitude_id` (subset). Verified preselect gửi tối đa 24 destination vào deterministic stub, chỉ tạo 5 station state; unavailable metric vẫn null, không fabricate road distance/ETA.
- Frontend clustered GeoJSON fixture 19.181: create p50/p95 5.543/14.264ms, update 6.795/12.953ms; `MapPicker` chỉ có hai site tạo DOM marker. Full report/JSON nhỏ ở `docs/benchmarks/`; production build pass. Budget là measured local p95 reference, không phải SLA/claim AWS.
- Validation: focused discovery/provision/routing có 15 pass; test PostgreSQL plan với random nonexistent snapshot fail hợp lệ (W-041), không che bằng sửa test. Backend full `695 passed, 6 skipped, 1 warning`; frontend `24 passed`; ESLint/build/Ruff scope/Alembic offline/diff check pass. W-038 historical full Ruff debt giữ ngoài scope.
- Cleanup sau review: `docker stop p036-m13a-postgres16; docker rm p036-m13a-postgres16`. Chưa chạy M13B/AWS, không push/merge/deploy. Trạng thái: `M13_PARTIAL — LOCAL_BENCHMARK_COMPLETED — AWS_STAGING_PENDING`.

### 2026-08-30 — Phase M13A.1 — Bulk provisioning optimization (IN_PROGRESS)

- Base commit: `d54b4b0`; branch `feature/m0-m3-foundations`, worktree sạch, tracking `origin/feature/m0-m3-foundations`, Alembic head `f03600000011`.
- Bottleneck đã biết từ M13A: `StationService.provision()` được gọi cho từng discovery record, lặp lookup code/provisioning key/template, nhiều flush và `get_design()` cho từng station; first-run 5.850 là 226,849 giây và 19.181 là 12.994,988 giây.
- Phạm vi: profile PostgreSQL fresh; giữ single-station service; bulk path tái sử dụng validation/canonicalization và dùng prefetch + set-based insert theo batch cho station/charger/connector/pricing/link; không tạo source of truth hoặc pipeline cạnh tranh.
- Tiêu chí: statement tăng theo batch thay vì theo station; first-run 19.181 tối đa 15 phút trên cùng máy/container; rerun idempotent nhanh; interruption/resume và rollback không đánh dấu record chưa commit; production guard giữ nguyên.
- Benchmark reliability: W-041 dùng snapshot thật có dữ liệu; cursor dùng dense bbox với trang đầu đủ limit, `has_more=true`, trang hai có item và không duplicate/gap; summary toàn snapshot tách khỏi summary có filter; ghi warm/cold cache và repetitions.
- Test dự kiến: focused unit/PostgreSQL cho bốn capability profile, count/provenance/code/coordinate, bulk-single equivalence, conflict/rollback/retry/resume/production guard; fresh benchmark 5.850/19.181; backend full, Ruff scope, Alembic one-head/offline, diff/secret scan. Frontend chỉ chạy lại nếu contract/payload thay đổi.
- Ràng buộc: không AWS/provider live/database người dùng; không sửa raw source; không xóa container benchmark trước khi report được review.
- Trạng thái đầu phiên: `M13A.1_IN_PROGRESS`.

### 2026-08-30 — Phase M13A.1 — Bulk provisioning optimization closeout

- Code/test commit: `0152ea9` (`perf(stations): batch demo network provisioning`). `StationService.provision()` giữ nguyên vai trò API đơn trạm; `station_provisioning.py` là helper canonical dùng chung, còn bulk path prefetch code/key/template và multi-row insert station/charger/connector/pricing/link theo batch.
- Profile 1.000 fresh, batch 100: từ 14.370 xuống 82 SQL statement (1.437 xuống 8,2 statement/100 station); không còn 1.000 code lookup, 1.116 template lookup, 3.116 flush và 1.000 design reload. Peak `tracemalloc` mới 9.749.384 bytes và vẫn bounded theo batch.
- Fresh 5.850: import resume/rerun 2,439/0,794 giây; provision first/rerun 14,291/0,565 giây. Fresh 19.181: import resume/rerun 8,457/2,227 giây; provision first/rerun 45,603/2,226 giây, đạt engineering budget local 15 phút.
- Restart evidence: provisioning cố ý dừng sau hai batch/500 station trên cả hai quy mô; invocation sau resume đủ 5.850/19.181, 0 conflict/reject/duplicate. Batch 250 tối đa 250 station, 295 charger, 590 connector và 250 pricing/link.
- Benchmark reliability: W-041 đã đóng bằng snapshot PostgreSQL 1.000 row thật + `ANALYZE`; dense bbox cho cả hai quy mô có trang 1/2 đều 100 item, `has_more=true`, ghép 200 ID đúng direct `limit=200` và không duplicate/gap. Unfiltered summary tách khỏi bbox summary; mỗi metric ghi first-call `coldish` và 15 warm repetition, không tuyên bố disk-cold cache.
- Query/provider: plan full 19.181 dùng `ix_discovery_snapshot_longitude_id`, execution 1,348 ms; initial bbox chỉ 100 lightweight item, không nested equipment/full registry; routing stub fan-out tối đa 24 và unavailable vẫn null, không fabricate distance/ETA.
- Regression: focused connector/discovery `34 passed, 1 skipped`; isolated PostgreSQL bulk/W-041 `4 passed`; backend full `695 passed, 9 skipped, 1 warning` (9 skip là PostgreSQL-gated test khi chạy full không bật isolated DB flag). Ruff lint scope `src/tests` + scripts M13A.1 pass; Ruff format 9 file pass; mypy isolated 4 module pass; Alembic một head/offline SQL `f03600000011`; `git diff --check` pass.
- Frontend contract/payload không đổi nên không chạy lại frontend test/ESLint/build; M13A frontend evidence giữ nguyên. Không AWS/provider live/database người dùng; container `p036-m13a-postgres16` và các database benchmark được giữ lại để review, chưa cleanup.
- Discovered Work: W-042 — ORM pricing check constraints thiếu trong migration lịch sử; deferred tới schema maintenance/M15, không mở migration ngoài scope. License dataset W-009 vẫn là production blocker.
- Evidence: `docs/benchmarks/M13A1_BULK_DEMO_PROVISIONING.md` và bốn JSON nhỏ; không commit raw CSV/database dump.
- Trạng thái cuối: `M13_PARTIAL — M13A.1_PROVISIONING_OPTIMIZED — AWS_STAGING_READY`; chưa bắt đầu M13B/AWS/M15.

### 2026-08-30 — Phase M13B — AWS staging rollout closeout

- Base commit/target image: `03048120d647bb63cbbbe8492821079ee8e24777`; AWS profile/region `p036-staging` / `ap-southeast-1`. Target image index digest `sha256:213a8c23a89da9a21665f32f814ed594cbc903dc68f1a8d7389cc6e1fb9672a9`; rollback image digest `sha256:3ad67cbd5f78683a2f66f4366a284d633c277853f4ac654351e00508510c036e`.
- Backup/rollback: snapshot `smartcharging-db-m13b-pre-03048120-20260830-0148` và rollback RDS `smartcharging-db-m13b-rollback-03048120` đều `available`; rollback RDS bật deletion protection. Một failed import dry-run do ad-hoc `--user root` đã kích hoạt rollback đúng runbook; repository không chứa `--user root`, nên không sửa production code.
- Offline resume dùng image `USER` mặc định `appuser` UID 1000; `pydantic` presence pass. Dry-run 19.181 valid/0 rejected; import 19.181 created rồi rerun 19.181 unchanged. Provision rehearsal 500 station, resume tạo 18.681 còn lại trong 48 giây, rerun 19.181 unchanged/0 conflict.
- W-043: aggregate harness xác minh payload thật, sửa `invalid_station_metata` thành canonical `invalid_station_metadata` và hard-fail nếu thiếu evidence. Gate pass: 19.181 discovery/link/demo station; 13.174 AC-only, 3.541 DC, 2.309 mixed, 157 fallback; 21.490 charger, 31.280 Type 2, 11.700 CCS2, 19.181 pricing; invalid provenance/metadata/conflict đều 0.
- Presence-only LLM gate chỉ xuất boolean provider/model/key tương ứng, không đọc/in secret. Guarded cutover sang target image + original RDS thành công; final verification `f66b651b-df12-4eb8-8d02-0ff141a749e4`: container healthy, `/health` ok, `/readiness` ready, Alembic `f03600000011`, OpenAPI HTTP 200.
- Provider-isolated AWS benchmark 15 warm repetition: bbox 100 item p95 19,971 ms; radius p95 90,314 ms; filter p95 108,193 ms; cursor hai trang 100 item không duplicate/gap; summary toàn 19.181 p95 63,493 ms; detail p95 3,568 ms. Initial viewport không full-load/nested equipment; routing stub fan-out 24, unavailable distance/ETA là null.
- S3 transfer bucket private/encrypted đã cleanup sau khi evidence an toàn. Rollback RDS, snapshot và image cũ vẫn giữ theo yêu cầu; W-044 ghi chi phí retention cần owner quyết định sau. Không frontend deploy, routing provider live, production, push/merge hoặc M15.
- Evidence đầy đủ: `docs/benchmarks/M13B_AWS_STAGING.md`. Trạng thái: `M13_PARTIAL — M13B_AWS_STAGING_VALIDATED — PRODUCTION_PENDING`; M15 vẫn `NOT_STARTED`.

### 2026-08-30 — Phase M15 — End-to-end validation và demo closeout (IN_PROGRESS)

- Base commit: `35b6938f6c3896dac5a8761078f108549c2e1e7e`; branch `feature/m0-m3-foundations`, tracking `origin/feature/m0-m3-foundations`, worktree sạch.
- AWS baseline: target image index digest `sha256:213a8c23a89da9a21665f32f814ed594cbc903dc68f1a8d7389cc6e1fb9672a9`, RDS `smartcharging-db`, Alembic `f03600000011`, 19.181 discovery/demo station đã import/provision; rollback RDS/snapshot/image cũ giữ nguyên.
- Phạm vi: read-only runtime/provider preflight; backend/frontend full regression; local feature frontend trỏ backend AWS; Driver/Operator/failure E2E desktop/mobile và screenshot; báo cáo/demo runbook closeout. Không Amplify deploy, routing provider live, merge/push, production publication hoặc cleanup rollback assets.
- Tiêu chí: auth/form/chat Vietnamese/viewport/verified-offer/reservation/check-in/reload/notification/operator KPI/failure boundary đều có evidence; không full-load registry, không fabricate distance/ETA, LLM chỉ render backend facts; full tests/lint/build/Alembic/diff/secret gate đạt.
- Trạng thái đầu phiên: `M15_IN_PROGRESS`; chỉ chuyển `M15_COMPLETED — RELEASE_CANDIDATE_READY` khi browser/AWS/provider gate thực tế đều đạt.

### 2026-08-30 — Phase M15 — End-to-end validation closeout (PARTIAL)

- Runtime preflight qua SSM read-only giữ nguyên AWS: image index digest `sha256:213a8c23a89da9a21665f32f814ed594cbc903dc68f1a8d7389cc6e1fb9672a9`, Alembic `f03600000011`, `/health` đạt và `/readiness` báo `ready` với 19.206 station/43.258 connector. LLM presence-only là `deepseek` / `deepseek-v4-flash`, key tương ứng hiện diện; không đọc/in secret và không đổi provider.
- W-046 đã đóng: Next proxy không còn forward browser `Accept-Encoding` sang upstream khi response encoding header không được bảo toàn. AWS live Driver smoke đăng ký/đăng nhập, tạo xe, viewport bounded, hội thoại deadline và đăng nhập lại pass. W-048 đã đóng bằng copy tiếng Việt/backend-owned enum labels ở Operator.
- Regression: backend focused `335 passed, 3 skipped`; backend full `695 passed, 9 skipped`; Ruff `src tests` pass; Alembic một head/offline SQL tới `f03600000011`; frontend Vitest `26 passed`, ESLint pass, Next production build pass; Playwright fixture desktop/mobile `12 passed, 4 skipped`; AWS live resident desktop `1 passed`. `git diff --check` và secret scan ngoài `.env` pass tại closeout.
- Evidence provider-isolated chụp sáu trạng thái Driver/Operator/failure; viewport/routing không gọi provider live và không tạo distance/ETA giả. Baseline cũ 25 station/278 connector cộng delta demo 19.181/42.980 giải thích readiness 19.206/43.258. AWS p95 giữ nguyên evidence M13B: bbox 19,971 ms; radius 90,314 ms; connector filter 108,193 ms; summary 63,493 ms; detail 3,568 ms.
- Chưa đủ điều kiện đánh dấu `COMPLETED`: W-045 không có request form để chứng minh form/chat thống nhất; W-049 không có Operator staging credential nên chưa chứng minh live Driver → Operator; full live recommendation/hold/check-in/no-show không chạy vì routing provider live không được phê duyệt và không mutation nguy hiểm trên AWS dùng chung. Các flow này có focused backend và fixture E2E nhưng không được trình bày như live evidence.
- Báo cáo: `docs/benchmarks/M15_END_TO_END_VALIDATION.md`; runbook: `docs/M15_DEMO_RUNBOOK.md`. Không deploy Amplify, không gọi routing provider live, không push/merge, không cleanup rollback RDS/snapshot/image cũ.
- Trạng thái cuối: `M15_PARTIAL — LIVE_OPERATOR_AND_REQUEST_FORM_EVIDENCE_PENDING — M13_PRODUCTION_PENDING`; chưa đủ điều kiện `RELEASE_CANDIDATE_READY`.

### 2026-08-30 — Phase M15 — Close W-045/W-049 và live cross-role validation (IN_PROGRESS)

- Base commit: `229308e73cd3c4059e5097c98aeadcf5bd70708f`; branch `feature/m0-m3-foundations`, tracking `origin/feature/m0-m3-foundations`, worktree sạch.
- Repository discrepancy: canonical `POST /charging-requests` đã có `ChargingRequestSource.FORM`, idempotency, immutable connector snapshot và durable list/get; canonical `POST /verified-decisions/requests/{id}/recommend` cũng đã có. W-045 là interaction/frontend composition còn thiếu, không cần model, endpoint hay optimizer thứ hai.
- W-049 supported path hiện có là admin API/`UserService.admin_update`; phiên này chỉ được tạo resident demo qua public registration rồi nâng role bằng chính service boundary trong one-off staging process. Không sửa SQL, không log password/hash/token và không hard-code credential.
- Phạm vi: form Driver nhỏ gọn dùng canonical request/recommend contracts; browser/address location confirmation; desktop/mobile component/API/E2E; một live routing smoke tối đa 24 candidate; live Driver → Operator evidence; manual browser walkthrough và screenshot thật.
- Gate dự kiến: focused backend/frontend, backend full, Vitest, ESLint, production build, Playwright desktop/mobile, manual browser, AWS health/readiness/Alembic/provider presence-only, Ruff, offline Alembic, diff/secret scan.
- Ràng buộc: không Amplify deploy, không push/merge, không cleanup rollback assets, không benchmark/lặp paid provider và không fabricate distance/ETA.
- Trạng thái đầu phiên: `M15_IN_PROGRESS — CLOSING_W045_W049`.

### 2026-08-30 — Phase M15 — W-045/W-049 và release-candidate closeout (COMPLETED)

- W-045: thêm compact Driver form dùng canonical `POST /charging-requests` + verified recommendation contract, durable reload, browser/address location confirmation và existing overlay; không thêm backend model/API/optimizer. Manual browser phát hiện raw `charging` và đã sửa presentation label sang “Đang sạc”.
- W-049: demo Operator được tạo qua public registration và `UserService.admin_update`. Lỗi transaction harness W-050 được đóng bằng explicit `session.begin()` và persisted-role verification từ session mới; không SQL, không log/hard-code credential.
- Live evidence: đúng một recommendation routing live, candidate fan-out cap 24; request `7dfa1adb…` trả 5 candidate/3 verified offer, accept/hold pass, reload/re-login durable, Operator thấy cùng request/run/schedule, Driver check-in chuyển session sang charging và Operator/mobile đồng bộ. Các continuation run không gọi `/recommend`.
- Failure/no-show/notification fallback giữ provider-isolated/focused evidence vì staging dùng chung không có rollback nghiệp vụ an toàn; không mutation fault/no-show nguy hiểm và không tạo distance/ETA giả.
- Gate: focused backend `254 passed, 1 skipped`; backend full `695 passed, 9 skipped`; frontend focused `4 passed`, full `30 passed`; ESLint/build/Ruff/PowerShell parser pass; Playwright default desktop/mobile `14 passed, 8 live-opt-in skipped`; focused form desktop/mobile `2 passed`; live continuation cuối `1 passed`; Alembic một head/offline `f03600000011`; manual browser desktop/mobile và AWS health/readiness/provider presence-only pass.
- AWS recheck: target image giữ nguyên, `/health=ok`, `/readiness=ready` với 19.206 station/43.258 connector; `deepseek` / `deepseek-v4-flash`, LLM/routing key presence true. Không đọc/in secret và không đổi provider.
- Evidence: `docs/benchmarks/M15_END_TO_END_VALIDATION.md`, `docs/M15_DEMO_RUNBOOK.md`, `docs/benchmarks/m15-live-screenshots/`. Không deploy Amplify, push/merge hoặc cleanup rollback RDS/snapshot/image cũ.
- Trạng thái cuối: `M15_COMPLETED — RELEASE_CANDIDATE_READY`. M13 production, W-009 và các quyết định merge/deploy/cleanup vẫn là gate riêng của owner.

### 2026-08-30 — M15 release-safety quick-fix — driver form (COMPLETED)

- Base `a0af2b5ca0348181582a7f8ea3f78b82a3f092cc`, branch `feature/m0-m3-foundations`; không migration, push, merge, deploy hoặc thay đổi AWS.
- D-031 thực thi: browser không còn gọi Mapbox forward-geocoding trực tiếp. Authenticated `POST /api/v1/geocoding/forward` chỉ điều phối `GeocodingService` hiện hữu, trả `result: null` khi không có kết quả và structured `geocoding_provider_unavailable` khi provider lỗi; không có tọa độ hoặc khoảng cách fallback.
- Form phân biệt loading / API error / empty vehicle. Empty state “Bạn chưa thêm xe” dẫn tới Vehicle flow, lưu xe xong quay về Dashboard, tự mở form và chọn vehicle vừa tạo; không có select trắng.
- Modal giữ layout desktop/mobile, lock scroll nền, trap Tab, Escape/backdrop close và trả focus về trigger sau native click; action bar mobile vẫn dễ thao tác. Feature flag `NEXT_PUBLIC_ENABLE_CHARGING_REQUEST_FORM` giữ nguyên, flag false không render form/toggle.
- Regression: backend geocoding `4 passed`; frontend focused `7 passed`, full Vitest `35 passed`; Playwright quick-fix desktop/mobile `4 passed`; ESLint source/test/e2e pass; Next production build flag false và true đều pass; Ruff changed backend scope và `git diff --check` pass.
- Không đọc/in secret hoặc `.env`; no-result/provider failure đều có thông báo tiếng Việt và không fabricate data. W-052 RESOLVED.

### 2026-08-30 — Post-M15 reservation/notification hardening (COMPLETED)

- Sửa root cause notification lặp mỗi scheduler tick: fact payload nay lưu canonical entity key/id ở top-level; repository vẫn nhận legacy ID trong `evidence`, còn frontend gom các bản cũ theo `event + entity`. Reminder đến trạm loại trừ session đã check-in.
- Thêm notification deduplicated `charging_started` khi cấp điện thật, `battery_full_soon` khi ETA đầy pin còn tối đa 10 phút; giữ nguyên `target_soc_reached` và `battery_full` hiện hữu.
- Lịch mới dùng travel ETA đã verified và buffer động bằng 20% thời gian di chuyển, bounded 10–20 phút. Driver thấy ETA, buffer, arrival deadline và hold deadline; cảnh báo hủy mặc định trước 10 phút.
- Thêm quote/accept gia hạn giữ chỗ: policy demo cấu hình mặc định 1.000 VND/phút, tổng tối đa 30 phút; chỉ dùng trước expiry và trước check-in. Acceptance có idempotency, lock, audit trong schedule facts và ghi `fee_commitment_recorded`; không tuyên bố thanh toán thật khi chưa có payment gateway.
- Gate: backend full `704 passed, 9 skipped, 1 warning`; frontend Vitest `36 passed`; scoped ESLint, Next production build, Ruff `src/tests` và `git diff --check` pass. Không migration hoặc AWS mutation trong scope này.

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
