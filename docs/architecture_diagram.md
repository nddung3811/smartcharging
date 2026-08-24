# SmartCharging Architecture

Tài liệu này mô tả kiến trúc đang được triển khai trong source hiện tại. Luồng quyết định chính dùng verified M3/M4; bộ heuristic cũ vẫn còn cho fleet optimization và một số API tương thích, nhưng Agent tạo đề xuất sạc mới bằng `VerifiedDecisionService`.

## System context

```mermaid
flowchart LR
    Resident[Resident]
    Operator[Operator]
    Admin[Admin]
    Browser[Browser geolocation]
    Web[Next.js 15]
    API[FastAPI]
    DB[(PostgreSQL 17)]
    OpenAI[OpenAI chat model]
    Mapbox[Mapbox GL + Matrix API]

    Resident --> Web
    Operator --> Web
    Admin --> Web
    Browser --> Web
    Web -->|JWT, REST, SSE| API
    Web -->|tiles and styles| Mapbox
    API --> DB
    API --> OpenAI
    API -->|road matrix| Mapbox
```

## Component diagram

```mermaid
flowchart TB
    subgraph FE[Next.js frontend]
        Shell[Role-aware application shell]
        ResidentUI[Resident dashboard and charging]
        ChatUI[Chat widget and SSE client]
        OperatorUI[Operator console and strategy comparison]
        AdminUI[User and audit administration]
        MapUI[Mapbox map]
        Proxy[Same-origin API proxy]
    end

    subgraph BE[FastAPI application]
        Auth[JWT, RBAC and ownership]
        Routes[REST and SSE routes]
        Agent[LangGraph conversational workflow]
        Services[Application services]
        Worker[5-second lifecycle worker]
    end

    subgraph Decision[Verified decision path]
        Adapter[PostgreSQL + Mapbox snapshot adapter]
        M4[M4 grounding, policy and verdict]
        Coordinator[M3 network coordinator]
        Solver[CVXPY + HiGHS station solver]
        Verifier[Allocation verifier]
        Economics[Economic ranking]
    end

    subgraph Other[Operational path]
        Legacy[Heuristic and fleet optimizer]
        Sessions[Session, billing and telemetry]
        HITL[Approval and overload services]
    end

    subgraph Data[Persistence]
        DomainDB[(Domain tables)]
        EvidenceDB[(Verified offers and proposals)]
        Checkpoint[(LangGraph checkpoints)]
    end

    subgraph External[External services]
        LLM[OpenAI ChatOpenAI]
        MB[Mapbox Matrix API]
    end

    Shell --> ResidentUI
    Shell --> ChatUI
    Shell --> OperatorUI
    Shell --> AdminUI
    ResidentUI --> MapUI
    ChatUI --> Proxy
    OperatorUI --> Proxy
    AdminUI --> Proxy
    Proxy --> Routes
    Routes --> Auth
    Routes --> Agent
    Routes --> Services
    Agent -->|structured extraction| LLM
    Agent -->|typed tools| Services
    Agent --> Checkpoint
    Services --> Adapter
    Adapter --> DomainDB
    Adapter --> MB
    Adapter --> M4
    M4 --> Coordinator
    Coordinator -->|at most 2 station solves concurrently| Solver
    Solver --> Verifier
    Verifier --> Economics
    Economics --> EvidenceDB
    Services --> Legacy
    Services --> Sessions
    Services --> HITL
    Worker --> Sessions
    Worker --> HITL
    Services --> DomainDB
    MapUI --> MB
```

## Luồng đề xuất verified

```mermaid
sequenceDiagram
    autonumber
    actor R as Resident
    participant FE as Next.js
    participant API as Chat/Verified API
    participant AG as LangGraph Agent
    participant VS as VerifiedDecisionService
    participant AD as State adapter
    participant MB as Mapbox Matrix
    participant M3 as M3 coordinator
    participant SV as HiGHS + verifier
    participant DB as PostgreSQL

    R->>FE: Xe, SoC, target, deadline, vị trí/trạm ưu tiên
    FE->>API: JWT + message/location
    API->>DB: Kiểm tra ownership, lưu conversation/request
    API->>AG: Invoke theo conversation_id
    AG->>AG: Classify, extract, resolve vehicle, validate
    AG->>VS: recommend_verified_charging_request
    VS->>AD: Tạo authoritative snapshot
    AD->>DB: Đọc trạm/cổng, lịch confirmed và phiên active
    AD->>MB: Road matrix cho trạm active, compatible
    MB-->>AD: mapbox_driving distance + ETA
    AD-->>VS: Snapshot bất biến + source version
    VS->>M3: Grounded hard constraints
    M3->>SV: Đánh giá 1, 2 hoặc tối đa 5 trạm
    SV-->>M3: VERIFIED_FEASIBLE / PROVEN_INFEASIBLE / UNRESOLVED

    alt Có offer verified cho target đầy đủ
        M3-->>VS: Tối đa Top 3 allocations
    else Tất cả candidate proven infeasible
        loop Tối đa 4 vòng bounded bisection
            VS->>M3: Thử mức năng lượng thấp hơn trên cùng snapshot
            M3->>SV: Solve + verify, tối đa 2 giây/trạm
        end
        M3-->>VS: Offer sạc một phần đã xác minh hoặc không có offer
    else Có kết quả unresolved
        M3-->>VS: Safe failure, không suy diễn infeasible
    end

    VS->>VS: Xếp hạng economic trên tập verified
    VS->>DB: Lưu source version, solver payload, evidence, expiry
    VS-->>AG: Verdict + tối đa 3 non-binding offers
    AG-->>FE: Câu tiếng Việt + metadata bản đồ
    FE-->>R: Trạm, lịch, SoC/chi phí và giải thích
```

### Candidate breadth và Top-K

| Thời gian còn lại tới deadline | Candidate tối đa đưa vào solver |
|---|---:|
| ≤ 15 phút | 1 |
| > 15 và ≤ 45 phút | 2 |
| > 45 phút | `VERIFIED_CANDIDATE_STATION_LIMIT`, mặc định 5 |

`VERIFIED_TOP_K` mặc định là 3. Trạm ưu tiên được đưa vào tập candidate nếu nó nằm trong bán kính verified; số offer hiển thị không vượt Top-K.

## Luồng giải thích và so sánh chiến lược

```mermaid
flowchart LR
    Offers[(Verified offers cùng source_version)]
    Explain[Offer explanation]
    Why[Why recommended]
    WhyNot[Why not others]
    Factors[Travel, completion, cost, verification]
    Compare[Counterfactual strategy comparison]
    Canonical[Canonical rank]
    Travel[Shortest travel]
    Complete[Earliest completion]
    Cost[Lowest user cost]

    Offers --> Explain
    Explain --> Why
    Explain --> WhyNot
    Explain --> Factors
    Offers --> Compare
    Compare --> Canonical
    Compare --> Travel
    Compare --> Complete
    Compare --> Cost
```

So sánh chiến lược chỉ chọn lại trong cùng tập offer/source version. Nó không solve lại bốn lần, không nới hard constraints và không tự commit lịch. Evidence hết hạn được đánh dấu là lịch sử.

## Luồng chấp nhận offer

```mermaid
sequenceDiagram
    autonumber
    actor R as Resident
    participant API as POST /offers/{id}/accept
    participant VS as VerifiedDecisionService
    participant DB as PostgreSQL
    participant MB as Mapbox
    participant M3 as M3/M4
    participant SS as ChargingSessionService

    R->>API: Chấp nhận offer
    API->>VS: actor + offer_id
    VS->>DB: BEGIN, lock offer/request/network state
    VS->>VS: Kiểm tra status và expires_at
    VS->>DB: Đọc authoritative state mới
    VS->>MB: Lấy road evidence mới
    VS->>M3: Revalidate đúng offer và verified energy
    alt Allocation vẫn verified
        M3-->>VS: Action proposal + exact allocation
        VS->>DB: Supersede lịch cũ, ghi schedule và slots
        VS->>SS: Tạo session từ schedule
        VS->>DB: Mark offer accepted, offer khác stale, COMMIT
        VS-->>API: Offer + committed proposal + schedule
    else Stale, expired hoặc không còn verified
        VS->>DB: ROLLBACK / mark stale
        VS-->>API: 409 stale_decision hoặc revalidation_required
    end
```

Offer là non-binding cho đến transaction này. Với fallback một phần, revalidation dùng `verified_energy_kwh` và schedule lưu `expected_final_soc` tương ứng.

## Phiên sạc, telemetry và sự cố

```mermaid
stateDiagram-v2
    [*] --> Starting
    Starting --> Charging: plug-in/đến lịch
    Charging --> Paused: approved remote action
    Paused --> Charging: resume
    Charging --> ChargeFinished: đạt 100%
    Charging --> Stopped: approved stop
    Charging --> Failed: charger fault
    Paused --> Stopped
    ChargeFinished --> Unplugged: unplug
    Stopped --> Unplugged: unplug
    Failed --> Unplugged: cleanup/unplug
    Unplugged --> [*]
```

- Worker trong lifespan chạy mỗi 5 giây để expire proposal/request, kích hoạt session tới giờ, tick phiên, mô phỏng tải, xử lý overload và notification.
- Đạt target SoC tạo notification; phiên chỉ chuyển `charge_finished` khi đạt 100%.
- Telemetry charger fault đánh dấu session `failed`, giải phóng trạng thái vật lý phù hợp và cố tạo verified reroute offer mới.
- Nếu reroute không thể được chứng minh tại thời điểm lỗi, fault vẫn được commit; hệ thống không công bố offer chưa verified.

## Ranh giới tin cậy

| Thành phần | Được phép quyết định | Không được phép quyết định |
|---|---|---|
| Frontend | Hiển thị, thu input, gửi lựa chọn đã xác thực | Không tính hoặc sửa allocation |
| LLM/LangGraph | Hiểu intent, hỏi thiếu dữ liệu, gọi tool, diễn đạt | Không tự tuyên bố feasible/infeasible, không tự đặt chỗ |
| Service layer | Ownership, transaction, idempotency, state transition | Không thay verifier bằng câu trả lời LLM |
| M3 solver | Tìm candidate allocation trong ngân sách | Không persist hay phê duyệt thay user |
| Verifier | Kiểm tra hard constraints của allocation | Không xếp hạng bằng ngôn ngữ tự do |
| PostgreSQL | Nguồn trạng thái domain và evidence đã persist | Không thay road evidence của Mapbox |
| Mapbox | Distance/ETA lái xe | Haversine fallback không đủ cho verified workflow |

## Deployment

```mermaid
flowchart LR
    Push[Push/PR main] --> CI[GitHub Actions CI]
    CI --> BackendChecks[Migration + Ruff critical + pytest]
    CI --> FrontendChecks[Vitest + ESLint + Next build]
    CI -->|success| Mirror[Mirror deployable source]
    Mirror --> DeployRepo[P-036-deploy]
    DeployRepo --> ECR[AWS ECR image]
    ECR --> EC2[EC2 Docker Compose]
    EC2 --> Caddy[Caddy HTTPS]
    EC2 --> RDS[(External PostgreSQL/RDS)]
```

Source repository hiện tự động kiểm thử và mirror sau CI thành công. Các bước build/deploy tiếp theo thuộc deployment repository. Cấu hình runtime EC2 trong `deploy/` chạy một backend worker để tránh nhân đôi lifecycle worker.

## Source anchors

- Frontend/API proxy: `frontend/app/`, `frontend/app/api/v1/[...path]/route.js`
- API composition: `src/api/main.py`, `src/api/router.py`
- LangGraph: `src/agents/graph.py`, `src/agents/nodes.py`
- Verified integration: `src/services/verified_decision.py`, `src/integrations/verified_charging/state.py`
- M3/M4: `src/verified_charging/network_offers/`, `src/verified_charging/agents/m4/`
- Session/telemetry: `src/services/charging_session.py`, `src/services/telemetry.py`
- Persistence: `src/db/models/`, `migrations/versions/`
- CI/deploy: `.github/workflows/`, `deploy/`
