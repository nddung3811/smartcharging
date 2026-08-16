# SmartCharging Architecture

## Component diagram

```mermaid
flowchart TB
    subgraph Clients[Client layer]
        Resident[Resident UI]
        Operator[Operator UI]
        Admin[Admin UI]
        Browser[Browser Geolocation]
    end

    subgraph Frontend[Next.js 15 frontend]
        RoleUI[Role-based pages]
        Map[Mapbox GL map]
        Chat[Chat widget and SSE client]
        Notify[Notification center]
    end

    subgraph Backend[FastAPI application]
        Auth[JWT authentication and RBAC]
        API[REST and SSE routes]
        Agent[LangGraph agent]
        Services[Domain service layer]
        Optimizer[Smart charging optimizer]
        Worker[Lifecycle and proactive worker]
        Repositories[Repository layer]
    end

    subgraph Data[Persistence]
        PostgreSQL[(PostgreSQL 17)]
        Checkpoint[(LangGraph checkpoints)]
    end

    subgraph External[External services]
        LLM[OpenAI-compatible LLM]
        Mapbox[Mapbox Maps and Matrix API]
    end

    Resident --> RoleUI
    Operator --> RoleUI
    Admin --> RoleUI
    Browser --> Map
    RoleUI --> Map
    RoleUI --> Chat
    RoleUI --> Notify
    Chat -->|JWT and SSE| API
    RoleUI -->|JWT and JSON REST| API
    Map -->|tiles and styles| Mapbox
    API --> Auth
    API --> Agent
    API --> Services
    Agent -->|structured extraction and response| LLM
    Agent -->|typed tools| Services
    Services --> Optimizer
    Services -->|route matrix| Mapbox
    Services --> Repositories
    Worker --> Services
    Repositories --> PostgreSQL
    Agent --> Checkpoint
    Checkpoint --> PostgreSQL
```

## Data flow: tạo lịch sạc

```mermaid
sequenceDiagram
    autonumber
    actor R as Resident
    participant FE as Next.js
    participant API as FastAPI/SSE
    participant AG as LangGraph Agent
    participant SV as Domain Services
    participant MB as Mapbox Matrix
    participant OP as Optimizer
    participant DB as PostgreSQL

    R->>FE: Yêu cầu sạc + vị trí trình duyệt
    FE->>API: POST /chat/stream + JWT + location
    API->>DB: Kiểm tra ownership và lưu user message
    API->>AG: Invoke theo conversation_id
    AG->>AG: Classify intent, extract vehicle/SoC/deadline/station
    AG->>SV: Resolve vehicle và station qua typed tools
    SV->>DB: Đọc catalog, connector và lịch đã cam kết
    SV->>MB: Tính distance/ETA cho các trạm hợp lệ
    MB-->>SV: Route matrix hoặc fallback
    SV->>OP: OptimizationRequest đã validate
    OP-->>SV: Trạm/cổng/slots/chi phí khả thi
    SV->>DB: Transaction lưu request và proposed schedule
    SV-->>AG: Trusted tool result
    AG-->>API: Câu trả lời tiếng Việt + schedule_id
    API->>DB: Lưu assistant message và metadata
    API-->>FE: SSE tokens, message_end, schedule_id
    FE-->>R: Proposal trên chat và bản đồ
    R->>FE: Xác nhận hoặc hủy proposal
    FE->>API: Confirm schedule hoặc cancel request
    API->>SV: Revalidate trạng thái realtime
    SV->>DB: Commit state transition
```

## Data flow: phiên sạc realtime

```mermaid
stateDiagram-v2
    [*] --> Proposed: Agent tạo proposal
    Proposed --> Cancelled: Resident hủy
    Proposed --> Confirmed: Resident chọn trạm/cổng
    Confirmed --> Starting: Giả lập cắm đầu sạc
    Starting --> Charging: Đến slot cấp điện
    Charging --> Charging: Worker cập nhật năng lượng, SoC, chi phí
    Charging --> Paused: HITL chấp thuận tạm dừng
    Paused --> Charging: Tiếp tục
    Charging --> ChargeFinished: SoC đạt 100%
    Charging --> Stopped: Dừng cấp điện
    ChargeFinished --> Unplugged: Resident rút sạc
    Stopped --> Unplugged: Resident rút sạc
    Unplugged --> [*]
    Cancelled --> [*]
```

Khi đạt target SoC dưới 100%, hệ thống tạo notification nhưng không dừng cấp điện. Trụ chỉ trở lại trạng thái trống sau sự kiện rút sạc.

## Ranh giới trách nhiệm

| Thành phần | Trách nhiệm | Không chịu trách nhiệm |
|---|---|---|
| Frontend | UI theo role, định vị, map, SSE | Không tự tính lịch hoặc tin cậy dữ liệu client |
| API | Contract, authentication, RBAC, ownership, streaming | Không chứa thuật toán tối ưu |
| Agent | Hiểu ngôn ngữ, giữ ngữ cảnh, chọn workflow/tool | Không truy cập DB trực tiếp |
| Service | Luật nghiệp vụ, transaction, idempotency, state transition | Không tạo câu trả lời tự do |
| Optimizer | Lọc cổng, xếp slot, chi phí/ETA/deadline | Không persist trực tiếp |
| Repository | Query và persistence | Không quyết định chính sách sản phẩm |
| Worker | Tick phiên, auto-start, notification, overload workflow | Không thay quyền phê duyệt của resident |

## Mô hình dữ liệu trọng tâm

```mermaid
erDiagram
    USER ||--o{ VEHICLE : owns
    VEHICLE_MODEL ||--o{ VEHICLE : defines
    USER ||--o{ CHARGING_REQUEST : creates
    VEHICLE ||--o{ CHARGING_REQUEST : requested_for
    CHARGING_REQUEST ||--o{ CHARGING_SCHEDULE : versions
    CHARGING_STATION ||--o{ CHARGER : contains
    CHARGER_TYPE ||--o{ CHARGER : defines
    CHARGER ||--o{ CHARGER_CONNECTOR : exposes
    CHARGING_SCHEDULE }o--|| CHARGER_CONNECTOR : reserves
    CHARGING_SCHEDULE ||--o| CHARGING_SESSION : realizes
    CHARGING_SESSION ||--o{ APPROVAL_REQUEST : may_require
    USER ||--o{ NOTIFICATION : receives
    USER ||--o{ CONVERSATION : owns
    CONVERSATION ||--o{ CONVERSATION_MESSAGE : contains
```

ERD chi tiết theo cột nằm tại [database_erd.md](database_erd.md).

## Quyết định kiến trúc chính

- PostgreSQL là nguồn dữ liệu chuẩn cho domain và checkpoint hội thoại.
- Agent chỉ gọi typed tools; tools dùng chung service layer với REST API.
- Tính toán tiền/năng lượng quan trọng dùng `Decimal`.
- Confirm proposal re-optimize trong transaction để tránh hai xe giữ cùng cổng.
- JWT và RBAC được kiểm tra tại backend; ẩn menu không được xem là phân quyền.
- Mapbox Matrix cung cấp ETA thực tế; Haversine là fallback có kiểm soát.
- Worker định kỳ xử lý mô phỏng realtime, lịch đến giờ, phí giữ cổng và tác vụ chủ động.
