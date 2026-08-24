# Phân tích hệ thống SmartCharging

Tài liệu này mô tả source code hiện tại của repository, không suy diễn từ roadmap. Hệ thống gồm frontend Next.js, backend FastAPI, PostgreSQL, LangGraph Agent, luồng điều phối sạc verified M3/M4 và các dịch vụ vận hành phiên sạc mô phỏng.

## 1. Bài toán và phạm vi

SmartCharging giải quyết bài toán nhiều chủ xe cùng cần sạc trong các cửa sổ thời gian khác nhau, trong khi mỗi trạm có số cổng, chuẩn kết nối, giới hạn công suất và cam kết hiện hữu khác nhau. Người dùng cần câu trả lời dễ hiểu; operator cần điều phối, giám sát và xử lý sự cố; mọi quyết định sạc phải có thể kiểm tra lại.

### Mục tiêu sản phẩm

- Chuyển yêu cầu `xe + SoC hiện tại + target SoC + deadline + vị trí` thành một tập phương án khả thi.
- Tách hiểu ngôn ngữ khỏi quyền quyết định kỹ thuật: LLM diễn giải, solver/verifier quyết định feasibility.
- Không công bố offer nếu thiếu road evidence hoặc chưa có kết luận solver an toàn.
- Revalidate bằng trạng thái mới trước khi một offer trở thành schedule/session.
- Công bố phương án sạc một phần khi target đầy đủ đã được chứng minh là bất khả thi.
- Cung cấp evidence “vì sao chọn/vì sao không chọn” và so sánh chiến lược cho operator.
- Mô phỏng vòng đời phiên sạc, telemetry, billing, notification, overload và HITL.

### Ngoài phạm vi hiện tại

- Chưa tích hợp OCPP/MQTT với phần cứng thật.
- Chưa có message broker; realtime dùng SSE, polling và worker trong process.
- Không có payment gateway, SMS/email provider hoặc vector database đang hoạt động.
- Fallback sạc một phần là bounded best-effort, không chứng minh cực đại toàn cục.

## 2. Actor và khả năng

| Actor | Khả năng hiện có | Điểm vào chính |
|---|---|---|
| Resident | Auth/profile, quản lý xe, bản đồ trạm, chat, request/offer/schedule/session, chốt offer, notification, approval | `frontend/app/dashboard`, `frontend/app/chat`, `frontend/app/notifications` |
| Operator | Quản lý trạm/trụ, xem lịch/phiên/telemetry, fleet optimization, so sánh chiến lược | `frontend/app/operator` |
| Admin | Quản lý user/role, catalog và audit log | `frontend/app/admin`, catalog APIs |
| AI Agent | Phân loại intent, trích xuất dữ liệu, hỏi thiếu trường, gọi typed tool, diễn đạt evidence | `src/agents/` |
| System worker | Expire proposal, kích hoạt/tick session, mô phỏng tải, overload/HITL, notification | `src/api/lifespan.py` |

## 3. Input, quyết định và output

### Input nghiệp vụ

- Identity: user, role, JWT và ownership.
- Vehicle: model, battery capacity, max charging power, connector, efficiency, current SoC.
- Charging request: current/target SoC, earliest start, departure time, immediate flag, origin, accuracy, preferred station, radius.
- Network state: station/charger/connector status, grid power, confirmed schedules và active sessions.
- External evidence: Mapbox driving distance và ETA.
- Operation: telemetry, plug/unplug event, meter/SoC, approval decision.

### Quyết định hệ thống

- Request có hợp lệ và thuộc user hay không.
- Trạm/cổng nào active, compatible và trong bán kính.
- Target energy có khả thi trước deadline khi vẫn giữ các obligation hiện hữu hay không.
- Allocation nào vượt qua verifier và được phép công bố.
- Cách xếp Top-K trong tập verified.
- Offer có còn hợp lệ khi user chấp nhận hay không.
- Fault/overload có cần reroute hoặc approval hay không.

### Output

- Charging request và trạng thái.
- Tối đa ba verified offers hoặc safe failure.
- Explanation và strategy comparison có source version.
- Confirmed schedule, exact slots và session.
- Telemetry/session summary, billing, notification, approval và audit log.

## 4. Kiến trúc tổng thể

```mermaid
flowchart LR
    subgraph Client[Next.js 15]
        ResidentUI[Resident UI]
        ChatUI[Chat + SSE]
        OperatorUI[Operator UI]
        AdminUI[Admin UI]
        MapUI[Mapbox GL]
    end

    subgraph API[FastAPI]
        Auth[JWT/RBAC/ownership]
        Routes[REST + SSE routes]
        Agent[LangGraph]
        Services[Service layer]
        Worker[Lifecycle worker]
    end

    subgraph Verified[Verified decision]
        Adapter[Authoritative state adapter]
        M4[M4 grounding/verdict/policy]
        M3[M3 network coordinator]
        Solver[CVXPY + HiGHS]
        Verify[Verifier]
        Rank[Economics ranking]
    end

    subgraph Persistence[PostgreSQL]
        Domain[(Domain data)]
        Evidence[(Verified evidence)]
        Checkpoint[(LangGraph checkpoints)]
    end

    OpenAI[OpenAI]
    Mapbox[Mapbox]

    Client --> Routes
    Routes --> Auth
    Routes --> Agent
    Routes --> Services
    Agent --> OpenAI
    Agent --> Services
    Agent --> Checkpoint
    Services --> Domain
    Services --> Adapter
    Adapter --> Domain
    Adapter --> Mapbox
    Adapter --> M4
    M4 --> M3
    M3 --> Solver
    Solver --> Verify
    Verify --> Rank
    Rank --> Evidence
    Worker --> Services
    MapUI --> Mapbox
```

Sơ đồ chi tiết nằm tại [architecture_diagram.md](architecture_diagram.md).

## 5. Frontend

Frontend dùng Next.js App Router và React 18. Browser gọi backend qua proxy động `frontend/app/api/v1/[...path]/route.js` khi `NEXT_PUBLIC_API_BASE_URL=/api/v1`.

### Các khu vực UI

| Khu vực | Chức năng | Source |
|---|---|---|
| Public/auth | Landing, register, login | `frontend/app/page.js`, `login/`, `register/` |
| Resident dashboard | Xe, request, verified offer, schedule, session | `frontend/app/dashboard/` |
| Chat | SSE conversation, map context, approval | `frontend/app/chat/`, `frontend/features/chat/` |
| Notification | Danh sách, unread, popup state | `frontend/app/notifications/`, `NotificationCenter.js` |
| Operator | Overview, station, charger, session, telemetry, strategy comparison | `frontend/app/operator/`, `components/operator/StrategyComparison.js` |
| Admin | User/role và audit | `frontend/app/admin/` |

### Hiển thị quyết định AI

Frontend không hiển thị trực tiếp mã nội bộ làm nội dung chính. Helper chuyển:

- charger code thành tên trụ/cổng công khai;
- ISO timestamp thành thời gian tự nhiên;
- verdict/verification thành nhãn tiếng Việt;
- evidence refs thành số lượng tham chiếu;
- partial fulfillment thành target ban đầu và SoC dự kiến.

Mã kỹ thuật vẫn có thể tồn tại trong payload/evidence để audit.

### Streaming

`POST /api/v1/chat/stream` trả SSE. Client xử lý token/progress/approval/message end và dùng `conversation_id` cho multi-turn. Source hiện tại không dùng WebSocket.

## 6. Backend API và service layer

Entry point là `src/api/main.py`; tất cả API nghiệp vụ nằm dưới `/api/v1`, health/docs nằm ở root.

Luồng tầng:

```text
Route → Dependency/Auth → Service → Repository → PostgreSQL
```

| Nhóm | Route | Service chính |
|---|---|---|
| Auth/user | `/auth`, `/users` | `AuthService`, `UserService` |
| Vehicle/catalog | `/vehicles`, `/vehicle-models`, `/charger-types` | `VehicleService`, `CatalogService` |
| Station/charger | `/stations`, `/chargers` | `StationService`, `ChargerService` |
| Request/schedule | `/charging-requests`, `/charging-schedules` | `ChargingRequestService`, `SmartChargingService` |
| Verified decision | `/verified-decisions` | `VerifiedDecisionService` |
| Session/billing | `/charging-sessions` | `ChargingSessionService`, `BillingService` |
| Telemetry | `/telemetry` | `TelemetryService` |
| Fleet | `/optimization/run` | `FleetOptimizationService` |
| Approval | `/approvals` | `ApprovalRequestService` |
| Chat/conversation | `/chat`, `/conversations` | LangGraph, `ConversationService` |
| Notification/audit | `/notifications`, `/audit-logs` | notification/audit services |

Service layer enforce ownership, business rule, transaction và state transition; repository chỉ xử lý persistence.

## 7. AI Agent

### Vai trò

Agent hỗ trợ tiếng Việt nhiều lượt nhưng không phải nguồn chân lý về feasibility. Nó:

1. phân loại intent;
2. trích xuất dữ liệu có schema;
3. resolve xe/request/trạm trong phạm vi user;
4. hỏi lại trường còn thiếu;
5. gọi typed tool;
6. chuyển trusted result thành câu trả lời tự nhiên;
7. interrupt khi cần approval.

### Intent hiện có

- `create_charging_request`
- `update_charging_request`
- `optimize_charging_request`
- `view_charging_schedule`
- `find_nearby_stations`
- `get_station_realtime`
- `get_directions`
- `list_user_vehicles`
- `cancel_charging_request`
- `request_sensitive_action`
- `approve_action`
- `reject_action`
- `general_question`
- `unknown`

### Agent flow tạo đề xuất

```mermaid
flowchart TD
    Start([Message]) --> Classify[Classify intent]
    Classify --> Extract[Extract request fields]
    Extract --> Resolve[Resolve vehicle/context]
    Resolve --> Missing{Thiếu dữ liệu?}
    Missing -->|Có| Ask[Ask missing information]
    Missing -->|Không| Create[Create/update charging request]
    Create --> Recommend[recommend_verified_charging_request]
    Recommend --> Explain[Explain trusted offers]
    Explain --> End([End turn])
    Classify --> Station[Nearby/realtime/directions tools]
    Classify --> Schedule[Get schedule]
    Classify --> Sensitive[Create approval]
    Sensitive --> Interrupt[LangGraph interrupt]
    Interrupt --> Decision{Approve/reject}
    Decision --> Action[Execute service action]
    Station --> End
    Schedule --> Explain
    Ask --> End
    Action --> End
```

State được lưu theo `thread_id = conversation.id` bằng `AsyncPostgresSaver`. Conversation/message domain được lưu riêng để phục vụ UI.

### Ranh giới LLM

LLM không được:

- tự tạo station/connector/allocation;
- tự đổi hard constraint;
- biến `UNRESOLVED` thành `PROVEN_INFEASIBLE`;
- tuyên bố offer là reservation;
- commit schedule mà không qua revalidation.

## 8. Verified M3/M4 decision engine

### 8.1 Authoritative snapshot

`PostgreSQLVerifiedStateAdapter`:

1. yêu cầu request có origin;
2. đọc station `active/busy` chưa soft-delete;
3. giữ station có connector được verified engine hỗ trợ;
4. gọi Mapbox matrix cho toàn bộ station compatible;
5. fail closed nếu thiếu metric hoặc source không phải `mapbox_driving`;
6. lọc theo radius tối đa 10 km;
7. đưa active sessions và confirmed schedules khác vào obligation;
8. tạo immutable `AuthoritativeNetworkState` và source version.

Verified engine hiện hỗ trợ `CCS2` và `CHAdeMO`. `Type 2` vẫn tồn tại trong domain/session thông thường nhưng không đi qua adapter verified.

### 8.2 Candidate breadth

Candidate được sắp theo ETA Mapbox rồi giới hạn thích ứng:

| Slack tới deadline | Candidate limit |
|---|---:|
| ≤ 15 phút | 1 |
| > 15 và ≤ 45 phút | 2 |
| > 45 phút | `VERIFIED_CANDIDATE_STATION_LIMIT`, mặc định 5 |

Preferred station được giữ nếu nằm trong covered set. M3 đánh giá mọi candidate đã chọn, với tối đa hai station solve đồng thời, sau đó chỉ trả `VERIFIED_TOP_K` (mặc định 3).

### 8.3 Solver và verdict

Mỗi station evaluation:

- bảo vệ obligation hiện hữu;
- kiểm tra connector, arrival/deadline và site power;
- giải allocation bằng CVXPY/HiGHS;
- verifier kiểm tra exact slices;
- trả một trong ba trạng thái.

| Verdict | Ý nghĩa chính xác | HTTP/service behavior |
|---|---|---|
| `VERIFIED_FEASIBLE` | Có allocation vượt verifier | Persist non-binding offer |
| `PROVEN_INFEASIBLE` | Tất cả candidate có proof infeasible | Thử partial fallback; nếu vẫn không có thì 409 |
| `UNRESOLVED` | Time limit, solver error hoặc evidence chưa đủ | 503, không suy diễn infeasible |

`VERIFIED_SOLVE_LIMIT_SECONDS` mặc định 8 giây cho mỗi station.

### 8.4 Fallback sạc một phần

Fallback chỉ chạy nếu kết quả target đầy đủ có diagnostics và tất cả đều `PROVEN_INFEASIBLE`.

- Search interval: 0 đến `required_energy_kwh`.
- Lower publishable bound: tối đa giữa 0,5 kWh và lượng điện tương ứng 1% pin sau efficiency.
- Tối đa 4 vòng bisection.
- Mỗi station solve fallback dùng `min(VERIFIED_SOLVE_LIMIT_SECONDS, 2)`.
- Chỉ giữ candidate có offer và grounded reply verified.

Hệ thống công bố “mức cao nhất đã xác minh trong bounded search”, không gọi đó là cực đại toàn cục. Offer lưu requested/verified energy, requested/expected SoC và `is_partial_fulfillment` trong solver payload.

### 8.5 Economic ranking

Sau feasibility, `VerifiedEconomicsAdapter` lấy tariff theo station/interval. Ranking chỉ nhận verified offers:

- operator energy cost dùng tariff input theo khung giờ;
- resident fee dùng pricing policy, mặc định 3.858 VNĐ/kWh;
- canonical rank và economic rank đều được persist;
- nếu dữ liệu economic không đủ, provenance và unavailable reason được lưu thay vì bịa giá.

### 8.6 Explainability

`GET /verified-decisions/offers/{offer_id}/explanation` trả:

- summary và verdict;
- why recommended;
- why not others từ diagnostic reason;
- factors: travel, completion, cost, verification;
- evidence refs, source version, expiry và limitations.

Explanation chỉ dùng persisted evidence. LLM không tạo proof mới.

### 8.7 Strategy comparison

`GET /verified-decisions/requests/{request_id}/strategy-comparison` chọn trong offers của source version mới nhất:

- canonical;
- shortest travel;
- earliest completion;
- lowest user cost.

Tất cả strategy dùng cùng snapshot và cùng hard-feasible set. Nếu offer đã stale/expired, response ghi `current=false` và yêu cầu recommendation mới trước acceptance.

### 8.8 Acceptance và commit

`POST /verified-decisions/offers/{offer_id}/accept`:

1. mở transaction và lock offer;
2. reject offer stale/expired;
3. lock request và network station rows;
4. tạo snapshot/Mapbox evidence mới;
5. chạy M4 conversation acceptance và M3 revalidation đúng station;
6. kiểm tra exact allocation khớp connector đã chọn;
7. supersede lịch cũ;
8. persist schedule/slots, tạo session;
9. mark selected offer accepted, các offer khác stale.

Với partial offer, schedule/session dùng verified energy và expected final SoC, không quay lại target không khả thi ban đầu.

## 9. Nghiệp vụ domain khác

### User, vehicle và catalog

- Register công khai chỉ tạo resident.
- Operator/admin APIs được bảo vệ bằng role dependency.
- Vehicle phải thuộc user và active.
- Battery/power/connector/efficiency được snapshot từ published vehicle model.
- Một biển số chỉ unique trong phạm vi một user.

### Charging request

- `departure_time` phải ở tương lai và sau earliest start.
- `target_soc > current_soc`.
- Radius trong `(0, 10]`.
- Một vehicle không có nhiều active request cạnh tranh.
- Update/cancel request có physical session có thể yêu cầu approval.

### Schedule và session

- Schedule versioned, idempotent, gắn station/charger/connector và exact slots.
- Plug-in event id và unplug event id chống xử lý lặp.
- Một vehicle/connector không được có nhiều physical session active.
- Tick không chấp nhận meter đi lùi hoặc power vượt giới hạn.
- Đạt target tạo notification; đạt 100% chuyển `charge_finished`.
- Cổng chỉ được giải phóng hoàn toàn sau unplug/cleanup hợp lệ.

### Billing

- Resident energy rate mặc định: 3.858 VNĐ/kWh.
- Operator input tariff: thấp điểm 00:00–06:00; bình thường 06:00–17:30 và 22:30–24:00; cao điểm 17:30–22:30.
- Idle fee mặc định: phút 1–10 miễn phí, 11–60 là 1.000 VNĐ/phút, 61–120 là 2.000, từ 121 là 4.000.
- Session lưu pricing snapshot để tránh thay đổi lịch sử khi policy đổi.

### Approval và overload

Các action như reduce power, pause, stop, unplug/reschedule đang chạy đi qua `ApprovalRequestService`. Approval phải pending, thuộc đúng user, chưa hết hạn và chỉ execute một lần.

Overload service dùng threshold, safe ratio, debounce và telemetry freshness. Candidate giảm công suất chỉ được chọn nếu vẫn bảo vệ deadline; proposal được revalidate khi execute.

## 10. Telemetry và fault recovery

Charger telemetry validate charger/session/connector, power và timestamp. Grid telemetry enforce:

```text
total_load_kw = base_load_kw + ev_load_kw
```

Khi charger chuyển `faulted`:

1. active physical session trên charger được chuyển `failed`;
2. fault transition được commit kể cả khi reroute thất bại;
3. service cố tạo fresh verified offers cho request bị gián đoạn;
4. notification/audit chứa faulted charger, session và offer metadata;
5. offer reroute vẫn non-binding và cần acceptance/revalidation.

Điều này tách “ghi nhận sự cố thật” khỏi “khẳng định đã có phương án thay thế”.

## 11. Persistence

ORM hiện có 23 bảng nghiệp vụ, chia thành:

- identity/catalog/infrastructure;
- request/schedule/session;
- verified offers/action proposals;
- pricing/grid/telemetry;
- conversation/notification/approval/audit.

Chi tiết cột và quan hệ nằm tại [database_erd.md](database_erd.md).

Hai JSONB quan trọng:

- `verified_offers.solver_payload`: exact offer, energy/SoC, economics và partial metadata;
- `verified_offers.evidence_payload`: grounded reply, evidence refs và diagnostic facts.

LangGraph checkpoint tables do `AsyncPostgresSaver.setup()` quản lý, không thuộc ORM/Alembic domain.

## 12. Background processing

Một task được tạo trong FastAPI lifespan và lặp mỗi 5 giây:

1. expire proposal và orphan request;
2. expire missed confirmed schedule;
3. activate due sessions;
4. tick charging sessions;
5. capture simulated station load;
6. process overload;
7. process proactive notifications;
8. commit transaction.

Vì worker nằm trong process API, production Compose cố định `--workers 1`. Tăng số Uvicorn workers mà không tách scheduler sẽ nhân đôi background work.

## 13. Bảo mật và tính nhất quán

- JWT bearer, Argon2 password hashing và role dependency.
- Ownership được kiểm tra ở service/repository, không dựa vào menu frontend.
- Production từ chối JWT secret mặc định.
- CORS cấu hình theo environment.
- Sensitive data không được đưa vào response/evidence tự do.
- Decimal được dùng cho energy, power và money.
- Offer acceptance khóa dữ liệu và revalidate trong transaction.
- Idempotency áp dụng cho schedule và physical plug/unplug events.

## 14. CI/CD và vận hành

### Local

`docker-compose.yml` chạy PostgreSQL 17, backend reload và frontend dev. Backend tự chạy `alembic upgrade head`.

### CI

`.github/workflows/ci.yml` chạy trên push/PR `main` hoặc manual:

- PostgreSQL service và migrations;
- Ruff critical checks;
- toàn bộ pytest;
- Vitest;
- ESLint;
- Next.js production build.

### Deployment handoff

Sau CI thành công, `mirror-deploy-repo.yml` rsync deployable source sang `photienanh/P-036-deploy`, loại trừ secret, cache và artefact phát triển.

`deploy/` chứa:

- EC2 Compose cho backend + Caddy;
- HTTPS/security headers;
- bootstrap Amazon Linux;
- ECR pull/deploy/health-check script;
- environment template cho RDS/OpenAI/Mapbox/JWT/CORS.

Source repository không chứa bước release cuối của deployment repository, vì vậy chỉ có thể kết luận chắc chắn tới bước mirror handoff.

## 15. Failure semantics

| Failure | Hành vi |
|---|---|
| Thiếu input chat | Agent hỏi lại, không tạo request sai |
| Mapbox không cover candidate | Verified adapter fail closed |
| Target proven infeasible | Thử bounded partial fallback |
| Solver timeout/error | `UNRESOLVED`, HTTP 503 |
| Offer expired/stale | HTTP 409 `stale_decision` |
| Revalidation không giữ offer | HTTP 409 `revalidation_required` |
| Fault nhưng không reroute được | Persist fault, không fabricate offer |
| Approval hết hạn/không thuộc user | Không execute |

## 16. Source anchors

- App/API: `src/api/main.py`, `src/api/router.py`, `src/api/routes/`
- Agent: `src/agents/graph.py`, `src/agents/nodes.py`, `src/agents/tools/`
- Verified service: `src/services/verified_decision.py`
- Snapshot adapter: `src/integrations/verified_charging/state.py`
- M3/M4: `src/verified_charging/network_offers/`, `src/verified_charging/agents/m4/`
- Solver/verifier: `src/verified_charging/optimization/`, `src/verified_charging/runtime/`
- Session/telemetry: `src/services/charging_session.py`, `src/services/telemetry.py`
- ORM/migration: `src/db/models/`, `migrations/versions/`
- Frontend: `frontend/app/`, `frontend/components/`, `frontend/features/`
- Tests: `tests/`, `frontend/tests/`, `frontend/e2e/`
- CI/deploy: `.github/workflows/`, `deploy/`
