---
title: "P-036 UI Phase 2 Completion Report"
description: "Báo cáo Acceptance, Revalidation, ActionProposal, Fault Recovery và browser E2E của UI Phase 2"
status: "Completed"
date: "2026-08-22"
---

# Báo cáo hoàn thành P-036 UI Phase 2

## A. Baseline

Baseline được chạy trước khi thêm Playwright hoặc sửa Phase 2 frontend:

```text
Product tests:
PASS — 30 passed in 158.71s

Workflow/fault targeted tests:
PASS — tests/test_application: 27 passed in 89.23s

Frontend tests:
PASS — 8 passed, 0 failed

Frontend lint:
PASS

Frontend build:
PASS — /driver 10.5 kB, First Load JS 117 kB

Browser E2E before Phase 2:
NOT AVAILABLE — chưa có browser runner/dependency/config
```

Phase 0 và Phase 1 đều ở trạng thái PASS. Baseline không phát hiện Product/workflow regression và không có lý do thay solver, verifier, Runtime hoặc economics semantics.

## B. Product/API audit

### Acceptance endpoint

```text
POST /api/product/driver/requests/{request_id}/accept
body: { utterance: string }
```

Station được truyền trong utterance, ví dụ `Accept station-c`. Schema `AcceptRequest` chỉ có field `utterance`; extra field bị cấm.

Normal acceptance response:

```text
request
outcome.kind
outcome.reply
outcome.verdict
outcome.recovery_offers
outcome.proposal
```

Fresh reroute acceptance sử dụng chính endpoint này, không có second acceptance API.

### Latest-state revalidation

- normal path chạy qua `NormalE2EFlow.respond()`;
- reroute path chạy qua `RerouteE2EFlow.accept()`;
- Workflow-owned `AgentWorkingState.latest_action_proposal` được mirror vào Product bằng `_sync_workflow_artifacts()`;
- Verifier/Workflow events chỉ được ghi khi `action_proposal` thực sự được tạo.

Frontend không tạo proposal hoặc revalidation result.

### Fault trigger endpoint

```text
POST /api/product/demo/control
body: { action: "fault" }
```

Fault mutation đi qua runtime authority: `ChargerFaulted` → `process_fault_and_notify()` → `RuntimeDisruptionBridge.handle_committed()` → Product read model.

### Reset endpoint

```text
POST /api/product/demo/control
body: { action: "reset" }
```

Reset dựng lại Runtime owner và xóa requests, notifications, fault/reroute artifacts. Response trả full snapshot sạch.

### Reroute path

```text
Runtime committed fault
→ RuntimeDisruptionBridge
→ recommend_disrupted_session_reroute
→ ProductRequest.reroute_offers
→ request.current_verified_alternatives
→ snapshot.offers
```

Reroute là fresh verified alternative recommendation, không phải physical relocation.

### Current workflow payload

```text
current_workflow: {
  stage,
  label
}

workflow_steps: [
  { stage, status }
]

authority_summary: {
  RUNTIME,
  VERIFIER,
  WORKFLOW,
  AGENT
}
```

Normal proposal-ready steps thực tế:

```text
REVIEW_OPTIONS              completed
EXPLICIT_ACCEPTANCE         completed
CHECKING_LATEST_STATE       completed
VERIFIED_AFTER_REVALIDATION completed
ACTION_PROPOSAL_READY       current
```

Recovery-required steps thực tế:

```text
DISRUPTED                    completed
NEW_VERIFIED_ALTERNATIVE     current
FRESH_ACCEPTANCE_REQUIRED    next
REVALIDATING                 upcoming
ACTION_PROPOSAL_READY        upcoming
```

### ActionProposal fields

```text
proposal_id
request_id
station_id
offer_id
snapshot_minute
validated_at_minute
expires_at_minute
source_version
non_binding
```

`proposal.offer_id` là Workflow offer identity (`RQ-1042:station-b`), không cùng serialization với Product display offer ID (`station-b:{source_version}`). Current coherence vì vậy được kiểm tra bằng request, station và exact source version, không ép hai ID format khác nhau phải bằng nhau.

### Fault notification fields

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

### Fault-session fields

`stations[].affected_work[]` và `chargers[].session` expose:

```text
request_id
phase
service_status
charger_id
remaining_energy_kwh
energy_deadline_minute
earliest_start_minute
```

Station cung cấp thêm `station.id` và `current_minute`. Actual fault snapshot trả:

```text
station-c · C-02
phase=BLOCKED_BY_FAULT
service_status=DISRUPTED
remaining_energy_kwh=18.0
energy_deadline_minute=1110
earliest_start_minute=614
current_minute=615
```

### Reroute offer fields

Reroute dùng cùng full offer schema Phase 1. Actual fault flow trả station B/A, đều `VERIFIED_FEASIBLE`, với fresh source:

```text
minute-615|station-a:1,station-b:1,station-c:2
```

Source cũ trước fault là:

```text
minute-614|station-a:1,station-b:1,station-c:1
```

### Repeated fault behavior

Fault C-02 lần hai là idempotent. Product trả cùng snapshot, không tạo duplicate `evt-fault`, notification hoặc proposal. Backend hiện không expose distinct second-fault target.

### Stale/invalidated semantics

Product không expose một `proposal.stale=true` flag. Product authority clear `proposal` và `accepted_station_id` khi fault/source invalidation xảy ra. Frontend không giữ proposal history; ngoài ra có safety mapping để proposal chỉ được render current khi:

```text
proposal.request_id == current request
proposal.station_id == accepted_station_id
proposal.source_version == current station offer source_version
current_workflow.stage == ACTION_PROPOSAL_READY
proposal.non_binding == true
```

### Missing Product capabilities

- không có intermediate progress events trong synchronous accept/fault HTTP calls;
- không có frontend-exposed normal session admission/time advance/completion/departure controls;
- không có battery SoC hoặc charging progress;
- không có second distinct supported fault target;
- no-alternative diagnostics không được expose dưới full option schema;
- backend Agent/workflow reply vẫn có thể là technical English; UI dùng grounded human summary khi proposal được tạo.

Không capability nào ở trên được giả lập trong frontend.

## C. Files changed

### `frontend/app/driver/page.js`

- thêm pending Driver choice presentation trong lúc acceptance request chạy;
- thêm Demo fault/reset API handlers dùng chung request sequence guard;
- disable conflicting controls trong mọi mutation;
- clear local conversation khi Product reset xác nhận clean state;
- render recovery layout, Decision Rail, fault notice, affected session và proposal artifact;
- giữ nguyên Phase 1 conversation, structured form, Top-K, Why, retry và error behavior.

### `frontend/components/driver/DriverCore.js`

- mở rộng loading copy cho acceptance, fault và reset;
- thêm selected option semantics;
- reuse cùng option component cho fresh alternatives;
- đổi Top-K heading sang recovery variant khi fault;
- giữ chỉ `VERIFIED_FEASIBLE` selectable.

### `frontend/components/driver/DriverWorkflow.js`

- thêm reusable `VerifiedDecisionRail` và recovery variant;
- thêm authority chips và textual rail statuses;
- thêm `ActionProposalArtifact` với technical disclosure;
- thêm `FaultNotice`, `AffectedSession` và `DemoControls`;
- không tạo business truth riêng.

### `frontend/components/driver/DriverCore.module.css`

- style vertical evidence/recovery rail cho narrow Current Decision column;
- thêm proposal, fault, affected-session và demo-control surfaces;
- mobile recovery order: conversation → fault/current decision → fresh options → economics;
- giữ semantic color restrained và 44px controls.

### `frontend/lib/driver-view-model.mjs`

- thêm exact current proposal/source mapping;
- map Verified Decision Rail và Recovery Rail từ authoritative payload;
- map affected runtime session mà không suy ra charging progress;
- thêm no-alternative human label;
- suppress raw acceptance diagnostics bằng grounded workflow copy.

### `frontend/tests/driver-view-model.test.mjs`

- mở rộng từ 8 lên 13 tests;
- thêm workflow-stage, proposal coherence, recovery gating, affected-session và acceptance-copy tests.

### `frontend/playwright.config.mjs`

- cấu hình Playwright backend thật, frontend thật, Chrome channel, one worker và retained failure trace.

### `frontend/e2e/driver-helpers.js`

- reset/snapshot helpers và UI/API coherence assertions dùng chung.

### `frontend/e2e/driver-happy-path.spec.js`

- Scenario A happy acceptance;
- Scenario B Why + acceptance.

### `frontend/e2e/driver-fault-recovery.spec.js`

- Scenario C fault invalidation;
- Scenario D reroute/fresh acceptance/repeated fault;
- Scenario E reset after fault;
- Scenario F repeatability.

### `frontend/e2e/driver-mobile.spec.js`

- full acceptance → fault → fresh acceptance flow ở viewport 390px;
- horizontal overflow assertion.

### `frontend/package.json` và `frontend/package-lock.json`

- thêm `@playwright/test@1.62.1`;
- thêm `npm run test:e2e`;
- lint cả E2E/config.

### `.gitignore`

- ignore `playwright-report/` và `test-results/`.

Không có file Product/backend, solver, verifier, Runtime hoặc economics nào được sửa trong Phase 2.

## D. Acceptance/revalidation implementation

Implementation thực tế:

```text
Driver click VERIFIED_FEASIBLE option
↓
UI ghi nhận pending choice cho presentation và disable conflicts
↓
POST /driver/requests/{id}/accept
↓
Workflow chạy latest-state flow synchronously
↓
Verifier revalidate exact selected offer trên latest authoritative state
↓
Product trả final request/workflow/proposal payload
↓
UI thay toàn bộ current state bằng response hiện hành
```

Trong lúc chờ, UI nói `Đang kiểm tra lại trạng thái mới nhất…`; đây là truthful request state, không phải fake intermediate backend event.

Sau response, Driver choice và revalidation là hai rail stages riêng:

```text
Bạn đã chọn Trạm X             DRIVER
Đã kiểm tra trạng thái mới nhất RUNTIME + WORKFLOW
ActionProposal sẵn sàng         WORKFLOW
```

Nếu response không tạo proposal, UI không giữ proposal trước làm fallback.

## E. Verified Decision Rail

| Rail stage | Backend source | UI state | Authority | Fallback |
|---|---|---|---|---|
| `REQUEST` | `request` | passed/running/pending | DRIVER / AGENT interaction | pending nếu chưa có request |
| `OPTIMIZER` | current offers | passed/running/blocked | OPTIMIZER | blocked nếu request kết thúc không có offer |
| `VERIFIER` | `offer.status`, verification evidence | passed/running/blocked | VERIFIER | không gọi unresolved là infeasible |
| `DRIVER CHOICE` | `accepted_station_id`, `EXPLICIT_ACCEPTANCE`; local pending click khi HTTP đang chạy | pending/running/passed | DRIVER | không auto-select |
| `LATEST STATE` | `CHECKING_LATEST_STATE`, `VERIFIED_AFTER_REVALIDATION` | pending/running/passed | RUNTIME + WORKFLOW | running chỉ trong accept request |
| `ACTION PROPOSAL` | coherent current `proposal` | pending/passed/stale | WORKFLOW | invalidated artifact không render ready |

Rail không sử dụng timer hoặc tự advance. Final passed state chỉ đến từ Product response.

## F. ActionProposal semantics

### Current detection

Proposal chỉ current khi request, accepted station, workflow stage và exact source version đồng nhất như audit mục B.

### Stale/invalidated handling

- Product fault/new-state response trả `proposal=null` và `accepted_station_id=null`;
- frontend không cache old proposal;
- trong lúc fault/reset mutation đang chờ, proposal trước tạm ẩn thay vì tiếp tục trông current;
- mismatch defensive case hiển thị `ActionProposal không còn hiện hành`, không hiển thị ready artifact.

### Source version

Proposal source được so với current offer cùng station. Fresh proposal sau reroute dùng source 615, không source 614.

### Presentation

Primary content là station + charger và verified-latest-state message. Raw proposal ID, offer identity, request ID, validated/expiry minute và source version nằm trong collapsed technical disclosure.

### Non-binding

Copy hiển thị rõ:

```text
Đây là đề xuất không ràng buộc.
Việc chấp nhận không tạo đặt chỗ,
không commit phiên sạc và không di chuyển phương tiện.
```

## G. Fault/recovery implementation

Actual sequence:

```text
Demo / Runtime control gọi action=fault
↓
Runtime commit ChargerFaulted cho station-c/C-02
↓
Product snapshot mode=fault
↓
request proposal/accepted station cũ bị clear
↓
current_operational_state = BLOCKED_BY_FAULT / DISRUPTED
↓
affected_work expose remaining energy/deadline
↓
fresh station-b/station-a offers trên source 615
↓
current_workflow = FRESH_ACCEPTANCE_REQUIRED
↓
Driver chọn lại
↓
cùng acceptance endpoint chạy RerouteE2EFlow revalidation
↓
new ActionProposal trên fresh source
```

Recovery Rail:

```text
FAULT
→ DISRUPTED
→ ALTERNATIVES
→ VERIFIED
→ FRESH ACCEPTANCE
→ REVALIDATION
→ NEW ACTION PROPOSAL
```

Fault notice dùng station/charger/session fields từ snapshot. Copy nói fresh recommendation và explicitly không nói phương tiện đã di chuyển.

Nếu offers rỗng, notice nói chưa có phương án thay thế đủ bằng chứng; không restore proposal cũ, tự chọn station hoặc claim tất cả station proven infeasible.

## H. State coherence

Browser và API assertions xác nhận:

```text
old offer IDs
old accepted station
old source version
old proposal
```

đều không còn current sau fault.

Sau fresh acceptance:

```text
new accepted station == proposal station
proposal request == current request
proposal source == fresh current offer source
proposal ID != old proposal ID
proposal source != old source
```

Reset trả:

```text
request=null
offers=[]
notifications=[]
mode=normal
```

và UI xóa conversation, fault notice, options và proposal. Request sequence guard tiếp tục ngăn late response overwrite newer state; busy/initializing disable double acceptance, concurrent refresh và Demo conflicts.

## I. Browser E2E infrastructure

```text
runner: Playwright Test
version: 1.62.1
browser: installed Google Chrome through Playwright channel=chrome
config: frontend/playwright.config.mjs
workers: 1 — Product demo service là shared in-memory state
timeout: 180s/test
expect timeout: 60s
trace: retain-on-failure
test files:
  e2e/driver-happy-path.spec.js
  e2e/driver-fault-recovery.spec.js
  e2e/driver-mobile.spec.js
reset strategy:
  POST /api/product/demo/control { action: reset } trước mỗi scenario
backend startup:
  repo .venv Python → uvicorn src.product.main:app on 127.0.0.1:8000
frontend startup:
  npm run dev on 127.0.0.1:3000
backend data:
  real Product demo, deterministic grounding, real solver/verifier/workflow/runtime paths
```

Không test Phase 2 bằng static mocked JSON, localStorage hoặc DevTools mutation.

## J. Tests added

### Frontend focused tests

1. Driver choice và latest-state revalidation là hai rail stage riêng;
2. current proposal cần exact request/station/source coherence;
3. recovery rail bắt buộc fresh acceptance trước revalidation/new proposal;
4. affected-session mapping chỉ dùng runtime fields, không tạo battery progress;
5. acceptance conversation dùng grounded human copy thay raw diagnostic.

### Browser E2E

- happy acceptance;
- Why giữ Top-K rồi acceptance;
- fault invalidation;
- reroute fresh source;
- fresh acceptance;
- new ActionProposal coherence;
- repeated fault idempotency/no duplicate notifications;
- reset after fault;
- repeatability sau reset;
- double-action prevention qua disabled controls;
- full mobile acceptance/recovery và no-overflow.

Backend regression coverage hiện có tiếp tục bảo vệ stale-state, reset, fresh proposal và repeated fault behavior.

## K. Validation results

```text
Product tests:
PASS — 30 passed in 160.02s

Workflow/fault targeted:
PASS — tests/test_application: 27 passed in 89.53s

Frontend unit:
PASS — 13 passed, 0 failed

Frontend lint:
PASS

Frontend build:
PASS — /driver 14.3 kB, First Load JS 120 kB

Browser E2E:
PASS — 7 passed in 7.6m

Desktop:
PASS — Playwright 1440×1000 happy, Why, fault, recovery, reset, repeat

Mobile:
PASS — Playwright 390×844 full acceptance/recovery
       scrollWidth == clientWidth
```

Initial E2E run có 6/7 pass; reset test helper đọc boolean HTML `open` attribute bằng falsy string check và tự đóng disclosure. Helper được sửa để đọc DOM `element.open`; targeted reset pass, sau đó full suite pass 7/7.

Không chạy full benchmark. Không giảm solver budget. Không commit và không push.

## L. Authority/semantic audit

Xác nhận:

```text
Offer != reservation
Acceptance != commit
ActionProposal != commit
UNRESOLVED != PROVEN_INFEASIBLE
```

- Agent không trở thành Runtime hoặc Verifier authority;
- Driver là authority của explicit option choice;
- Runtime fault chỉ đến từ Product/runtime control;
- Workflow sở hữu acceptance/revalidation/proposal lifecycle;
- không fabricate vehicle movement hoặc relocation;
- không fabricate charging progress, battery %, timer, completion hoặc departure;
- economics values vẫn lấy nguyên từ Product payload;
- reroute được mô tả là fresh verified alternatives, không phải xe đã chuyển trạm.

## M. Remaining gaps

### Phase 2 blocker

```text
None.
```

### Phase 3 work

- Operator Needs Attention và Network Now;
- Operator request/session detail và authority timeline;
- Operator Copilot conversation/evidence refs;
- four-policy comparison redesign;
- phản chiếu cùng incident/fresh acceptance ở Operator UI.

### Phase 4 polish

- full accessibility audit;
- cross-browser matrix ngoài Chrome;
- visual regression snapshots;
- finer typography/spacing polish cho long technical content.

### Future Product wiring

- granular intermediate revalidation/fault progress events nếu cần rail progress chi tiết hơn;
- authoritative normal session admission/time advance/completion/departure controls;
- distinct second-fault scenario nếu demo cần repeated different incident;
- full option-shaped no-alternative diagnostics;
- localized backend Agent/workflow replies.

Frontend không fake các gap này.

## N. Phase 2 verdict

> **PHASE 2 PASS — READY FOR PHASE 3**

Acceptance, latest-state revalidation và ActionProposal đã được tách rõ; Decision Rail phản ánh Product state; fault thực invalidates decision cũ; fresh alternatives yêu cầu Driver chọn lại; proposal mới gắn exact fresh source; reset/repeat E2E không leak state; Phase 0/1 regressions tiếp tục PASS và authority semantics không bị thay đổi.
