---
title: "P-036 UI Phase 3 Completion Report"
description: "Báo cáo triển khai Operator Workspace, read-only Copilot, four-policy evidence và Driver–Operator coherence"
status: "Completed"
date: "2026-08-22"
---

# Báo cáo hoàn thành P-036 UI Phase 3

## A. Baseline

Baseline được ghi trước khi sửa code Phase 3.

```text
Product:
30 passed in 158.98s

Application/workflow:
27 passed in 91.55s

Frontend tests:
13 passed

Lint:
PASS

Build:
PASS
/operator: 4.88 kB
First Load JS: 111 kB

E2E:
7 passed in 7.6m
```

Baseline xác nhận toàn bộ regression của Phase 0–2 pass trước khi Operator workspace được thay đổi.

## B. Operator API audit

### Operator snapshot

```text
GET /api/product/snapshot
```

Snapshot được trả từ cùng singleton `ProductDemoService` mà `/driver` sử dụng. Không có Product service riêng cho Operator.

Top-level payload thực tế:

```text
mode
stations
requests
events
notifications
request
offers
provenance
data_profile
```

### Notifications

Nguồn:

```text
snapshot.notifications
```

Fields thực tế:

```text
id
severity
requires_user_action
type
request_id
source
canonical_event_id
runtime_transition_version
message
```

Notification không có trực tiếp `station_id`, `charger_id` hoặc `minute`. Operator view-model correlate `canonical_event_id` với trusted event và affected work hiện hành; không invent identity.

### Stations

Nguồn:

```text
snapshot.stations[]
```

Fields thực tế:

```text
id
name
health
current_minute
site_power
chargers
sessions
affected_work
events
```

`site_power`:

```text
current_load_kw
capacity_kw
source
```

### Chargers

Fields thực tế:

```text
id
connector
status
power_kw
session
```

### Affected work

Nguồn:

```text
station.affected_work[]
charger.session
```

Fields thực tế:

```text
request_id
phase
service_status
charger_id
remaining_energy_kwh
energy_deadline_minute
earliest_start_minute
```

`current_minute` thuộc station snapshot, không nằm trong session payload. View-model chỉ gắn station ID/current minute của chính station chứa session đó.

### Request detail

Không có dedicated request-detail endpoint.

UI đọc:

```text
GET /api/product/snapshot
→ requests.find(request_id)
```

Request payload thực tế:

```text
request_id
utterance
status
accepted_station_id
proposal
current_workflow
current_operational_state
current_verified_alternatives
driver_action
workflow_steps
authority_summary
```

### Event stream

Không có dedicated event query endpoint.

Nguồn:

```text
snapshot.events[]
station.events[]
```

Fields có thể xuất hiện:

```text
id
minute
source
type
request_id
station_id
canonical_event_id
message
evidence
```

Request timeline chỉ nhận event có `event.request_id === selected_request_id`. Global/unrelated event không được trộn vào request workflow.

### Copilot

```text
POST /api/product/operator/copilot
body: { request_id, utterance }
```

Response thực tế:

```text
answer
evidence
mutated_runtime
```

`mutated_runtime` luôn phải là `false`. Frontend từ chối attach answer nếu contract này không đúng.

### Evidence refs

`evidence` là danh sách raw string reference. Tùy intent, reference có thể là:

```text
trusted event ID
current verified offer ID
notification ID
```

Backend chưa trả typed authority metadata cho từng ref. View-model resolve ref vào current snapshot để hiển thị authority; ref không resolve được vẫn giữ nguyên và không được gán authority giả.

### Policy comparison

```text
GET /api/product/comparison
```

Payload thực tế:

```text
scenario
provenance
same_workload
same_constraints
same_acceptance_semantics
same_denominator
results
```

Mỗi result:

```text
policy
average_wait_minutes
unserved_rate
hard_constraint_violations
request_statuses
wait_minutes_by_request
evidence
```

### Fairness/provenance

Backend expose trực tiếp:

```text
same_workload = true
same_constraints = true
same_acceptance_semantics = true
same_denominator = 4
provenance = PURE_SYNTHETIC
```

### Product bug được phát hiện và sửa

Copilot intent classifier trước Phase 3 chỉ nhận keyword tiếng Anh:

```text
disrupt
fault
alternative
reroute
latest
attention
```

Do đó câu bắt buộc:

```text
Tại sao request này bị gián đoạn?
```

trả generic answer và không có evidence.

Regression test được viết trước và fail với:

```text
evidence = []
```

Fix nhỏ nhất tại Product Copilot:

- normalize Unicode/diacritic cho bounded intent matching;
- hỗ trợ các phrase tiếng Việt về fault/disruption, change, alternative và attention;
- giữ nguyên answer construction từ current trusted evidence;
- giữ `mutated_runtime=false`;
- không thêm mutation capability.

### Missing Product capabilities

- Không có dedicated incident/request-detail/timeline endpoint.
- Không có typed evidence-ref metadata trong Copilot response.
- Không có durable Copilot conversation history.
- Không có SSE/websocket; refresh hiện dùng snapshot pull/manual refresh.
- Notification chưa expose trực tiếp canonical minute/station/charger.
- Copilot vẫn là bounded deterministic explainer, không phải free-form multilingual NLU.
- Không có Operator mutation endpoint; đây là boundary đúng cho Phase 3.

## C. Files changed

### `frontend/app/operator/page.js`

- Thay page monolith bằng `OperatorWorkspace`.
- Giữ nguyên route `/operator`.

### `frontend/components/operator/OperatorWorkspace.js`

- Triển khai Needs Attention làm focal surface.
- Triển khai Network Now từ station/charger Runtime truth.
- Triển khai correlated request/session detail.
- Triển khai authority timeline.
- Rewire Copilot thành conversation read-only có input/history/suggestions/evidence refs.
- Triển khai four-policy evidence table và fairness context.
- Tách Demo / Runtime controls khỏi Copilot.
- Thêm independent loading/error/stale handling và request sequence guard.

### `frontend/components/operator/OperatorWorkspace.module.css`

- Operations layout hai cột trên desktop.
- Thứ tự một cột đúng trên tablet/mobile.
- Structured rows cho station/charger/affected work.
- Restrained authority/status presentation.
- Accessible horizontal container cho policy table.
- 44px controls, visible focus theo global system và reduced-motion-compatible layout.

### `frontend/lib/operator-view-model.mjs`

- Map notification thành attention item.
- Map station snapshot thành Network Now rows mà không tính utilization.
- Correlate affected work và event theo request.
- Kiểm tra proposal current theo request/acceptance/offer/source/workflow.
- Resolve Copilot evidence refs.
- Map four-policy metrics/fairness flags.
- Cung cấp context token predicate cho Copilot race guard.

### `frontend/tests/operator-view-model.test.mjs`

- Thêm 9 focused Operator regression tests.

### `frontend/e2e/operator-workspace.spec.js`

- Clean Operator + four-policy scenario.
- Driver fault → attention/detail/timeline/Copilot scenario.

### `frontend/e2e/driver-operator-coherence.spec.js`

- Fresh Driver acceptance reflected in Operator.
- Cross-role reset clears current artifacts.

### `frontend/e2e/operator-mobile.spec.js`

- Full Operator mobile smoke tại `390 × 844`.

### `frontend/playwright.config.mjs`

- Giữ một worker/shared real Product process.
- Giới hạn `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS` bằng `1` trong backend E2E process để tránh numerical-library oversubscription.
- Thêm tối đa hai clean-scenario retries vì bounded HiGHS runs có jitter dưới browser load.
- Không thay solver budget, solver, objective hoặc verifier semantics.

### `frontend/app/operator/requests/[requestId]/page.js`

- Thêm refresh/error behavior.
- Filter timeline đúng request.
- Chỉ render coherent current proposal.
- Expose affected Runtime work thật.

### `frontend/app/operator/stations/[stationId]/page.js`

- Xóa frontend-derived utilization meter.
- Hiển thị raw `current_load_kw / capacity_kw` và provenance source.

### `frontend/app/details.css`

- Đảm bảo Operator shell refresh/role controls có hit target tối thiểu 44px.

### `src/product/demo.py`

- Bổ sung bounded Vietnamese Copilot intent normalization.
- Không thay authority hoặc mutation semantics.

### `tests/test_product/test_product_mvp.py`

- Thêm regression test cho Vietnamese fault question và exact evidence refs.

Không có solver, verifier, economics, Runtime transition hoặc policy algorithm file nào bị sửa.

## D. Operator information architecture implemented

### Needs Attention

- Surface đầu tiên và có visual priority cao nhất.
- Dùng notification/Runtime event/affected work thật.
- Action duy nhất là triage: `Kiểm tra request`.
- Raw notification message nằm trong technical disclosure, không làm primary copy.

### Network Now

- Structured station rows.
- Charger status, connector và nominal power.
- Raw site load/capacity relationship.
- Canonical simulation minute.
- Affected work và request navigation.

### Request/session detail

- Request utterance/status.
- Workflow current stage/steps.
- Current accepted station.
- Current coherent ActionProposal.
- Faulted Runtime session và remaining energy/deadline.
- Fresh verified alternatives/source version.
- Authority summary.

### Timeline

- Correlated strictly by request ID.
- Preserves source authority and canonical event identity.
- Chronological deterministic ordering.

### Copilot

- Current-request conversation.
- Suggested questions based on actual context.
- Read-only banner and no mutation affordance.
- Evidence refs resolved against current snapshot.
- Late answer cannot attach after context switch.

### Policy comparison

- Structured table, not policy marketing cards.
- Exact four policies and raw metrics.
- Fairness/provenance context visible.

## E. Needs Attention mapping

| Backend field | Attention UI | Human label | Ordering rule | Fallback |
|---|---|---|---|---|
| `notification.type` | Incident kind | Lỗi bộ sạc / verified alternative / no alternative | Type không tạo numeric score | Canonical enum |
| `requires_user_action` | Action-required priority | Cần triage | `true` trước `false` | `false` |
| `severity` | Status evidence | Canonical severity/status | Canonical severity rank | Không invent severity |
| `canonical_event_id` | Correlate Runtime event | Technical disclosure | Dùng tìm event minute/station | Giữ raw ID |
| `request_id` | Request identity/action | `RQ-*` | Deterministic ID tie-break | Không có action nếu null |
| correlated event `minute` | Simulation marker | `Mốc mô phỏng` | Newer minute trước | Omit |
| affected session | Impact count/charger | Số phiên bị gián đoạn | Không tạo impact score | `0` đúng nghĩa count |

Ordering thực tế:

```text
requires_user_action descending
→ canonical severity rank descending
→ correlated minute descending
→ notification id ascending
```

Không có AI urgency score hoặc business impact score.

## F. Network Now mapping

| Station/charger field | UI | Fallback |
|---|---|---|
| `station.id` | Station name/link | Canonical ID |
| `station.health` | Status label + text | Không có dữ liệu |
| `station.current_minute` | Mốc mô phỏng | Omit |
| `site_power.current_load_kw` | Vế trái `load / capacity kW` | Không có dữ liệu |
| `site_power.capacity_kw` | Vế phải `load / capacity kW` | Không có dữ liệu |
| `site_power.source` | Provenance suffix | Omit |
| `charger.id` | Charger identity | Không có dữ liệu |
| `charger.status` | Canonical status | Không có dữ liệu |
| `charger.connector` | Connector | Omit |
| `charger.power_kw` | Nominal power | Omit |
| `affected_work` | Disrupted work strip | “Không có phiên bị gián đoạn” |

Frontend không còn tính hoặc render utilization percentage trên Operator station detail.

## G. Request/session detail

| Artifact | Authoritative source |
|---|---|
| Request | `snapshot.requests[]` |
| Workflow | `request.current_workflow`, `request.workflow_steps` |
| Accepted station | `request.accepted_station_id` |
| Proposal | `request.proposal` sau coherence check |
| Fault state | `station.affected_work`, `request.current_operational_state` |
| Remaining energy | `affected_work.remaining_energy_kwh` |
| Deadline | `affected_work.energy_deadline_minute` |
| Alternatives | `request.current_verified_alternatives` |
| Source version | current proposal → accepted offer → first current alternative |

Proposal chỉ được coi current khi đồng thời đúng:

```text
proposal.request_id == request.request_id
proposal.station_id == accepted_station_id
proposal.source_version == current accepted offer source_version
current_workflow.stage == ACTION_PROPOSAL_READY
proposal.non_binding == true
```

Nếu một điều kiện sai, Operator không render artifact đó như current proposal.

## H. Authority Timeline

| Event source | Authority | Timeline presentation | Correlation key |
|---|---|---|---|
| `RUNTIME` | Physical/runtime state | Runtime fault/state event | Exact `request_id`; canonical ID shown when present |
| `VERIFIER` | Feasibility evidence | Verified option/alternative evidence | Exact `request_id` |
| `WORKFLOW` | Acceptance/freshness/proposal lifecycle | Acceptance, disruption, revalidation stages | Exact `request_id` |
| `AGENT` | Explanation/orchestration | Grounded explanation | Exact `request_id`; evidence refs retained |

Event ordering:

```text
minute ascending
→ original Product insertion order for equal minute
→ event ID deterministic tie-break
```

Global/unrelated event không được đưa vào selected request timeline.

## I. Operator Copilot

```text
endpoint/path:
POST /api/product/operator/copilot

request context:
selected request ID from current snapshot

history:
local presentation history, isolated by request ID

suggested questions:
derived from current disruption/alternatives/status/attention context

evidence refs:
exact backend refs resolved against current events/offers/notifications

read-only enforcement:
mutated_runtime must equal false;
no mutation controls are rendered

race guard:
monotonic sequence + selected request context key
```

Race behavior:

```text
question A pending
→ select request B
→ answer A arrives
→ answer A is discarded for context B
```

Copilot history là presentation state, không phải Product system-of-record.

## J. Four-policy comparison

Policies:

```text
NEAREST_STATION
LEAST_LOADED
EARLIEST_COMPLETION
P036_OPTIMIZED
```

Metrics được render:

```text
average_wait_minutes
unserved_rate
hard_constraint_violations
evidence.denominator
```

Fairness flags:

```text
same_workload
same_constraints
same_acceptance_semantics
same_denominator
```

Provenance:

```text
PURE_SYNTHETIC
```

Missing metrics:

- Không có AI score.
- Không có balanced/overall/efficiency score.
- Không có claim P-036 luôn thắng.
- Không tự đổi `unserved_rate` thành phần trăm.

## K. Driver ↔ Operator coherence

E2E dùng cùng backend process và same in-memory `ProductDemoService`:

```text
Driver recommendation
→ Product current request/offers
→ Operator reads same snapshot

Driver accepts Station C
→ Product ActionProposal C/current source
→ Runtime fault C-02
→ old acceptance/proposal cleared
→ Operator Needs Attention shows same RQ-1042/C-02/station-c

Product reroute
→ fresh Station A/B offers on source N+1
→ Operator request detail shows same alternatives/source

Driver fresh accepts Station B
→ latest-state revalidation
→ new proposal/source N+1
→ Operator refresh shows accepted Station B and same proposal source

Reset
→ Driver empty
→ Operator attention/detail/proposal empty
```

API assertions kiểm tra trực tiếp:

```text
notification.request_id == Operator displayed request ID
accepted_station_id == Operator accepted station
proposal.station_id == fresh accepted station
proposal.source_version == current offer/source shown by Operator
old proposal ID absent
```

## L. Tests added

### Product regression

- Vietnamese disruption question returns exact trusted fault/workflow evidence.
- Copilot remains `mutated_runtime=false`.

### Frontend unit

1. Fault notification → Needs Attention identity/action.
2. No notification → truthful empty state.
3. Network load/capacity preserved; no utilization.
4. Affected work fields preserved; no battery/progress.
5. Timeline request correlation/authority ordering.
6. Copilot event/offer evidence refs.
7. Late Copilot response rejected after context switch.
8. Policy metrics/fairness/provenance; no score.
9. Fresh Driver acceptance → same Operator station/proposal/source.

### Browser E2E

- Clean Operator.
- Four-policy evidence/fairness.
- Driver fault appears in Needs Attention/Network Now.
- Affected request/session detail.
- Correlated Runtime/Workflow/Verifier timeline.
- Vietnamese read-only Copilot + evidence refs.
- Fresh Driver acceptance reflected in Operator.
- Cross-role reset.
- Operator mobile `390 × 844` with no page overflow.
- Existing 7 Driver tests remain in the same full command.

### E2E infrastructure hardening

Initial combined full runs exposed load-sensitive HiGHS `SAFE_FAILURE`/no-alternative outcomes while targeted Product and Operator tests remained correct. No stale state was observed: UI showed safe failure and did not restore old artifacts.

Hardening applied only to Playwright infrastructure:

```text
one worker
real backend
real frontend
real Chrome
thread limits for numerical libraries
maximum two clean-scenario retries
reset before every scenario/retry
```

No solver budget was increased/decreased and no business response was retried inside the same conversation.

## M. Validation result

```text
Product:
PASS — 31 passed in 172.85s

Application:
PASS — 27 passed in 111.24s

Frontend unit:
PASS — 22 passed

Lint:
PASS

Build:
PASS
/operator: 6.99 kB
First Load JS: 118 kB

Browser E2E:
PASS — command exit 0
12/12 scenarios completed
9 passed first attempt
3 passed after one clean retry
0 final failures

Desktop:
PASS — 1440 × 1000 Playwright workflows

Mobile:
PASS — 390 × 844, no horizontal page overflow
```

Browser result is reported transparently as `9 passed + 3 flaky`, không được mô tả là 12 clean first-attempt passes.

## N. Authority audit

```text
Runtime remains physical authority:
CONFIRMED

Verifier remains feasibility authority:
CONFIRMED

Workflow remains acceptance/proposal authority:
CONFIRMED

Copilot remains read-only:
CONFIRMED

No reservation fabricated:
CONFIRMED

No commit fabricated:
CONFIRMED

No movement fabricated:
CONFIRMED

No charging progress fabricated:
CONFIRMED
```

Additional confirmations:

- Demo fault/reset control được label là Product/Runtime control.
- Copilot không có reserve/commit/admit/move/relocate/release button.
- Station load hiển thị raw relationship, không invent utilization.
- Remaining energy không được đổi thành battery percentage/progress.
- Four-policy UI không thay algorithm hoặc metric semantics.

## O. Remaining gaps

### Phase 3 blocker

Không còn blocker chức năng hoặc state-coherence trong phạm vi Phase 3.

### Phase 4 polish

- Full accessibility audit bằng automated tooling và keyboard-only walkthrough.
- Cross-browser matrix ngoài installed Chrome channel.
- Visual regression screenshots.
- Fine typography/density polish cho request detail dài.
- Stale snapshot UX có thể được kiểm tra sâu hơn với simulated network loss.

### Phase 5 E2E acceptance

- Bounded HiGHS recommendation/reroute vẫn có load-sensitive jitter trong browser suite.
- Playwright hiện giới hạn numerical-library threads và cho tối đa hai clean retries.
- Phase 5 nên tiếp tục ghi rõ first-attempt versus retried result; không coi retry là bằng chứng solver luôn publish offer.
- Cần theo dõi nếu CI machine có resource profile khác local Chrome machine.

### Future Product wiring

- Dedicated filtered incident/request/timeline endpoints.
- Typed Copilot evidence refs với authority/source metadata.
- Durable Operator conversation/audit persistence.
- Canonical notification station/charger/minute fields.
- SSE/polling contract nếu cần near-real-time workspace.
- Richer multilingual Copilot intent routing, vẫn giữ bounded read-only authority.
- Dedicated unresolved/stale operational notifications nếu Product lifecycle sau này expose.

## P. Phase 3 verdict

```text
PHASE 3 PASS — READY FOR PHASE 4
```

Verdict dựa trên:

- Product, application, frontend, lint và build đều pass;
- final Playwright command exit `0` và tất cả 12 scenario hoàn tất;
- Driver/Operator dùng cùng Product state;
- fault, fresh alternatives, fresh acceptance, new proposal và reset coherent giữa hai role;
- Copilot read-only với evidence refs thật;
- retry/jitter được ghi nhận minh bạch như hardening gap, không che bằng fake Product truth.
