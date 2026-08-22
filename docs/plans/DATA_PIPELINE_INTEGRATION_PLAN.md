---
title: "P-036 Data Pipeline Integration Design and Implementation Plan"
description: "Thiết kế tích hợp data pipeline vào domain, simulator, runtime, benchmark và Product"
date: 2026-08-22
status: "approved"
weight: 10
---

**Status:** Draft for review. Chưa triển khai source code.

**Phạm vi:** tích hợp chiến lược dữ liệu trong docs/product/reference/deep-research-report (2).md vào codebase hiện tại mà không viết lại simulator, optimizer, verifier, runtime, Agent hoặc Product flow.

## 1. Executive Summary

P-036 hiện có scenario-processing flow hoạt động được, nhưng chưa có data ingestion pipeline production. Scenario được tạo từ fixture hoặc dữ liệu request truyền trực tiếp qua API; state runtime và Product demo nằm trong memory. tests/fixtures/scenarios.py, src/evaluation/benchmark.py và src/product/demo.py đều tự tạo dữ liệu synthetic/hardcoded ở các boundary khác nhau.

Research đề xuất data lane độc lập:

    External sources
      -> raw immutable snapshots
      -> source adapters and normalization
      -> P-036 canonical data
      -> derived/calibrated data
      -> deterministic scenario generation
      -> existing ScenarioConfig/domain models
      -> simulator / optimizer / runtime / Agent / Product

Đề xuất:

1. Giữ nguyên EVRequest, Station, Charger, ScenarioConfig, TravelTimeMatrix và StationRuntimeState.
2. Thêm offline src/data_pipeline/ để đọc source và xuất canonical records/scenario inputs.
3. Không để optimizer đọc ACN, VinFast HTML, OSM hoặc NREL trực tiếp.
4. Đưa vehicle/charger catalog vào trước; giữ travel matrix, fault schedule và site caps synthetic trong MVP đầu.
5. Thêm ACN ingestion sau khi canonical schema, provenance và validation ổn định.
6. Product demo tiếp tục dùng fixture riêng; chỉ đổi khi chọn explicit data profile.
7. Không thêm Kafka, Airflow, warehouse, OCPP hoặc production database ở giai đoạn này.

Pipeline mới chủ yếu thay đổi cách cung cấp input, không thay đổi business logic M1/M3/M4/M5. Rủi ro breaking change lớn nhất là connector vocabulary, semantics deadline/departure và thay đổi scale của scenario.

## 2. Current Data Architecture

### 2.1 Current data sources

| Data | Hiện tại lấy từ đâu | File/module | Loại | Được sử dụng bởi |
|---|---|---|---|---|
| Station | Fixture factory; Product _stations | tests/fixtures/scenarios.py, src/product/demo.py | Synthetic/hardcode | M1, M3, runtime, Product |
| Charger | make_network hoặc Product _stations | tests/fixtures/scenarios.py, src/product/demo.py | Synthetic/hardcode | Optimizer, verifier, runtime |
| Connector | Chọn ngẫu nhiên từ ConnectorType | src/domain/charging.py, fixtures | Synthetic | Compatibility/scheduling |
| Site cap | charger power x count hoặc hardcode | fixtures, Product | Synthetic/hardcode | M3/runtime |
| Vehicle | Chưa có vehicle catalog/entity riêng | EVRequest.max_charge_power_kw | Không đầy đủ | M1/M3 power bound |
| Request | make_workload, API payload, Product utterance | fixtures, src/application, Product | Synthetic/input | Simulator/recommendation |
| Required energy | Random 10-40 hoặc UI | fixtures, benchmark, Product | Synthetic/input | Scheduling/economics |
| Arrival | Random 0-60 hoặc Product time | fixtures/benchmark/Product | Synthetic/hardcode | Simulator/recommendation |
| Deadline | arrival + 150 hoặc input | fixtures/benchmark/application | Synthetic/input | Feasibility/max wait |
| Session | Tạo khi simulator/runtime chạy | src/simulation/runner.py, src/runtime/models.py | Runtime-generated | Runtime/reroute/Product |
| Travel time | Random 5-30 hoặc Product fixed matrix | fixtures, benchmark, Product | Synthetic/hardcode | Recommendation/reroute |
| Queue/occupancy | Emergent trong simulator/runtime | src/simulation, src/runtime | Runtime-derived | Baselines/optimizer |
| Fault | ChargerFailureEvent hoặc Product inject_fault | src/domain/scenario.py, Product | Seeded/pure synthetic | Simulator/runtime/reroute |
| Recovery | Runtime transitions/reroute | src/runtime/transitions.py, src/application/e2e.py | Runtime-generated | M3 recovery |
| Tariff | Ba giá test theo station | src/product/demo.py, src/economics | Pure synthetic | M5.1/M5.2 |
| Demo fixture | _build_owner và _stations | src/product/demo.py | Hardcoded/in-memory | Driver/Operator |
| Benchmark | Hai family, seed và policy tự build | src/evaluation/benchmark.py | Pure synthetic | compare_scenario |
| Agent evaluation | Project-owned cases | src/agents/m4/evaluation.py, tests | Pure synthetic | M4 evaluation |

### 2.2 Current execution flow

M1/M2:

    ScenarioRequest hoặc fixture
      -> ScenarioInput
      -> src/application/scenarios.py
      -> ScenarioConfig + EVRequest/Station/Charger/TravelTimeMatrix
      -> src/simulation/runner.py
      -> baseline policy / transitions / metrics

M2 là request-scoped, synchronous, in-memory. Không có background worker, streaming, database hoặc shared state.

M3:

    ScenarioConfig hoặc Product authoritative state
      -> NetworkSnapshotInput + InitialNetworkRequest
      -> src/network_offers/coordinator.py
      -> station optimization + verification
      -> NetworkRecommendationResult / StationOffer
      -> M4 acceptance/revalidation / Product UI

Product tạo ba station trong ProductDemoService._stations(): station-a/b/c, charger CCS2 60 kW, cap 60/120/120 kW và travel matrix origin-campus cố định. inject_fault() tạo session mẫu rồi gọi runtime transition. State chỉ sống trong process.

Benchmark trong src/evaluation/benchmark.py tự có fixture builder riêng, không dùng trực tiếp tests/fixtures/scenarios.py. Mặc định có normal-demand và uneven-demand, seed 1..5, bốn policy qua compare_scenario(). Đây là evidence harness, không phải ingestion pipeline.

### 2.3 Current fragmentation

Có ba nơi tạo scenario:

1. tests/fixtures/scenarios.py cho M1/test fixture.
2. src/evaluation/benchmark.py cho benchmark.
3. src/product/demo.py cho Product.

Không nên bắt cả ba dùng cùng snapshot ngay lập tức. Cần thêm provider/profile boundary để chúng có thể dùng canonical input khi muốn, nhưng vẫn giữ default fixture cũ cho regression.

## 3. Research Target Architecture

### 3.1 Source decisions

| Nhóm | Dùng trực tiếp | Calibration/validation | Derived | Synthetic/data gap |
|---|---|---|---|---|
| Vehicle | VinFast official specs | Version/source conflict review | Units, connector mapping | Vehicle mix |
| Charger | VinFast/V-Green catalog | Deployment cross-check | Station archetype | Exact VinUni inventory/site cap |
| Sessions | ACN raw qua official API | JPL, NREL Workplace, ElaadNL | Dwell/occupancy | New scenarios |
| Geography | OSM geometry | Operator map | OSRM route matrix | Driver origin |
| Reliability | Literature/CEC categories | Không suy local hazard trực tiếp | Taxonomy mapping | Fault timing/recovery |
| Product semantics | Không có external source | Không claim behavior | Scenario identity | Preference/reroute/Agent |
| Economics | Chưa có driver price source | Tariff validation later | Cost from slices | Current tariff synthetic |

### 3.2 Provenance labels

- REAL: giá trị/event xuất hiện trực tiếp trong source thật.
- DERIVED: deterministic transformation có thể audit.
- CALIBRATED_SYNTHETIC: scenario mới do generator sinh từ empirical template/literature.
- PURE_SYNTHETIC: product assumption, stress test hoặc demo không có empirical evidence.

Một field có thể đổi label theo tầng. ACN connectionTime là REAL; local minute sau timezone conversion là DERIVED; arrival của scenario bootstrap từ template là CALIBRATED_SYNTHETIC.

## 4. Current vs Target Gap Analysis

| Data domain | Hiện tại | Target | Gap | Hướng thay đổi |
|---|---|---|---|---|
| Vehicle | Không có catalog; request chỉ có max power | VinFast catalog, usable/total/UNKNOWN rõ | Cao | Catalog adapter; chưa cần sửa optimizer |
| Charger | Connector random, power 50/60 | Catalog Type2/CCS2, AC11/DC30/60/150/300 | Cao | Catalog/archetype, giữ Charger |
| Station | ID/cap/chargers, chưa có location | Config + coordinates + metadata | Trung bình | Location sidecar, không nhét vào Station phase đầu |
| Request | EVRequest tối thiểu | Template ACN + vehicle context | Trung bình | Mapper, metadata ngoài domain |
| Arrival | Random 0-60 | Empirical resampling | Trung bình | Generator mới, giữ legacy factory |
| Dwell | Không có field trực tiếp | disconnect - connection | Cao | Normalize/session metadata; không đổi deadline |
| Energy | Random 10-40 | ACN kWhRequested | Trung bình | Calibration + capacity guard |
| Deadline | arrival + 150/input | requestedDeparture/minutesAvailable | Trung bình | Mapper semantics |
| Session | Runtime-generated | Vẫn runtime-generated | Thấp | Không đưa runtime state vào offline input |
| Site cap | Derived/hardcode | VinUni internal hoặc labeled synthetic | Cao | Profile + provenance |
| Location | Chưa có domain location | OSM/operator coordinates | Trung bình | Separate catalog |
| Origin | origin-001/origin-campus | OSM hoặc synthetic rõ label | Trung bình | Origin catalog |
| Travel | Random/fixed | OSM + OSRM cached | Cao | Offline routing adapter |
| Queue | Runtime emergent | Vẫn derived từ arrivals/dwell/capacity | Thấp | Không ingest static queue |
| Fault | Seeded/button | Evidence -> profile -> seeded schedule | Trung bình | Fault calibration manifest |
| Recovery | Runtime transition | Calibrated/synthetic sensitivity | Trung bình | Schedule metadata |
| Runtime state | In-memory authoritative | Runtime-owned, telemetry later | Thấp | Giữ transition boundary |
| Reroute | Runtime composition | Vẫn runtime-derived | Thấp | Tốt hơn static input, không rewrite |
| Tariff | Synthetic Product prices | Versioned source later | Cao | Tách tariff catalog |
| Demo | Hardcoded Product | Catalog-backed optional profile | Trung bình | DemoScenarioProvider |
| Benchmark | Duplicate fixture builder | Snapshot/version/seed identity | Trung bình | Inject provider |
| Agent eval | Project-owned cases | Versioned bilingual corpus | Thấp | Manifest/corpus version |

## 5. Data Pipeline Boundary

Boundary đề xuất:

    External source
      -> source adapter/downloader
      -> immutable raw snapshot
      -> normalization + quality validation
      -> P-036 canonical records
      -> derivation/calibration
      -> ScenarioGenerator
      -> ScenarioConfig + existing domain objects
      -> simulator / baseline / optimizer / runtime / Agent / Product

Business modules không import ACN schema, parse VinFast HTML, đọc OSM PBF hoặc gọi OSRM. Chúng chỉ nhận canonical/domain input.

**Offline data lane** chuẩn bị catalog, sessions, templates, route matrix, calibration manifest và scenario profile.

**Online/simulation runtime** sinh session, queue, fault, remaining energy, offers và ActionProposal. Runtime-derived fields không nên được lưu như offline inputs mặc định.

## 6. Proposed Repository Architecture

    data/
      manifests/
        sources.yaml
        datasets.yaml
        profiles.yaml
      raw/                 # gitignored, immutable local snapshots
      processed/           # local/cache; approved aggregates only
      generated/           # reproducible scenarios
      demo/                # small approved fixtures
      eval/                # project-owned Agent cases
      reports/

    src/data_pipeline/
      __init__.py
      contracts.py         # canonical records/provenance IDs
      provenance.py        # lineage helpers
      manifests.py         # source/profile validation
      validation.py        # quality gates
      derivation.py        # deterministic derived fields
      domain_mapping.py    # canonical -> existing P-036 objects
      scenario_generator.py
      profiles.py
      io.py
      catalogs/
        vehicle.py
        charger.py
      adapters/
        acn.py
        nrel.py
        elaad.py
        osm.py
        osrm.py
      calibration/
        sessions.py
        reliability.py

    scripts/data_pipeline.py
    tests/test_data_pipeline/
      test_provenance.py
      test_catalogs.py
      test_adapters.py
      test_validation.py
      test_calibration.py
      test_scenario_generator.py
      test_domain_mapping.py

| Module | Input/output | Dependency | Consumer |
|---|---|---|---|
| contracts.py | Canonical records | stdlib dataclasses | adapters/generator |
| provenance.py | Source/transform metadata -> lineage | hashlib/stdlib | all offline stages |
| catalogs/* | Normalized facts -> catalogs | manifest/io | generator |
| adapters/acn.py | Raw ACN -> sessions | io/validation | calibration |
| adapters/osrm.py | Coordinates/response -> matrix/cache | routing boundary | generator |
| calibration/* | Sessions/evidence -> templates | deterministic processing | generator |
| domain_mapping.py | Canonical profile -> domain objects | src.domain | M1/M3/Product |
| validation.py | Record/config -> report | no solver dependency | CLI/CI |
| scenario_generator.py | Profile/catalog/template/seed -> ScenarioConfig + manifest | domain mapping | simulation/benchmark |

## 7. Source-by-Source Pipeline

### 7.1 VinFast vehicle data

    Official facts/manual manifest
      -> normalized vehicle facts
      -> field validation/provenance
      -> vehicle catalog
      -> request/vehicle mapper
      -> existing EVRequest constraints

Store published battery capacity separately from usable capacity. Only mark usable when the source says usable. Unknown max AC/DC power remains unknown; do not infer it from fast-charge duration.

EVRequest currently has no vehicle ID/battery field. Phase 1 maps only known connector/power constraints and keeps richer vehicle data in the data lane. Adding vehicle context is a later contract change.

Conflicting official observations are separate observations with source date and conflict flag; never average silently.

### 7.2 Charger catalog

Use discrete catalog: Type 2 AC 11 kW, CCS2 DC 30/60/150/300 kW where evidence supports them. Current ConnectorType has CCS2 and CHADEMO, but no Type2. This is a known contract gap.

Integration order:

1. Add catalog vocabulary in data layer.
2. Add explicit mapper to current ConnectorType.
3. Obtain contract approval before adding Type2 to domain.
4. Do not silently map Type2 to CCS2.
5. Keep old fixtures until compatibility tests pass.

Charger power comes from catalog/archetype, not Random.uniform. Mapped Charger.max_power_kw remains optimizer input.

### 7.3 ACN sessions

    ACN API/download
      -> raw snapshot + hash + retrieval manifest
      -> normalized sessions
      -> timezone/timestamp validation
      -> empirical templates + missingness report
      -> calibrated request generator

Preserve semantics:

- connectionTime: plug-in/occupancy begins.
- disconnectTime: vehicle leaves/occupancy ends.
- doneChargingTime: last non-zero charging time; not departure.
- kWhRequested: requested energy when present; not battery capacity.
- kWhDelivered: delivered energy; not automatically requested energy.
- requestedDeparture/minutesAvailable: user deadline signals.

Preserve missingness and quality flags. Adapter outputs normalized sessions, not EVRequest directly.

ACN raw data is downloaded by script and kept local/controlled according to terms. Commit manifest, checksum, transformation and approved aggregates only.

### 7.4 NREL/JPL/ElaadNL

These are calibration/validation adapters, not online dependencies. Their normalized records should support comparison reports. Do not merge their distributions into primary ACN templates without an explicit calibration version.

### 7.5 OSM/OSRM

    Frozen OSM snapshot + coordinates
      -> normalized coordinates
      -> offline OSRM Table
      -> validated cache
      -> TravelTimeMatrix

Current TravelTimeMatrix is a good boundary: integer minutes by origin/station with completeness validation. Serialize matrix plus OSM/OSRM versions and coordinate hash. Unit tests use a checked-in matrix and never call OSRM.

Fallback: exact cached matrix, then deterministic demo/test matrix, then clear preparation error. Do not silently generate random times for production-like profiles.

### 7.6 Fault/reliability

    Reliability evidence
      -> category/envelope manifest
      -> seeded fault schedule
      -> ChargerFailureEvent
      -> existing simulator/runtime

Keep category, severity, occurrence minute and recovery duration separate. Literature supports categories/envelope, not local per-minute hazard. Without VinUni event logs, timing/recovery remain synthetic or sensitivity-controlled.

## 8. Canonical Data Model Mapping

| Existing model | Compatible | Missing/ambiguous | Recommendation |
|---|---|---|---|
| EVRequest | ID/origin/connector/energy/power/arrival/deadline/wait | vehicle ID, battery, physical departure, metadata | REUSE; map canonical request, sidecar extras |
| Charger | ID/connector/power/status | rated vs operational power, provenance | REUSE; catalog supplies static values |
| Station | ID/site cap/chargers | coordinates, archetype, metadata | REUSE for optimizer; location sidecar |
| TravelTimeMatrix | origin/station integer minutes | distance/source identity | REUSE; cache manifest outside model |
| ScenarioConfig | kind/seed/stations/matrix/workload/fault | profile/snapshot/generator version | REUSE; identity in manifest |
| StationRuntimeState | charger/session/plan/current minute/version | telemetry provenance | REUSE; runtime remains authority |
| RuntimeSession | phase/remaining energy/deadline/charger | raw source session fields | REUSE; derive at runtime |
| TariffSchedule | windows/currency/provenance | effective dates/source snapshot | REUSE; richer metadata sidecar |

Do not attach a large provenance object to every domain object. Use ScenarioManifest plus compact provenance_id/quality flags and a sidecar lineage index.

Minimum metadata:

    source_type, source_name, dataset_snapshot_id, source_version,
    source_sha256, transformation, transformation_version,
    calibration_method, synthetic_flag, synthetic_reason,
    seed, generator_version, quality_flags

## 9. Scenario Generator Integration

Current fixture factories use separate Random(seed), but network, travel and workload use repeated seeds and benchmark duplicates logic. This is deterministic but not a stable named-stream contract.

Proposed contract:

    ScenarioProfile
      + dataset_snapshot_id
      + generator_version
      + scenario_name
      + seed
      + vehicle_mix
      + station_archetype
      + behavior_template
      + travel_matrix_id
      + fault_profile
      -> ScenarioConfig + ScenarioManifest

Use streams:

    vehicle_rng, session_rng, origin_rng, preference_rng, fault_rng

Sort IDs before stream-sensitive operations. Record stream/version in manifest. Keep tests/fixtures/scenarios.py as legacy API until the new provider has regression coverage.

Add:

    ScenarioProvider
      -> LegacySyntheticProvider
      -> CatalogBackedScenarioProvider

run_scenario, compare_scenario and M3 coordinator continue accepting ScenarioConfig.

## 10. Simulator / M3 / Runtime / Product Integration

### Static/scenario data

Feed from canonical profiles: station/charger definitions, connector/power, site cap, IDs/coordinates, travel matrix, initial workload and optional fault schedule.

### Runtime data

Keep queue, occupancy, sessions, remaining energy, fault transition, recovery, offer verification timestamp and ActionProposal runtime-owned.

### M1

Current interface is already suitable:

    ScenarioConfig -> run_scenario/run_all_baselines -> ScenarioResult

Add ScenarioProvider before ScenarioConfig. Do not rewrite src/simulation/runner.py.

### M3

Optimizer needs request power/energy, charger connector/power/status, site cap, arrival, deadline and runtime obligations. Pipeline supplies static/scenario values. Existing optimizer, verifier, runtime and network_offers remain source-agnostic.

### Product

Add an optional profile-backed provider behind ProductDemoService while retaining the current hardcoded profile for UI regression. Product must not call ACN or OSRM.

### Economics

M5.1/M5.2 consume ChargingSlice plus a versioned tariff profile. M5.3 stays opt-in and must not be enabled implicitly by catalog/data migration.

## 11. Travel Time Pipeline

Suggested artifacts:

    data/raw/osm/<snapshot>/source.pbf
    data/processed/geo/<snapshot>/stations.json
    data/processed/geo/<snapshot>/origins.json
    data/processed/geo/<snapshot>/travel_matrix.json
    data/processed/geo/<snapshot>/manifest.yaml

TravelTimeMatrix remains pure and network-free. The manifest stores routing profile, versions, coordinate hash and generation timestamp.

## 12. Provenance and Data Lineage

For required_energy_kwh:

    ACN kWhRequested
      -> valid-session filter
      -> empirical joint template
      -> calibrated sample using session_rng
      -> EVRequest.required_energy_kwh

For a current Product fixture:

    Product fixture -> PURE_SYNTHETIC -> profile version -> Product UI

Generated ACN-based scenario is CALIBRATED_SYNTHETIC, not REAL. offer_verified_at and ActionProposal are runtime-derived.

## 13. Storage, License and Git Policy

| Layer | Format | Reason |
|---|---|---|
| Manifest/profile | YAML | Human-reviewed configuration |
| Raw API | JSON/JSONL | Preserve source shape |
| Normalized sessions | Parquet | Typed columnar filtering |
| Small catalogs | JSON | Reviewable and deterministic |
| Generated scenario | JSON | Domain-shaped/replayable |
| Scenario manifest | JSON/YAML | Audit metadata |
| Benchmark | JSON/CSV; Parquet later | Matches current CLI |
| Quality report | JSON + Markdown | CI and human review |

Commit manifests, schemas, adapters, checksums, small demo fixtures, approved generated scenarios and project-owned Agent cases.

Do not commit ACN raw, VinUni internal data, credentials, API tokens, large OSM PBF, uncontrolled HTML or local caches. Commit downloader/manifest for ACN/NREL/Elaad/OSM. Add .env.example only for optional credentials.

## 14. Data Quality Gates

Source/canonical checks:

- unique vehicle/charger/station/request IDs;
- timestamp order: connection <= done charging <= disconnect;
- positive energy and non-negative durations;
- required energy is not silently battery capacity;
- connector compatibility is explicit;
- unknown limits remain unknown;
- conflicts are not silently averaged;
- travel matrix covers every origin/station pair;
- allocated power <= site cap;
- tariff currency/coverage comparable before ranking;
- provenance complete for every generated field.

Runtime invariants:

    required_energy != battery_capacity by default
    doneCharging != physicalDeparture
    vehicle charge power != motor power
    sum(station allocated power) <= site_power_cap
    ActionProposal -> explicit acceptance -> latest-state revalidation

Determinism key:

    dataset_snapshot_id + generator_version + profile_id
    + scenario_name + seed

must produce the same canonical identity and JSON semantics.

## 15. Testing Strategy

Unit tests: provenance, catalogs, UNKNOWN/conflict handling, ACN normalization, calibration bounds, RNG stream stability, cache parsing, canonical mapping, scenario identity and validators.

Integration tests:

1. Small processed fixture -> ScenarioConfig -> existing run_scenario.
2. Same fixture -> M3 recommendation -> verified/infeasible/unresolved typed result.
3. Fault schedule -> runtime transition -> reroute.
4. Catalog-backed Product profile -> existing Product read model.
5. Benchmark provider -> compare_scenario and four-policy evidence.

Tests must not call live ACN, OSRM, OSM or LLM. Use recorded samples and checked-in fixtures.

Keep current default Product fixture and benchmark identities unchanged until deliberate migration with golden tests.

## 16. Migration Strategy

### Phase 0 - Contracts and provenance

Canonical records, manifests, labels, identity and validation. No behavior change.

### Phase 1 - Static catalogs

VinFast/V-Green catalog and station archetype. Resolve Type2 contract before enabling it.

### Phase 2 - Catalog-backed provider

Same ScenarioConfig, real catalog values, synthetic behavior/travel/fault/site cap.

### Phase 3 - ACN preparation

Raw downloader, normalized sessions, quality report and templates. No live ACN in Product.

### Phase 4 - Calibrated workload

Named RNG streams and ACN-calibrated arrival/dwell/energy/deadline.

### Phase 5 - Geography

OSM/OSRM offline snapshot and cached matrix with deterministic fallback.

### Phase 6 - Reliability

Evidence manifest and seeded fault/recovery profiles.

### Phase 7 - Consumers

Optional provider injection into benchmark, API fixtures, Product and Agent evaluation.

## 17. REUSE / MODIFY / ADD / REMOVE

| Component | Decision | Reason |
|---|---|---|
| src/domain/charging.py | REUSE; possibly MODIFY after approval | Boundary fits; Type2 gap |
| src/domain/scenario.py | REUSE | ScenarioConfig/TravelTimeMatrix/fault boundary fits |
| src/application/scenarios.py | MODIFY lightly | Accept provider-built ScenarioConfig |
| src/simulation/runner.py | REUSE | Source-agnostic business logic |
| src/optimization/* | REUSE | Inputs remain same |
| src/runtime/* | REUSE | Runtime truth remains runtime-owned |
| src/network_offers/* | REUSE | Canonical snapshot/request boundary |
| src/product/demo.py | MODIFY lightly | Extract hardcoded profile behind provider |
| tests/fixtures/scenarios.py | REUSE legacy; modify later | Backward compatibility |
| src/evaluation/benchmark.py | MODIFY | Inject provider and manifest identity |
| src/data_pipeline/ | ADD | Offline adapters/catalogs/generator |
| data/ | ADD | Raw/processed/generated/profile manifests |
| Raw external data in Git | DEPRECATE/REMOVE | License, size, privacy |
| Random production-like power/travel | DEPRECATE | Catalog/matrix or explicit error |
| Direct ACN/OSRM in business code | FORBID | Layer boundary/testability |

## 18. Proposed Repository Tree

    P-036/
    ├── data/
    │   ├── manifests/
    │   ├── raw/                 # gitignored
    │   ├── processed/
    │   ├── generated/
    │   ├── demo/
    │   ├── eval/
    │   └── reports/
    ├── src/
    │   ├── domain/
    │   ├── simulation/
    │   ├── optimization/
    │   ├── runtime/
    │   ├── network_offers/
    │   ├── agents/
    │   ├── economics/
    │   ├── evaluation/
    │   └── data_pipeline/
    │       ├── adapters/
    │       ├── catalogs/
    │       ├── calibration/
    │       ├── contracts.py
    │       ├── derivation.py
    │       ├── domain_mapping.py
    │       ├── manifests.py
    │       ├── provenance.py
    │       ├── profiles.py
    │       ├── scenario_generator.py
    │       ├── validation.py
    │       └── io.py
    ├── scripts/data_pipeline.py
    ├── tests/test_data_pipeline/
    └── docs/plans/DATA_PIPELINE_INTEGRATION_PLAN.md

## 19. Data Architecture Diagram

    OFFLINE DATA PIPELINE:
    Sources
      -> ingestion/download manifest
      -> immutable raw
      -> normalize/validate
      -> canonical P-036 data
      -> derive/calibrate
      -> scenario generator
      -> ScenarioConfig + ScenarioManifest

    ONLINE / SIMULATION RUNTIME:
    ScenarioConfig
      -> existing domain objects
      -> simulator/baselines
      -> M3 optimizer/verifier
      -> runtime fault/session/reroute
      -> offers/Agent/Product
      -> M5 economics

The critical boundary is ScenarioConfig + ScenarioManifest; no runtime consumer reads raw source schema.

## 20. Charging Request Data Lineage

    ACN connectionTime/requestedDeparture/kWhRequested [REAL]
      + VinFast connector/max power [REAL]
      + charger catalog [REAL]
      + OSRM route matrix [DERIVED]
      + station preference/origin [PURE_SYNTHETIC]
      -> calibrated template + profile + named seed [CALIBRATED_SYNTHETIC]
      -> EVRequest + network scenario
      -> M3 optimizer/verifier
      -> StationOffer/VERIFIED_FEASIBLE [runtime-derived]

required_energy_kwh comes from ACN-calibrated request behavior, not battery capacity. deadline comes from requested-departure semantics, not physical disconnect. offer verification and ActionProposal are runtime-derived.

## 21. Implementation Backlog

| ID | Task | Goal | Files | Dependency | Priority |
|---|---|---|---|---|---|
| DATA-01 | Canonical/provenance contracts | Chốt labels, snapshot identity | src/data_pipeline/contracts.py, provenance.py | None | MUST |
| DATA-02 | Source/profile manifests | Source, version, license, profile | data/manifests, manifests.py | DATA-01 | MUST |
| DATA-03 | Canonical validators | IDs, units, time/energy semantics | validation.py, tests | DATA-01 | MUST |
| DATA-04 | Catalog records/mapper | VinFast/V-Green -> existing inputs | catalogs, domain_mapping.py | DATA-01/03 | MUST |
| DATA-05 | Connector vocabulary decision | Resolve Type2/CCS2 before use | approved contract/tests | DATA-04 | MUST |
| DATA-06 | Catalog-backed provider | Same ScenarioConfig, real hardware | profiles, scenario_generator.py | DATA-04/05 | MUST |
| DATA-07 | Scenario identity | Snapshot/version/profile/seed replay | generator/tests | DATA-01/06 | MUST |
| DATA-08 | Named RNG streams | Isolate random dimensions | generator/tests | DATA-06 | MUST |
| DATA-09 | ACN downloader/raw manifest | Official download/checksum/local cache | adapters/acn.py, CLI, gitignore | DATA-02 | SHOULD |
| DATA-10 | Normalize ACN | Preserve all timestamp/energy semantics | adapters/acn.py/tests | DATA-03/09 | SHOULD |
| DATA-11 | Empirical templates | Calibration/missingness report | calibration/sessions.py | DATA-10 | SHOULD |
| DATA-12 | Calibrated workload profile | Arrival/dwell/energy/deadline | generator/tests | DATA-08/11 | SHOULD |
| DATA-13 | OSM/OSRM cache | Offline deterministic matrix | adapters/osm.py/osrm.py | DATA-02 | SHOULD |
| DATA-14 | Reliability profile | Evidence vs seeded fault timing | calibration/reliability.py | DATA-01/02 | SHOULD |
| DATA-15 | Benchmark provider injection | Remove duplicate fixture later | evaluation/benchmark.py | DATA-06/07 | SHOULD |
| DATA-16 | Optional Product provider | Catalog-backed demo without breakage | Product/provider module | DATA-06/07 | SHOULD |
| DATA-17 | End-to-end regression | Processed fixture -> M1/M3 | tests/test_data_pipeline | DATA-06/15 | MUST |
| DATA-18 | Agent eval manifest | Version project-owned corpus | data/eval, M4 loader | DATA-01 | LATER |
| DATA-19 | NREL/Elaad validation | Transferability report | adapters/reports/tests | DATA-10 | LATER |
| DATA-20 | VinUni private adapter | Replace approved synthetic fields | private adapter/storage | Legal approval | LATER |
| DATA-21 | OCPP/telemetry ingestion | Production runtime truth | new service boundary | Infra approval | LATER |

## 22. Minimum Viable Data Pipeline

Nếu thời gian ngắn, implement:

1. ScenarioManifest và provenance labels.
2. VinFast/V-Green normalized charger catalog.
3. Vehicle facts tối thiểu cho connector/max power, giữ vehicle catalog ngoài EVRequest.
4. Catalog-backed provider trả đúng ScenarioConfig.
5. Named RNG streams và deterministic identity.
6. Validation connector/power/deadline/energy/matrix/site cap.
7. Giữ arrival, site cap, fault và travel synthetic nhưng gắn PURE_SYNTHETIC.
8. Một processed fixture và integration test đi qua simulator/M3.

ACN ingestion, empirical calibration, OSM/OSRM và reliability calibration là phase tiếp theo. MVP này thay synthetic hardware, tạo provenance và boundary mới mà vẫn giữ Product end-to-end.

## 23. Risks and Open Questions

| Risk/question | Impact | Handling |
|---|---|---|
| Connector enum thiếu Type2 | Không map đúng catalog | Approval trước khi bật Type2; không silent map |
| Vehicle chưa là domain entity | Không truyền variant/battery đầy đủ | Sidecar catalog; map power/connector phase đầu |
| Không có public site cap VinUni | Physical realism thấp | Synthetic archetype có label; xin internal data sau |
| ACN redistribution terms | Không commit raw dump | Downloader/checksum/local cache |
| ACN không phải Hanoi | Transfer risk | Calibrated label + NREL/JPL/Elaad validation |
| OSRM unavailable | Reproducibility risk | Cached matrix + deterministic fallback |
| Product/benchmark fixtures khác nhau | Regression ambiguity | Profile/provider identity |
| Duplicate generators | Drift | Delegate dần sang provider |
| Unknown max power | False infeasibility | Typed unknown + explicit policy |
| Synthetic tariff | Economic misinterpretation | Provenance; M5.3 vẫn opt-in |
| VinUni internal data | Privacy/legal | Không ingest trước approval |
| New distributions change KPI | Benchmark break | Golden identities + migration report |

Các quyết định cần review: connector vocabulary, vehicle context contract, canonical schema version, source licenses, site-cap policy và Product profile. Nếu chưa có bằng chứng: **Chưa đủ thông tin để xác định**.

## 24. Recommended Implementation Order

1. DATA-01 đến DATA-03: contracts, manifests, provenance, validation.
2. DATA-04 đến DATA-08: catalogs và deterministic provider sau khi resolve connector.
3. DATA-17: regression qua simulator/M3.
4. DATA-09 đến DATA-12: ACN raw/normalization/calibration.
5. DATA-13: OSM/OSRM cache.
6. DATA-14: reliability/fault profile.
7. DATA-15/16: benchmark/Product optional integration.
8. DATA-18/19: Agent corpus/external validation.
9. DATA-20/21: VinUni data/OCPP khi approved.

## 25. What Not To Do Now

- Không thêm Kafka, Airflow, Spark hoặc warehouse cho vài offline profile.
- Không thêm database chỉ để lưu research raw data trong MVP.
- Không gọi ACN live, OSRM live hoặc scraping từ Product request.
- Không rewrite optimizer/verifier/runtime.
- Không thêm ML arrival khi empirical resampling đủ.
- Không biến reliability percentage thành local hazard.
- Không commit raw ACN, VinUni data, OSM PBF hoặc credentials.
- Không bật M5.3 chỉ vì đã có catalog/tariff pipeline.
- Không thay fixture mặc định trước golden regression.

## 26. Impact Assessment

**Gần như không cần sửa:** src/simulation/runner.py, baseline policies, src/optimization, verifier, src/runtime, src/network_offers và M4 ActionProposal flow. Chúng nhận domain/runtime objects, không đọc external schema.

**Cần sửa nhẹ:** src/product/demo.py để tách hardcoded profile; src/evaluation/benchmark.py để nhận provider và manifest; tests/fixtures/scenarios.py để delegate dần nhưng giữ legacy API.

**Cần module mới:** src/data_pipeline và data/ cho adapters, catalog, normalization, calibration, provenance, generator, manifest và CLI.

**Breaking-change risk:** connector enum, thêm vehicle semantics vào EVRequest, thay energy/arrival distributions, hoặc biến missing value thành default. Mọi thay đổi cần versioned contract và migration test.

**Tác động business logic:** không thay đổi optimizer/verifier/runtime trong kế hoạch này. Pipeline chỉ thay nguồn input và mapping vào domain. Chỉ khi có contract mới như Type2 hoặc vehicle-specific constraints được phê duyệt mới cần đánh giá lại business logic.
