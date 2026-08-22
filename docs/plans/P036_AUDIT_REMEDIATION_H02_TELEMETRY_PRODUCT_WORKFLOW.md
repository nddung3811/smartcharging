---
title: "P-036 Audit Remediation: H-02 Telemetry to Product Workflow"
description: "Nối committed telemetry transitions với Product notification và M3 reroute"
date: 2026-08-22
status: "approved"
weight: 22
---

## 1. Scope

Lượt remediation này chỉ xử lý `H-02`: nối telemetry-originated runtime transition đã commit sang Product notification và existing M3 reroute workflow.

Không triển khai live OCPP, hardware control, database, event bus, WebSocket, optimizer mới, Agent behavior mới hoặc các issue Medium.

## 2. Previous H-02 Gap

Flow trước thay đổi dừng tại:

```text
replay fixture
→ canonical telemetry event
→ TelemetryRuntimeIngestor.ingest()
→ process_runtime_message()
→ InMemoryAuthoritativeNetworkState.commit_runtime_transition()
→ Product chỉ ghi reconciliation result
```

Điểm thiếu cụ thể là `TelemetryIngestionOutcome` chỉ chứa `event_id`, reconciliation result và reason. Product không nhận typed committed transition để gọi notification/reroute workflow. Manual Product fault đã có runtime notification và reroute riêng, nhưng telemetry replay không dùng được phần này.

## 3. Current Telemetry Flow

Flow sau remediation:

```text
Synthetic offline replay fixture
→ replay adapter
→ CanonicalTelemetryEvent
→ TelemetryRuntimeIngestor
→ existing ChargerFaulted / ChargerRecovered transition
→ authoritative state commit
→ TelemetryIngestionOutcome(transition, runtime_message)
→ RuntimeDisruptionBridge
→ typed notification + existing RerouteE2EFlow
→ Product read model
```

`TelemetryRuntimeIngestor` vẫn là nơi duy nhất map canonical telemetry thành runtime message. Raw replay/OCPP-like fields không đi vào Product, M3, Agent hoặc optimizer.

## 4. New Application Bridge

Thêm `src/application/runtime_disruption.py` với `RuntimeDisruptionBridge`.

Bridge chỉ nhận business/runtime outcome sau commit. Trách nhiệm giới hạn ở:

- bỏ qua outcome không phải `APPLIED`;
- phát typed runtime notification bằng event projection hiện có;
- xác định session thực sự bị `BLOCKED_BY_FAULT` trên charger bị fault;
- gọi existing `RerouteE2EFlow.recommend()`;
- phát typed network recommendation notification;
- trả `RuntimeDisruptionResult` cho Product projection.

Bridge không chứa station selection, solver, verifier hoặc physical action logic. Manual simulation fault và telemetry fault cùng sử dụng bridge sau runtime commit.

## 5. Runtime Authority

Thứ tự authority được giữ bắt buộc:

```text
runtime transition
→ authoritative commit
→ bridge
→ M3 reroute / notification
```

Bridge không mutate charger/session. Nó đọc `RuntimeTransitionResult.state` và latest state từ `InMemoryAuthoritativeNetworkState`.

Nếu reroute thất bại sau commit, result được trả dưới trạng thái `REROUTE_FAILED`; runtime `FAULTED` state không rollback. Notification failure cũng không rollback runtime truth.

## 6. Fault Impact Detection

Bridge xác định impacted request từ committed runtime state, không từ raw telemetry payload:

```text
session.charger_id == faulted charger
and session.phase == BLOCKED_BY_FAULT
```

Idle charger fault vẫn cập nhật runtime state và operational notification, nhưng không tạo request hoặc reroute giả.

## 7. Remaining Energy Semantics

Reroute giữ nguyên authority hiện có trong `validate_and_prepare_reroute()`:

```text
RuntimeSession.remaining_energy_kwh
→ InitialNetworkRequest.required_energy_kwh
```

Bridge không đọc original request demand và không reset năng lượng. E2E test dùng session còn `20 kWh` và xác nhận M3 reroute evaluation nhận đúng `20 kWh`.

## 8. M3 Reroute Integration

Bridge reuse:

- `RerouteE2EFlow`;
- `recommend_disrupted_session_reroute`;
- current authoritative network snapshot;
- prepared travel matrix;
- existing optimizer và verifier.

Source station bị loại theo existing reroute validation. Faulted charger xuất hiện trong latest snapshot với status `FAULTED`, không được coi là usable resource.

Kết quả vẫn theo typed contract `VERIFIED_FEASIBLE`, `PROVEN_INFEASIBLE` hoặc `UNRESOLVED`. Không có telemetry-specific optimizer.

## 9. Product Notification Integration

Bridge reuse `ProactiveNotificationService` và trusted operations-event projections hiện có.

Product read model nhận additive metadata:

- canonical event/correlation ID;
- runtime transition version;
- source `TELEMETRY_REPLAY` hoặc `SIMULATION`;
- affected request nếu có;
- verified alternative hoặc no-verified-alternative state.

Raw telemetry payload không được đưa vào notification. Stable notification event IDs và bridge correlation dedup ngăn duplicate append.

## 10. Recovery Handling

`RecoveryObservedEvent` vẫn đi qua existing `ChargerRecovered` transition. Sau `APPLIED`, bridge phát runtime recovery notification và Product phản ánh charger/session state mới.

Recovery không tự động:

- move EV;
- cancel pending reroute;
- reassign EV về charger cũ;
- accept offer;
- tạo ActionProposal.

## 11. Idempotency / Duplicate / Stale Behavior

`TelemetryRuntimeIngestor` chỉ gắn typed transition vào outcome `APPLIED`.

Các outcome sau không trigger bridge workflow:

```text
DUPLICATE
STALE
CONFLICT
UNKNOWN_RESOURCE
INVALID
IGNORED
```

Bridge có thêm handled-correlation set để bảo vệ application side effects. Product chỉ append telemetry reconciliation event cho `APPLIED`, nên replay duplicate/stale không thêm event, notification, reroute hoặc offer mới.

## 12. ActionProposal / Acceptance Boundary

Telemetry fault chỉ tạo verified reroute alternatives. Không auto-accept và không auto-create ActionProposal.

E2E test chứng minh:

```text
telemetry fault
→ verified reroute offer
→ explicit service.accept(...)
→ latest-state revalidation
→ non-binding ActionProposal
```

Một test khác fault target station sau khi offer được tạo. Acceptance của offer cũ trả `PREVIOUS_OFFER_NOT_VERIFIED`, không có proposal và cung cấp fresh recovery offers.

`ActionProposal` vẫn không phải reservation, hardware command hoặc vehicle movement.

## 13. Tests

Coverage mới tại `tests/test_application/test_telemetry_product_workflow.py`:

- active-session telemetry fault → runtime fault → remaining energy → M3 reroute → notification;
- explicit acceptance → latest-state revalidation → non-binding ActionProposal;
- duplicate event không lặp event/notification/reroute;
- stale event không tạo Product workflow;
- idle charger fault không tạo impacted request giả;
- no feasible alternative vẫn hiển thị typed disruption, không tạo offer giả;
- recovery cập nhật runtime/Product nhưng không auto-reassign;
- state change trước acceptance invalidates stale reroute offer.

Kết quả kiểm tra:

| Command | Result |
| --- | --- |
| Focused runtime/network/application regression | `148 passed` |
| Focused telemetry/Product regression | `35 passed` |
| `pytest -q` | `802 passed` |
| `ruff check src tests` | passed |
| `python -m compileall -q src` | passed |
| `git diff --check` | passed |

Tests hoàn toàn offline; không gọi OCPP, ACN, OSRM live hoặc OpenAI.

## 14. Full Regression

Full repository suite pass sau thay đổi. Existing normal Product flow, manual simulation fault, fault benchmark, runtime-only telemetry tests, legacy Product mode và profile-backed mode tiếp tục chạy.

Không có test bị skip, xóa hoặc giảm assertion để đạt green.

## 15. Remaining Limitations

- Replay fixture vẫn là project-authored `PURE_SYNTHETIC TEST DATA`, không phải live telemetry.
- Active session/inventory phải tồn tại trong authoritative initial state trước fault; Phase này không thêm telemetry session-start ingestion.
- Không có live OCPP version/endpoint/transport.
- Product notification storage vẫn in-memory theo MVP.
- Bridge synchronous/in-process; không có distributed delivery guarantee.
- Không triển khai automatic relocation, reservation hoặc hardware execution.

## 16. H-02 Status

```text
H-02: RESOLVED
```

Evidence: offline telemetry replay fault đi qua canonicalization, existing runtime transition và authoritative commit; impacted session được nhận diện từ runtime truth; existing M3/verifier tạo typed reroute result; Product notification/read model được cập nhật; duplicate/stale không lặp workflow; explicit acceptance và latest-state revalidation mới có thể tạo non-binding ActionProposal.
