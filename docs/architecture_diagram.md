# SmartCharging Architecture

Tài liệu này mô tả kiến trúc đang được triển khai trong source hiện tại. Mọi lịch sạc mới đều đi qua `VerifiedDecisionService`: M4 ground intent và kiểm soát policy, còn M3 solver/verifier quyết định tính khả thi trước khi commit.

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
    LLM[DeepSeek/OpenAI-compatible chat model]
    Realtime[OpenAI Realtime transcription]
    Mapbox[Mapbox GL + Matrix API]

    Resident --> Web
    Operator --> Web
    Admin --> Web
    Browser --> Web
    Web -->|JWT, REST, SSE| API
    Web -->|tiles and styles| Mapbox
    API --> DB
    API --> LLM
    API -->|ephemeral transcription token| Realtime
    Web -->|WebRTC audio/transcript| Realtime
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
        Sessions[Session, billing and telemetry]
        HITL[Approval and overload services]
    end

    subgraph Data[Persistence]
        DomainDB[(Domain tables)]
        EvidenceDB[(Verified offers and proposals)]
        Checkpoint[(LangGraph checkpoints)]
    end

    subgraph External[External services]
        LLM[Configured OpenAI-compatible LLM]
        Realtime[OpenAI Realtime transcription]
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
    Services --> Sessions
    Services --> HITL
    Worker --> Sessions
    Worker --> HITL
    Services --> DomainDB
    MapUI --> MB
    ChatUI -->|WebRTC audio| Realtime
    Routes -->|ephemeral client secret| Realtime
```

Provider hội thoại mặc định là DeepSeek qua giao diện OpenAI-compatible; có thể
chọn OpenAI bằng `LLM_PROVIDER`. Voice transcription là integration độc lập:
backend chỉ cấp ephemeral token đã bind cấu hình, còn browser gửi audio trực tiếp
tới OpenAI Realtime API và tự commit audio turn sau khoảng im lặng.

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
    API->>DB: Kiểm tra ownership, lưu user message
    API->>AG: Invoke theo conversation_id
    AG->>AG: Typed planner → policy → fixed extract/resolve/validate flow
    AG->>DB: Service tạo charging request sau validation
    AG->>VS: recommend_verified_charging_request
    VS->>DB: Mở durable optimization audit run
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
    VS->>DB: Lưu run result, source version, solver payload, evidence, expiry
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
    Starting --> Released: quá hạn hold/chưa check-in
    ChargeFinished --> Unplugged: unplug
    Stopped --> Unplugged: unplug
    Failed --> Unplugged: cleanup/unplug
    Released --> [*]
    Unplugged --> [*]
```

- Worker trong lifespan chạy mỗi 5 giây để expire proposal/request, kích hoạt session tới giờ, tick phiên, mô phỏng tải, xử lý overload và notification.
- Đạt target SoC tạo notification; phiên chỉ chuyển `charge_finished` khi đạt 100%.
- Telemetry charger fault đánh dấu session `failed`, giải phóng trạng thái vật lý phù hợp và cố tạo verified reroute offer mới.
- Nếu reroute không thể được chứng minh tại thời điểm lỗi, fault vẫn được commit; hệ thống không công bố offer chưa verified.
- `completed` chỉ còn để đọc legacy row; flow mới kết thúc theo `charge_finished → unplugged`.

## Discovery, provenance và optimization audit

```mermaid
flowchart LR
    Dataset[Versioned station dataset] --> Import[Intentional import command]
    Import --> Snapshot[(data_import_snapshots)]
    Snapshot --> Discovery[(station_discovery_records)]
    Discovery -->|optional promotion| Station[(charging_stations)]
    Request[charging_request] --> Run[(optimization_runs)]
    Run --> Offer[(verified_offers)]
```

Discovery record là projection có provenance để tìm kiếm/hiển thị, không phải
operational truth cho verified solve. Mỗi lần recommendation tạo một durable
`optimization_runs` audit record; offer giữ nullable FK tới run đã sinh ra nó.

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

CI đầy đủ của repo portfolio được kích hoạt thủ công. Workflow mirror của dự án nguồn được giữ trong `docs/upstream-workflows/` để tham chiếu. Cấu hình EC2 trong `deploy/` vẫn dùng một backend worker. Khi có nhiều process hoặc replica dùng chung PostgreSQL, mỗi chu kỳ lifecycle lấy `pg_try_advisory_xact_lock` trong transaction chứa toàn bộ cập nhật của chu kỳ. Process không lấy được khóa chờ lượt polling tiếp theo. Commit, rollback hoặc hủy task giải phóng khóa để replica khác tiếp tục xử lý.

## Source anchors

- Frontend/API proxy: `frontend/app/`, `frontend/app/api/v1/[...path]/route.js`
- API composition: `src/api/main.py`, `src/api/router.py`
- LangGraph: `src/agents/graph.py`, `src/agents/nodes/`, `src/agents/flows/`
- Verified integration: `src/services/verified_decision.py`, `src/integrations/state.py`
- M3 network engine: `src/verified_charging/network_offers/`
- M4 verified decision agent: `src/verified_decision_agent/`
- Session/telemetry: `src/services/charging_session.py`, `src/services/telemetry.py`
- Persistence: `src/db/models/`, `migrations/versions/`
- CI/deploy: `.github/workflows/`, `deploy/`
