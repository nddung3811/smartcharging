# M2 API Contract — Stateless HTTP Surface for M1

Trạng thái: `APPROVED`

Ngày phê duyệt: 2026-08-13

Approver: Product Owner / user

M2 implementation status: `IN_PROGRESS`. M2.1 và M2.2 Scenario API đã `COMPLETED` sau implementation và independent review với verdict `SAFE TO COMMIT M2.1` và `SAFE TO COMMIT M2.2`; M2.3 D01–D10 đã `APPROVED`, contract `READY`, implementation `NOT STARTED`; M2.4 vẫn `NOT STARTED`.

## Mục đích và dependency direction

M2 public API wrap M1 đã hoàn thành. Hướng dependency bắt buộc là:

```text
HTTP / Pydantic
        ↓
application
        ↓
M1 public APIs
        ↓
domain / recommendation / simulation / evaluation
```

`src/application` không import FastAPI. M1 không import Pydantic/API code. HTTP route không gọi trực tiếp validator, transition, mutable `NetworkState`, `commit_candidate`, `prepare_replan` hoặc internal scheduler helper.

## Public endpoint surface

| Method | Path | Semantic |
|---|---|---|
| `GET` | `/health` | Liveness/status đơn giản của application. |
| `POST` | `/api/v1/recommendations` | Read-only Top-K recommendation cho supplied snapshot/request/travel data. |
| `POST` | `/api/v1/scenarios/run` | Chạy một inline `ScenarioConfig` với một policy. |
| `POST` | `/api/v1/scenarios/compare` | Chạy cùng inline `ScenarioConfig` qua ba policy canonical. |

Không có public validator, commit, charger-failure, transition hoặc mutable-state endpoint.

`/api/v1/chat` và `/api/v1/status` hiện là starter/template Agent endpoints, không phải M2 product surface. M2 **phải** unmount cả hai endpoint khỏi application/product router. M2 không được xóa hoặc redesign `src/agents` hay LLM implementation; M3 sở hữu real Agent trên application layer M2.

## D01–D18 — approved decisions

Metadata chung: mọi decision dưới đây được Product Owner / user phê duyệt ngày 2026-08-13; affected milestone là M2. Bảng metadata này bổ sung problem, alternative bị loại, rationale và impact/risk theo lifecycle repository; nội dung normative của từng decision nằm ở section tương ứng.

| Decision | Problem / rationale | Alternative rejected | Impact / risk |
|---|---|---|---|
| D01 | Giữ HTTP tách khỏi M1 để không đảo dependency. | Route gọi internals/M1 import API. | Cần application boundary rõ. |
| D02 | Chốt product surface nhỏ nhất. | Public transition/validator endpoints. | Router/API tests chỉ cover bốn route. |
| D03 | Tách starter Agent khỏi product API. | Coi chat/status là P-036 surface hoặc redesign Agent. | Router M2 phải unmount cả hai endpoint; Agent code giữ nguyên. |
| D04 | Request scenario phải self-contained/reproducible. | Fixture/server scenario IDs canonical. | DTO phải map inline topology/workload/travel/event. |
| D05 | Recommendation phải read-only snapshot. | Expose mutable state/transition operation. | DTO tách NetworkSnapshot khỏi NetworkState. |
| D06 | JSON travel route phải portable. | Python tuple-key mapping. | Application map nested mapping sang M1. |
| D07 | Enum public phải stable. | Incidental Enum serialization. | Explicit DTO mapping/test required. |
| D08 | Operator cần audit exact allocation. | Raw plan/domain object hoặc public commit. | Immutable allocation DTO only. |
| D09 | Không leak internal/mutable representation. | Return dataclass/domain/internal containers. | Explicit response DTO and mapper required. |
| D10 | Phát hiện client typo/schema drift sớm. | Ignore unknown input. | All request DTO strict. |
| D11 | Phân biệt client, business empty và internal failure an toàn. | Leak exception details hoặc HTTPException trong M1/application. | Error normalization and safe adapter required. |
| D12 | Không tạo stateful/async infrastructure ngoài scope. | Worker, polling, shared runtime state. | Sync request-scoped handler only. |
| D13 | Reuse immutable M1 result mà không expose workflow internals. | HTTP adapter/domain coupling. | Application DTO mapping boundary required. |
| D14 | API phải parity/deterministic và isolate runs. | Shared state/RNG. | Repeat/parity/isolation tests required. |
| D15 | Giữ compatible public evolution. | Unversioned/breaking silent changes. | `/api/v1` and approved change control. |
| D16 | M2 là local demo API. | Add auth/DB/security platform. | No persistence/auth/deployment hardening. |
| D17 | Chỉ xử lý template debt trên API path. | Opportunistic Agent/LLM cleanup. | Touched API typing errors become M2 responsibility. |
| D18 | Closeout cần measurable API evidence. | Mark complete on implementation alone. | Full quality/parity/OpenAPI/3×3 evidence required. |

### M2-D01 — Dependency direction (`APPROVED`)

HTTP/Pydantic → application → M1 public APIs → domain/recommendation/simulation/evaluation. Application không import FastAPI; M1 không import Pydantic/API. Route không được trực tiếp invoke validator, transitions, mutable state, commit/replan hoặc scheduler internal.

### M2-D02 — Public endpoints (`APPROVED`)

Product surface chỉ gồm bốn endpoint trong bảng trên.

### M2-D03 — Starter Agent endpoints (`APPROVED`)

Chat/status là template, không là P-036 M2 surface; M2 **phải** unmount cả hai endpoint khỏi application/product router. Agent/LLM code không thuộc scope redesign/delete M2. M3 sẽ xây Agent thực trên M2 application layer.

### M2-D04 — Scenario input (`APPROVED`)

`/scenarios/run` và `/scenarios/compare` nhận full inline `ScenarioConfig` representation. Fixture ID hoặc server-owned scenario ID không phải canonical contract; fixture chỉ dùng test/demo.

### M2-D05 — Recommendation input (`APPROVED`)

`/recommendations` nhận `NetworkSnapshot` DTO, `EVRequest` DTO, `TravelTimeMatrix` DTO, `policy` và `k`. Không expose mutable `NetworkState` hoặc transition operation.

### M2-D06 — Travel-time JSON (`APPROVED`)

Canonical JSON là nested mapping:

```json
{
  "travel_times": {
    "origin-a": {
      "station-1": 5,
      "station-2": 8
    }
  }
}
```

Application map representation này sang M1 `TravelTimeMatrix`. Không expose Python tuple-key structure qua HTTP.

### M2-D07 — Enum serialization (`APPROVED`)

Public enum là uppercase symbolic stable value với explicit mapping, gồm `NEAREST_STATION`, `LEAST_LOADED`, `EARLIEST_COMPLETION`, `NORMAL_DEMAND`, `UNEVEN_DEMAND`, `CHARGER_FAILURE`. Không dựa vào incidental Python Enum serialization.

### M2-D08 — Exact plan visibility (`APPROVED`)

Response recommendation/scenario **phải** expose exact candidate/accepted allocation khi allocation đó relevant cho auditability, và chỉ qua immutable operator-facing API DTO. Không được serialize raw `CandidatePlan` hoặc `AcceptedPlan`; không có public commit endpoint.

### M2-D09 — Response DTO boundary (`APPROVED`)

Dùng explicit Pydantic response DTO. Không return mutable domain object, `NetworkState`, `dataclasses.asdict` public contract, `MappingProxyType`/internal container hoặc transition-result internal. Recommendation DTO **phải** chứa exact candidate allocation; scenario DTO **phải** chứa accepted allocation trong plan history khi relevant. Cả hai chỉ dùng API DTO, không dùng raw M1 plan object.

### M2-D10 — Unknown fields (`APPROVED`)

Public request DTO dùng `extra = "forbid"`; unknown field là invalid input.

### M2-D11 — Error contract (`APPROVED`)

| Condition | HTTP result |
|---|---|
| Malformed/type/enum input | `422` |
| Invalid cross-field/domain input | `422` |
| Empty recommendation | `200` với `options=[]` |
| Unknown route/resource | `404` |
| Internal invariant/orchestration failure | safe `500` |
| Unexpected internal failure | safe `500` |

Public `500` không được expose `str(exception)`, traceback, implementation path hoặc internal object detail. Response dùng stable error code và generic public message. Application layer **phải** normalize invalid application/product input và internal invariant/orchestration failure thành stable application-level error categories trước khi HTTP adapter map chúng sang HTTP response. M2.1-D03/D04 đã resolve foundation error envelope, approved error codes và normalized `422` mapping. Exact generic public message strings cho `INTERNAL_INVARIANT_ERROR` và `INTERNAL_ERROR` vẫn `OPEN/TODO`. Application/M1 không dùng `HTTPException`.

### M2-D12 — Execution model (`APPROVED`)

M2 synchronous, request-scoped, stateless, in-memory. Không background job, polling, Celery, WebSocket, shared `NetworkState`, shared RNG/runtime state. Handler CPU-bound không được giả vờ là async I/O.

### M2-D13 — Application service boundary (`APPROVED`)

Application có thể consume immutable M1 public result như `ScenarioResult` và `RecommendationOption`, sau đó HTTP adapter map sang DTO. Application không expose mutable `NetworkState` hoặc transition workflow object.

### M2-D14 — Isolation and parity (`APPROVED`)

Cùng payload/cùng seed phải tạo cùng JSON. API behaviorally equivalent với M1 direct engine. Separate request/run không leak charger status, plans, queue, active requests, RNG position hoặc runtime state.

### M2-D15 — Versioning (`APPROVED`)

Public product API bắt đầu tại `/api/v1`. Trong M2 development contract change đã duyệt là có thể. Sau closeout, breaking public change cần approved contract change và khi thích hợp API version mới.

### M2-D16 — Auth/persistence/security scope (`APPROVED`)

M2 local/demo API không auth, database hoặc session persistence. CORS/deployment production hardening thuộc milestone sau.

### M2-D17 — Template debt policy (`APPROVED`)

Chỉ sửa template debt trên M2 API path: app metadata, mounted routes, API schemas hoặc typing errors trong touched API files. Không opportunistically sửa `src/agents/tools/example_tool.py`, `src/services/llm.py` hay Agent/LLM template file khác. Nếu M2 refactor `src/api/routes.py`, typing error của file đó không còn được coi là unrelated baseline exception.

### M2-D18 — Acceptance and quality (`APPROVED`)

M2 chỉ `COMPLETED` khi evidence chứng minh: 3 scenario × 3 policy qua API; recommendation cả 3 policy; direct-M1 parity; structured `422`; safe `500` không partial; request isolation; tested OpenAPI/request/response schemas; scoped Ruff/format/mypy/pytest, full pytest; full mypy không M2 errors mới; touched API files không dựa previous unrelated-error exception.

## Request contract

Mọi public request DTO reject unknown fields. Public JSON dùng scalar, object, array và nested mapping; HTTP không nhận/lộ Python dataclass, enum object, tuple-key mapping hoặc mutable collection.

Ngoại trừ API paths và `/api/v1` đã được phê duyệt, các label code chỉ là **NON-NORMATIVE semantic component labels** nếu chưa được decision tương ứng chốt thành public key. M2.2-D01/D02 đã chốt exact public scenario JSON envelopes và key names cho `/api/v1/scenarios/run` và `/api/v1/scenarios/compare`; M2.3-D01/D06 đã chốt exact recommendation request keys `network_snapshot`, `request`, `travel_times`, `policy`, `k`, snapshot keys `current_minute`, `stations`, `committed_plans`, response key `options` và nested keys `recommendation`, `candidate_allocation`. Các key đã nêu là normative. `travel_times` vẫn là dynamic mapping với key động; các label chưa được chốt khác không phải frozen public JSON key.

### Shared field/enum/unit semantics

- Minute fields (`current_minute`, `arrival_minute`, `deadline_minute`, `max_wait_minutes`, plan start/end và failure time) là integer simulation minutes theo M1.
- Power là kW; energy là kWh.
- Interval plan là half-open `[start_minute, end_minute)` theo M1.
- Connector/status/reason/violation/final-status vocabulary map explicit sang approved uppercase symbolic values.

### `POST /api/v1/recommendations`

Input semantic fields:

- `network_snapshot`: station list (station id, site cap, charger id/connector/max power/status), current minute, committed plan list; không chứa transition methods hoặc mutable M1 state object.
- `request`: id, origin id, required connector, required energy, max charge power, arrival, deadline, max wait.
- `travel_times`: nested mapping D06.
- `policy`: approved policy symbolic value.
- `k`: mandatory positive integer.

Success response semantic components:

- `options`: immutable-semantics JSON array, possibly empty; đây là key normative cho empty-recommendation semantics (`options=[]`).
- Mỗi option phải có ranked recommendation (request/station id, rank, travel/wait/charge/finish estimates, feasibility, reason codes) và exact candidate allocation (request/station/charger id, start/end minute, allocated kW) qua API DTO.

### `POST /api/v1/scenarios/run`

Input semantic fields:

- Inline `scenario`: kind, seed, stations/nested chargers, travel-times nested mapping, workload request list và failure event list nếu applicable.
- `policy`, mandatory positive `k`, mandatory `acceptance_probability` trong `[0.0, 1.0]`.

Success response semantic components:

- scenario kind, policy, seed, k, acceptance probability;
- ordered request outcomes: id, final status, total wait, replan count, immutable-semantics plan history with accepted allocation fields;
- metrics: average wait, unserved/rejected rate, hard-constraint violations.

### `POST /api/v1/scenarios/compare`

Input giống scenario run nhưng không nhận policy. Response là ordered result sequence theo canonical order `NEAREST_STATION`, `LEAST_LOADED`, `EARLIEST_COMPLETION`, với mỗi result theo scenario-run response semantics.

### `GET /health`

Liveness/status đơn giản; M2.1-D05 đã resolve foundation health response là explicit `HealthResponse` với JSON `{"status":"ok"}`. Các health fields bổ sung ngoài foundation này vẫn là implementation detail OPEN nếu API về sau cần chúng.

## Response DTO and non-leak policy

HTTP adapter map M1 object sang explicit immutable operator-facing Pydantic DTO. Không return raw `CandidatePlan`, `AcceptedPlan`, `ScenarioResult`, `RecommendationOption`, `NetworkState`, transition result, mapping proxy hoặc raw dataclass serialization. Exact candidate/accepted allocation phải được map field-for-field sang DTO audit representation khi relevant.

## Statelessness, parity và execution

Mỗi request tạo input/run state riêng. Cùng payload/seed tạo cùng JSON semantics; request khác không share mutable charger, plan, queue, active request, RNG position hoặc runtime state. API chỉ wrap M1 public behavior, không modify scheduling/validation/recovery semantics. Execution synchronous/request-scoped/in-memory; không background/distributed/streaming model.

## Compatibility and change control

`/api/v1` là version public đầu. Trong M2, implementation detail chưa chốt phải giữ ở `OPEN/TODO`; không tự tạo product decision. Sau closeout, breaking change cần approved contract update và API version mới khi phù hợp.

## Explicit non-goals

Không Agent/LLM/LangGraph product flow/chat, UI, database/persistence/migration, auth/tenant, background/worker/WebSocket, optimizer/LP/MILP, forecasting, pricing/tariff, real routing, telemetry/OCPP/hardware, public stateful commit endpoint, M1 semantics change hoặc production deployment/observability platform.

## OPEN/TODO — implementation details not decided by D01–D18

- M2.1 đã resolve foundation module layout, application error categories, foundation error envelope/codes, normalized `422`, health response và starter-router retirement tại [M2.1 contract](../plans/M2.1.md).
- M2.2-D01/D02 đã resolve exact public scenario JSON envelopes và key names; các concrete Pydantic class names và OpenAPI component names vẫn là implementation details, không phải frozen public contract.
- Concrete Python/Pydantic class names và concrete internal function/service names ngoài phần đã được phê duyệt vẫn là implementation detail `OPEN/TODO`, không phải public contract.
- Exact generic public message cho `INTERNAL_INVARIANT_ERROR` và `INTERNAL_ERROR`, miễn không leak internal detail, vẫn `OPEN/TODO`.

Các mục còn lại không phải approved product decision; implementation phải resolve qua task contract hoặc approval phù hợp trước khi tạo public behavior.
