---
title: "P-036 Data Pipeline Phase 4: Reliability and Fault Calibration"
description: "Reliability evidence, deterministic fault schedule, recovery và runtime integration"
date: 2026-08-22
status: "approved"
weight: 14
---

## 1. Implemented

Phase 4 bổ sung offline reliability/fault lane:

```text
Reliability evidence metadata
        ↓
Canonical fault taxonomy
        ↓
FaultProfile
        ↓
Seeded FaultSchedule
        ↓
Existing ChargerFailureEvent
        ↓
Existing Simulator / Runtime / reroute boundary
```

Đã triển khai:

- `ReliabilitySource` và `reliability_sources.json`.
- `FaultMode`, `FaultSeverity`, `CanonicalFaultEvent`.
- `FaultProfile` với explicit count, timing, category, severity, recovery và collision policy.
- `FaultSchedule` deterministic, có identity và quality report.
- Mapping canonical event về existing `ChargerFailureEvent`.
- Profile mới `acn_osrm_fault_smoke`.
- Fault schedule được tạo trong existing `CatalogBackedScenarioProvider`.
- Recovery metadata giữ ở canonical schedule sidecar; runtime vẫn nhận các message hiện tại.

## 2. Current Fault Flow

Trước Phase 4:

```text
tests/fixtures hoặc Product inject_fault
        ↓
ChargerFailureEvent / ChargerFaulted
        ↓
charger FAULTED
        ↓
affected session BLOCKED_BY_FAULT / DISRUPTED
        ↓
M3 reroute hoặc runtime recovery flow
```

Các boundary hiện tại:

| Data | Current source | File/boundary | Current provenance |
|---|---|---|---|
| Fault occurrence | fixture hoặc Product action | `tests/fixtures/scenarios.py`, `src/product/demo.py` | `PURE_SYNTHETIC` |
| Fault category | chưa có field | existing `ChargerFailureEvent` | chưa được biểu diễn |
| Severity | binary `AVAILABLE/FAULTED` | `src/domain/charging.py` | runtime state, không có evidence metadata |
| Recovery duration | runtime message/test timing | `src/runtime/transitions.py` | synthetic/test-controlled |
| Affected session | committed plan hoặc runtime charger binding | `src/simulation/transitions.py`, `src/runtime/transitions.py` | runtime-derived |

Phase 4 chỉ thay cách chuẩn bị fault scenario. Runtime vẫn là authority để mutate physical/service state.

## 3. Reliability Evidence Strategy

`data/manifests/reliability_sources.json` ghi một metadata record grounded từ research summary. Scope được ghi rõ là public EV/DC fast-charging reliability evidence dùng để xây taxonomy và service-effect envelope.

Source không được dùng để suy ra:

```text
public reliability percentage → p_fault
uptime target → hazard rate
functional test percentage → VinUni per-hour failure probability
```

Public evidence không phải VinUni-specific event-level dataset. Manifest ghi các quality flags:

```text
NO_EVENT_LEVEL_LOCAL_DATA
NO_HAZARD_RATE
PUBLIC_DCFC_SCOPE
```

## 4. Canonical Fault Taxonomy

Taxonomy hiện hỗ trợ các category bounded ở mức runtime-safe:

```text
CONNECTOR_FAILURE
COMMUNICATION_FAILURE
SESSION_INITIATION_FAILURE
POWER_DELIVERY_FAILURE
CHARGER_UNAVAILABLE
UNKNOWN
```

Severity là categorical, không phải điểm số tự tạo:

```text
MINOR
SERVICE_BLOCKING
FULL_OUTAGE
```

Profile Phase 4 smoke dùng:

```text
fault_mode = POWER_DELIVERY_FAILURE
severity = SERVICE_BLOCKING
affected_resource_type = CHARGER
service_effect = cannot_accept_new_sessions
physical_effect = charging_power_zero
```

Runtime hiện chỉ hỗ trợ binary faulted/available, vì vậy category/severity/effect được giữ trong canonical event/manifest và map về `ChargerFailureEvent` tối giản.

## 5. Fault Profiles

`single_charger_failure_sensitivity` là profile stress-control, không phải prevalence estimate:

```text
fault_count = 1
timing = 500..540 minutes
recovery_duration = 60 minutes
collision_policy = FORBID_OVERLAP
category provenance = CALIBRATED_SYNTHETIC
timing provenance = PURE_SYNTHETIC
recovery provenance = PURE_SYNTHETIC
```

Exact count/timing/recovery giúp các policy chạy cùng một disruption. Không có probability model hay hazard model.

## 6. Fault Schedule Generation

Generator dùng named deterministic stream riêng:

```text
p036-fault-rng-v1:<scenario seed>:<fault profile id>
```

Charger target được chọn bằng `rng.sample()` từ các charger thực tế trong generated stations. Event ID, charger, station và fault minute đều reproducible.

Schedule identity hash dựa trên:

```text
dataset_snapshot_id
generator_version
fault_profile_id
scenario seed
generated event targets/times
```

Profile không ép event phải tác động vào active session. Nếu scenario không tạo được session bị ảnh hưởng thì đó là kết quả hợp lệ, không âm thầm đổi timing để làm demo đẹp hơn.

Fault schedule quality report ghi:

```text
fault count
category counts
severity counts
affected stations/chargers
recovery durations
exact event frequency is not observed failure rate
```

## 7. Recovery Model

Existing `ScenarioConfig` chỉ có `ChargerFailureEvent(station_id, charger_id, occurred_minute)`, nên recovery duration không được nhét vào domain event.

Canonical event giữ:

```text
recoverable
expected_recovery_class
recovery_duration_minutes
recovery_minute
recovery_provenance
```

Runtime recovery vẫn dùng existing `ChargerRecovered` message/transition. Phase 4 không tự mutate runtime hoặc tự phát recovery event trong `run_scenario`.

Smoke recovery 60 phút là `PURE_SYNTHETIC` sensitivity value, không phải local recovery distribution.

## 8. Provenance

Provenance được tách theo chiều dữ liệu:

| Field | Provenance | Ý nghĩa |
|---|---|---|
| fault category/mode | `CALIBRATED_SYNTHETIC` | taxonomy bounded từ evidence, không replay event thật |
| severity/effect envelope | `CALIBRATED_SYNTHETIC` | categorical service/physical interpretation |
| exact fault minute | `PURE_SYNTHETIC` | seeded scenario control |
| fault count | `PURE_SYNTHETIC` | benchmark/stress scenario control |
| recovery duration | `PURE_SYNTHETIC` trong smoke | sensitivity value, không local distribution |
| charger target | `DERIVED` from generated scenario resources | target tồn tại thật trong ScenarioConfig |
| affected session | runtime-derived | phụ thuộc plan/session tại fault time |

Một event trace được về:

```text
generated event
→ FaultProfile
→ reliability source manifest
```

và timing trace riêng về:

```text
fault minute
→ fault RNG stream
→ scenario seed/profile identity
```

## 9. Scenario Integration

Các profile cũ không thay đổi:

```text
catalog_smoke
acn_calibrated_smoke
acn_osrm_smoke
```

Profile mới:

```text
acn_osrm_fault_smoke
```

Flow:

```text
Vehicle Catalog [REAL]
+ Charger Catalog [REAL]
+ ACN behavior [CALIBRATED_SYNTHETIC]
+ OSRM travel [DERIVED]
+ Fault category/severity [CALIBRATED_SYNTHETIC]
+ Fault timing/recovery [PURE_SYNTHETIC]
        ↓
ScenarioConfig + ScenarioManifest + FaultSchedule
```

Đối với fault profile, provider đưa thêm station IDs vào travel-matrix origin set vì existing simulator preflight yêu cầu route coverage từ fault station tới mọi station khi tạo recovery request. Đây là adapter input concern, không phải thay đổi simulator.

## 10. Runtime Integration

`CanonicalFaultEvent.to_domain_event()` tạo existing `ChargerFailureEvent`. Test đã chứng minh event generated được chấp nhận bởi `apply_charger_failure()` và generated runtime event đi qua `ChargerFaulted` transition.

Runtime tiếp tục quyết định:

```text
charger status → FAULTED
active session → BLOCKED_BY_FAULT / DISRUPTED
remaining energy → giữ theo observation hiện tại
```

Data pipeline không reset `required_energy_kwh`, không tự tính lại delivered energy và không commit physical action.

## 11. Rerouting Integration

Reroute authority vẫn là:

```text
runtime disruption
→ network coordinator
→ optimizer/verifier
→ typed alternative offer
```

Không sửa `src/network_offers`, `src/runtime` hoặc verifier. Fault event chỉ là disruption input; nó không tự move vehicle, reserve charger hoặc commit alternative.

Trong Phase 4, integration test chính chứng minh generated failure scenario chạy qua existing Simulator và Runtime. Product fault demo và full Product reroute migration vẫn giữ nguyên, vì Product integration thuộc Phase 5.

## 12. Tests

Đã chạy:

```text
.\.venv\Scripts\ruff.exe check src\data_pipeline tests\test_data_pipeline
# passed

.\.venv\Scripts\python.exe -m pytest tests\test_data_pipeline -q
# 24 passed
```

Test coverage gồm:

- reliability source/profile manifest parsing;
- category/severity/provenance validation;
- deterministic target/time/schedule identity;
- target charger tồn tại và mapping về `ChargerFailureEvent`;
- collision/recovery validation;
- generated schedule qua existing M1 simulator;
- existing Runtime `FAULTED` → `AVAILABLE` recovery transition.

## 13. Remaining Synthetic Data

Các phần vẫn synthetic hoặc runtime-controlled:

```text
exact VinUni fault rate
fault occurrence timing
fault count trong stress scenario
recovery duration distribution
station topology nếu chưa có inventory thực
site power cap
station preference
traffic/congestion
```

## 14. Limitations

- Public reliability evidence không được xem là VinUni-specific failure distribution.
- Chưa có event-level local fault logs để estimate hazard, MTBF hoặc per-hour probability.
- Runtime domain hiện chỉ biểu diễn binary `AVAILABLE/FAULTED`; richer category/severity nằm ở sidecar.
- `ScenarioConfig` chưa có recovery event schedule; recovery metadata được giữ trong `FaultSchedule` và map thủ công/ở runtime boundary.
- Product `inject_fault` chưa dùng `FaultProfile`.
- Không có live reliability API hoặc external dependency.

## 15. Files Added / Modified

### Added

```text
src/data_pipeline/faults.py
data/manifests/reliability_sources.json
data/manifests/fault_profiles.json
tests/test_data_pipeline/test_phase4_faults.py
docs/plans/DATA_PIPELINE_PHASE4_RELIABILITY_IMPLEMENTATION.md
```

### Modified

```text
src/data_pipeline/contracts.py
src/data_pipeline/manifests.py
src/data_pipeline/profiles.py
src/data_pipeline/scenario_generator.py
src/data_pipeline/__init__.py
data/manifests/profiles.json
```

Không sửa Simulator, Optimizer, Verifier, Runtime, Network Offers hoặc Agent.

## 16. Next Phase

Phase tiếp theo là **Phase 5 Benchmark + Product Integration**. Khi đó có thể quyết định cách Product chọn profile/fault schedule và cách benchmark ghi sidecar provenance. Không triển khai Phase 5 trong lượt này.
