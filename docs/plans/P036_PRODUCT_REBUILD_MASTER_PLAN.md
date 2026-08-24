# P-036 Product Rebuild Master Plan

> Nguồn sự thật vận hành cho đợt tái cấu trúc Product, Driver UI và Operator UI.
>
> File này phải được cập nhật trong cùng thay đổi với tiến độ thực tế. Không được đánh dấu hoàn thành dựa trên ý định, mô tả hoặc mockup.

## 0. Bảng điều khiển thực thi

| Trường | Giá trị hiện tại |
| --- | --- |
| Trạng thái tài liệu | `ACTIVE` |
| Phiên bản kế hoạch | `1.0` |
| Cập nhật lần cuối | `2026-08-24` |
| Nhánh được review | `developer1` |
| Commit baseline | `79df0a891378a0c699c5d73c24e9431d65e56f20` |
| Phase hiện hành | `P9 — Deploy, security, observability và performance hardening` |
| Trạng thái phase hiện hành | `IN_PROGRESS` |
| Việc tiếp theo duy nhất | `P9-02/P9-07/P9-08 — staging rehearsal cần Docker/PostgreSQL/OSRM` |
| Phase hoàn thành gần nhất | `P8 — UI simplification, accessibility và resilience` |
| Blocker hiện tại | Chưa có blocker đã xác minh |
| Quyền thực thi thường trực | `GRANTED_WITH_COST_GUARDRAIL_AND_GIT_PUSH` ngày `2026-08-24` |

### Trạng thái hợp lệ

- `PENDING`: chưa bắt đầu.
- `IN_PROGRESS`: đang triển khai và đã ghi người thực hiện, thời điểm bắt đầu, base commit.
- `BLOCKED`: không thể tiến tiếp sau khi đã ghi rõ blocker, bằng chứng và điều kiện gỡ blocker.
- `COMPLETE`: toàn bộ Definition of Done và quality gate của phase đã đạt.
- `SUPERSEDED`: việc bị thay thế bởi một quyết định mới có liên kết tới discovery/decision tương ứng.

### Quy tắc cập nhật bắt buộc

1. Trước khi sửa code của một phase, đổi phase sang `IN_PROGRESS` và cập nhật bảng điều khiển.
2. Mỗi task dùng mã cố định `P<phase>-<số>`. Không đổi mã sau khi task đã bắt đầu.
3. WIP limit là một phase và một primary task `IN_PROGRESS`; phát hiện khác được ghi log trước, không âm thầm mở nhiều nhánh việc.
4. Sau mỗi thay đổi vật chất, cập nhật task, file đã sửa, test đã chạy và rủi ro còn lại trong file này trước khi chuyển việc khác.
5. Chỉ chuyển phase sau khi quality gate của phase hiện hành đạt và evidence ledger đã có bằng chứng.
6. Khi được yêu cầu thực thi master plan, sau khi đóng một phase phải cập nhật trạng thái rồi tiếp tục task đầu tiên của phase kế tiếp nếu không cần thêm quyền hoặc quyết định Product Owner.
7. Phát hiện mới phải được thêm vào Discovery Log trước hoặc cùng lúc với thay đổi code xử lý phát hiện đó.
8. Product Owner đã cấp quyền thực thi thường trực trong workspace cho rebuild này: được tự sửa code/tài liệu, refactor, thêm dependency miễn phí, chạy Docker/service local, tạo/chạy migration trên local/test database, chạy test/browser và tiếp tục phase mà không cần hỏi lại.
9. Không mua dịch vụ, bật gói trả phí, tạo tài nguyên tính phí hoặc thực hiện hành động có thể làm Product Owner mất tiền. Nếu một bước có khả năng phát sinh chi phí, phải dừng trước bước đó và xin quyết định.
10. Product Owner đã cấp quyền commit/push thường trực trong thời gian rebuild. Tự commit và push `developer1` ở checkpoint hợp lý đã qua quality gate; trước mỗi commit phải kiểm tra staged files, loại `.env`/artifact/secret và sau push ghi commit/hash vào Evidence Ledger. Không tự deploy production khi chưa có target deployment rõ ràng.
11. Trước hành động khó hoàn tác trên production hoặc xóa dữ liệu thật, phải xác minh chính xác target, backup/rollback và báo Product Owner trước khi thực hiện. Local disposable test data không thuộc giới hạn này.
12. Không đọc, chép hoặc ghi nội dung `.env` vào tài liệu. Chỉ dùng tên biến môi trường đã được công khai trong `.env.example` hoặc source.

---

## 1. Mục tiêu cuối cùng

P-036 phải trở thành một sản phẩm điều phối sạc nhiều yêu cầu, có trạng thái bền vững và có thể chứng minh quyết định, thay vì một tập hợp màn demo độc lập.

Kết quả cuối cùng phải thể hiện được chuỗi sau bằng dữ liệu thật của chính phiên demo:

```text
Driver tạo yêu cầu sạc
        ↓
Yêu cầu và hội thoại được lưu bền vững
        ↓
Hệ thống ghi nhận sự kiện và tạo optimization run
        ↓
Bộ tối ưu xét các yêu cầu đang hoạt động cùng trạng thái trạm hiện hành
        ↓
Các phương án đã kiểm chứng được lưu và trả về Driver
        ↓
Driver hiểu trade-off, chọn trạm và theo dõi trạng thái
        ↓
Operator thấy ngay hàng chờ, tải trạm, quyết định và tác động KPI
        ↓
Khi request/trạm/runtime thay đổi, hệ thống tự tính lại có kiểm soát
        ↓
LLM diễn giải bằng chứng và hội thoại nhiều lượt, không tự quyết feasibility
```

### 1.1 Trải nghiệm cuối cùng của Driver

- Tạo được nhiều yêu cầu độc lập với ID do server sinh.
- Request, conversation, offers, decision và trạng thái phiên vẫn còn sau refresh, reload và restart backend.
- Nhập vị trí trình duyệt hoặc địa chỉ; không bắt buộc điền tất cả trường khi hệ thống đã có đủ dữ kiện.
- Nhận Top-K phương án trong một lớp kết quả nổi dễ chú ý, không phải cuộn xuống cuối trang.
- Xem Top 3 trước, mở rộng tối đa 10 candidate; chỉ offer đã xác minh mới được chọn.
- Card chỉ chứa thông tin quét nhanh; chi tiết nằm trong panel/modal riêng.
- Chọn card đồng bộ marker bản đồ; chỉ đường Google Maps có origin và destination.
- Hiểu vì sao chọn trạm và khung giờ đó, tiết kiệm bao nhiêu, còn bao nhiêu dư địa deadline.
- Tiền, thời gian, khoảng cách, công suất và năng lượng được format theo chuẩn Driver UI tiếng Việt.
- Sau khi chọn, UI chuyển sang theo dõi phiên sạc thay vì tiếp tục phô toàn bộ form và evidence kỹ thuật.

### 1.2 Trải nghiệm cuối cùng của Operator

- Dashboard lấy hàng chờ yêu cầu làm trung tâm, không lấy trạm A/B/C hay kịch bản slide làm trung tâm.
- Driver gửi request mới thì Operator thấy request đó xuất hiện và thấy tiến trình tối ưu.
- Click một request mở context detail, decision, deadline, tác động tải và bằng chứng liên quan.
- Thấy tải/công suất của các trạm đang liên quan, yêu cầu rủi ro và phiên đang được bảo vệ.
- So sánh P-036 với baseline trên cùng một snapshot yêu cầu, không dùng workload `CMP-*` cố định.
- Timeline là activity/audit feed có ý nghĩa, không phải log kỹ thuật đập vào mặt người dùng.
- Trợ lý vận hành hội thoại nhiều lượt, đọc đúng context request/station/run và giải thích bằng chứng.
- Trợ lý có thể đề xuất bước xử lý nhưng không tự thực hiện runtime write hoặc thay đổi lịch sạc.

### 1.3 Tiêu chí sản phẩm cấp cao

- Không mất request khi restart backend.
- Không có request ID cố định trong UI production path.
- Không có state business chỉ tồn tại ở React state hoặc `localStorage`.
- Không có dữ liệu trạm mô phỏng được trình bày như trạm thật.
- Không có LLM tự tạo số tiền, thời gian, trạng thái cổng, tải trạm hoặc feasibility.
- Không tuyên bố P-036 tốt hơn baseline nếu kết quả cùng snapshot không chứng minh điều đó.
- Không để multi-worker backend có mỗi worker một “sự thật” khác nhau.

---

## 2. Ranh giới và nguyên tắc không được phá

### 2.1 Authority boundaries

- Optimizer sở hữu numerical scheduling và allocation.
- Verifier sở hữu kết luận hard-constraint feasibility.
- Runtime state machine sở hữu physical/session transitions.
- Workflow sở hữu acceptance, freshness và revalidation.
- Economics chỉ đánh giá chi phí của schedule đã có; economics không làm phương án infeasible thành feasible.
- LLM chỉ grounding, hội thoại, truy vấn tool và diễn giải evidence.
- Frontend không được suy diễn runtime truth, utilization, charging progress hoặc reservation.

### 2.2 Dữ liệu thật và dữ liệu mô phỏng

- Registry 5.850 trạm là snapshot vị trí/capability có provenance; không phải telemetry trực tuyến.
- Trạng thái charger/runtime hiện hành vẫn là mô phỏng hoặc telemetry replay cho tới khi có adapter thật.
- Operator UI phải dùng các nhãn riêng: `Thông tin trạm đã xác minh`, `Có thể phục vụ theo snapshot`, `Có trạng thái trực tuyến`, `Chưa có telemetry`.
- A/B/C được giữ trong test fixture và simulation laboratory khi cần tái lập; không được xuất hiện như network production mặc định.
- Tariff hiện tại là dữ liệu demo có provenance; UI có thể nói “chi phí ước tính theo biểu giá demo”, không được gọi là hóa đơn hoặc giá bán cho khách hàng.

### 2.3 Non-goals của đợt này

- Điều khiển phần cứng/OCPP thật.
- Thanh toán, hóa đơn, doanh thu hoặc profit production.
- Đặt chỗ có cam kết pháp lý.
- Tự động di chuyển xe hoặc gán cổng vật lý ngoài runtime workflow hiện có.
- Hệ thống auth/RBAC enterprise hoàn chỉnh. Demo phải có session isolation tối thiểu và đường nâng cấp rõ ràng.
- Live traffic routing. OSRM là static road routing.

---

## 3. Thứ tự ưu tiên tài liệu

Khi tài liệu xung đột, dùng thứ tự sau:

1. System/developer/workspace instructions và yêu cầu mới nhất của Product Owner.
2. File master plan này cho phạm vi Product rebuild.
3. Canonical domain/optimizer/runtime/agent contracts trong `docs/spec/` cho authority semantics.
4. Data provenance và deployment docs hiện hành.
5. Các UI/MVP plan cũ dùng làm lịch sử và nguồn test, không mặc định là target UX mới.

Các tài liệu sau mô tả MVP in-memory hoặc UI cũ và không còn là đích cuối cho rebuild:

- `docs/product/PRODUCT_MVP.md`: xác nhận persistence, auth và SSE từng bị defer.
- `docs/ui_ux/P036_UI_IMPLEMENTATION_AND_TEST_PLAN.md`: hữu ích cho state correctness/E2E, nhưng chưa có persistence và event-driven operation.
- `docs/product/reference/P036_UI_FUNCTIONAL_SPEC_V2.md`: giữ authority safety, nhưng layout A/B/C, Scenario Center và một số presentation decision đã bị hướng sản phẩm mới thay thế.

Không xóa các tài liệu cũ trong phase đầu. Khi rebuild hoàn tất, đánh dấu rõ `SUPERSEDED BY` hoặc cập nhật liên kết để tránh hai source of truth.

---

## 4. Baseline đã xác minh

### 4.1 Backend và state

- `src/api/routes/product.py` tạo một `ProductDemoService` singleton ở module scope.
- `ProductDemoService.requests`, events, charging demos và location contexts nằm trong RAM.
- `reset()` xóa toàn bộ business state và seed một event `RQ-1042` dù chưa có request hiện hành.
- Restart process làm mất request; nhiều worker có state độc lập.
- Snapshot chọn request đầu tiên trong dictionary làm request hiện hành.
- Clock simulation từng trả minute `614`; realtime được neo theo process lifecycle.
- Product API chưa có request list/detail lifecycle phù hợp cho nhiều Driver.

### 4.2 Frontend Driver

- Driver dùng hằng `DRIVER_REQUEST_ID = "RQ-1042"`.
- React state giữ message, location result, selection và operation state.
- Refresh gọi snapshot; full reload dựng lại một phần conversation từ backend memory.
- Form, conversation, status rail, proposal và lifecycle cùng tồn tại trên một trang dài.
- Top-K nằm sau nhiều nội dung và không tạo khoảnh khắc chú ý rõ.
- Structured form còn lựa chọn station A/B/C.

### 4.3 Frontend Operator

- Navigation hard-code request `RQ-1042` và trạm mô phỏng.
- Dashboard hiện ghép: incident queue, A/B/C network, request detail, copilot, scenario center và comparison trong cùng trang.
- Khi không có dữ liệu, nhiều empty surface lớn làm trang giống sản phẩm lỗi.
- Live review ngày `2026-08-24` thấy Scenario Center không tải được và policy comparison báo lỗi.
- Copilot backend hiện là keyword matching read-only với câu trả lời cố định, chưa phải hội thoại LLM.
- Scenario Center dùng fixture `EV-A` tới `EV-H`, `station-a/b`, và nút “sự kiện tiếp theo”.
- `/comparison` dùng workload `CMP-*` cố định, không liên quan request Driver vừa gửi.

### 4.4 Data và infrastructure

- Registry hiện có 5.850 station record.
- OSRM đã có provider, bounded preselection và short-lived process-local cache.
- Production yêu cầu `P036_OSRM_BASE_URL`; development/test có public fallback.
- Geocoder có provider boundary nhưng môi trường cần endpoint hoạt động.
- `src/config.py` có `database_url` mặc định SQLite nhưng Product chưa dùng database.
- SQLAlchemy, Alembic và PostgreSQL driver chưa được bật trong requirements.
- Docker Compose chưa có PostgreSQL, worker hoặc durable job transport.

### 4.5 Evidence baseline đã có

| Ngày | Phạm vi | Kết quả | Ghi chú |
| --- | --- | --- | --- |
| 2026-08-23 | Product MVP targeted | `34 passed` | Sau thay đổi multi-turn/geocoder |
| 2026-08-23 | Frontend unit | `26 passed` | Driver/operator view-model |
| 2026-08-23 | Frontend lint/build | Pass | Build đủ routes hiện hành |
| 2026-08-23 | Product full suite | `103 passed, 1 failed` | Một location optimization test fail trong full suite nhưng pass khi chạy riêng; cần điều tra timing/load |
| 2026-08-24 | Scenario + charging API targeted | `15 passed` | Một deprecation warning |
| 2026-08-24 | Chrome live review | Connected | Driver và Operator được inspect trực tiếp |

Đây chưa phải full baseline gate của P0.

---

## 5. Kiến trúc đích

```text
Next.js Driver / Operator
        │
        ├── command/query API
        └── SSE event stream + polling fallback
                    │
FastAPI Product API
        │
        ├── repositories ─────────────── PostgreSQL
        │                                  ├── requests/conversations
        │                                  ├── events/sessions
        │                                  ├── optimization runs/offers
        │                                  └── jobs/outbox/idempotency
        │
        ├── station/routing providers ── Registry + OSRM + Geocoder
        │
        └── optimization job producer
                    │
Optimization Worker
        ├── load consistent network snapshot
        ├── run baseline policies
        ├── run P-036 optimizer + verifier
        ├── persist result atomically
        └── publish domain events
                    │
Agent layer
        ├── Driver conversation tools
        ├── Operator read-only tools
        └── evidence-grounded explanations
```

### 5.1 Lựa chọn persistence

- Production/deploy: PostgreSQL.
- Local test nhanh: SQLite được phép nếu repository contract và migration test tương thích.
- Local development gần production: PostgreSQL qua Docker Compose là đường khuyến nghị.
- Không dùng SQLite file chia sẻ cho nhiều backend worker.
- Dùng SQLAlchemy 2.x và Alembic.
- Migration chạy qua release command/explicit command, không để mọi worker tự migration khi boot.

### 5.2 Job execution

MVP ưu tiên PostgreSQL-backed job table + worker process riêng để giảm hạ tầng. Chỉ thêm Redis/RQ/Celery nếu benchmark chứng minh DB job queue không đủ.

Yêu cầu:

- `SELECT ... FOR UPDATE SKIP LOCKED` hoặc cơ chế claim tương đương trên PostgreSQL.
- Retry bounded với backoff.
- Job có `deduplication_key` theo request/snapshot/reason.
- Persist attempt, started/completed time và error class đã sanitize.
- HTTP submit không chờ solver hoàn tất.
- Worker crash không làm mất job.

### 5.3 Realtime transport

- SSE là transport chính cho Driver/Operator update một chiều.
- Polling có exponential backoff là fallback.
- SSE chỉ truyền event/projection đã persist; SSE không phải authority.
- Client reconnect bằng `Last-Event-ID` hoặc cursor.

---

## 6. Mô hình dữ liệu mục tiêu

### 6.1 Bảng lõi Phase 1–2

#### `driver_sessions`

- `id` UUID.
- `public_token_hash` hoặc signed-session identity.
- `created_at`, `last_seen_at`, `expires_at` nullable.
- Không lưu secret thô.

#### `charging_requests`

- `id` UUID do server sinh.
- `driver_session_id`.
- `vehicle_id`, `connector_type`.
- `current_soc_percent`, `target_soc_percent` nullable.
- `required_energy_kwh`, `max_charge_power_kw`.
- `origin_address`, `origin_latitude`, `origin_longitude`.
- `deadline_at` kiểu timezone-aware timestamp.
- `status`, `version` optimistic concurrency.
- `created_at`, `updated_at`, `submitted_at`, `closed_at`.
- Raw user text có thể lưu nhưng không thay thế canonical typed fields.

#### `conversation_turns`

- `id`, `conversation_id`, `request_id` nullable.
- `actor`: `DRIVER`, `OPERATOR`, `ASSISTANT`, `SYSTEM`.
- `content`, `created_at`, `sequence`.
- `tool_refs`/`evidence_refs` dạng JSON có schema/version.
- Không lưu prompt chứa secret.

#### `domain_events`

- `id` monotonic/UUID, `aggregate_type`, `aggregate_id`.
- `event_type`, `occurred_at`, `sequence`, `source`, `correlation_id`.
- `payload` JSONB có version.
- Append-only; sửa projection bằng event mới, không rewrite lịch sử.

#### `idempotency_records`

- Scope theo driver/session + endpoint.
- Request fingerprint, response status/body reference, expiry.

### 6.2 Bảng optimization/runtime Phase 4+

#### `optimization_jobs`

- `id`, `request_id` nullable, `trigger_event_id`.
- `reason`, `deduplication_key`, `status`, `attempt_count`.
- `available_at`, `claimed_at`, `completed_at`, `worker_id`.
- `input_snapshot_hash`, `last_error_code`.

#### `optimization_runs`

- `id`, `trigger_reason`, `network_snapshot_version`.
- `started_at`, `completed_at`, `duration_ms`, `status`.
- Objective configuration/version và solver metadata.
- Danh sách request/station tham gia qua relation hoặc versioned JSON snapshot.

#### `recommendation_offers`

- `id`, `optimization_run_id`, `request_id`, `station_id`, `charger_id` nullable.
- Rank, travel/arrival/start/completion/deadline.
- Road distance, wait, power, energy, cost/currency.
- Feasibility, verification status, proof stage, source version.
- `expires_at`, `invalidated_at`, `invalidation_reason`.

#### `driver_decisions`

- `id`, `request_id`, `offer_id`, `decision`, `decided_at`.
- Offer/source version được chấp nhận.
- Revalidation outcome và action proposal reference.

#### `charging_sessions`

- Request/station/charger identity.
- Runtime phase/service status.
- Remaining energy, deadline, occupancy timestamps.
- State version và last authoritative event.

#### `station_state_snapshots`

- Station, source, observed time, source version.
- Site load/capacity và charger/session state có schema version.
- Không gắn nhãn live nếu source là simulation/registry-only.

#### `policy_run_results`

- Cùng `network_snapshot_version` và request denominator.
- Policy identity/version.
- Wait, served/unserved, deadline, cost, peak load, fairness và runtime metrics.
- Dùng cho comparison Operator; không dùng workload cố định ngoài demo lab.

#### `explanation_artifacts`

- `request_id`, `offer_id`, `optimization_run_id`.
- Structured fact bundle, rendered explanation, provider/model/version.
- Evidence refs và timestamp.
- Explanation cũ không được gắn vào offer version mới.

### 6.3 Station catalog

- Import registry bằng command idempotent có snapshot/version.
- Index `station_id`, normalized text, province/commune, connector.
- Preselection geo ban đầu có thể dùng bounding-box/index lat/lon; PostGIS chỉ thêm khi benchmark cần.
- Registry import không ghi đè telemetry/runtime state.

---

## 7. Vòng đời request và sự kiện

### 7.1 Request lifecycle

```text
DRAFT
  → SUBMITTED
  → OPTIMIZING
  → OPTIONS_AVAILABLE | CLARIFICATION_REQUIRED | NO_FEASIBLE_OPTION
  → OFFER_SELECTED
  → REVALIDATING
  → ACTION_PROPOSAL_READY | SELECTION_STALE
  → ADMITTED
  → WAITING | CONNECTED_CHARGING
  → COMPLETED | DEPARTED | DISRUPTED | CANCELLED
```

Không ép mọi request đi qua toàn bộ state nếu Product adapter chưa có authority tương ứng. State transition phải có event và validation.

### 7.2 Trigger re-optimization

- Request mới được submit hoặc canonical constraint thay đổi.
- Driver chọn/hủy offer.
- Offer hết hạn hoặc source version thay đổi.
- Vehicle admitted/connected/departed.
- Charger fault/recovered.
- Runtime observation thay đổi remaining energy/site load.
- Deadline risk threshold bị vượt.
- Rolling-horizon periodic tick.

### 7.3 Scope của một optimization run

- Không mặc định tối ưu toàn bộ 5.850 trạm.
- Xác định request/station bị ảnh hưởng bằng geography, connector, active obligations và network relation.
- Giữ past execution immutable.
- Giữ accepted/active sessions là protected obligations theo canonical runtime contract.
- Candidate solve có timeout riêng và global deadline cho run.
- Kết quả persist atomically; partial result chỉ được công bố nếu contract nói rõ partial.

---

## 8. API target và compatibility

Khuyến nghị tạo `/api/product/v2` rồi giữ compatibility adapter cho endpoint demo cũ trong thời gian migration.

### 8.1 Driver API

- `POST /api/product/v2/driver/requests` → `202`, server-generated request ID.
- `GET /api/product/v2/driver/requests` → request của session hiện tại.
- `GET /api/product/v2/driver/requests/{request_id}` → projection hiện hành.
- `POST /api/product/v2/driver/requests/{request_id}/messages` → conversation turn.
- `POST /api/product/v2/driver/requests/{request_id}/location` → geocoded/browser location update.
- `POST /api/product/v2/driver/requests/{request_id}/decisions` → accept/reject exact offer version.
- `GET /api/product/v2/driver/requests/{request_id}/events` → SSE hoặc cursor stream.

### 8.2 Operator API

- `GET /api/product/v2/operator/requests` với filter/status/pagination.
- `GET /api/product/v2/operator/requests/{request_id}`.
- `GET /api/product/v2/operator/network` cho projection các trạm liên quan.
- `GET /api/product/v2/operator/events` với cursor/filter.
- `GET /api/product/v2/operator/comparisons/{optimization_run_id}`.
- `POST /api/product/v2/operator/copilot/messages` read-only tool workflow.

### 8.3 Station API

- `GET /api/product/v2/stations` với query, connector, province, pagination, bounded map viewport.
- `GET /api/product/v2/stations/{station_id}`.
- Response phải tách catalog capability và runtime/telemetry status.

### 8.4 Contract requirements

- Mọi create/decision command hỗ trợ idempotency.
- Timestamp dùng ISO 8601 timezone-aware; minute integer chỉ tồn tại trong canonical solver boundary.
- Error envelope có stable code, message tiếng Việt ở presentation layer và correlation ID.
- Pagination/cursor bắt buộc cho request/event/station list.
- Không trả secret, internal exception hoặc raw LLM prompt.

---

## 9. Target UX — Driver

### 9.1 Information architecture

Trước khi có request:

1. Xe, SOC, deadline và vị trí.
2. Hội thoại tự nhiên nhiều lượt.
3. Một CTA tạo request rõ ràng.

Sau khi submit:

1. Form collapse thành summary có nút sửa.
2. Trạng thái tối ưu hiện ngay: đã nhận, đang tìm, đang kiểm tra.
3. Khi có kết quả, tự mở Recommendation Overlay một lần cho run mới.

Sau khi chọn:

1. Overlay đóng về decision summary.
2. Timeline phiên sạc trở thành nội dung chính.
3. Form và evidence kỹ thuật không còn chiếm diện tích chính.

### 9.2 Recommendation Overlay

Desktop:

- Dialog gần vuông khoảng 1.100 × 720 px, responsive theo viewport.
- Trái: Top 3 compact cards và `Xem thêm N trạm`.
- Phải: bản đồ origin + candidate markers.
- Card/marker selection đồng bộ.
- Header hành động: `7 phương án phù hợp · tốt nhất hoàn tất 02:22 · hạn 02:50`.
- Không dùng câu chỉ nói số trạm mà không chỉ ra best outcome và deadline.

Mobile:

- Bottom sheet 90–95% chiều cao.
- Card list là primary; map collapse.
- CTA `Chỉ đường` và `Chọn trạm` sticky dưới sheet.

Behavior:

- Tự mở khi run mới chuyển sang `OPTIONS_AVAILABLE`.
- Không tự mở lại sau khi Driver đóng, trừ khi run/version mới thay đổi kết quả vật chất.
- ESC, focus trap, return focus, screen reader announcement.
- Không modal chồng modal. `Xem chi tiết` thay nội dung hoặc mở detail pane trong overlay.

### 9.3 Compact card

- Station ID/name ngắn và quận/thành phố.
- Khoảng cách · thời gian đi.
- Công suất · connector.
- Completion time · estimated cost.
- Tối đa hai badge có ý nghĩa như `Tiết kiệm nhất`, `Hoàn tất sớm nhất`, `Đúng ưu tiên`.
- Actions: `Xem chi tiết`, `Tại sao`, `Chỉ đường`, `Chọn trạm` theo hierarchy.
- Chỉ verified offer có CTA chọn.

### 9.4 Driver detail

- Địa chỉ đầy đủ.
- Arrival, charging start, completion, deadline margin.
- Charger, connector, power.
- Distance/travel/wait.
- Required energy và cost.
- Human-readable verification statement.
- Technical proof nằm trong collapsed disclosure.

### 9.5 Number formatting

- Tiền: round tới đồng; `35.789 đ`, không `.00`, `.799`, `.000`, không raw `VND` trên primary UI.
- Khoảng cách: `1,5 km`.
- Công suất: `30 kW`.
- Năng lượng: `11,2 kWh` khi Driver không cần precision kỹ thuật.
- Duration: `10 giờ 14 phút`, không `614 phút`.
- Deadline/completion luôn kèm ngày khi có thể qua ngày.

### 9.6 Nội dung cần bỏ/gộp

- Gộp Current Decision, Verified Decision Rail và ActionProposal thành một status/progress surface.
- Economics table riêng chỉ giữ khi cung cấp insight khác card; tránh lặp lại giá.
- Demo control mặc định collapse và tách khỏi primary journey.
- Raw provenance/source/version chỉ ở technical disclosure.
- Hero lớn thu nhỏ sau khi có request.

---

## 10. Target UX — Operator

### 10.1 Dashboard hierarchy

1. Compact operational header và thời điểm dữ liệu.
2. KPI strip có tối đa bốn chỉ số thật:
   - yêu cầu đang mở;
   - nguy cơ trễ hạn;
   - tải/capacity có authority;
   - saving hoặc served-rate delta chỉ khi comparison thật tồn tại.
3. Hàng chờ request là focal surface.
4. Selected request detail/decision ở panel bên phải hoặc drawer.
5. Các trạm đang liên quan và activity feed ở dưới.

Không dựng KPI để lấp chỗ trống. Khi không có data, dùng một empty state gọn và CTA phù hợp.

### 10.2 Request queue

- Filter: đang xử lý, rủi ro, đang tối ưu, đã phân bổ.
- Sort mặc định theo risk/deadline có explanation.
- Row: request ID, vehicle/location, deadline + remaining duration, energy, proposed station, status.
- Request mới xuất hiện qua SSE với subtle highlight; không animation lặp.
- Click row chọn context cho detail, activity và copilot.

### 10.3 Request detail

- Current canonical requirement.
- Current optimization run và state.
- Recommended offer + alternatives.
- Start/completion/deadline margin/cost.
- Tác động tới station load và request khác.
- Acceptance/revalidation/session status.
- Evidence refs ở progressive disclosure.

Không render một empty detail panel khổng lồ khi chưa chọn request.

### 10.4 Station/network

- Menu đổi từ `Trạm mô phỏng` thành `Trạm sạc`.
- Search/filter/pagination cho registry thật.
- Bản đồ chỉ render station trong viewport hoặc station đang liên quan; không render 5.850 marker một lần.
- Tách `catalog capability` và `operational status`.
- Nếu chưa có telemetry: hiển thị `Chưa có trạng thái trực tuyến`, không mặc định xanh `Bình thường`.

### 10.5 Comparison

Mỗi comparison phải dùng cùng:

- network snapshot;
- request set/denominator;
- hard constraints;
- acceptance semantics;
- tariff/source version.

Policies tối thiểu:

- nearest;
- earliest completion;
- lowest evaluated cost;
- P-036 coordinated optimization.

Metrics:

- average/p95 wait;
- served/unserved rate;
- deadline success;
- hard constraint violations;
- total evaluated cost;
- peak load/site-cap violations;
- fairness metric có định nghĩa;
- runtime/timeout rate.

Hiển thị delta trung tính. Nếu P-036 kém hơn baseline ở metric nào, phải hiển thị đúng.

### 10.6 Activity và Scenario Lab

- Event feed trên dashboard chỉ hiển thị business event có ý nghĩa.
- Raw event payload/correlation/source vào technical detail.
- Scenario Center hard-code bị gỡ khỏi dashboard.
- Nếu vẫn cần demo tái lập, tạo route `Simulation Lab` riêng dùng seed/workload rõ ràng.
- Simulation Lab không được trộn KPI của nó với live request projections.

### 10.7 Operator Copilot placement

- Không chiếm một card lớn khi chưa chọn request.
- Mở dạng drawer/panel theo selected context.
- Suggested questions thay đổi theo evidence thật.
- Answer có evidence refs và trạng thái data freshness.
- Không có runtime write tool trong phase đầu.

---

## 11. Target Agent/LLM

### 11.1 Driver assistant

Cho phép LLM:

- hiểu câu tự nhiên và sửa/ghép constraint qua nhiều lượt;
- hỏi phần còn thiếu theo cách tự nhiên;
- nhớ conversation summary + recent turns;
- gọi tool đọc vehicle, request, station search, current offers;
- diễn giải result và trade-off;
- giúp cập nhật draft trước submit.

Không cho phép LLM:

- tự khẳng định một station feasible;
- tự tính schedule/cost;
- tự accept offer;
- tự đặt origin giả khi geocoding thất bại;
- giữ offer cũ như current sau constraint change.

### 11.2 Operator assistant

Read-only tools:

- `get_request_context`;
- `get_current_optimization_run`;
- `get_station_state`;
- `get_related_events`;
- `compare_policies`;
- `explain_offer_facts`.

Copilot được tự do về diễn đạt và suy luận vận hành trong phạm vi evidence. Nếu đề xuất action, phải tách rõ `Đề xuất` và `Dữ kiện`, đồng thời không thực thi.

### 11.3 Explanation fact bundle

LLM phải nhận structured bundle gồm:

- recommended/baseline offer identity;
- optimized and baseline start/completion;
- deadline and margin;
- travel/wait;
- cost and saving amount/percent;
- tariff windows/provenance;
- station load before/after;
- affected requests;
- verification and freshness status.

Nếu field thiếu, explanation phải nói thiếu dữ liệu thay vì suy diễn.

### 11.4 Memory

- Persist turns trong database.
- Prompt dùng summary bền vững + 10–20 lượt gần + retrieved context cần thiết.
- Summary có version và được regenerate khi constraint thay đổi lớn.
- Không đưa toàn bộ audit/event log vào prompt mặc định.
- Có deterministic fallback khi provider timeout/unavailable.

### 11.5 Evaluation

- Multi-turn clarification.
- User đổi xe/SOC/deadline/location.
- User hỏi “tại sao” ở offer cũ sau reoptimization.
- Address không geocode được.
- Không có feasible offer.
- LLM không hallucinate cost/station/status.
- Operator hỏi request khác với selected context.
- Provider timeout và malformed tool output.

---

## 12. Kế hoạch triển khai theo phase

## P0 — Khóa baseline và hợp đồng migration

**Status:** `COMPLETE`

### Mục tiêu

Tạo baseline tái lập, xác nhận contract cần giữ và khóa đường migration trước khi thêm database.

### Tasks

- [x] `P0-01` Chạy full Python tests, frontend unit/lint/build và E2E khả dụng; ghi command, duration, pass/fail.
- [x] `P0-02` Tạo state ownership inventory: request/offer/proposal/runtime/event/conversation.
- [x] `P0-03` Chốt API v2 schemas và compatibility window cho API cũ.
- [x] `P0-04` Chốt PostgreSQL/SQLite repository contract và migration strategy.
- [x] `P0-05` Chụp screenshot baseline Driver/Operator desktop/mobile bằng Chrome.
- [x] `P0-06` Reproduce và điều tra test location optimization bị flaky trong full suite.
- [x] `P0-07` Ghi ADR cho job queue bằng PostgreSQL và SSE/poll fallback.
- [x] `P0-08` Đánh dấu UI docs cũ là historical target nếu mâu thuẫn, chưa xóa acceptance evidence hữu ích.

### Quality gate

- Baseline failures đều có mã issue/discovery, không có failure vô danh.
- API/data/authority contract được review bằng test hoặc ADR.
- Có rollback plan cho migration.
- Không thay đổi product behavior ngoài regression fix được test.

### Phase completion record

- Started at: `2026-08-24`
- Completed at: `2026-08-24`
- Base commit: `4647135`
- Completion commit: `b2b4dcf`
- Evidence IDs: `E-006` đến `E-010`
- Remaining risks: `D-006` đến `D-010` đã có owner phase; không còn failure vô danh.

## P1 — Durable persistence foundation

**Status:** `COMPLETE`

### Mục tiêu

Thay business state trong RAM bằng repository bền vững mà không thay authority semantics.

### Tasks

- [x] `P1-01` Bật SQLAlchemy 2, Alembic và PostgreSQL driver.
- [x] `P1-02` Thêm database service vào Compose và config production-safe.
- [x] `P1-03` Tạo migration cho driver session, request, conversation, event, idempotency.
- [x] `P1-04` Tạo repository interfaces và SQL implementations.
- [x] `P1-05` Tạo `DurableRequestService` inject `Database`; instance không giữ business state. Legacy `/api/product` singleton được giữ đúng compatibility window và sẽ bị UI/API v2 thay thế ở P2.
- [x] `P1-06` Persist request/conversation/event trong transaction.
- [x] `P1-07` Thêm restart persistence test và concurrent write/version test.
- [x] `P1-08` Thêm migration upgrade/downgrade smoke test trên database disposable.
- [x] `P1-09` Định nghĩa explicit demo reset scope; reset không đồng nghĩa refresh.

### Quality gate

- Tạo ít nhất hai request, restart backend, cả hai vẫn đọc được.
- Hai backend process đọc cùng một authoritative projection.
- Duplicate POST với cùng idempotency key không tạo hai request.
- Migration mới chạy trên DB sạch và upgrade từ baseline được hỗ trợ.

### Rollback

- Giữ repository interface và optional in-memory adapter cho unit tests trong migration window.
- Không xóa code path cũ trước khi parity tests đạt.

### Phase completion record

- Started at: `2026-08-24`
- Completed at: `2026-08-24`
- Base commit: `ccf44a9`
- Completion commit: `04b5b85`
- Evidence IDs: `E-012` đến `E-016`
- Remaining risks: PostgreSQL runtime check chưa chạy vì máy không có Docker/PostgreSQL daemon (`D-011`, `R-008`); bắt buộc chạy trong CI/release gate trước deploy.

## P2 — Request identity, lifecycle và refresh consistency

**Status:** `COMPLETE`

### Mục tiêu

Loại bỏ `RQ-1042`, tách refresh khỏi reset và bảo đảm mọi client thấy cùng một state.

### Tasks

- [x] `P2-01` Server-generated UUID và signed anonymous Driver session tối thiểu.
- [x] `P2-02` API list/detail request theo session; Operator projection thấy toàn bộ demo scope.
- [x] `P2-03` Persist request state machine, version và transition events.
- [x] `P2-04` Frontend route/state dùng request ID thật.
- [x] `P2-05` Refresh button, page reload và role switch dùng chung server projection.
- [x] `P2-06` Browser storage chỉ giữ signed session identity; không giữ offer/decision/runtime truth.
- [x] `P2-07` Idempotent submit/selection intent và stale version handling; canonical legacy workflow vẫn revalidate trước ActionProposal trong compatibility window.
- [x] `P2-08` Request history và active request selector.
- [x] `P2-09` Reset demo thành explicit action có confirmation và session scope.

### Quality gate

- Refresh, F5 và chuyển Driver ↔ Operator hiển thị cùng request/version.
- Hai Driver session không đọc request riêng của nhau.
- Operator thấy request mới không cần hard-code URL.
- Constraint change làm invalid offer/proposal cũ đúng contract.

### Phase completion record

- Started at: `2026-08-24`
- Completed at: `2026-08-24`
- Base commit: `75db81b`
- Completion commit: `d41586d`
- Evidence IDs: `E-018` đến `E-021`
- Remaining risks: offers/proposal/runtime của legacy compatibility service chưa durable; P4 chuyển execution/result projection sang job store (`D-013`).

## P3 — Real station catalog và truthful operational status

**Status:** `COMPLETE`

### Mục tiêu

Đưa 5.850 station registry vào data path deployable và gỡ A/B/C khỏi production UI.

### Tasks

- [x] `P3-01` Tạo station catalog schema/import command có snapshot version.
- [x] `P3-02` Index text, connector, province và bounded geo preselection.
- [x] `P3-03` Station list/detail/search API có pagination.
- [x] `P3-04` Operator `Trạm sạc` list/map dùng registry thật.
- [x] `P3-05` Driver structured input bỏ lựa chọn A/B/C; preference đi qua candidate thật.
- [x] `P3-06` Tách registry capability, simulated runtime và telemetry unknown trong UI/API.
- [x] `P3-07` Giữ A/B/C chỉ trong tests và Simulation Lab namespace.
- [x] `P3-08` Verify OSRM/geocoder deployment contract và failure UI.

### Quality gate

- Search/filter 5.850 trạm đáp ứng target latency.
- Không có UI production mặc định gọi A/B/C là trạm hiện hành.
- Registry-only station không hiển thị xanh `Bình thường` nếu không có telemetry.
- Map không render toàn bộ marker ngoài viewport.

### Phase completion record

- Started at: `2026-08-24`
- Completed at: `2026-08-24`
- Base commit: `d51a424`
- Completion commit: `8bdf02c`
- Evidence IDs: `E-023` đến `E-026`
- Remaining risks: PostgreSQL runtime gate vẫn chờ môi trường CI/release (`D-011`); OSM public tiles có thể bị chặn nên UI có degraded background trung thực; connector/power provenance mô phỏng tiếp tục được theo dõi qua `D-014`/`R-016`.

## P4 — Event-driven optimization và realtime projections

**Status:** `COMPLETE`

### Mục tiêu

Mỗi request/runtime event tự kích hoạt tối ưu có persist, không cần người dùng bấm qua slide.

### Tasks

- [x] `P4-01` Tạo optimization job/run/offer/policy result schemas và migrations.
- [x] `P4-02` Tạo transactional job enqueue từ domain event.
- [x] `P4-03` Worker claim/retry/deduplicate jobs; stale worker lease được reclaim có evidence.
- [x] `P4-04` Build consistent network snapshot từ active requests, obligations và station state, giữ tách biệt registry/runtime provenance.
- [x] `P4-05` Candidate preselection, bounded OSRM evidence cache và bounded solve; worker tái sử dụng provider cache giữa các job.
- [x] `P4-06` Persist P-036 + `NEAREST_STATION` + `EARLIEST_COMPLETION` trên cùng snapshot/denominator; `LEAST_LOADED` báo `UNAVAILABLE` khi chưa có runtime load thay vì bịa baseline.
- [x] `P4-07` Atomic publish projection/events sau run.
- [x] `P4-08` SSE stream + polling fallback; Driver/Operator dùng polling 2 giây và API có cursor/SSE.
- [x] `P4-09` Trigger reoptimization cho request, acceptance, expiry, fault, runtime event và rolling tick; external event/bucket dedup chống enqueue lặp và selection revalidation không tự đổi trạm.
- [x] `P4-10` Timeout/fallback semantics và partial failure reporting; retry/terminal failure/lease expiry/baseline unavailable đều có trạng thái bền vững.
- [x] `P4-11` Load/performance benchmark và query/solver profiling (`E-029`, `E-030`).

### Quality gate

- Driver A submit tạo run; Driver B submit tạo run mới xét cả A+B trong affected scope.
- Active accepted session không bị reassignment trái contract.
- Worker restart không mất job và không công bố duplicate offer set.
- P036/baseline comparison dùng cùng snapshot/denominator.
- HTTP submit không block chờ solver.

### Performance targets ban đầu

- Request submit p95 < 300 ms.
- Projection read p95 < 500 ms.
- First verified results p95 < 5 giây cho candidate set chuẩn demo.
- Operator update < 2 giây sau persisted event.
- Không candidate nào vượt hard solve deadline mà không tạo timeout evidence.

### Phase completion record

- Started at: `2026-08-24`
- Completed at: `2026-08-24`
- Base commit: `160c4c2`
- Completion commit: `4d3624f`
- Evidence IDs: `E-027` đến `E-033`
- Remaining risks: PostgreSQL multi-worker runtime gate vẫn chờ CI/release (`D-011`, `R-008`); exact-solver production profile chờ telemetry authoritative (`D-016`); SSE frontend hiện dùng polling fallback 2 giây làm primary và sẽ được harden ở P8.

## P5 — Driver Recommendation Experience

**Status:** `COMPLETE`

### Mục tiêu

Biến kết quả tối ưu thành khoảnh khắc quyết định rõ, gọn và dễ hiểu.

### Tasks

- [x] `P5-01` Refactor Driver information architecture theo lifecycle.
- [x] `P5-02` Implement optimization loading/progress từ persisted run.
- [x] `P5-03` Desktop result dialog + mobile bottom sheet.
- [x] `P5-04` Top 3 + expand to 10 candidates.
- [x] `P5-05` Compact cards, verified selection rules và detail pane.
- [x] `P5-06` Map card/marker synchronization và Google Maps directions.
- [x] `P5-07` Auto-open/version/dismiss behavior đúng accessibility.
- [x] `P5-08` Structured explanation endpoint/artifact + deterministic fallback.
- [x] `P5-09` LLM explanation của station/time/cost/deadline từ fact bundle.
- [x] `P5-10` Collapse form sau submit; gộp duplicate status/proposal surfaces.
- [x] `P5-11` Vietnamese number/time/date formatting regression tests.
- [x] `P5-12` Desktop/mobile/keyboard/screen-reader E2E và screenshots trước/sau.

### Quality gate

- Không cần scroll để biết có kết quả.
- Trong tối đa hai thao tác, Driver hiểu best option, mở map hoặc chọn trạm.
- Chỉ verified offer được chọn.
- Explanation không chứa số ngoài fact bundle.
- Reload giữ overlay/result/decision đúng version, nhưng không gây auto-open loop.

### Phase completion record

- Started at: `2026-08-24`
- Completed at: `2026-08-24`
- Base commit: `66f8a66`
- Completion commit: `ca03423`
- Evidence IDs: `E-034` đến `E-037`
- Remaining risks: nền OSM có thể bị chặn bởi mạng trình duyệt nhưng marker vẫn dùng tọa độ thật; diễn giải LLM live là opt-in có chủ đích vì có thể phát sinh chi phí, mặc định dùng deterministic fallback; so sánh khung giờ chỉ được diễn giải khi economics artifact cung cấp bằng chứng tương ứng.

## P6 — Live Operator Workspace

**Status:** `COMPLETE`

### Mục tiêu

Thay dashboard mô phỏng dài bằng workspace điều phối request thật.

### Tasks

- [x] `P6-01` KPI projections có source/time và honest empty states.
- [x] `P6-02` Live request queue, filters, risk sorting và selected context.
- [x] `P6-03` Request decision/detail drawer.
- [x] `P6-04` Related station load/session view.
- [x] `P6-05` Business activity feed + technical disclosure.
- [x] `P6-06` Live same-snapshot policy comparison và delta view.
- [x] `P6-07` Di chuyển Scenario Center sang Simulation Lab hoặc xóa khỏi product navigation.
- [x] `P6-08` Contextual Copilot drawer placeholder dùng persisted context.
- [x] `P6-09` Responsive Operator mobile/tablet behavior.
- [x] `P6-10` Cross-role E2E: Driver event xuất hiện đúng trên Operator.

### Quality gate

- Operator mở trang và nhận ra việc cần xử lý trong 5 giây.
- Request vừa submit xuất hiện mà không reload thủ công.
- Click row cập nhật detail/comparison/copilot context đồng bộ.
- Không có giant empty panels hoặc lỗi Scenario/Comparison trên primary dashboard.
- Không trộn Simulation Lab metrics với live projections.

### Phase completion record

- Started at: `2026-08-24`
- Completed at: `2026-08-24`
- Base commit: `6f0dd6e`
- Completion commit: `08c62df`
- Evidence IDs: `E-038` đến `E-043`
- Remaining risks: runtime load thật chưa có source nên chính sách ít tải hiển thị unavailable thay vì suy diễn; contextual Copilot ở phase này là read-only deterministic preview và sẽ được nối conversation service tại P7; trang hồ sơ kỹ thuật cũ còn được giữ để đối chiếu và sẽ được dọn ở P8.

## P7 — Conversational Driver Agent và Operator Copilot

**Status:** `COMPLETE`

### Mục tiêu

Cho LLM đủ không gian hội thoại/suy luận nhưng giữ authority boundaries.

### Tasks

- [x] `P7-01` Persisted conversation service và context retrieval.
- [x] `P7-02` Driver assistant tạo draft có cấu trúc và chỉ kích hoạt tool vị trí/tối ưu sau xác nhận của tài xế.
- [x] `P7-03` Context summary + recent-turn strategy.
- [x] `P7-04` Operator read-only tools và contextual Copilot.
- [x] `P7-05` Evidence citation/freshness in answers.
- [x] `P7-06` Deterministic fallback, timeout và malformed-output handling.
- [x] `P7-07` Prompt/tool observability không log secret hoặc nội dung hội thoại vào event payload.
- [x] `P7-08` Multi-turn and hallucination eval suite.
- [x] `P7-09` Vietnamese consistency và technical-term presentation mapping.

### Quality gate

- Driver thay đổi constraint qua nhiều lượt mà không giữ offer stale.
- Operator hỏi request A không nhận evidence của request B.
- LLM không quyết feasibility hoặc numeric schedule.
- Provider unavailable vẫn có câu trả lời/failure state hữu ích.
- Reload giữ hội thoại và context đúng request.

### Completion record

- Started at: `2026-08-24`.
- Completed at: `2026-08-24`.
- Base commit: `211b4d3`.
- Evidence IDs: `E-044` đến `E-048`.
- Implementation: Driver conversation được lưu theo UUID request, gom facts qua nhiều lượt, resolve deadline theo ngày Việt Nam và áp dụng vào form mà không tạo request mới. Draft không enqueue optimizer cho đến khi vị trí/canonical input được tài xế xác nhận. Operator conversation được lưu riêng trong projection, đọc đúng request/offers/events và không có write tool.
- LLM path: Responses API structured output là opt-in (`P036_CONVERSATION_LLM_ENABLED=false` mặc định), `store:false`, có timeout và numeric grounding guard. Quality gate không gọi provider trả phí; deterministic grounded fallback là đường chạy mặc định.
- Remaining risks: môi trường local hiện chặn outbound Nominatim nên arbitrary-address live E2E dừng ở degraded state trung thực; deployment cần `P036_GEOCODER_BASE_URL`. LLM live chưa được gọi do cost guardrail, chỉ được xác minh bằng mock/schema tests.

## P8 — UI simplification, accessibility và resilience

**Status:** `COMPLETE`

- Started at: `2026-08-24`.
- Base commit: `8268b6d`.

### Mục tiêu

Dọn toàn bộ technical clutter, duplicate UI và polish responsive sau khi data flow đã ổn.

### Tasks

- [x] `P8-01` Content inventory: keep/merge/remove cho mọi primary surface (`docs/ui_ux/P8_CONTENT_INVENTORY.md`).
- [x] `P8-02` Việt hóa primary UI và centralized copy mapping.
- [x] `P8-03` Technical details disclosure thống nhất.
- [x] `P8-04` Loading/empty/error/stale/offline/reconnect states.
- [x] `P8-05` Accessibility audit WCAG-oriented: focus, labels, contrast, reduced motion.
- [x] `P8-06` Responsive review ở breakpoint thực và device browser.
- [x] `P8-07` Visual regression snapshots mới.
- [x] `P8-08` Remove dead components/routes/API adapters sau parity evidence.

### Quality gate

- Không English/Vietnamese mix ở primary UI.
- Không raw enum/provenance ở primary card.
- Không overflow/overlap ở desktop/mobile acceptance viewport.
- Keyboard-only hoàn thành được core Driver journey.
- Operator density tốt nhưng không che hierarchy.

### Completion record

- Started at: `2026-08-24`.
- Completed at: `2026-08-24`.
- Base commit: `8268b6d`.
- Evidence IDs: `E-049` đến `E-053`.
- Implementation: primary Driver/Operator được Việt hóa và giảm clutter; disclosure kỹ thuật dùng một convention; loading/error/stale/reconnect có trạng thái trung thực; tablet/mobile hết overflow; contrast và keyboard gate đạt. Trang request detail chỉ còn durable API v2, không ghép snapshot mô phỏng.
- Visual evidence: `docs/ui_ux/evidence/p8/driver-clean-desktop.png`, `driver-clean-mobile.png`, `operator-live-desktop.png`, `operator-live-mobile.png`.
- Remaining risks: bộ spec lịch sử của luồng in-memory A/B/C được loại khỏi active Playwright match nhưng giữ làm migration reference; P10 phải viết lại fault/recovery/cross-browser trên durable request trước khi xóa file. Production auth/dependency topology thuộc P9.

## P9 — Deploy, security, observability và performance hardening

**Status:** `IN_PROGRESS`

### Mục tiêu

Chạy ổn định trong topology deploy nhiều process với dependency thật.

### Tasks

- [x] `P9-01` Production Compose/deployment topology: frontend, API, worker, PostgreSQL, OSRM.
- [ ] `P9-02` Explicit migration release step và backup/restore rehearsal.
- [x] `P9-03` Readiness/liveness cho DB, worker, OSRM, geocoder, LLM degraded mode.
- [x] `P9-04` CORS/session/cookie/CSRF policy phù hợp deployment topology.
- [x] `P9-05` Rate limiting, request size limit và abuse protection cho chat/geocoder.
- [x] `P9-06` Structured logs, metrics, correlation IDs và error monitoring.
- [ ] `P9-07` Load test concurrent submit/read/SSE/worker.
- [ ] `P9-08` Failure drills: DB restart, worker crash, OSRM timeout, LLM timeout.
- [x] `P9-09` Data retention và demo reset procedure.
- [x] `P9-10` Production config validation fail-fast; không fallback public service trong production.

### Phase P9 execution record

- Status: IN_PROGRESS
- Started at: `2026-08-24`
- Base commit: `c29c7fb`
- Tasks completed: `P9-01`, `P9-03`, `P9-04`, `P9-05`, `P9-06`, `P9-09`, `P9-10`
- Implementation: Compose có release migration gate và secret bắt buộc; production config fail-fast; exact-origin CORS; operator login bằng token ký có hạn; payload/rate guard; correlation JSON log và bounded metrics; liveness/readiness probe DB, worker/scheduler heartbeat, OSRM, geocoder; backup/restore tooling và retention runbook.
- Tests/evidence IDs: `E-054`, `E-055`
- Remaining risks: distributed ingress rate limit vẫn là yêu cầu khi scale nhiều API replica; backup/restore, service restart và near-production load test chưa chạy vì Docker daemon/PostgreSQL client/OSRM dataset không khả dụng trên host.
- Next action: chạy staging rehearsal cho `P9-02/P9-07/P9-08`; không tuyên bố quality gate production trước evidence này.

### Quality gate

- Multi-worker consistency test đạt.
- Restart từng service không mất durable request/run/event.
- Backup restore có bằng chứng.
- Degraded dependencies hiển thị đúng, không fabricate fallback.
- Performance targets P4 đạt trong topology gần production.

## P10 — Final E2E, demo evidence và closeout

**Status:** `IN_PROGRESS` — application closeout đã có live evidence; production closeout vẫn chờ staging gate tại `D-027`.

### Mục tiêu

Chứng minh sản phẩm hoàn chỉnh, cập nhật tài liệu và loại bỏ demo debt còn lại.

### Tasks

- [ ] `P10-01` Full clean-database E2E Driver A + Driver B + Operator.
- [ ] `P10-02` Fault/reoptimization/fresh acceptance E2E.
- [ ] `P10-03` Refresh/reload/backend restart/multi-worker E2E.
- [x] `P10-04` Cost/time explanation evidence review.
- [x] `P10-05` Same-snapshot policy comparison review.
- [x] `P10-06` Desktop/mobile screenshots và live demo script.
- [x] `P10-07` Full Python/frontend/E2E/accessibility/performance gates (local/application gate; production topology vẫn theo D-027).
- [x] `P10-08` Update architecture, Product docs, deployment docs và README.
- [x] `P10-09` Mark superseded docs và remove dead demo path.
- [ ] `P10-10` Final risk acceptance và Product Owner review.

### Final demo acceptance flow

1. Driver A tạo request bằng xe/SOC/deadline/address.
2. Request được lưu và có ID mới.
3. Operator thấy request A và optimization progress.
4. Driver A nhận overlay Top-K, map và explanation.
5. Driver B tạo request; hệ thống tính lại affected scope.
6. Operator thấy assignment/load/KPI thay đổi và comparison cùng snapshot.
7. Driver chọn offer; workflow revalidate đúng source version.
8. Fault làm offer/session bị ảnh hưởng; hệ thống tạo alternative và yêu cầu fresh acceptance.
9. Reload cả hai UI và restart backend; state vẫn nhất quán.
10. Copilot giải thích thay đổi với evidence refs; không tự thực thi action.

### Final quality gate

- Tất cả phase P0–P9 `COMPLETE` hoặc có waiver được Product Owner ghi rõ.
- Full test suite pass hoặc known failure có accepted risk rõ ràng; không có failure bị che.
- Không còn hard-coded request ID/A-B-C trong production journey.
- Không còn Product business state phụ thuộc process memory.
- Documentation khớp implementation và deployment thực tế.

## P11 — Xác thực Driver và Operator

**Status:** `COMPLETE`

### Mục tiêu

Bắt buộc xác thực ở cả hai vai trò, gắn lịch sử Driver vào tài khoản bền vững và giữ đường nâng cấp không mất dữ liệu từ phiên ẩn danh cũ.

### Tasks

- [x] `P11-01` Account schema + Alembic migration, email unique và password hash.
- [x] `P11-02` Driver đăng ký/đăng nhập/me và ownership isolation.
- [x] `P11-03` Claim phiên Driver ẩn danh đã ký khi đăng ký.
- [x] `P11-04` Operator username/password login bắt buộc; không có self-registration.
- [x] `P11-05` Driver/Operator login UI, logout, route protection và account indicator.
- [x] `P11-06` Production fail-fast khi anonymous Driver bật hoặc thiếu Operator credential.
- [x] `P11-07` Backend, migration, accessibility, responsive, build và E2E evidence.

### Security boundary

- Frontend không quyết định quyền truy cập; mọi Driver request được kiểm tra theo session owner và mọi Operator API kiểm tra bearer token.
- Development credential không được dùng ở production; production chỉ nhận credential từ secret/configuration store.
- Không có endpoint đăng ký Operator hoặc đưa password hash/token vào response/log.

---

## 13. Cross-cutting Definition of Done

Một task chỉ được check khi:

- Code hoặc tài liệu thực sự tồn tại trong worktree.
- Có test phù hợp hoặc lý do có bằng chứng vì sao không thể test.
- Lint/build/type checks liên quan đã chạy.
- Failure path được xét, không chỉ happy path.
- Không đọc/ghi secret.
- UI thay đổi có screenshot/browser verification khi browser khả dụng.
- API/data change có migration/compatibility note.
- File master plan được cập nhật cùng trạng thái và evidence.
- `git diff --check` pass.
- Không tự commit/push nếu chưa được yêu cầu.

---

## 14. Risk register

| ID | Risk | Severity | Mitigation | Owner phase | Status |
| --- | --- | --- | --- | --- | --- |
| `R-001` | Migration làm thay đổi canonical authority semantics | Critical | Repository chỉ persist/restore typed state; contract regression tests | P0–P2 | Open |
| `R-002` | Multi-worker duplicate optimization | High | DB job claim + dedup key + atomic result publish | P4 | Mitigated; PostgreSQL CI gate remains |
| `R-003` | Solver latency làm UI treo | High | Async worker, bounded candidate, timeout, progress state | P4 | Mitigated for simulation; exact path monitor |
| `R-004` | 5.850 stations gây query/map chậm | High | Index, viewport query, clustering/bounded render | P3 | Open |
| `R-005` | Registry bị hiểu nhầm là telemetry live | Critical | Separate source/status fields and labels | P3/P6 | Open |
| `R-006` | LLM hallucinate cost/time/feasibility | Critical | Structured fact bundle, tools, eval, deterministic fallback | P5/P7 | Open |
| `R-007` | SSE disconnect làm UI stale | Medium | Cursor reconnect + polling fallback + freshness marker | P4/P8 | Poll fallback implemented; SSE hardening open |
| `R-008` | SQLite behavior lệch PostgreSQL | High | PostgreSQL CI/integration tests for lock/job/migration | P1/P4 | Open |
| `R-009` | Old UI docs khiến agent khôi phục A/B/C/Scenario layout | High | Source priority + superseded notices | P0/P10 | Open |
| `R-010` | Test optimization flaky dưới full-suite load | High | Full suite pass + focused 5/5; tiếp tục giữ deterministic budgets, không tăng timeout mù | P0/P3 | Monitoring |
| `R-011` | Public geocoder/OSRM rate or network failure | Medium | Self-host/private endpoints in prod, truthful degraded UI | P3/P9 | Open |
| `R-012` | Reset demo xóa nhầm dữ liệu | Critical | Explicit scoped reset, confirmation, environment guard | P1/P2/P9 | Open |
| `R-013` | Conversation growth tăng cost/latency | Medium | Summary + recent turns + bounded retrieval | P7 | Open |
| `R-014` | Comparison thiên lệch do khác workload/denominator | Critical | Persist shared snapshot and fairness contract | P4/P6 | Snapshot/denominator fixed; Operator presentation open |
| `R-015` | UI redesign trước data flow dẫn đến làm lại | High | Enforce phase dependencies; P5/P6 chỉ sau P1–P4 gates | All | Open |
| `R-016` | Connector/power profile mô phỏng bị hiểu nhầm là telemetry hay capability đã xác minh | Critical | Gắn provenance riêng, label “cấu hình mô phỏng”, không suy diễn online/availability | P3/P4/P6 | Mitigated, monitor |

---

## 15. Discovery log

Mỗi phát hiện mới dùng mẫu:

```text
### D-XXX — Tên phát hiện
- Date:
- Found during phase/task:
- Severity:
- Evidence:
- Impact:
- Decision:
- Plan change:
- Status:
```

### D-001 — Product state là process-local singleton

- Date: `2026-08-24`
- Found during phase/task: pre-plan architecture review.
- Severity: Critical.
- Evidence: module-global `ProductDemoService`; requests/events/runtime collections trong RAM.
- Impact: mất data khi restart và sai state khi nhiều worker.
- Decision: PostgreSQL + repositories là tiền đề bắt buộc.
- Plan change: tạo P1 trước mọi redesign product behavior.
- Status: Open.

### D-002 — Driver request identity hard-code

- Date: `2026-08-24`
- Found during phase/task: live/source Driver review.
- Severity: Critical.
- Evidence: `DRIVER_REQUEST_ID = "RQ-1042"`; Operator nav link cùng ID.
- Impact: không hỗ trợ nhiều request/driver và reload semantics sai.
- Decision: server-generated UUID + session-scoped list/detail.
- Plan change: P2.
- Status: Open.

### D-003 — Scenario và comparison không dùng request live

- Date: `2026-08-24`
- Found during phase/task: Operator review.
- Severity: High.
- Evidence: `EV-A…H`, `station-a/b`, `CMP-*` fixtures.
- Impact: demo giống slide và không chứng minh tác động của P-036.
- Decision: event-driven run + same-snapshot comparison; fixture chỉ ở Simulation Lab.
- Plan change: P4/P6.
- Status: Open.

### D-004 — Operator live page đang lỗi Scenario/Comparison

- Date: `2026-08-24`
- Found during phase/task: Chrome review.
- Severity: High.
- Evidence: Scenario Center “Chưa tải được mô phỏng”; comparison “Không thể tải bảng so sánh chính sách”.
- Impact: primary demo surface trông hỏng ngay khi mở.
- Decision: ghi baseline failure ở P0; gỡ khỏi primary dashboard ở P6.
- Plan change: P0-01/P6-07.
- Status: Open.

### D-005 — Driver recommendation nằm dưới fold

- Date: `2026-08-24`
- Found during phase/task: Chrome full-page review.
- Severity: High.
- Evidence: form/conversation/status surfaces nằm trước Top-K.
- Impact: Driver không nhận thấy kết quả chính.
- Decision: Recommendation Overlay auto-open theo run version.
- Plan change: P5.
- Status: Open.

### D-006 — Màu Driver/Operator không đạt WCAG AA

- Date: `2026-08-24`.
- Found during phase/task: P0-01 Chrome E2E accessibility.
- Severity: High.
- Evidence: Driver author label contrast `4.18:1`; nhiều Operator action/label chỉ `2.74–4.46:1` trong axe output.
- Impact: nội dung khó đọc và hai accessibility tests fail.
- Decision: dùng token màu semantic có contrast gate; không giữ xanh nhạt làm text/action trên nền trắng.
- Plan change: P5/P6/P8.
- Status: Open.

### D-007 — Location E2E phụ thuộc routing provider nhưng chưa có degraded contract đủ nhanh

- Date: `2026-08-24`.
- Found during phase/task: P0-01 Chrome E2E.
- Severity: High.
- Evidence: cả browser-location và address-location chờ `2.1m` rồi fail khi không có `P036_OSRM_BASE_URL` khả dụng.
- Impact: người dùng đã chọn được vị trí nhưng không nhận kết quả/map; demo trông như treo.
- Decision: P3 bổ sung provider health, timeout có giới hạn và degraded UI trung thực; E2E dùng OSRM local/mock contract miễn phí.
- Plan change: P3-04/P3-05/P3-08/P9.
- Status: Open.

### D-008 — Reset liên vai chưa ổn định

- Date: `2026-08-24`.
- Found during phase/task: P0-01 Chrome E2E.
- Severity: Critical.
- Evidence: cross-role reset timeout `3.0m`; final acceptance reset/repeat fail `1.6m`.
- Impact: đúng nhóm lỗi reload/làm mới không đồng bộ mà Product Owner đã quan sát.
- Decision: reset phải là command có scope/idempotency, không phải refresh; persistence tests phải bao phủ Driver và Operator cùng projection.
- Plan change: P1-07/P1-09/P2-08/P8.
- Status: Open.

### D-009 — Operator Copilot interaction có selector/state không ổn định

- Date: `2026-08-24`.
- Found during phase/task: P0-01 Chrome E2E.
- Severity: High.
- Evidence: keyboard test và transport-failure test chờ nút `Hỏi Copilot` tới timeout.
- Impact: trợ lý không thể tin cậy bằng bàn phím hoặc khi mạng lỗi.
- Decision: tách selected context, enabled state và transport state; redesign chat nhiều lượt có test keyboard/network rõ ràng.
- Plan change: P6/P7/P8.
- Status: Open.

### D-010 — Driver tablet overflow và visual baseline đã lỗi thời

- Date: `2026-08-24`.
- Found during phase/task: P0-01 Chrome E2E.
- Severity: High.
- Evidence: viewport `768×1024` có `scrollWidth=800`; ba visual tests sai kích thước/hierarchy.
- Impact: tablet có cuộn ngang; snapshot không còn bảo vệ đúng target UI.
- Decision: sửa responsive structure ở P5, sau review mới cập nhật golden snapshots.
- Plan change: P5/P8.
- Status: Open.

### D-011 — Máy thực thi không có PostgreSQL/Docker daemon

- Date: `2026-08-24`.
- Found during phase/task: P1-02/P1-08 integration verification.
- Severity: Medium for local demo, High before deployment.
- Evidence: `docker compose up -d postgres` không kết nối được `dockerDesktopLinuxEngine`; không có Docker Desktop, Podman, `psql` hoặc PostgreSQL service cục bộ.
- Impact: migration/repository đã test SQLite nhưng PostgreSQL runtime dialect chưa được thực thi trên máy này.
- Decision: không cài nền tảng container lớn ngoài scope; giữ PostgreSQL Compose/config và bắt buộc CI/release gate chạy migration + repository integration trên PostgreSQL trước deploy.
- Plan change: P8/P9 CI gate; `R-008` tiếp tục Open.
- Status: Open.

### D-012 — Full-repository ruff baseline có lỗi ngoài P1

- Date: `2026-08-24`.
- Found during phase/task: P1 quality gate.
- Severity: Low.
- Evidence: 7 lỗi trong `scripts/log_manual.py`, M4 contracts/evaluation, example tool và ACN adapter; targeted persistence ruff pass.
- Impact: không thể dùng `ruff check .` làm gate xanh cho P1 nếu chưa sửa baseline ngoài phase.
- Decision: ghi baseline, không trộn cleanup không liên quan vào persistence checkpoint; xử lý ở P8.
- Plan change: P8 quality cleanup.
- Status: Open.

### D-013 — Compatibility solver state chưa durable cùng request projection

- Date: `2026-08-24`.
- Found during phase/task: P2 frontend/API migration.
- Severity: High.
- Evidence: UUID/session/request/selection đã nằm trong SQL; offers, ActionProposal và runtime artifacts vẫn do legacy `ProductDemoService` in-memory giữ trong compatibility window.
- Impact: reload cùng process giữ đầy đủ UI, nhưng restart backend chỉ khôi phục request/conversation/status đã lưu và trung thực hiển thị chưa có offers.
- Decision: không serialize/pickle canonical object; P4 persist optimization run/offers/proposals từ worker atomically rồi frontend đọc projection đó.
- Plan change: P4-01 đến P4-06 là điều kiện xóa compatibility singleton.
- Status: Open.

### D-014 — Vị trí registry là dữ liệu nguồn nhưng connector profile hiện dùng cho mô phỏng

- Date: `2026-08-24`.
- Found during phase/task: P3 station catalog import và live UI review.
- Severity: Critical nếu trình diễn sai nguồn.
- Evidence: snapshot 5.850 trạm có provenance vị trí `vinfast_official+evcs.vn`; `connector_provenance.confidence=P036_SIMULATED` cho cấu hình connector/power được Product dùng để chạy demo.
- Impact: không được gọi connector/power là telemetry live hoặc tình trạng đã xác minh; registry station cũng không được tự động gắn nhãn online/rảnh/bình thường.
- Decision: API giữ provenance tách biệt; Operator detail dùng nhãn “Năng lực và cấu hình mô phỏng”, operational status mặc định `TELEMETRY_UNKNOWN`; P4 network snapshot phải giữ cùng ranh giới nguồn.
- Plan change: thêm `R-016`; P4-04/P6-01 phải hiển thị freshness/source và không hợp nhất registry với runtime.
- Status: Mitigated in P3, monitor through P4/P6.

### D-015 — Durable projection từng bị mất khỏi Driver sau reload

- Date: `2026-08-24`.
- Found during phase/task: P4 browser validation sau khi worker đã persist kết quả.
- Severity: High.
- Evidence: trước fix, SQL có run hoàn tất và 3 offers nhưng `refresh()` gán `offers: []` cho request v2; F5 hiện “Chưa có phương án đã xác minh” và làm mất map trên UI.
- Impact: backend đúng nhưng demo tạo cảm giác mất dữ liệu, phá mục tiêu persistence và làm hai vai không đồng bộ.
- Decision: hydrate `projection.offers` và `projection.location_result` cho cả reload lẫn chuyển request lịch sử; browser đã xác nhận F5 giữ 3 phương án, 10 candidate và map.
- Plan change: thêm reload/historical-request restoration vào P5-07 và P8 cross-role regression.
- Status: Fixed in P4; regression protection tiếp tục ở P5/P8.

### D-016 — Exact CVXPY path quá chậm cho runtime mô phỏng nhiều trạm

- Date: `2026-08-24`.
- Found during phase/task: P4 live worker profiling.
- Severity: High.
- Evidence: exact path 10 candidate mất `32.300–33.618 ms`; giảm còn 4 candidate vẫn chịu model/solver overhead. `FAST_SIMULATION` dùng lịch xác định trên cấu hình runtime mô phỏng, OSRM và registry thật, hoàn tất run live `1.079 ms`.
- Impact: UI chờ lâu hơn target 5 giây dù HTTP submit đã async.
- Decision: `P036_LOCATION_EVALUATION_MODE=auto` dùng deterministic verified scheduling chỉ khi `runtime_mode=simulation` và recommender mặc định; custom/exact path không bị thay. Kết quả ghi rõ `evaluation_mode=FAST_SIMULATION`, connector/runtime vẫn mang provenance `P036_SIMULATED`.
- Plan change: P8/P9 phải benchmark exact path khi có telemetry thật; không được bỏ nhãn mô phỏng hoặc diễn giải fast path thành telemetry/live feasibility.
- Status: Mitigated for demo, exact-production benchmark remains open.

### D-017 — Kết quả tốt nhưng bị chìm dưới các bề mặt Driver trùng ý

- Date: `2026-08-24`.
- Found during phase/task: P5 browser review sau khi durable offer đã khôi phục qua reload.
- Severity: High.
- Evidence: kết quả nằm sau form, hội thoại, trạng thái và decision rail; đóng modal xong trang vẫn buộc Driver đọc lại cùng một trạng thái dưới nhiều cách diễn đạt.
- Impact: giảm độ chú ý vào quyết định chính và tạo cảm giác sản phẩm là màn kỹ thuật thay vì trợ lý cho người lái.
- Decision: dùng result dialog/mobile sheet làm decision surface chính; sau khi có kết quả thì thu gọn setup và hội thoại, ẩn status/rail trùng lặp cho đến khi có lựa chọn hoặc recovery; giữ result dock để mở lại có chủ đích.
- Plan change: hoàn tất P5-01/P5-03/P5-10 cùng một information architecture; Operator P6 cũng phải tránh lặp KPI, event và technical provenance trên nhiều card.
- Status: Fixed in P5.

### D-018 — Polling hàng chờ trả projection đầy đủ cho mọi request

- Date: `2026-08-24`.
- Found during phase/task: P6-01/P6-02 live queue inspection.
- Severity: High.
- Evidence: endpoint `/operator/requests` trả toàn bộ offers, candidates và provenance của mọi request sau mỗi chu kỳ 2 giây; payload tăng nhanh theo lịch sử demo.
- Impact: UI chậm dần khi dữ liệu được lưu đúng như mục tiêu sản phẩm, đi ngược yêu cầu realtime và khả năng deploy.
- Decision: thêm contract `compact=true&limit=100` cho hàng chờ và chỉ fetch projection đầy đủ của request đang chọn; event API nhận `request_id` để lấy đúng context.
- Plan change: P9 load test phải đo riêng compact queue và selected-detail polling; P8 loại bỏ adapter list cũ sau parity.
- Status: Fixed in P6.

### D-019 — Artifact so sánh chính sách thiếu trên các run cũ

- Date: `2026-08-24`.
- Found during phase/task: P6-06 browser review.
- Severity: Medium.
- Evidence: durable request cũ có offers nhưng không có `policy_comparison`; UI ban đầu hiển thị honest empty state. Reoptimization `ROLLING_TICK` bằng worker hiện hành hoàn tất trong `730 ms`, persist 3 offers và đủ 4 policy rows trên cùng snapshot.
- Impact: demo không thể chứng minh giá trị tối ưu nếu dùng run cũ; việc dựng số giả sẽ phá invariant evidence.
- Decision: giữ honest empty state cho dữ liệu lịch sử, chỉ hiển thị comparison khi artifact thật tồn tại; least-loaded tiếp tục unavailable khi thiếu runtime load.
- Plan change: P8/P10 seed demo phải tạo run bằng worker hiện hành; P9 migration/backfill chỉ thực hiện nếu có contract bằng chứng rõ.
- Status: Mitigated in P6; historical records intentionally not fabricated.

### D-020 — Driver chat tạo request/job mới ở mỗi lượt

- Date: `2026-08-24`.
- Found during phase/task: P7-01 live multi-turn review.
- Severity: Critical.
- Evidence: frontend gọi create request rồi legacy in-memory chat cho mỗi utterance; lượt bổ sung deadline/location không cùng durable transcript và optimizer chạy khi facts còn thiếu.
- Impact: trợ lý mất ngữ cảnh, hàng chờ bị phân mảnh và sinh kết quả `NO_FEASIBLE` không có ý nghĩa.
- Decision: hội thoại dùng một durable request; request draft ở `CLARIFICATION_REQUIRED`, không enqueue job; chỉ `LOCATION_UPDATED` sau xác nhận mới bắt đầu tối ưu.
- Plan change: P7-01/P7-02 và P8 empty/loading state review.
- Status: Fixed in P7.

### D-021 — Ô địa chỉ chỉ dò text trong station registry

- Date: `2026-08-24`.
- Found during phase/task: P7-02 Browser E2E với `43 Lương Khánh Thiện, Hà Nội`.
- Severity: High.
- Evidence: UI điền đúng địa chỉ từ hội thoại nhưng `/stations/search` trả rỗng vì địa chỉ tài xế không phải địa chỉ trạm.
- Impact: nút “Tìm địa chỉ” tạo kỳ vọng geocoding nhưng không đổi được địa chỉ tự do thành tọa độ.
- Decision: giữ registry match nhanh, fallback Nominatim-compatible provider có timeout/cache; phân biệt unavailable/not-found và không tạo tọa độ giả.
- Plan change: P9 cấu hình self-hosted `P036_GEOCODER_BASE_URL` và provider health gate.
- Status: Fixed in contract; local outbound provider remains unavailable and is shown honestly.

### D-022 — Copilot P6 là nút trả lời một lượt trong React state

- Date: `2026-08-24`.
- Found during phase/task: P7-04 source/live review.
- Severity: High.
- Evidence: hai nút câu hỏi cố định, answer mất khi reload, không thể hỏi tiếp và không có evidence reference.
- Impact: không đạt mục tiêu trợ lý vận hành theo context request.
- Decision: lưu operator conversation riêng theo request; endpoint chỉ đọc canonical/offers/events, trả evidence refs và chặn late response gắn sang request khác.
- Plan change: P8 polish conversation surface; P9 thêm auth/role enforcement trước production.
- Status: Fixed in P7.

### D-023 — Empty decision column và default `<details>` làm Driver UI trông hỏng

- Date: `2026-08-24`.
- Found during phase/task: P8-01 visual inventory sau P7 screenshot.
- Severity: High.
- Evidence: draft request không render decision component nhưng grid vẫn chừa cột phải; `<details>` không có `<summary>` render nhãn trình duyệt “Chi tiết”, còn `{offers.length && …}` render literal `0`.
- Impact: khoảng trắng lớn, nội dung vô nghĩa và hierarchy bị vỡ ngay trong luồng demo chính.
- Decision: render Conversation trực tiếp khi chưa có offer, chỉ mount decision column khi có nội dung, dùng one-column draft layout và chuyển demo controls xuống cuối trang.
- Plan change: P8-01/P8-06/P8-07.
- Status: Fixed in P8-01.

### D-024 — Raw backend detail và enum lạ rò ra giao diện chính

- Date: `2026-08-24`.
- Found during phase/task: P8-02 rà lại trạng thái lỗi và các trang chi tiết.
- Severity: High.
- Evidence: lớp API nối nguyên `Product: Not Found.` vào banner đỏ; các fallback copy thay dấu gạch dưới trong enum rồi hiển thị trực tiếp.
- Impact: giao diện lẫn Anh–Việt, lộ implementation detail và làm lỗi khởi tạo trông nghiêm trọng hơn bản chất.
- Decision: ánh xạ lỗi HTTP sang câu tiếng Việt có hành động tiếp theo; enum/event chưa biết dùng fallback trung tính, mã gốc chỉ được phép xuất hiện trong disclosure kỹ thuật.
- Plan change: P8-02/P8-03/P8-04.
- Status: Fixed in P8-02; tiếp tục audit disclosure ở P8-03.

### D-025 — Form Driver năm cột gây tràn ngang ở đúng viewport tablet 768 px

- Date: `2026-08-24`.
- Found during phase/task: P8-06 Browser viewport matrix.
- Severity: High.
- Evidence: tại `768×1024`, `documentElement.scrollWidth = 800` trong khi `innerWidth = 768`; chuỗi min-width của năm cột đẩy `vehicleSetup` ra ngoài parent.
- Impact: tablet có cuộn ngang và phần bên phải form bị cắt dù desktop/mobile không tái hiện.
- Decision: chuyển form thành hai cột từ breakpoint 1100 px, giữ một cột ở mobile; đo lại Driver/Operator/Stations tại 1440/768/390.
- Plan change: P8-06/P8-07.
- Status: Fixed; toàn bộ 9 tổ hợp route/viewport không overflow.

### D-026 — Bộ E2E quality cũ vẫn kiểm tra dashboard và luồng A/B/C đã bị thay thế

- Date: `2026-08-24`.
- Found during phase/task: P8-05 chạy `accessibility.spec.js`, `keyboard.spec.js`, `responsive.spec.js`.
- Severity: Medium.
- Evidence: test chờ `network-now` trên `/operator` và heading `So sánh phương án hiện tại`; UI hiện hành đúng là durable queue và Driver conversation cần ngày/vị trí. Không có axe failure trước các assertion legacy này.
- Impact: quality command mặc định tạo false negative và timeout 60 giây/test; không còn phản ánh primary surface.
- Decision: thêm quality spec read-only cho route hiện hành ngay trong P8; P8-08 phải cập nhật hoặc loại bỏ test legacy chỉ sau khi mapping coverage tương đương.
- Plan change: P8-05/P8-08.
- Status: Contained in P8-08: active Playwright gate chỉ chạy durable primary spec; historical files được giữ ngoài active match làm migration reference cho P10.

### D-027 — Host kiểm thử không có production dependency runtime

- Date: `2026-08-24`.
- Found during phase/task: P9-02/P9-07/P9-08.
- Severity: High for production evidence, none for local demo code path.
- Evidence: Docker CLI có nhưng `com.docker.service` dừng và tiến trình hiện tại không có quyền khởi động; Docker Desktop executable không tồn tại ở đường dẫn cài mặc định; `pg_dump`/`pg_restore` không có; `osrm-data` không có dataset đã prepare.
- Impact: không thể chạy PostgreSQL backup/restore, multi-container restart hoặc OSRM failure/load rehearsal thật trên host này.
- Decision: cung cấp tooling/runbook và automated component drills; giữ P9 `IN_PROGRESS`, không ngụy tạo evidence; staging phải chạy ba gate còn lại.
- Plan change: `P9-02`, `P9-07`, `P9-08` giữ unchecked; P10 application/demo verification có thể chuẩn bị nhưng final production closeout không được COMPLETE nếu chưa có staging evidence/waiver.
- Status: Open external environment blocker.

### D-028 — SQLite trả datetime không timezone làm UI lệch ngày/giờ

- Date: `2026-08-24`.
- Found during phase/task: P10 live Driver → Operator review.
- Severity: High cho deadline/timeline Driver và Operator.
- Evidence: timestamp `created_at` đọc từ SQLite mất `tzinfo`, chuỗi ISO không có offset khiến browser hiểu là giờ local và hiển thị lệch 7 giờ.
- Impact: request vừa tạo lúc `05:19` có thể hiển thị `22:19` ngày trước, làm sai nhận thức realtime.
- Decision: chuẩn hóa mọi timestamp persistence projection sang UTC có hậu tố `Z`; thêm regression test cho request, turn và event.
- Plan change: P10-03/P10-07.
- Status: Fixed and covered by persistence tests.

### D-029 — `next dev` và `next build` không được dùng chung `.next`

- Date: `2026-08-24`.
- Found during phase/task: P10 E2E rerun.
- Severity: Medium; process/test contamination, không phải product defect.
- Evidence: build trong khi dev server đang chạy làm dev runtime thiếu chunk `./589.js`; 4 E2E fail trước assertion. Sau khi dừng dev, xóa đúng `frontend/.next`, build sạch và khởi động lại, `5/5` E2E pass.
- Impact: có thể tạo false negative và làm phiên demo local lỗi cho đến khi clean build.
- Decision: ghi rõ thứ tự stop → clean build → restart trong README; không chạy dev/build đồng thời trên cùng worktree.
- Plan change: P10-07/P10-08.
- Status: Fixed process and verified.

---

## 16. Decision log

| ID | Date | Decision | Rationale | Status |
| --- | --- | --- | --- | --- |
| `ADR-001` | 2026-08-24 | PostgreSQL production, SQLite chỉ local/test | Durable multi-worker state | Accepted in `ADR-009-PRODUCT_DURABILITY_AND_REALTIME.md` |
| `ADR-002` | 2026-08-24 | SQLAlchemy 2 + Alembic | Repository/migration portability | Accepted in `ADR-009-PRODUCT_DURABILITY_AND_REALTIME.md` |
| `ADR-003` | 2026-08-24 | PostgreSQL job table trước Redis | Ít hạ tầng cho MVP, durable | Accepted for P4 benchmark |
| `ADR-004` | 2026-08-24 | SSE + polling fallback | One-way realtime phù hợp dashboard | Accepted in `ADR-009-PRODUCT_DURABILITY_AND_REALTIME.md` |
| `ADR-005` | 2026-08-24 | API v2 + compatibility window | Migration nhỏ, tránh big-bang | Accepted in `PRODUCT_API_V2_CONTRACT.md` |
| `ADR-006` | 2026-08-24 | Recommendation Overlay cho Driver | Đưa decision lên trên fold | Approved direction |
| `ADR-007` | 2026-08-24 | Request queue là focal Operator surface | Phù hợp công việc điều phối thật | Approved direction |
| `ADR-008` | 2026-08-24 | LLM diễn giải, không quyết feasibility | Giữ canonical authority | Approved invariant |
| `ADR-009` | 2026-08-24 | Quyền tự chủ triển khai, commit/push với cost guardrail | Giảm interruption; được tự push checkpoint lên `developer1`, không phát sinh chi phí hoặc rủi ro production âm thầm | Approved by Product Owner |

---

## 17. Evidence ledger

Mỗi evidence mới dùng ID `E-XXX` và không sửa kết quả cũ; thêm dòng mới khi rerun.

| ID | Date | Phase/task | Command/action | Result | Commit/worktree |
| --- | --- | --- | --- | --- | --- |
| `E-001` | 2026-08-24 | Planning baseline | `uv run pytest tests/test_product/test_scenario_center.py tests/test_product/test_product_charging_api.py -q` | 15 passed, 1 warning | `79df0a8`, clean |
| `E-002` | 2026-08-24 | Planning baseline | `npm.cmd test` | 26 passed | `79df0a8`, clean |
| `E-003` | 2026-08-24 | Driver review | Chrome inspect + refresh click | Connected; refresh worked; no request present | `79df0a8` |
| `E-004` | 2026-08-24 | Operator review | Chrome full-page inspect | A/B/C layout; Scenario and Comparison errors visible | `79df0a8` |
| `E-005` | 2026-08-24 | UX exploration | Interactive Operator concept outside repo | Desktop/mobile concept reviewed; not implementation | no repo change |
| `E-006` | 2026-08-24 | P0-01 | `uv run pytest -q` | `962 passed, 1 warning` in `420.86s` | `4647135` + P0 docs |
| `E-007` | 2026-08-24 | P0-01 | frontend unit + lint + build | `26 passed`; lint pass; 8-route production build pass | `4647135` + P0 docs |
| `E-008` | 2026-08-24 | P0-01 | isolated Chrome E2E, 1 worker, no retry | `23 passed, 12 mapped failures` in `22.8m`; see P0 baseline report | `4647135` + P0 docs |
| `E-009` | 2026-08-24 | P0-05 | Chrome full-page capture at `1440×1000` and `390×844` | four verified Driver/Operator PNGs in `docs/ui_ux/baseline/p0/` | `4647135` + P0 docs |
| `E-010` | 2026-08-24 | P0-06 | focused location regression repeated 5 times | `5/5 passed`, `13.06–13.41s`; prior flake not reproduced after full suite passed | `4647135` + P0 docs |
| `E-011` | 2026-08-24 | P0 checkpoint | commit + staged-file audit | P0 contracts/baseline committed; no `.env`, Playwright report or test-result artifact staged | `b2b4dcf` |
| `E-012` | 2026-08-24 | P1-03/P1-08 | `python -m pytest tests/test_product/test_product_persistence.py -q` | `7 passed`; includes Alembic up/down on disposable DB | P1 working tree |
| `E-013` | 2026-08-24 | P1-04/P1-07 | restart, two-service, idempotency and optimistic-version tests | pass; two service instances share two durable requests and duplicate key returns one ID | P1 working tree |
| `E-014` | 2026-08-24 | P1 quality | `python -m pytest -q` | `969 passed, 1 warning` in `407.98s` | P1 working tree |
| `E-015` | 2026-08-24 | P1 quality | targeted ruff + `docker compose config --quiet` | pass | P1 working tree |
| `E-016` | 2026-08-24 | P1 PostgreSQL check | `docker compose up -d postgres` + local runtime discovery | not run: no Docker/PostgreSQL daemon; mapped to `D-011`/`R-008` | no database mutation |
| `E-017` | 2026-08-24 | P1 checkpoint | staged-file audit + commit | persistence foundation committed; `.env` and generated test artifacts excluded | `04b5b85` |
| `E-018` | 2026-08-24 | P2 API | Product v2 + persistence targeted tests | `11 passed, 1 warning`; session isolation, UUID, idempotency, version conflict and scoped reset covered | P2 working tree |
| `E-019` | 2026-08-24 | P2 E2E | `durable-request-lifecycle.spec.js`, Chrome, 1 worker | pass in `29.1s`: create → reload → selection → Operator queue/detail uses same UUID | P2 working tree |
| `E-020` | 2026-08-24 | P2 regression | `python -m pytest -q` | `973 passed, 1 warning` in `375.95s` | P2 working tree |
| `E-021` | 2026-08-24 | P2 frontend | unit + lint + production build | `26 passed`; lint pass; 9 routes build pass | P2 working tree |
| `E-022` | 2026-08-24 | P2 checkpoint | staged-file audit + commit | request lifecycle committed; `.env`, local SQLite DB and Playwright artifacts excluded | `d41586d` |
| `E-023` | 2026-08-24 | P3 persistence/API | station import, migration and Product API targeted tests | `23 passed, 1 warning`; local Alembic upgrade and idempotent import produced 5.850 stations | `8bdf02c` |
| `E-024` | 2026-08-24 | P3 frontend | frontend unit + lint + production build | `26 passed`; lint pass; 10-route build pass including `/operator/simulation` | `8bdf02c` |
| `E-025` | 2026-08-24 | P3 browser | Chrome desktop/mobile: catalog → search “Bà Triệu” → Vincom detail → default Operator redirect | 5.850 loaded; 6 search results; detail/map responsive; `/operator` redirected to durable request queue | `8bdf02c` |
| `E-026` | 2026-08-24 | P3 regression | `python -m pytest -q` after replacing obsolete A/B/C UI assertion | `976 passed, 1 warning` in `375.27s` | `8bdf02c` |
| `E-027` | 2026-08-24 | P4 persistence/worker/API | targeted optimization, location and v2 API tests + ruff | `25 passed, 1 warning`; lease reclaim, retry, terminal failure, snapshot denominator, supersede and SSE/poll cursor covered | P4 working tree |
| `E-028` | 2026-08-24 | P4 browser E2E | Chrome: create → public address search → durable worker → options → reload | 10 candidates, 3 verified options, Google Maps origin/destination; reload restores request/options/map | P4 working tree |
| `E-029` | 2026-08-24 | P4 live optimization profile | 10 location runs, one shared worker-style service/provider cache | first result `1.181 s`; p95 `667.88 ms`; max `1.181 s`; 10 candidates/3 offers | P4 working tree |
| `E-030` | 2026-08-24 | P4 persistence profile | 100 SQLite local request writes/reads on disposable DB | submit p95 `8.19 ms`; projection read p95 `0.44 ms` | P4 working tree |
| `E-031` | 2026-08-24 | P4 regression | full backend + frontend unit/lint/build | backend `986 passed, 1 warning` in `360.99s`; frontend `26 passed`; lint/build pass, 10 routes | P4 working tree |
| `E-032` | 2026-08-24 | P4 runtime triggers | targeted persistence/API/executor tests + ruff + Compose config | `18 passed, 1 warning`; fault/runtime/tick dedup, offer expiry and selection revalidation covered | `4d3624f` |
| `E-033` | 2026-08-24 | P4 final regression | `python -m pytest -q` + frontend unit/lint | backend `990 passed, 1 warning` in `361.13s`; frontend `26 passed`; lint pass | `4d3624f` |
| `E-034` | 2026-08-24 | P5 overlay browser | Chrome desktop/mobile, reload/dismiss/reopen, nested detail | centered desktop dialog and mobile bottom sheet; top 3 verified offers, square map and 10 candidates render; reload keeps result but does not auto-open the same run again | P5 working tree |
| `E-035` | 2026-08-24 | P5 accessibility/semantics | Chrome accessibility snapshot + keyboard Escape + candidate disclosure | 3 verified offers selectable; 7 candidate-only stations labelled and not selectable; Escape closes overlay; dialog has accessible name and focus restoration | P5 working tree |
| `E-036` | 2026-08-24 | P5 explanation | targeted backend tests + live localhost click | `10 passed, 1 warning`; explanation endpoint returns grounded deterministic copy from persisted offer; paid LLM path remains explicit opt-in and rejects prose containing unbound numbers | P5 working tree |
| `E-037` | 2026-08-24 | P5 frontend quality | frontend unit, lint, production build | `26 passed`; lint pass; 10-route production build pass; Driver first-load JS `136 kB` | P5 working tree |
| `E-038` | 2026-08-24 | P6 compact realtime API | Product v2 API tests + ruff | `7 passed, 1 warning`; compact queue limit and request-scoped events covered; lint pass | P6 working tree |
| `E-039` | 2026-08-24 | P6 queue/view model | frontend unit + lint | `29 passed`; priority, KPI, filter and unavailable-policy semantics covered; lint pass | P6 working tree |
| `E-040` | 2026-08-24 | P6 browser desktop/mobile | Chrome live workspace, filter, selected request, responsive viewport | KPI/queue/detail/activity synchronized; ready filter shows exactly 3 requests; mobile `390×844` has no overlap | P6 working tree |
| `E-041` | 2026-08-24 | P6 contextual assistant | Chrome click on selected durable request | exact response: `11,2 kWh`, `CCS2`, deadline `05:40 24/08/2026`, `3` persisted offers | P6 working tree |
| `E-042` | 2026-08-24 | P6 same-snapshot comparison | live `ROLLING_TICK` reoptimization + browser verification | completed `730 ms`; 3 offers; 4 policies; least-loaded remains unavailable without runtime source; delta view uses P-036 baseline | P6 working tree |
| `E-043` | 2026-08-24 | P6 quality gate | targeted backend tests + frontend unit/lint/build | backend `10 passed, 1 warning`; frontend `29 passed`; lint and 10-route production build pass; Operator route `117 kB` first-load JS | P6 working tree |
| `E-044` | 2026-08-24 | P7 Driver memory | in-app Browser: three Vietnamese turns + reload | same durable UUID retained VF 8 Plus, 15→80%, deadline 22:30 and address; reload restored exactly 6 turns without transcript from prior request | P7 working tree |
| `E-045` | 2026-08-24 | P7 Driver action bridge | Browser desktop/mobile + API tests | “Dùng thông tin này” fills VF 8 Plus, 15%, 80%, dated 22:30, derives 57 kWh and pre-fills address; draft does not enqueue optimization; screenshots in `docs/ui_ux/evidence/p7/` | P7 working tree |
| `E-046` | 2026-08-24 | P7 Operator conversation | Browser question + follow-up + reload-safe projection | first answer grounded to Vinhomes Times City; “phương án thứ 2” returns HTV GREENWAY and 04:04; audit feed records assistant events | P7 working tree |
| `E-047` | 2026-08-24 | P7 LLM guardrails | mocked Responses API structured-output tests | natural rephrase accepted only when every displayed number exists in deterministic draft; invented number falls back; `store:false`, timeout and explicit paid opt-in | P7 working tree |
| `E-048` | 2026-08-24 | P7 quality gate | full backend + targeted ruff + frontend unit/lint/build | backend `1004 passed, 1 warning` in `363.62s`; targeted P7 `31 passed`; frontend `29 passed`; lint pass; 10-route build pass; Driver `136 kB`, Operator `118 kB` | P7 working tree |
| `E-049` | 2026-08-24 | P8-01 content inventory + first cleanup | Browser DOM/visual review + frontend unit/lint | content inventory recorded; removed literal `0`/default “Chi tiết”, empty rail column and repeated runtime sentence; `29 passed`, lint pass; screenshot `docs/ui_ux/evidence/p8/driver-draft-clean-desktop.png` | `8268b6d` + P8 working tree |
| `E-050` | 2026-08-24 | P8-02 Vietnamese primary UI | Browser DOM review of request/station detail + frontend unit/lint | map controls localized; no Leaflet/telemetry/snapshot/raw scheduler/event code on reviewed primary surfaces; API no longer exposes `Product: Not Found.`; `33 passed`, lint pass | P8 working tree |
| `E-051` | 2026-08-24 | P8-03/P8-04 disclosure + resilience | Browser DOM/visual review + route-interception E2E | one “Xem chi tiết kỹ thuật” convention; short request IDs on primary cards; initial loading is truthful; polling failure retains last data and reconnect succeeds | P8 working tree |
| `E-052` | 2026-08-24 | P8-05/P8-06/P8-07 quality | `p8-primary-quality.spec.js` + unit/lint/build + Browser screenshots | `4 passed`: zero serious/critical axe violations, keyboard reachability, 1440/768/390 no overflow, reconnect; unit `33 passed`, lint/build pass, 10 routes; four screenshots in `docs/ui_ux/evidence/p8/` | P8 working tree |
| `E-053` | 2026-08-24 | P8-08 legacy isolation | active Playwright quality + durable detail Browser/API audit | `5 passed`; detail route calls only scoped v2 request/events, mobile has no overflow; request detail bundle reduced from `6.4 kB / 118 kB` to `2.73 kB / 114 kB`; production build 10 routes | P8 working tree |
| `E-054` | 2026-08-24 | P9 topology/security foundation | targeted backend tests + ruff + frontend unit/lint/build + Compose config | backend focused gates pass except one pre-existing stale P8 copy assertion in broader Product MVP file; targeted auth/config/health tests `25 passed`; frontend `33 passed`, lint and 11-route build pass; Compose validates with non-secret placeholders | P9 working tree |
| `E-055` | 2026-08-24 | P9 dependency health/recovery tooling | migration, heartbeat, backup safety, metrics and local concurrency tests | `26 passed` persistence/health/backup suite; Alembic up/down includes service heartbeat table; 100 requests at concurrency 8 persisted 100 unique IDs, submit median `14.83 ms`, p95 `955.47 ms`, read p95 `0.44 ms` on serialized local SQLite; Docker/PostgreSQL/OSRM staging gate unavailable per D-027 | P9 working tree |
| `E-056` | 2026-08-24 | P10-04/P10-05 live product review | Browser Driver → durable API → worker → Operator | request `cd4624c8-d16d-49ec-9221-f9f490f59719`: 10 candidates, 3 verified offers, selected Times City persisted after reload; explanation stayed evidence-bound; Operator showed same request, selection, 4-policy comparison and 6 events | P10 working tree |
| `E-057` | 2026-08-24 | P10-06 responsive visual evidence | Browser review at 1440×1000 and 390×844 | Driver and Operator had no horizontal overflow; recommendation overlay, map, detail modal and queue remained usable; four screenshots in `docs/ui_ux/evidence/p10/` | P10 working tree |
| `E-058` | 2026-08-24 | P10-03/P10-07 final local regression | full pytest + ruff + frontend unit/lint/clean build + Playwright | Python `1022 passed` (1 upstream deprecation warning); ruff pass; frontend `33 passed`, lint pass, 10-route production build pass; active E2E `5 passed` for accessibility, responsive, keyboard, reconnect and durable request detail independence; UTC `Z` regression covers request/turn/event | P10 working tree |
| `E-059` | 2026-08-24 | P11 Driver/Operator authentication | migration + Browser live flow + full regression | migration `20260824_0005`; Browser registered Driver, retained account after reload, logged out, and authenticated Operator; expiring Driver token covered; Python `1025 passed`; ruff pass; frontend `33 passed`, lint and 11-route build pass; Playwright `6 passed` including both role guards and accessibility | P11 working tree |

---

## 18. Continuity protocol — chống quên context và chống làm lặp

### 18.1 Startup checklist cho mọi phiên/agent

Trước khi làm bất kỳ task rebuild nào:

1. Đọc `AGENTS.md`/workspace instructions đang áp dụng.
2. Đọc sections `0`, `1`, active phase trong `12`, `14`, `15`, `17`, `18` của file này.
3. Chạy `git status --short --branch` và `git log -1 --oneline`.
4. So sánh HEAD với `Commit baseline`, phase completion record và Evidence Ledger.
5. Kiểm tra task `IN_PROGRESS` hoặc việc tiếp theo duy nhất.
6. Không bắt đầu task mới nếu task hiện hành chưa có trạng thái rõ.
7. Không đọc `.env`.

### 18.2 Quy tắc chống lặp

- Mỗi task có ID cố định và checklist.
- Trước khi sửa, search code/diff để xác nhận task chưa được implement.
- Nếu evidence ledger đã ghi test pass ở cùng commit và không có code liên quan thay đổi, không rerun chỉ để “chắc lại”; chuyển sang next action.
- Nếu command fail, ghi failure signature và hypothesis. Không chạy lại y hệt quá hai lần nếu không có thay đổi hoặc hypothesis mới.
- Không tạo component/service/schema thứ hai khi một implementation cùng trách nhiệm đã tồn tại; ưu tiên refactor/reuse.
- Không đánh dấu complete chỉ vì code compile; gate phải có test/evidence.
- Không tự động làm lại phase COMPLETE. Reopen phase chỉ bằng discovery mới có impact và decision record.

### 18.3 Checkpoint trước khi kết thúc mỗi lượt

Cập nhật tối thiểu:

- Bảng điều khiển: active phase, status, next action.
- Task checkbox/status đã làm.
- Discovery mới và plan change.
- Evidence ledger.
- Phase completion record nếu đủ gate.
- File sửa, test chạy, blocker và risk còn lại trong final response.

### 18.4 Khi context bị compaction hoặc chuyển agent

Không cố nhớ từ hội thoại. File này và Git là nguồn phục hồi:

```text
read master plan → inspect Git → verify active task → continue first unchecked task
```

Nếu file và Git mâu thuẫn:

1. Không sửa code tiếp.
2. Inspect diff/tests để xác định sự thật.
3. Cập nhật file bằng discovery/evidence.
4. Sau đó mới tiếp tục.

### 18.5 Khi phát hiện scope mới

- Nếu là bug cần để phase hiện hành đạt gate: thêm task vào phase hiện hành.
- Nếu là dependency của phase sau: thêm task/risk vào phase phù hợp.
- Nếu thay đổi kiến trúc/mục tiêu: tạo ADR mới và cập nhật dependency/quality gates.
- Nếu ngoài mục tiêu cuối: ghi `DEFERRED`, lý do và không tự mở rộng scope.

---

## 19. Phase transition template

Copy block sau khi bắt đầu/kết thúc phase:

```text
### Phase P? execution record

- Status: IN_PROGRESS | BLOCKED | COMPLETE
- Started at:
- Completed at:
- Base commit:
- Current/Completion commit:
- Tasks completed:
- Files changed:
- Migrations:
- Tests/evidence IDs:
- Screenshots:
- Discoveries added:
- Decisions added/changed:
- Remaining risks:
- Rollback note:
- Next action:
```

---

## 20. Câu hỏi phải trả lời trước khi tuyên bố hoàn thành sản phẩm

1. Request có sống qua restart và nhiều backend worker không?
2. Driver và Operator có cùng thấy một request/version không?
3. Mỗi optimization result có snapshot, reason, duration và evidence không?
4. P-036 comparison có dùng cùng workload/denominator với baseline không?
5. Driver có thấy kết quả ngay mà không phải tìm ở cuối trang không?
6. Driver có hiểu vì sao trạm/khung giờ được đề xuất bằng số liệu thật không?
7. Operator có thấy request mới, risk và tác động network realtime không?
8. Trạm thật có bị trình bày sai như có telemetry không?
9. LLM có thể hội thoại tự nhiên nhưng vẫn không vượt authority không?
10. Refresh, reload, reconnect, restart và dependency failure có state trung thực không?
11. Desktop/mobile/keyboard/accessibility có đạt không?
12. Deployment, migration, backup và rollback có bằng chứng không?
13. Docs có khớp implementation và không còn source of truth xung đột không?

Chỉ khi tất cả câu hỏi có câu trả lời bằng evidence, P-036 Product Rebuild mới được xem là hoàn thành.
