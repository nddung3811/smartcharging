---
title: "P-036 UI Phase 5 Completion Report"
description: "Final end-to-end acceptance evidence cho Driver, fault recovery, Operator, reset và repeatability"
status: "Completed"
date: "2026-08-23"
---

# Báo cáo hoàn thành P-036 UI Phase 5

## A. Final baseline

Baseline và final regression đều được chạy tuần tự để không tạo solver contention không cần thiết.

```text
Product:
PASS — 31/31 in 170.05s

Application:
PASS — 27/27 in 89.96s

Frontend unit:
PASS — 22/22

Lint:
PASS

Build:
PASS
/driver: 14.5 kB, First Load JS 121 kB
/operator: 7.15 kB, First Load JS 119 kB
```

Baseline trước khi thêm final acceptance spec cũng PASS: Product 31/31, Application 27/27, frontend 22/22, lint và build sạch.

## B. Acceptance environment

```text
OS: Microsoft Windows NT 10.0.26200.0
Python: 3.11.9
Node: 24.18.0
npm: 11.16.0
Playwright: 1.62.1
Chrome: 151.0.7922.173
Firefox: 153.0
WebKit: 26.5
Logical processors: 12
Physical memory: 15.6 GiB
```

Browser versions đến từ installed browser executables/Playwright launch trên chính acceptance host, không phải version dự đoán từ package metadata.

## C. Acceptance architecture

| Layer | Acceptance implementation |
|---|---|
| Browser | Installed Chrome channel cho final full flow; Playwright Firefox/WebKit cho representative smoke |
| Frontend | Next.js app thật khởi động bởi Playwright webServer tại `127.0.0.1:3000` |
| Backend | FastAPI/Uvicorn thật tại `127.0.0.1:8000` |
| Product | Shared in-memory `ProductDemoService` thật cho Driver và Operator |
| Solver | Recommendation/reroute solver thật; không đổi objective hoặc budget |
| Verifier | Canonical verifier path thật; không mock verified status |
| Workflow | Explicit acceptance, latest-state revalidation và ActionProposal lifecycle thật |
| Runtime | Canonical demo fault control và disrupted-session transition thật |
| Reset | `POST /api/product/demo/control` với `{ action: "reset" }` trước mỗi logical attempt |
| Worker count | 1 |
| Thread limits | `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1` trong backend webServer |
| Agent mode | `P036_LLM_MODE=deterministic` trong Playwright backend process |

Final acceptance không route/mock business response và không mutate state qua localStorage/DevTools. UI assertions được đối chiếu trực tiếp với `/api/product/snapshot`, Copilot response và comparison API.

## D. Final Driver flow

| Step | UI result | API/Product evidence | Result |
|---|---|---|---|
| Clean open | Composer visible, structured form collapsed, không offer/proposal/fault | `request=null`, `offers=[]`, `notifications=[]` | PASS |
| Natural request | Truthful loading rồi Agent response | Request `RQ-1042` được Product tạo | PASS |
| Top-K | Station B/C/A visible; chỉ verified option selectable | Ba offer `VERIFIED_FEASIBLE`, exact offer IDs từ Product | PASS |
| Evidence | Canonical optimization/verifier/highest-stage/source values hiện trong disclosure | Mỗi visible value được assert từ exact offer payload | PASS |
| Travel/time/charger | Travel, arrival, start, completion, charger và connector được render khi có | Assert từng field hiện hữu; runtime minute được humanize đúng `HH:MM` | PASS |
| Economics | Cost/currency/rank/provenance/proof state visible | `EVALUATED`, `TEST_CURRENCY`, `PURE_SYNTHETIC`, `EVIDENCE_ONLY`; không biến missing thành zero | PASS |
| Why | Grounded Agent answer xuất hiện, Top-K giữ nguyên | Request ID và toàn bộ offer IDs trước/sau Why bằng nhau | PASS |
| Explicit acceptance | Driver chọn Station C; Driver choice stage riêng | `accepted_station_id=station-c` | PASS |
| Revalidation | Decision Rail tách acceptance/latest state/proposal | Workflow steps chứa `EXPLICIT_ACCEPTANCE`, `CHECKING_LATEST_STATE`, `VERIFIED_AFTER_REVALIDATION` | PASS |
| ActionProposal | Non-binding artifact visible; không có success reservation/commit copy | Proposal khớp request, Station C, exact source; `non_binding=true` | PASS |

Initial source/evidence version:

```text
minute-614|station-a:1,station-b:1,station-c:1
```

Initial proposal:

```text
proposal:RQ-1042:station-c:minute-614|station-a:1,station-b:1,station-c:1
```

## E. Fault/recovery flow

| Step | Runtime/Product state | UI state | Source version | Result |
|---|---|---|---|---|
| Fault | C-02 chuyển `FAULTED`; Runtime/Workflow events được tạo | Fault notice hiện từ Product/runtime control | `minute-615|station-a:1,station-b:1,station-c:2` | PASS |
| Invalidation | `accepted_station_id=null`, `proposal=null`, workflow `FRESH_ACCEPTANCE_REQUIRED` | Old proposal không còn ready; old selection không current | Old minute-614 source không còn current | PASS |
| Disrupted session | `BLOCKED_BY_FAULT`, `DISRUPTED`, remaining energy/deadline/earliest start có canonical values | Affected session humanize runtime minute, không battery %/progress | Runtime snapshot | PASS |
| Fresh alternatives | Offer IDs mới, tất cả `VERIFIED_FEASIBLE` | Recovery Top-K visible; fresh acceptance pending | Tất cả offer dùng minute-615 source | PASS |
| Fresh acceptance | Driver chọn lại Station B; không auto-selection | Recovery rail chuyển fresh acceptance → revalidation | minute-615 source | PASS |
| New proposal | Proposal ID/station/source mới, cùng request `RQ-1042` | New current non-binding ActionProposal visible | `minute-615|station-a:1,station-b:1,station-c:2` | PASS |

Fresh proposal:

```text
proposal:RQ-1042:station-b:minute-615|station-a:1,station-b:1,station-c:2
```

Nó khác proposal Station C/source minute-614 trước fault.

## F. Operator acceptance

| Surface | Acceptance evidence | Result |
|---|---|---|
| Needs Attention | Cùng request `RQ-1042`, Station C, charger C-02 và canonical fault notification | PASS |
| Network Now | Station C `FAULTED`; current simulated minute và site load/capacity khớp snapshot | PASS |
| Request detail | Current acceptance Station B, current proposal/source minute-615, disrupted evidence Station C | PASS |
| Timeline | Actual correlated RUNTIME, VERIFIER và WORKFLOW events; AGENT `GROUNDED_EXPLANATION` xuất hiện sau Copilot refresh | PASS |
| Copilot | Question dùng selected `RQ-1042`; answer humanized qua canonical mapping; evidence refs có authority/label; `mutated_runtime=false` | PASS |
| Copilot authority | `READ-ONLY` visible; không reserve/commit/move/release CTA | PASS |
| Policy comparison | Đủ bốn policy và exact wait/unserved/hard-violation metrics từ API | PASS |
| Fairness/provenance | Same workload/constraints/acceptance semantics, denominator và `PURE_SYNTHETIC` visible | PASS |

Policies được kiểm tra:

```text
NEAREST_STATION
LEAST_LOADED
EARLIEST_COMPLETION
P036_OPTIMIZED
```

Test không assert P-036 là winner.

## G. Driver ↔ Operator coherence

| Field | Driver | Operator | Product API | Result |
|---|---|---|---|---|
| Request ID | `RQ-1042` | `RQ-1042` | `RQ-1042` | PASS |
| Accepted station | `station-b` | `station-b` | `station-b` | PASS |
| Proposal station | `station-b` | `station-b` | `station-b` | PASS |
| Proposal source | minute-615 exact source | minute-615 exact source | `minute-615|station-a:1,station-b:1,station-c:2` | PASS |
| Workflow | ActionProposal ready | `ACTION_PROPOSAL_READY` | `ACTION_PROPOSAL_READY` | PASS |
| Incident | RQ-1042 / Station C / C-02 | RQ-1042 / Station C / C-02 | Same Runtime notification/session | PASS |

Old proposal ID không xuất hiện trong Operator current detail. Driver được mở lại sau Operator và vẫn hiển thị exact current Station B proposal/source từ cùng Product state.

## H. Reset/repeatability

### State trước reset

```text
request: RQ-1042
accepted station: station-b
current proposal: Station B / minute-615 source
fault notification: current
affected session: disrupted at Station C / C-02
```

### State sau canonical reset

```text
request: null
offers: []
notifications: []
Driver proposal/fault: absent
Operator Needs Attention: clean
Operator selected detail/current proposal: absent
```

### Second happy path

```text
request → Top-K → accept station-b → ActionProposal
proposal:RQ-1042:station-b:minute-614|station-a:1,station-b:1,station-c:1
```

Product reset có chủ đích khởi tạo lại canonical baseline source `minute-614`; đây không phải stale reuse. Proposal sau reset khớp exact current offer/source, khác cả old Station C proposal và fresh recovery proposal. Notifications rỗng, chỉ có một `ACTION_PROPOSAL_READY` event và toàn bộ event IDs unique.

## I. Acceptance scenario matrix

Các vòng development được giữ minh bạch vì chúng giúp phân biệt test defect với Product/UI failure.

| Scenario/run | First attempt | Built-in retry 1 | Built-in retry 2 | Standalone retry | Final | Failure stage | Classification |
|---|---|---|---|---|---|---|---|
| Development oracle — raw minute vs human time | FAIL | FAIL | FAIL | N/A | FAIL before test fix | Disrupted-session UI assertion | TEST_INFRA |
| Development oracle — raw Copilot answer vs localized answer | FAIL | FAIL | FAIL | N/A | FAIL before test fix | Copilot presentation assertion | TEST_INFRA |
| Development import — wrong `copilotAnswer` module | FAIL | FAIL | FAIL | N/A | FAIL before test fix | Copilot test execution | TEST_INFRA |
| First complete acceptance after fixes | PASS | N/A | N/A | N/A | PASS | None | None |
| Evidence-output replay | PASS | N/A | N/A | N/A | PASS | None | None |
| Strengthened verdict run | PASS | N/A | N/A | N/A | PASS | None | None |

Mỗi Playwright retry của các development runs chạy lại toàn test và `beforeEach` gọi Product reset. Không retry từ giữa workflow.

## J. Solver/HiGHS stability

Trong toàn bộ Phase 5 acceptance development và final runs:

```text
Initial recommendation publication attempts: 12
Repeat-happy recommendation publication attempts: 3
Total recommendation publications affected by jitter: 0
Reroute publication attempts: 12
Reroute attempts affected by jitter: 0
SAFE_FAILURE occurrences in final acceptance runs: 0
Clean retries caused by solver publication: 0
Targeted Product final result: 31/31 PASS
```

### UI correctness conclusion

UI/state/cross-role acceptance hoàn tất trên three consecutive complete first-attempt runs sau khi test oracle được sửa. Không phát hiện stale state, source mismatch, reset leakage hoặc authority violation.

### Solver publication reliability conclusion

Phase 5 không tái hiện HiGHS publication jitter trong 15 recommendation và 12 reroute publications đã chạy. Điều này không xóa limitation lịch sử ở Phase 3–4 và không được diễn giải là proof solver luôn deterministic trên mọi host/load. Clean retry policy vẫn cần được giữ ở CI/release acceptance.

## K. Regression result

```text
Product: PASS — 31/31
Application: PASS — 27/27
Frontend unit: PASS — 22/22
Ruff: PASS
Lint: PASS
Build: PASS
Accessibility: PASS — 4/4 first attempt, zero axe violations in scanned states
Keyboard: PASS — 3/3 first attempt
Responsive: PASS — 3/3 first attempt
Visual: PASS — 3/3 scenarios, 8/8 existing snapshots, no baseline update
Chrome final acceptance: PASS — 1/1 first attempt on strengthened verdict run
Firefox smoke: PASS — 1/1 first attempt
WebKit smoke: PASS — 1/1 first attempt
```

Không chạy GitHub-hosted CI trong local session. Workflow hiện hành được audit: nó chạy Python 3.11, Ruff và full Python tests, nhưng chưa chứa frontend/Playwright job. `CI PASS` không được claim; CI verification remains external.

## L. Authority audit

```text
Runtime authority unchanged
Verifier authority unchanged
Workflow authority unchanged
Agent authority unchanged
Copilot remains read-only
Offer != reservation
Acceptance != commit
ActionProposal != commit
UNRESOLVED != PROVEN_INFEASIBLE
No fake movement
No fake charging progress
No fake battery state
No fake offer/proposal/fault/reroute
No solver semantics changed
```

Acceptance/fault mutations chỉ đi qua Product/runtime endpoints hiện hữu.

## M. Files changed

### `frontend/e2e/final-acceptance.spec.js`

- thêm một readable full-sequence acceptance scenario;
- kết hợp UI assertions với Product snapshot, Copilot response và comparison API assertions;
- reset canonical trước mọi attempt;
- ghi structured request/proposal/source evidence vào test output/attachment;
- không mock business payload.

### `frontend/package.json`

- thêm `npm run test:acceptance` để chạy duy nhất final acceptance scenario.

### `docs/ui_ux/P036_UI_DEMO_ACCEPTANCE_SCRIPT.md`

- thêm script demo 14 bước cho reviewer/operator;
- ghi rõ Product reset và clean retry policy.

### `docs/ui_ux/P036_UI_PHASE_5_COMPLETION_REPORT.md`

- lưu acceptance evidence, stability matrix, regression và verdict A–Q.

Không có Driver/Operator UI source, Product/backend source, solver, verifier, runtime, workflow hoặc economics code nào phải sửa trong Phase 5.

## N. Acceptance bugs found

Không phát hiện Product/UI business bug.

Ba defect trong test mới được phát hiện trước official acceptance:

| Bug | Root cause | Owner layer | Regression test | Fix | Validation |
|---|---|---|---|---|---|
| Deadline assertion đòi raw `1110` | UI chủ đích format canonical minute thành `18:30` | TEST_INFRA | Final acceptance disrupted-session step | So sánh bằng canonical minute formatter | Three complete acceptance runs PASS |
| Copilot assertion đòi raw English answer | UI chủ đích humanize answer, vẫn giữ evidence refs | TEST_INFRA | Final acceptance Copilot step | Assert canonical `copilotAnswer` mapping và mapped evidence authority/label | PASS |
| `copilotAnswer` import sai module | Hàm thuộc `lib/copy`, không thuộc operator view-model | TEST_INFRA | Final acceptance module execution | Sửa import owner module | PASS |

Không patch test để bỏ state/source/authority assertion; các assertion được sửa để phản ánh contract thực tế.

## O. Known limitations / future work

### Solver reliability

- Phase 5 không tái hiện jitter, nhưng Phase 3–4 đã chứng minh publication có thể load-sensitive.
- Giữ clean whole-scenario retry và báo cáo attempt riêng trên CI/release host.

### CI/release environment

- Local acceptance PASS không đồng nghĩa GitHub-hosted CI PASS.
- Current CI chưa chạy frontend unit/build/Playwright; bổ sung CI coverage là workstream riêng.
- Production deployment/security/release certification ngoài phạm vi UI acceptance.

### Dependency upgrade

- `npm audit --omit=dev` hiện báo `0 critical`, `3 high` transitive advisories.
- Automated remediation yêu cầu major Next.js upgrade; không dùng `npm audit fix --force` trong Phase 5.

### Future Product wiring

- Canonical stale-snapshot timestamp chưa expose.
- Không có SSE/polling contract mới.
- Session admission, advance time, charging completion, departure và relocation vẫn không được UI fabricate.

## P. Hygiene

```text
git diff --check: PASS
Strict UTF-8: PASS for Phase 5 text files
node_modules in diff: none
playwright-report in diff: none
test-results in diff: none
temporary logs in diff: none
unintended screenshots: none
ports 3000/8000 after tests: clean
git commit: NOT RUN
git push: NOT RUN
```

Playwright reports/results tiếp tục nằm trong ignore rules; visual baselines không được update trong Phase 5.

## Q. Final acceptance verdict

```text
PHASE 5 PASS — UI ACCEPTANCE COMPLETE
```

Verdict này chỉ xác nhận UI acceptance. Nó không tuyên bố toàn hệ thống đã production-certified hoặc hoàn tất security/deployment/CI release acceptance.
