# Phân tích hệ thống VoltFlow / Smart City EV Charging Agent

Tài liệu này được viết dựa trên source code hiện có trong repository, không dựa vào mô tả suy đoán. Các đường dẫn source được dẫn để người đọc có thể kiểm chứng lại trong code.

Repository hiện tại không chỉ là template AI20K. Code thực tế triển khai một hệ thống điều phối sạc xe điện gồm frontend Next.js, backend FastAPI, cơ sở dữ liệu PostgreSQL, bộ tối ưu lịch sạc và AI Agent dùng LangGraph.

## Bài toán nghiệp vụ

Hệ thống thuộc domain **quản lý và điều phối hạ tầng sạc xe điện trong đô thị**. Bài toán thực tế là: nhiều chủ xe cần sạc trong các khung thời gian khác nhau, các trạm/bộ sạc/đầu nối có giới hạn công suất và trạng thái khác nhau, người vận hành cần giữ hệ thống ổn định, còn người dùng cần một lịch sạc đáp ứng mục tiêu pin và thời điểm cần xe.

Trước khi có hệ thống kiểu này, quy trình thường phải xử lý thủ công: người dùng tự tìm trạm, tự ước lượng thời gian sạc, người vận hành khó biết lịch nào đang giữ tài nguyên, khó điều phối khi tải trạm cao, và các thay đổi nhạy cảm như giảm công suất hoặc dừng phiên sạc dễ gây mất niềm tin nếu không có xác nhận của chủ xe.

Hệ thống giải quyết bằng cách:

- Cho resident quản lý xe và tạo yêu cầu sạc.
- Tự động tính năng lượng cần nạp dựa trên pin hiện tại, pin mục tiêu và thông số xe.
- Chọn trạm, bộ sạc, đầu nối và các slot thời gian phù hợp.
- Tối ưu lịch theo ràng buộc kỹ thuật và giá điện.
- Cho người dùng chat bằng tiếng Việt với Agent để tạo/cập nhật/xem/hủy yêu cầu sạc.
- Bảo vệ các hành động nhạy cảm bằng cơ chế phê duyệt của người dùng.
- Cho operator theo dõi trạm, charger, session, telemetry và chạy điều phối hàng loạt.
- Tự động xử lý một số tác vụ nền như kích hoạt phiên sạc tới hạn, tick phiên sạc, phát hiện quá tải và gửi thông báo.

### Actor chính

| Actor | Nhu cầu nghiệp vụ | Source |
| --- | --- | --- |
| Resident | Đăng ký, đăng nhập, quản lý xe, tạo yêu cầu sạc, nhận lịch tối ưu, xác nhận lịch, chat với Agent, phê duyệt/từ chối hành động nhạy cảm, xem thông báo | `frontend/app/dashboard`, `frontend/app/chat/page.js`, `src/api/routes/vehicles.py`, `src/api/routes/charging_requests.py`, `src/api/routes/system.py` |
| Operator | Giám sát trạm, charger, phiên sạc, telemetry, lịch sạc; chạy tối ưu nhiều xe; cập nhật trạng thái vận hành | `frontend/app/operator/page.js`, `frontend/features/operator/useOperatorData.js`, `src/api/routes/optimization.py`, `src/api/routes/telemetry.py` |
| Admin | Quản lý người dùng, phân quyền, khóa/mở tài khoản, xem audit log | `frontend/app/admin/users/page.js`, `frontend/app/admin/audit-logs/page.js`, `src/api/routes/users.py`, `src/api/routes/audit_logs.py` |
| AI Agent | Hiểu yêu cầu ngôn ngữ tự nhiên, trích xuất dữ liệu nghiệp vụ, gọi tool nội bộ, yêu cầu người dùng bổ sung thông tin hoặc phê duyệt | `src/agents/graph.py`, `src/agents/nodes.py`, `src/agents/tools` |
| System worker | Chạy xử lý nền: kích hoạt phiên sạc theo lịch, tick phiên đang sạc, phát hiện quá tải, gửi notification | `src/api/lifespan.py`, `src/services/overload.py`, `src/services/proactive_notifications.py` |

### Input chính

- Thông tin người dùng, vai trò và JWT.
- Hồ sơ xe: mẫu xe, dung lượng pin, công suất sạc tối đa, loại đầu nối, hiệu suất sạc.
- Yêu cầu sạc: xe, mức pin hiện tại, mức pin mục tiêu, thời điểm cần xe, sạc ngay hay không, vị trí hiện tại, trạm ưu tiên, bán kính tìm kiếm.
- Hạ tầng sạc: trạm, charger, connector, công suất, trạng thái.
- Telemetry charger/grid.
- Tin nhắn chat và quyết định approval.

### Xử lý và quyết định

Hệ thống quyết định:

- Yêu cầu sạc có hợp lệ không.
- Xe/trạm/connector có tồn tại, đang hoạt động và thuộc quyền truy cập không.
- Xe cần bao nhiêu kWh để đạt mục tiêu.
- Connector nào khả dụng và tương thích.
- Slot thời gian nào đáp ứng deadline và ràng buộc công suất.
- Khi nào cần hỏi thêm thông tin.
- Khi nào một thao tác phải đi qua human-in-the-loop approval.
- Khi nào quá tải trạm đủ điều kiện để đề xuất giảm công suất.

### Output cuối cùng

- Lịch sạc đề xuất hoặc đã xác nhận.
- Phiên sạc đang hoạt động hoặc đã kết thúc.
- Câu trả lời tự nhiên của Agent.
- Approval request.
- Notification.
- Audit log.
- Dashboard trạng thái cho resident/operator/admin.

### Business rule quan trọng

Các rule dưới đây được enforce trong service/code:

- `departure_time` phải nằm trong tương lai; nếu user chọn sạc ngay nhưng không cung cấp deadline thì mặc định dùng 24 giờ sau (`src/services/charging_request.py`).
- `target_soc` phải lớn hơn `current_soc` (`src/services/charging_request.py`).
- Một xe không được có nhiều yêu cầu sạc active trùng nhau, trừ trường hợp retry làm mới một request `PENDING` chưa có schedule (`src/services/charging_request.py`).
- Chỉ một số trạng thái request/schedule/session được chuyển tiếp hợp lệ (`src/services/charging_request.py`, `src/services/charging_schedule.py`, `src/services/charging_session.py`).
- Schedule không được vượt cửa sổ yêu cầu, không được overlap connector, và công suất slot không được vượt giới hạn charger/connector/vehicle (`src/services/charging_schedule.py`).
- Khi xác nhận schedule, station được chọn phải nằm trong danh sách recommendation (`src/services/smart_charging.py`).
- Station không được decommission nếu vẫn còn xe đang kết nối vật lý (`src/services/station.py`).
- Telemetry charger không được báo công suất vượt quá công suất tối đa của charger; grid telemetry phải có `total_load_kw = base_load_kw + ev_load_kw` (`src/services/telemetry.py`).
- Hành động nhạy cảm như giảm công suất, tạm dừng, dừng, rút đầu sạc hoặc reschedule phiên đang chạy cần approval trước khi thực thi (`src/services/approval_request.py`, `src/agents/graph.py`).

# 1. Kiến trúc Frontend - Backend - Agent

## 1.1 Frontend

Frontend là ứng dụng Next.js trong thư mục `frontend/`. Nó phục vụ ba nhóm actor chính:

- Resident: dùng dashboard, quản lý xe, tạo yêu cầu sạc, xem/confirm lịch, chat với Agent, xem notification.
- Operator: dùng console vận hành để xem charger, station, schedule, session, telemetry và chạy fleet optimization.
- Admin: quản lý user và audit log.

Frontend giao tiếp với backend chủ yếu bằng REST thông qua `frontend/lib/api/domain.js`. Riêng chat Agent dùng endpoint SSE `/api/v1/chat/stream` để nhận token, tiến trình node và approval event theo thời gian thực (`frontend/features/chat/useChatStream.js`). Không thấy WebSocket trong source hiện tại.

Frontend tương tác với Agent qua màn hình chat. Người dùng gửi message, frontend gọi SSE endpoint, nhận `node_update`, `token`, `approval_required` hoặc `message_end`. Nếu Agent yêu cầu phê duyệt, frontend giữ pending approval và gửi quyết định approve/reject bằng `POST /api/v1/chat` với payload `resume`.

| Chức năng | Actor | Mục đích nghiệp vụ | Source |
| --------- | ----- | ------------------ | ------ |
| Landing/Login/Register | Resident, Operator, Admin | Vào hệ thống, đăng nhập/đăng ký tài khoản | `frontend/app/page.js`, `frontend/app/login/page.js`, `frontend/app/register/page.js` |
| Auth context | Tất cả actor | Lưu access token, lấy user hiện tại, đăng xuất | `frontend/components/providers/AuthProvider.js`, `frontend/lib/auth/storage.js` |
| Resident dashboard | Resident | Xem dữ liệu cá nhân, yêu cầu/lịch/phiên sạc | `frontend/app/dashboard/page.js`, `frontend/app/dashboard/charging/page.js` |
| Quản lý xe | Resident | Thêm/sửa/xem xe gắn với tài khoản | `frontend/app/dashboard/vehicles/page.js` |
| Chat Agent | Resident | Tạo/cập nhật/xem/hủy yêu cầu sạc bằng ngôn ngữ tự nhiên | `frontend/app/chat/page.js`, `frontend/features/chat/useChatStream.js` |
| Approval card | Resident | Phê duyệt/từ chối hành động nhạy cảm do Agent hoặc system đề xuất | `frontend/components/chat/ApprovalCard.js` |
| Operator console | Operator, Admin | Giám sát hệ thống sạc và điều phối nhiều xe | `frontend/app/operator/page.js`, `frontend/features/operator/useOperatorData.js` |
| Station/charger management | Operator, Admin | Quản lý trạm, charger, trạng thái vận hành | `frontend/app/operator/stations/page.js`, `frontend/app/operator/chargers/page.js` |
| Session/telemetry/schedules | Operator, Admin | Theo dõi phiên sạc, telemetry và lịch | `frontend/app/operator/sessions/page.js`, `frontend/app/operator/telemetry/page.js`, `frontend/app/operator/schedules/page.js` |
| User management | Admin | Tạo user, phân quyền, khóa/mở tài khoản | `frontend/app/admin/users/page.js` |
| Audit log | Admin | Theo dõi thay đổi nghiệp vụ quan trọng | `frontend/app/admin/audit-logs/page.js` |
| Notifications | Resident | Xem và đánh dấu đã đọc thông báo | `frontend/app/notifications/page.js` |

## 1.2 Backend

Backend là FastAPI application. Entry point chính là `src/api/main.py`; `src/main.py` chỉ là compatibility alias.

Kiến trúc backend thực tế theo tầng:

```text
API route
↓
Dependency/Auth
↓
Service
↓
Repository
↓
Database
```

Vai trò từng tầng:

- API route: nhận request, validate schema, áp dependency role/current user, gọi service.
- Service: chứa business rules và workflow nghiệp vụ.
- Repository: tập trung query SQLAlchemy.
- Database model: định nghĩa entity và relationship.
- Background worker: chạy trong lifespan của FastAPI, không phải worker process riêng.

| Thành phần | Trách nhiệm nghiệp vụ | Source |
| ---------- | --------------------- | ------ |
| FastAPI app | Khởi tạo app, CORS, router, exception handler, lifespan | `src/api/main.py` |
| Router composition | Gom các route nghiệp vụ dưới `/api/v1` | `src/api/router.py` |
| Auth/authorization | JWT, current user, phân quyền resident/operator/admin | `src/api/deps.py`, `src/core/security.py`, `src/services/auth.py` |
| User/vehicle/catalog services | Quản lý actor, xe và dữ liệu danh mục | `src/services/user.py`, `src/services/vehicle.py`, `src/services/catalog.py` |
| Charging request service | Tạo/cập nhật/hủy request, tính required energy, enforce state | `src/services/charging_request.py` |
| Smart charging service | Tối ưu request, xác nhận schedule, tạo session mô phỏng | `src/services/smart_charging.py` |
| Optimization | Chọn connector/slot hợp lệ và rẻ nhất khả thi | `src/optimization/adapter.py`, `src/optimization/heuristic.py` |
| Session service | Plug-in, tick, unplug, remote update, billing state | `src/services/charging_session.py`, `src/services/billing.py` |
| Station/charger service | Provision station, quản lý charger/connector, nearby station | `src/services/station.py`, `src/services/charger.py` |
| Telemetry service | Nhận telemetry và cập nhật trạng thái charger/session | `src/services/telemetry.py` |
| Approval service | Tạo, quyết định và thực thi approval request | `src/services/approval_request.py` |
| Notification/audit | Gửi notification, ghi audit log | `src/services/notification.py`, `src/services/audit_log.py` |
| Repository layer | Truy vấn và cập nhật dữ liệu | `src/repositories/*.py` |
| Database | SQLAlchemy ORM models, Alembic migration, PostgreSQL | `src/db/models/*.py`, `migrations/` |
| Background processing | Kích hoạt session theo lịch, tick, overload, proactive notification | `src/api/lifespan.py` |
| Deployment local | Backend, frontend, PostgreSQL trong Docker Compose | `Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml` |

## 1.3 Agent

Agent là lớp hỗ trợ resident thao tác hệ thống bằng tiếng Việt tự nhiên. Về nghiệp vụ, Agent không tự ý thay đổi dữ liệu ngoài service layer. Agent hiểu yêu cầu, trích xuất thông tin, gọi tool nội bộ, hỏi thêm nếu thiếu dữ liệu, giải thích kết quả và dừng lại để xin phê duyệt với thao tác nhạy cảm.

Agent nhận input từ:

- `POST /api/v1/chat`
- `POST /api/v1/chat/stream`
- system event do overload worker tạo qua `ProactiveAgentService`

Agent nhận diện intent bằng LLM structured output với prompt `INTENT_CLASSIFICATION_SYSTEM_PROMPT` và schema `IntentClassification`. Các intent được hỗ trợ trong code gồm:

- `create_charging_request`
- `update_charging_request`
- `optimize_charging_request`
- `view_charging_schedule`
- `list_user_vehicles`
- `cancel_charging_request`
- `approve_action`
- `reject_action`
- `request_sensitive_action`
- `general_question`
- `unknown`

Agent sử dụng tool nội bộ, mỗi tool bọc một service hoặc repository. Tool nhận `user_id` và `db` qua injected runtime config, nên rule quyền truy cập vẫn do backend/service enforce.

Human-in-the-loop xuất hiện khi:

- User yêu cầu hành động nhạy cảm với phiên sạc đang chạy.
- Hủy/cập nhật request có active physical session cần approval.
- System phát hiện overload và đề xuất giảm công suất phiên sạc nhưng cần user xác nhận.

State/conversation được quản lý bằng:

- `Conversation` và `Message` trong database.
- `thread_id = conversation.id` khi invoke graph.
- LangGraph Postgres checkpointer (`src/agents/checkpointer.py`).

Implementation:

- Framework: LangGraph `StateGraph`, LangChain messages/tools, OpenAI `ChatOpenAI`.
- Workflow: `src/agents/graph.py`.
- State: `src/agents/state.py`.
- Nodes: `src/agents/nodes.py`.
- Conditions/edges: `src/agents/routing.py`.
- Prompts: `src/agents/prompts.py`.
- Tools: `src/agents/tools/*.py`.
- Runtime compile: `src/api/lifespan.py`.

| Khả năng Agent | Ý nghĩa nghiệp vụ | Node/Tool | Backend liên quan |
| -------------- | ----------------- | --------- | ----------------- |
| Phân loại intent | Hiểu người dùng muốn tạo lịch, xem lịch, hủy, cập nhật, phê duyệt hay hỏi chung | `classify_intent` | `src/agents/prompts.py`, `src/agents/schemas.py` |
| Tạo yêu cầu sạc | Resident mô tả nhu cầu sạc bằng chat | `extract_charging_request`, `resolve_vehicle`, `create_charging_request` tool | `ChargingRequestService` |
| Tối ưu lịch sạc | Sau khi có request hợp lệ, Agent gọi tối ưu | `optimize_charging_request` tool | `SmartChargingService`, `PostgreSQLOptimizationAdapter` |
| Giải thích lịch | Chuyển dữ liệu schedule đáng tin cậy thành câu trả lời dễ hiểu | `explain_schedule` | `ChargingScheduleResponse`, `ChargingSessionResponse` |
| Cập nhật yêu cầu | Đổi target SoC hoặc deadline của request hiện có | `extract_charging_request_update`, `update_charging_request` tool | `ChargingRequestService` |
| Xem lịch | Lấy lịch hiện tại, lịch cụ thể hoặc lịch sử | `get_charging_schedule` tool | `ChargingScheduleRepository`, `ChargingRequestService` |
| Liệt kê xe | Cho user chọn xe nếu thiếu thông tin | `list_user_vehicles` tool | `VehicleService` |
| Hủy request | Hủy request nếu trạng thái cho phép | `cancel_charging_request` tool | `ChargingRequestService` |
| Approval | Xin phép user trước khi thực hiện hành động nhạy cảm | `create_approval_request`, `request_approval`, `approve_action`, `reject_action` | `ApprovalRequestService`, `ChargingSessionService` |
| Xử lý lỗi | Trả lời lỗi an toàn, không lộ exception thô | `handle_error` | Error codes từ service/tool |

# 2. Các module nghiệp vụ chính

## Quản lý người dùng và phân quyền

### Mục tiêu nghiệp vụ

Đảm bảo mỗi thao tác trong hệ thống gắn với một người dùng hợp lệ và vai trò phù hợp.

### Actor

Resident, Operator, Admin.

### Chức năng chính

Đăng ký resident, đăng nhập, lấy hồ sơ hiện tại, admin tạo/sửa/khóa user, phân vai trò.

### Input

Email, mật khẩu, hồ sơ user, token bearer.

### Business Rules

- Email không được trùng.
- User inactive không được đăng nhập.
- Route operator/admin dùng dependency kiểm tra role.
- Production không được dùng JWT secret mặc định.

### Luồng xử lý

```text
User
→ Frontend Login/Register
→ Auth API
→ AuthService/UserService
→ UserRepository
→ Database
→ JWT + User profile
```

### Output

Access token, thông tin user, quyền truy cập tương ứng.

### Source code

| Layer | Component | Source |
| --- | --- | --- |
| Frontend | AuthProvider, login/register pages | `frontend/components/providers/AuthProvider.js`, `frontend/app/login/page.js`, `frontend/app/register/page.js` |
| API | Auth/users routes | `src/api/routes/auth.py`, `src/api/routes/users.py` |
| Service | AuthService, UserService | `src/services/auth.py`, `src/services/user.py` |
| Database | User model | `src/db/models/user.py` |

## Quản lý phương tiện

### Mục tiêu nghiệp vụ

Lưu thông tin xe của resident để hệ thống biết xe nào cần sạc, pin bao nhiêu, dùng đầu nối nào và giới hạn công suất ra sao.

### Actor

Resident; Agent sử dụng dữ liệu xe khi xử lý chat.

### Chức năng chính

Tạo xe, xem danh sách xe, cập nhật xe, lấy xe theo user, dùng xe để tạo charging request.

### Input

Vehicle model, biển số, current SoC, default target SoC, trạng thái active.

### Business Rules

- Agent/service chỉ lấy xe thuộc user hiện tại.
- Vehicle inactive không hợp lệ khi tạo request.
- Thông số model/connector được dùng trong tối ưu và session.

### Luồng xử lý

```text
Resident
→ Vehicle UI hoặc Chat Agent
→ Vehicle API hoặc Agent tool
→ VehicleService
→ VehicleRepository
→ Database
```

### Output

Danh sách xe, chi tiết xe, xe được chọn cho request.

### Source code

| Layer | Component | Source |
| --- | --- | --- |
| Frontend | Vehicles page | `frontend/app/dashboard/vehicles/page.js` |
| API | Vehicles routes | `src/api/routes/vehicles.py` |
| Service | VehicleService | `src/services/vehicle.py` |
| Agent | vehicle tools | `src/agents/tools/vehicle.py` |
| Database | Vehicle, VehicleModel | `src/db/models/vehicle.py`, `src/db/models/catalog.py` |

## Quản lý trạm, charger và connector

### Mục tiêu nghiệp vụ

Quản lý hạ tầng vật lý mà các lịch sạc và phiên sạc sử dụng.

### Actor

Operator, Admin; resident gián tiếp dùng qua station recommendation.

### Chức năng chính

Provision station, tạo charger/connectors theo charger type, cập nhật station/charger, tìm station gần vị trí user, decommission station.

### Input

Station code, vị trí, công suất, charger mix, charger type, trạng thái charger/connector.

### Business Rules

- Station code không được trùng.
- Provision station cần ít nhất một charger.
- Charger type phải published.
- Reserved power phải nhỏ hơn grid limit.
- Không được xóa/decommission station nếu vẫn còn xe đang kết nối vật lý.

### Luồng xử lý

```text
Operator/Admin
→ Station/Charger UI
→ Station/Charger API
→ StationService/ChargerService
→ Repository
→ Database
```

### Output

Station design, charger/connectors, trạng thái vận hành, station gần user.

### Source code

| Layer | Component | Source |
| --- | --- | --- |
| Frontend | Station/operator pages | `frontend/app/operator/stations/page.js`, `frontend/app/operator/chargers/page.js` |
| API | Stations, chargers routes | `src/api/routes/stations.py`, `src/api/routes/chargers.py` |
| Service | StationService, ChargerService, RoutingService | `src/services/station.py`, `src/services/charger.py`, `src/services/routing.py` |
| Database | ChargingStation, Charger, ChargerConnector | `src/db/models/station.py`, `src/db/models/charger.py` |

## Quản lý yêu cầu sạc

### Mục tiêu nghiệp vụ

Chuyển nhu cầu của resident thành một yêu cầu sạc có dữ liệu đủ chính xác để lập lịch.

### Actor

Resident, Agent.

### Chức năng chính

Tạo request, cập nhật target/deadline, hủy request, liệt kê request của user, operator cập nhật trạng thái.

### Input

Xe, SoC hiện tại, SoC mục tiêu, thời điểm cần xe, sạc ngay hay không, vị trí/trạm ưu tiên.

### Business Rules

- Xe phải active và thuộc user.
- Departure time phải trong tương lai.
- Target SoC phải lớn hơn current SoC.
- Một xe không được có active request trùng.
- Request đang ở trạng thái kết thúc không được sửa/hủy.
- Active physical session có thể yêu cầu approval trước khi hủy/cập nhật.

### Luồng xử lý

```text
Resident
→ Frontend hoặc Chat Agent
→ Charging Request API hoặc Agent tool
→ ChargingRequestService
→ Repository
→ Database
```

### Output

Charging request đã tạo/cập nhật/hủy, required energy, trạng thái request.

### Source code

| Layer | Component | Source |
| --- | --- | --- |
| Frontend | Charging dashboard/chat | `frontend/app/dashboard/charging/page.js`, `frontend/app/chat/page.js` |
| API | Charging request routes | `src/api/routes/charging_requests.py` |
| Service | ChargingRequestService | `src/services/charging_request.py` |
| Agent | charging request tools | `src/agents/tools/charging_request.py` |
| Database | ChargingRequest | `src/db/models/charging_request.py` |

## Lập lịch và tối ưu sạc

### Mục tiêu nghiệp vụ

Tự động chọn phương án sạc đáp ứng mục tiêu pin và deadline, đồng thời tôn trọng giới hạn hạ tầng và ưu tiên giá điện thấp.

### Actor

Resident, Operator, Agent.

### Chức năng chính

Tối ưu một request, xác nhận station/schedule, tối ưu batch nhiều request.

### Input

Charging request, vehicle specs, connector candidates, overlapping schedules, tariff windows, vị trí user nếu có.

### Business Rules

- Connector phải tương thích và khả dụng.
- Schedule không được overlap connector.
- Slot không vượt giới hạn vehicle/charger/connector.
- Nếu có vị trí, station nằm ngoài bán kính bị loại.
- Xác nhận schedule chỉ cho station nằm trong recommendation.
- Idempotency key được dùng để tránh tạo trùng schedule khi retry.

### Luồng xử lý

```text
Resident/Operator/Agent
→ Optimize API hoặc Agent tool
→ SmartChargingService
→ PostgreSQLOptimizationAdapter
→ HeuristicScheduler
→ ChargingScheduleService
→ Database
```

### Output

Charging schedule, schedule slots, expected SoC, expected cost, station recommendations.

### Source code

| Layer | Component | Source |
| --- | --- | --- |
| Frontend | Confirm/charging UI, operator optimization | `frontend/app/dashboard/charging/page.js`, `frontend/app/operator/page.js` |
| API | Optimize and schedules routes | `src/api/routes/charging_requests.py`, `src/api/routes/charging_schedules.py`, `src/api/routes/optimization.py` |
| Service | SmartChargingService, FleetOptimizationService | `src/services/smart_charging.py`, `src/services/fleet_optimization.py` |
| Optimization | Adapter, optimizer, heuristic | `src/optimization/adapter.py`, `src/optimization/optimizer.py`, `src/optimization/heuristic.py` |
| Database | ChargingSchedule, ScheduleSlot | `src/db/models/charging_schedule.py`, `src/db/models/schedule_slot.py` |

## Quản lý phiên sạc và tính phí

### Mục tiêu nghiệp vụ

Theo dõi quá trình sạc thực tế hoặc mô phỏng: xe đã cắm chưa, đang sạc bao nhiêu kW, pin đạt bao nhiêu, chi phí hiện tại là bao nhiêu, khi nào kết thúc.

### Actor

Resident, Operator, System worker.

### Chức năng chính

Plug-in, unplug, tick session, kích hoạt scheduled session, pause/stop/update power, tính energy fee/idle fee.

### Input

Connector, vehicle, schedule, plug/unplug event, meter energy, measured SoC, power, timestamp.

### Business Rules

- Connector phải available khi plug-in.
- Một xe không được chiếm nhiều connector active.
- Tick không được đi lùi meter.
- Remote update chỉ cho một số transition hợp lệ.
- Khi unplug, request/schedule được completed hoặc cancelled tùy session đạt mục tiêu hay chưa.
- Xe đầy pin nhưng vẫn cắm quá thời gian miễn phí có notification idle fee.

### Luồng xử lý

```text
Resident/Operator/System
→ Session API hoặc background worker
→ ChargingSessionService
→ BillingService
→ Repository
→ Database
→ Notification nếu cần
```

### Output

Charging session status, current SoC, delivered energy, cost, connector/charger status.

### Source code

| Layer | Component | Source |
| --- | --- | --- |
| Frontend | Session pages | `frontend/app/operator/sessions/page.js`, `frontend/app/dashboard/charging/page.js` |
| API | Charging session routes | `src/api/routes/charging_sessions.py` |
| Service | ChargingSessionService, BillingService | `src/services/charging_session.py`, `src/services/billing.py` |
| Database | ChargingSession, PricingPolicy | `src/db/models/charging_session.py`, `src/db/models/pricing.py` |

## Approval và Human-in-the-loop

### Mục tiêu nghiệp vụ

Đảm bảo người dùng vẫn giữ quyền quyết định với thay đổi có tác động trực tiếp tới phiên sạc.

### Actor

Resident, Agent, System worker.

### Chức năng chính

Tạo approval, liệt kê pending approval, approve/reject, execute approved action.

### Input

Action type, reason, proposed value, old value, charging session, station, trigger source.

### Business Rules

- Approval phải pending và thuộc user.
- Approval hết hạn không được quyết định.
- System overload reduction được kiểm tra lại trước khi thực thi.
- Approved action chỉ execute một lần.
- Stop with unplug có thể gọi unplug session; pause/stop/reduce power gọi session update; reschedule cập nhật request hoặc tạo schedule mới tùy trạng thái session.

### Luồng xử lý

```text
User/System
→ Agent hoặc Approval API
→ ApprovalRequestService
→ Notification/Audit
→ Database
→ User approve/reject
→ Execute session/request action nếu approved
```

### Output

Approval status, session/request/schedule thay đổi, notification, audit log.

### Source code

| Layer | Component | Source |
| --- | --- | --- |
| Frontend | Approval card/pending approvals | `frontend/components/chat/ApprovalCard.js`, `frontend/lib/api/domain.js` |
| API | Approvals routes | `src/api/routes/approvals.py` |
| Service | ApprovalRequestService | `src/services/approval_request.py` |
| Agent | approval tools/nodes | `src/agents/tools/approval.py`, `src/agents/graph.py` |
| Database | ApprovalRequest | `src/db/models/approval_request.py` |

## Telemetry, quá tải và thông báo chủ động

### Mục tiêu nghiệp vụ

Cho operator theo dõi tình trạng hệ thống và cho hệ thống tự phản ứng khi tải trạm cao hoặc có sự kiện cần thông báo resident.

### Actor

Operator, System worker, Resident.

### Chức năng chính

Ingest charger telemetry, ingest grid telemetry, xem history/latest, phát hiện overload, tạo approval giảm công suất, gửi reminder/idle fee notification.

### Input

Charger telemetry, grid telemetry, active sessions, request deadline.

### Business Rules

- Charger telemetry power không vượt charger max.
- Grid total load phải bằng base load cộng EV load.
- Overload phải kéo dài đủ số tick cấu hình.
- Chỉ chọn candidate giảm công suất nếu vẫn đảm bảo deadline.
- Nếu tải quay về safe ratio, pending overload approval bị cancel.

### Luồng xử lý

```text
Telemetry source/Operator
→ Telemetry API
→ TelemetryService
→ Database
→ Background worker
→ StationOverloadService
→ ProactiveAgentService/NotificationService
→ Resident
```

### Output

Telemetry records, updated charger/session, approval request, notification.

### Source code

| Layer | Component | Source |
| --- | --- | --- |
| Frontend | Telemetry/operator pages | `frontend/app/operator/telemetry/page.js`, `frontend/features/operator/useOperatorData.js` |
| API | Telemetry routes | `src/api/routes/telemetry.py` |
| Service | TelemetryService, StationOverloadService, ProactiveNotificationService | `src/services/telemetry.py`, `src/services/overload.py`, `src/services/proactive_notifications.py` |
| Agent | ProactiveAgentService | `src/services/proactive_agent.py` |
| Database | ChargerTelemetry, GridTelemetry, Notification | `src/db/models/charger_telemetry.py`, `src/db/models/grid.py`, `src/db/models/notification.py` |

## AI Agent và hội thoại

### Mục tiêu nghiệp vụ

Giảm thao tác biểu mẫu bằng cách cho resident nói bằng ngôn ngữ tự nhiên, nhưng vẫn kiểm soát bằng service rules và approval.

### Actor

Resident, System worker.

### Chức năng chính

Chat thường, chat streaming, lưu hội thoại, phân loại intent, trích xuất dữ liệu, gọi tool, hỏi thêm, xử lý approval resume.

### Input

Message, conversation id, resume decision, current location, station preference.

### Business Rules

- Một turn chỉ được có message hoặc resume.
- Resume approval bắt buộc có conversation id.
- Nếu conversation đang chờ approval, user không được gửi message mới mà phải resume quyết định.
- Agent không tự bypass service layer.

### Luồng xử lý

```text
Resident
→ Chat UI
→ Chat API/SSE
→ ConversationService
→ LangGraph Agent
→ Agent Tool
→ Backend Service
→ Database
→ SSE/Chat response
```

### Output

Câu trả lời, approval card, persisted messages, business side effects.

### Source code

| Layer | Component | Source |
| --- | --- | --- |
| Frontend | Chat UI/hook | `frontend/app/chat/page.js`, `frontend/features/chat/useChatStream.js` |
| API | Chat routes | `src/api/routes/system.py` |
| Service | ConversationService | `src/services/conversation.py` |
| Agent | Graph, nodes, routing, tools | `src/agents/graph.py`, `src/agents/nodes.py`, `src/agents/routing.py`, `src/agents/tools` |
| Database | Conversation, Message, LangGraph checkpoint | `src/db/models/conversation.py`, `src/agents/checkpointer.py` |

# 3. Luồng nghiệp vụ chính

## 3.1 Resident tạo yêu cầu sạc và nhận lịch tối ưu bằng giao diện

### Actor

Resident.

### Mục tiêu

Tạo một nhu cầu sạc hợp lệ và nhận schedule tối ưu.

### Trigger

Resident nhập thông tin sạc trong dashboard.

### Luồng chính

1. Resident chọn xe, nhập pin hiện tại, pin mục tiêu, thời điểm cần xe và tùy chọn vị trí/trạm.
2. Frontend gọi charging request API.
3. Backend xác thực user.
4. `ChargingRequestService` kiểm tra xe thuộc user, thời gian hợp lệ, SoC hợp lệ, conflict request.
5. Service tính required energy và lưu request.
6. User hoặc frontend gọi optimize.
7. `SmartChargingService` gọi adapter tối ưu.
8. Adapter đọc connector, schedule trùng, route, tariff.
9. `HeuristicScheduler` chọn slot khả thi.
10. Schedule và slots được lưu.
11. Backend trả schedule cho frontend.

### Business Rules

Xe phải active; departure trong tương lai; target SoC lớn hơn current SoC; không có request active trùng; schedule không overlap connector.

### Output

Charging request và charging schedule.

### Source code liên quan

- `frontend/app/dashboard/charging/page.js`
- `src/api/routes/charging_requests.py`
- `src/services/charging_request.py`
- `src/services/smart_charging.py`
- `src/optimization/adapter.py`
- `src/optimization/heuristic.py`

## 3.2 Resident tạo/cập nhật/xem lịch qua Agent chat

### Actor

Resident.

### Mục tiêu

Thực hiện nghiệp vụ sạc bằng tiếng Việt tự nhiên.

### Trigger

Resident gửi message trong chat.

### Luồng chính

1. Frontend gửi message tới `/api/v1/chat/stream`.
2. Backend tạo hoặc lấy conversation, lưu user message.
3. Backend invoke LangGraph với `thread_id`, `db`, `llm`, `user_id`.
4. Agent phân loại intent.
5. Agent trích xuất dữ liệu hoặc hỏi thêm nếu thiếu.
6. Agent gọi tool tương ứng: tạo request, tối ưu, xem lịch, cập nhật, hủy.
7. Tool gọi service layer.
8. Service đọc/ghi database.
9. Agent giải thích kết quả hoặc trả lỗi nghiệp vụ an toàn.
10. Frontend nhận token/SSE event và hiển thị kết quả.

### Business Rules

Agent không tự tạo ID, không tự bypass ownership, không tự thực thi hành động nhạy cảm nếu cần approval.

### Output

Câu trả lời chat, request/schedule/session thay đổi nếu tool thành công.

### Source code liên quan

- `frontend/features/chat/useChatStream.js`
- `src/api/routes/system.py`
- `src/streaming/chat.py`
- `src/agents/graph.py`
- `src/agents/nodes.py`
- `src/agents/tools/*.py`

## 3.3 Resident xác nhận lịch và phiên sạc bắt đầu

### Actor

Resident, System worker.

### Mục tiêu

Biến schedule đề xuất thành phiên sạc.

### Trigger

Resident confirm schedule hoặc worker tới giờ kích hoạt scheduled session.

### Luồng chính

1. Resident chọn/confirm schedule.
2. Backend kiểm tra schedule thuộc user.
3. `SmartChargingService.confirm_schedule` kiểm tra station được chọn nằm trong recommendation.
4. Service re-optimize tại thời điểm confirm để tránh stale connector.
5. `ChargingSessionService.create_from_schedule` tạo session.
6. Nếu sạc ngay, connector bị occupy và schedule/request chuyển active/charging.
7. Nếu lịch tương lai, session ở trạng thái starting/waiting.
8. Background worker kích hoạt session khi tới giờ.

### Business Rules

Không được xác nhận station ngoài recommendation; connector phải còn available; session không được tạo trùng.

### Output

Confirmed/active schedule và charging session.

### Source code liên quan

- `src/api/routes/charging_schedules.py`
- `src/services/smart_charging.py`
- `src/services/charging_session.py`
- `src/api/lifespan.py`

## 3.4 Phiên sạc được cập nhật theo telemetry hoặc tick nền

### Actor

Operator/System worker.

### Mục tiêu

Cập nhật trạng thái pin, năng lượng, chi phí và trạng thái charger/session.

### Trigger

Telemetry charger hoặc scheduled worker tick.

### Luồng chính

1. Telemetry được gửi vào API hoặc worker tự tick session.
2. `TelemetryService` validate charger/session.
3. Nếu session đang charging, gọi `ChargingSessionService.tick`.
4. Service tính elapsed time, energy, SoC mới, cost.
5. Nếu đạt target hoặc full battery, tạo notification.
6. Cập nhật vehicle SoC, connector power và charger status.

### Business Rules

Power không vượt charger max; meter không được đi lùi; full battery chuyển session sang `CHARGE_FINISHED`; idle notification chỉ sau thời gian miễn phí.

### Output

Session state, charger state, billing estimate, notification.

### Source code liên quan

- `src/api/routes/telemetry.py`
- `src/services/telemetry.py`
- `src/services/charging_session.py`
- `src/services/billing.py`
- `src/services/proactive_notifications.py`

## 3.5 Hành động nhạy cảm cần phê duyệt

### Actor

Resident, Agent.

### Mục tiêu

Cho phép điều chỉnh phiên sạc nhưng không tự ý làm khi chưa có sự đồng ý.

### Trigger

User yêu cầu giảm công suất/tạm dừng/dừng/rút đầu sạc/reschedule trong chat, hoặc một flow khác phát hiện cần approval.

### Luồng chính

1. Agent nhận diện `request_sensitive_action` hoặc business node tạo `pending_action`.
2. Agent tạo approval request bằng tool.
3. Graph đi tới `request_approval` và interrupt.
4. Frontend nhận `approval_required` và hiển thị approval card.
5. User approve hoặc reject.
6. Backend resume graph bằng `Command(resume=...)`.
7. Nếu approve, `ApprovalRequestService` thực thi action tương ứng.
8. Agent trả response xác nhận kết quả.

### Business Rules

Approval phải pending, thuộc user, chưa hết hạn; action chỉ execute một lần; một số system proposal được revalidate trước khi thực thi.

### Output

Approval status và thay đổi session/request/schedule nếu approved.

### Source code liên quan

- `src/agents/graph.py`
- `src/agents/nodes.py`
- `src/agents/tools/approval.py`
- `src/services/approval_request.py`
- `frontend/components/chat/ApprovalCard.js`

## 3.6 Operator chạy điều phối nhiều xe

### Actor

Operator hoặc Admin.

### Mục tiêu

Tối ưu hàng loạt các request có thể lập lịch.

### Trigger

Operator bấm “Điều phối nhiều xe” trên console.

### Luồng chính

1. Frontend gọi `/api/v1/optimization/run`.
2. Backend kiểm tra role operator/admin.
3. `FleetOptimizationService` lấy các request schedulable.
4. Mỗi request được tối ưu qua `SmartChargingService`.
5. Request không khả thi được đánh dấu infeasible.
6. Backend trả batch summary.

### Business Rules

Chỉ operator/admin được chạy; từng request dùng nested transaction; optimization error đánh dấu request infeasible.

### Output

Batch id, số request considered/scheduled/infeasible.

### Source code liên quan

- `frontend/app/operator/page.js`
- `src/api/routes/optimization.py`
- `src/services/fleet_optimization.py`
- `src/services/smart_charging.py`

## 3.7 Hệ thống xử lý quá tải trạm

### Actor

System worker, Resident.

### Mục tiêu

Giảm tải trạm an toàn mà vẫn tôn trọng quyền quyết định của chủ xe.

### Trigger

Worker thấy grid telemetry vượt ngưỡng nhiều tick liên tiếp.

### Luồng chính

1. Background worker lấy station đang có session charging.
2. `StationOverloadService` đọc telemetry gần nhất.
3. Nếu overload kéo dài và chưa có pending overload approval, tính mức cần giảm.
4. Service chọn candidate có thể giảm công suất nhưng vẫn kịp deadline.
5. `ProactiveAgentService` tạo conversation và invoke graph bằng `trigger_source=system`.
6. Agent tạo approval request.
7. Resident nhận notification/approval card.
8. Nếu tải đã an toàn trước khi user trả lời, approval có thể bị cancel.

### Business Rules

Overload phải đủ debounce ticks; không giảm nếu làm trễ deadline; không tạo trùng pending approval; revalidate trước khi execute approval.

### Output

Approval request hoặc cancellation notification.

### Source code liên quan

- `src/api/lifespan.py`
- `src/services/overload.py`
- `src/services/proactive_agent.py`
- `src/services/approval_request.py`

### Bảng tổng hợp luồng nghiệp vụ

| Luồng nghiệp vụ | Frontend | Backend | Agent | Database |
| --------------- | -------- | ------- | ----- | -------- |
| Tạo request và tối ưu bằng UI | `frontend/app/dashboard/charging/page.js` | `ChargingRequestService`, `SmartChargingService` | Không bắt buộc | `ChargingRequest`, `ChargingSchedule`, `ScheduleSlot` |
| Chat tạo/cập nhật/xem lịch | `frontend/app/chat/page.js` | `system.py`, services qua tools | `src/agents/graph.py` | `Conversation`, `Message`, domain tables |
| Confirm schedule/session | Dashboard charging UI | `SmartChargingService`, `ChargingSessionService` | Không bắt buộc | `ChargingSchedule`, `ChargingSession` |
| Tick/telemetry session | Operator telemetry UI | `TelemetryService`, `ChargingSessionService` | Không | `ChargerTelemetry`, `GridTelemetry`, `ChargingSession` |
| Approval sensitive action | `ApprovalCard.js` | `ApprovalRequestService` | Approval nodes/tools | `ApprovalRequest`, `ChargingSession` |
| Fleet optimization | `frontend/app/operator/page.js` | `FleetOptimizationService` | Không | `ChargingRequest`, `ChargingSchedule` |
| Overload coordination | Notification/chat UI | `StationOverloadService`, `ProactiveAgentService` | System-triggered graph | `GridTelemetry`, `ApprovalRequest`, `Conversation` |

# 4. System Overview Diagram

```mermaid
flowchart LR
    subgraph Actors["Actors"]
        Resident["Resident"]
        Operator["Operator"]
        Admin["Admin"]
        SystemWorkerActor["System Worker"]
    end

    subgraph Frontend["Frontend - Next.js"]
        ResidentUI["Resident Dashboard"]
        OperatorUI["Operator Console"]
        AdminUI["Admin Console"]
        ChatUI["Chat UI"]
    end

    subgraph Backend["Backend - FastAPI"]
        RestAPI["REST API"]
        ChatAPI["Chat API / SSE"]
        Auth["Auth + Role Guard"]
        LifespanWorker["Background Processing"]
    end

    subgraph Agent["Agent"]
        Graph["LangGraph StateGraph"]
        Tools["Agent Tools"]
        Prompts["Prompts + Structured Output"]
        LLM["OpenAI ChatOpenAI"]
        Checkpoint["Postgres Checkpoint"]
    end

    subgraph Services["Business Services"]
        UserVehicle["User / Vehicle"]
        StationCharger["Station / Charger"]
        RequestService["Charging Request"]
        ScheduleService["Scheduling / Optimization"]
        SessionService["Charging Session / Billing"]
        ApprovalService["Approval"]
        TelemetryService["Telemetry / Overload"]
        NotificationService["Notification / Audit"]
    end

    subgraph Data["Data Layer"]
        Database[("PostgreSQL")]
        Alembic["Alembic Migrations"]
    end

    subgraph External["External Systems"]
        Mapbox["Mapbox Matrix API"]
        BrowserGeo["Browser Geolocation"]
    end

    Resident --> ResidentUI
    Resident --> ChatUI
    Operator --> OperatorUI
    Admin --> AdminUI
    SystemWorkerActor --> LifespanWorker

    ResidentUI -->|"REST API"| RestAPI
    OperatorUI -->|"REST API"| RestAPI
    AdminUI -->|"REST API"| RestAPI
    ChatUI -->|"SSE + REST"| ChatAPI
    ChatUI --> BrowserGeo

    RestAPI --> Auth
    ChatAPI --> Auth
    RestAPI --> UserVehicle
    RestAPI --> StationCharger
    RestAPI --> RequestService
    RestAPI --> ScheduleService
    RestAPI --> SessionService
    RestAPI --> ApprovalService
    RestAPI --> TelemetryService
    RestAPI --> NotificationService

    ChatAPI --> Graph
    Graph --> Prompts
    Graph -->|"Prompt / Structured Output"| LLM
    Graph -->|"Tool Call"| Tools
    Tools --> RequestService
    Tools --> ScheduleService
    Tools --> SessionService
    Tools --> ApprovalService
    Tools --> UserVehicle
    Graph --> Checkpoint

    LifespanWorker --> SessionService
    LifespanWorker --> TelemetryService
    LifespanWorker --> NotificationService
    TelemetryService --> Graph

    ScheduleService --> Mapbox
    StationCharger --> Mapbox

    UserVehicle --> Database
    StationCharger --> Database
    RequestService --> Database
    ScheduleService --> Database
    SessionService --> Database
    ApprovalService --> Database
    TelemetryService --> Database
    NotificationService --> Database
    Checkpoint --> Database
    Alembic --> Database
```

Luồng thông thường:

```text
User → Frontend → Backend API → Business Service → Repository/Database → Response
```

Luồng Agent:

```text
User → Chat UI → Backend Chat API/SSE → LangGraph Agent → Agent Tool → Backend Service → Database → Agent response
```

System Overview không vẽ chi tiết từng node Agent vì phần đó được tách riêng trong Agent Flow Diagram.

# 5. Agent Flow Diagram

Agent flow dưới đây dựa trên `src/agents/graph.py` và các routing function trong `src/agents/routing.py`. Code hiện tại không triển khai ReAct loop tổng quát; các tool call được đặt trong node cụ thể. Multi-turn xảy ra qua checkpoint và hội thoại kế tiếp, không phải edge quay lại kiểu ReAct.

```mermaid
flowchart TD
    START([START])
    Entry{"Nguồn vào là system event?"}
    Classify["Phân loại intent"]

    CreateExtract["Trích xuất yêu cầu sạc"]
    ResolveVehicle["Xác định xe"]
    ValidateCreate{"Đủ dữ liệu tạo request?"}
    AskMissing["Hỏi thêm thông tin"]
    CreateRequest["Tạo charging request"]
    Optimize["Tối ưu lịch sạc"]
    Explain["Giải thích lịch sạc"]

    UpdateExtract["Trích xuất thông tin cập nhật"]
    ResolveUpdate["Xác định request cần cập nhật"]
    ValidateUpdate{"Đủ dữ liệu cập nhật?"}
    AskUpdate["Hỏi thêm thông tin cập nhật"]
    UpdateRequest["Cập nhật request"]

    GetSchedule["Lấy lịch sạc"]
    ListVehicles["Liệt kê xe"]

    ResolveCancel["Xác định request cần hủy"]
    AskCancel["Hỏi request cần hủy"]
    CancelRequest["Hủy request"]

    SensitiveExtract["Trích xuất hành động nhạy cảm"]
    CreateApproval["Tạo approval request"]
    Interrupt["Interrupt chờ người dùng phê duyệt"]
    Decision{"User approve hay reject?"}
    Approve["Approve action"]
    Reject["Reject action"]

    General["Trả lời câu hỏi chung"]
    Unknown["Yêu cầu làm rõ"]
    ActionResponse["Trả kết quả thao tác"]
    Error["Xử lý lỗi nghiệp vụ"]
    END([END])

    START --> Entry
    Entry -->|"Không"| Classify
    Entry -->|"Có"| CreateApproval

    Classify -->|"create_charging_request"| CreateExtract
    CreateExtract --> ResolveVehicle
    ResolveVehicle -->|"Thiếu xe"| AskMissing
    ResolveVehicle -->|"Có xe"| ValidateCreate
    ValidateCreate -->|"Thiếu dữ liệu"| AskMissing
    ValidateCreate -->|"Đủ dữ liệu"| CreateRequest
    CreateRequest --> Optimize
    Optimize --> Explain

    Classify -->|"update_charging_request"| UpdateExtract
    UpdateExtract --> ResolveUpdate
    ResolveUpdate -->|"Thiếu request"| AskUpdate
    ResolveUpdate -->|"Có request"| ValidateUpdate
    ValidateUpdate -->|"Thiếu dữ liệu"| AskUpdate
    ValidateUpdate -->|"Đủ dữ liệu"| UpdateRequest
    UpdateRequest -->|"Cập nhật thường"| Optimize
    UpdateRequest -->|"Cần phê duyệt"| CreateApproval

    Classify -->|"view_charging_schedule"| GetSchedule
    GetSchedule --> Explain
    Classify -->|"list_user_vehicles"| ListVehicles

    Classify -->|"cancel_charging_request"| ResolveCancel
    ResolveCancel -->|"Thiếu request"| AskCancel
    ResolveCancel -->|"Có request"| CancelRequest
    CancelRequest -->|"Hủy an toàn"| ActionResponse
    CancelRequest -->|"Phiên vật lý đang chạy"| CreateApproval

    Classify -->|"request_sensitive_action"| SensitiveExtract
    SensitiveExtract --> CreateApproval
    CreateApproval --> Interrupt
    Interrupt --> Decision
    Decision -->|"approve"| Approve
    Decision -->|"reject"| Reject
    Classify -->|"approve_action"| Approve
    Classify -->|"reject_action"| Reject
    Approve --> ActionResponse
    Reject --> ActionResponse

    Classify -->|"general_question"| General
    Classify -->|"unknown"| Unknown

    AskMissing --> END
    AskUpdate --> END
    AskCancel --> END
    Explain --> END
    ListVehicles --> END
    General --> END
    Unknown --> END
    ActionResponse --> END

    Classify -->|"Lỗi"| Error
    ResolveVehicle -->|"Lỗi"| Error
    CreateRequest -->|"Lỗi"| Error
    Optimize -->|"Lỗi"| Error
    ResolveUpdate -->|"Lỗi"| Error
    ValidateUpdate -->|"Lỗi"| Error
    UpdateRequest -->|"Lỗi"| Error
    GetSchedule -->|"Lỗi"| Error
    ResolveCancel -->|"Lỗi"| Error
    CancelRequest -->|"Lỗi"| Error
    CreateApproval -->|"Lỗi"| Error
    Decision -->|"Không hợp lệ"| Error
    Error --> END
```

| Node | Ý nghĩa nghiệp vụ | Điều kiện vào | Kết quả | Node tiếp theo | Source |
| ---- | ----------------- | ------------- | ------- | -------------- | ------ |
| `classify_intent` | Hiểu ý định mới nhất của user | User message, không phải system event | `intent`, `next_action` | Theo `route_after_intent` | `src/agents/nodes.py`, `src/agents/routing.py` |
| `extract_charging_request` | Lấy dữ liệu tạo yêu cầu sạc | Intent tạo request | `extracted_data`, có thể có `vehicle_id` | `resolve_vehicle` | `src/agents/nodes.py` |
| `resolve_vehicle` | Xác định xe thuộc user | Có dữ liệu request hoặc thiếu xe | `vehicle_id` hoặc `missing_fields` | `validate_required_data` hoặc `ask_missing_information` | `src/agents/nodes.py` |
| `validate_required_data` | Kiểm tra đủ dữ liệu tạo request | Có xe hoặc dữ liệu trích xuất | `missing_fields` hoặc ready | `ask_missing_information` hoặc `create_charging_request` | `src/agents/nodes.py`, `src/agents/routing.py` |
| `ask_missing_information` | Hỏi user bổ sung thông tin | Thiếu field bắt buộc | AIMessage hỏi thêm | END của turn hiện tại | `src/agents/nodes.py` |
| `create_charging_request` | Tạo request thật trong backend | Đủ vehicle/SoC/deadline | `charging_request_id`, `tool_result` | `optimize_charging_request` | `src/agents/nodes.py`, `src/agents/tools/charging_request.py` |
| `optimize_charging_request` | Tạo schedule tối ưu | Có request id | `optimization_result` | `explain_schedule` | `src/agents/tools/schedule.py` |
| `explain_schedule` | Giải thích kết quả cho resident | Có schedule/tool result | AIMessage | END | `src/agents/nodes.py` |
| `extract_charging_request_update` | Lấy target/deadline mới | Intent cập nhật request | `extracted_data` | `resolve_charging_request_update` | `src/agents/nodes.py` |
| `resolve_charging_request_update` | Chọn request đang active để cập nhật | Có intent update | `charging_request_id` hoặc thiếu thông tin | `validate_charging_request_update` hoặc hỏi thêm | `src/agents/nodes.py` |
| `validate_charging_request_update` | Kiểm tra có field cập nhật hợp lệ | Đã có request | ready hoặc `missing_fields` | `update_charging_request` hoặc hỏi thêm | `src/agents/routing.py` |
| `update_charging_request` | Cập nhật request tại chỗ | Đủ request và field mới | `tool_result`; có thể cần approval | `optimize_charging_request` hoặc `create_approval_request` | `src/agents/tools/charging_request.py` |
| `get_charging_schedule` | Lấy lịch hiện tại/lịch sử/lịch cụ thể | Intent xem lịch | `tool_result` | `explain_schedule` | `src/agents/tools/schedule.py` |
| `list_user_vehicles` | Liệt kê xe của user | Intent xem xe hoặc cần chọn xe | AIMessage/list | END | `src/agents/tools/vehicle.py` |
| `resolve_cancel_charging_request` | Xác định request cần hủy | Intent hủy | request id hoặc thiếu thông tin | `cancel_charging_request` hoặc hỏi thêm | `src/agents/nodes.py` |
| `cancel_charging_request` | Hủy request nếu an toàn | Có request id | tool result hoặc pending action | `action_response` hoặc `create_approval_request` | `src/agents/tools/charging_request.py` |
| `extract_sensitive_action` | Hiểu hành động nhạy cảm | Intent sensitive action | `pending_action` | `create_approval_request` | `src/agents/nodes.py` |
| `create_approval_request` | Tạo yêu cầu phê duyệt | Có pending action hoặc system trigger | `approval_request_id`, `awaiting_approval` | `request_approval` | `src/agents/tools/approval.py` |
| `request_approval` | Dừng workflow chờ user quyết định | Có approval request | LangGraph interrupt | `approve_action` hoặc `reject_action` sau resume | `src/agents/nodes.py`, `src/api/routes/system.py` |
| `approve_action` | Ghi nhận approve và execute nếu hợp lệ | Resume approve hoặc intent approve | `tool_result` | `action_response` | `src/agents/tools/approval.py`, `src/services/approval_request.py` |
| `reject_action` | Ghi nhận reject | Resume reject hoặc intent reject | `tool_result` | `action_response` | `src/agents/tools/approval.py` |
| `general_response` | Trả lời câu hỏi chung về sạc EV | Intent general question | AIMessage | END | `src/agents/nodes.py` |
| `unknown_response` | Hỏi user làm rõ yêu cầu | Intent unknown | AIMessage | END | `src/agents/nodes.py` |
| `action_response` | Xác nhận thao tác đã hoàn tất | Tool success | AIMessage | END | `src/agents/nodes.py` |
| `handle_error` | Biến lỗi backend/tool thành phản hồi an toàn | Bất kỳ node set error | AIMessage | END | `src/agents/nodes.py` |

## Kiểm tra độ chắc chắn từ source

- Frontend, backend, Agent, database, Docker Compose và CI đều có source cụ thể.
- Có Agent thật bằng LangGraph, không phải Agent giả.
- Không thấy WebSocket; chat streaming dùng SSE.
- Không thấy Redis/message broker/vector database/payment/email/SMS trong source hiện tại.
- Có Mapbox và OpenAI integration thật.
- Có Docker Compose local stack, nhưng không thấy workflow deploy cloud hoặc live URL trong source hiện tại; chưa thể xác định chắc chắn repo đã deploy production hay chưa từ source code.
