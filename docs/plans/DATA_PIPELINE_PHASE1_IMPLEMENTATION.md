---
title: "P-036 Data Pipeline Phase 1 Implementation"
description: "Canonical contracts, provenance, catalogs và deterministic ScenarioProvider"
date: 2026-08-22
status: "approved"
weight: 11
---

## 1. Implemented

Phase này triển khai DATA-01 đến DATA-08 và DATA-17 ở mức integration tối thiểu:

- Canonical vehicle/charger records và connector vocabulary riêng trong data layer.
- Provenance types: REAL, DERIVED, CALIBRATED_SYNTHETIC, PURE_SYNTHETIC.
- ProvenanceRecord và ScenarioManifest sidecar, không làm bẩn EVRequest/Station/Charger.
- JSON source/profile manifest loader có validation.
- Curated VinFast vehicle catalog: VF5, VF6, VF7 và VF8.
- Curated VinFast/V-Green charger catalog: AC_11, DC_30, DC_60, DC_150, DC_300.
- Explicit connector mapping từ CCS2_DC canonical sang ConnectorType.CCS2 hiện tại.
- TYPE2_AC không bị map ngầm sang CCS2; mapper ném UnsupportedConnectorMappingError.
- CatalogBackedScenarioProvider tạo existing ScenarioConfig.
- Deterministic scenario identity dựa trên dataset snapshot, generator version, profile, scenario name và seed.
- Named RNG streams sử dụng SHA-256-derived seeds, không dùng Python hash().
- Validation cho catalog và generated ScenarioConfig.
- Integration test chạy generated ScenarioConfig qua existing simulator và M3 network coordinator.

Không rewrite src/simulation, src/optimization, src/runtime, src/network_offers hoặc M4 Agent.

## 2. Files Added

| File | Trách nhiệm |
|---|---|
| src/data_pipeline/contracts.py | Canonical records, connector enum, provenance và ScenarioManifest |
| src/data_pipeline/manifests.py | Đọc/validate JSON source và profile manifests |
| src/data_pipeline/validation.py | Catalog và ScenarioConfig validation |
| src/data_pipeline/domain_mapping.py | Map canonical charger/request/station sang domain hiện tại |
| src/data_pipeline/profiles.py | ScenarioProfile và catalog_smoke profile |
| src/data_pipeline/scenario_generator.py | NamedRngStreams, GeneratedScenario, CatalogBackedScenarioProvider |
| src/data_pipeline/catalogs/vehicle.py | Curated vehicle catalog |
| src/data_pipeline/catalogs/charger.py | Curated charger catalog |
| data/manifests/sources.json | Source/snapshot/provenance declarations |
| data/manifests/profiles.json | catalog_smoke profile configuration |
| tests/test_data_pipeline/test_phase1_pipeline.py | Unit/contract tests |
| tests/test_data_pipeline/test_phase1_integration.py | Simulator/M3 integration tests |

## 3. Files Modified

| File | Thay đổi |
|---|---|
| .gitignore | Cho phép commit nhỏ data/manifests/*.json nhưng vẫn ignore raw/large data |
| docs/plans/DATA_PIPELINE_INTEGRATION_PLAN.md | Tài liệu thiết kế có từ phase trước; không thay đổi trong implementation này |

Không sửa domain model hoặc business logic hiện tại.

## 4. Data Flow sau Phase 1

    Vehicle Catalog [REAL]
          +
    Charger Catalog [REAL]
          +
    Scenario Profile
          +
    Seed
          |
          v
    CatalogBackedScenarioProvider
          |
          v
    Existing ScenarioConfig
          |
          +--> existing simulator / baseline policies
          |
          +--> existing M3 network coordinator
                |
                v
          typed NetworkRecommendationResult

Behavior hiện tại là PURE_SYNTHETIC:

- arrival minute;
- required energy;
- deadline;
- max wait;
- travel time;
- site power cap;
- vehicle mix;
- fault schedule nếu profile sau này thêm fault.

Catalog hardware và vehicle facts được đánh dấu REAL trong catalog provenance. Generated scenario không được gọi là REAL.

## 5. Example Generated Scenario

Profile catalog_smoke tạo:

- 3 station.
- Mỗi station một charger DC_60, mapped thành CCS2 60 kW trong domain hiện tại.
- 6 request.
- Vehicle mix VF5/VF6/VF7/VF8.
- Arrival, energy, deadline và travel time được sinh deterministic từ seed.
- Không có fault event trong profile mặc định.
- Scenario identity được hash từ profile/snapshot/version/seed và generated semantics.

Vehicle battery capacity không được dùng làm required energy. Required energy được sinh độc lập theo profile PURE_SYNTHETIC. Max charge power của request lấy từ vehicle catalog theo CCS2 DC limit.

## 6. Connector Compatibility

Canonical catalog đã support:

- TYPE2_AC
- CCS2_DC
- CHADEMO

Domain hiện tại chỉ có CCS2 và CHADEMO. Vì vậy:

- CCS2_DC -> ConnectorType.CCS2.
- CHADEMO -> ConnectorType.CHADEMO.
- TYPE2_AC -> UnsupportedConnectorMappingError.

Không có silent TYPE2_AC -> CCS2 mapping. catalog_smoke dùng DC_60/CCS2 để chạy được với domain hiện tại. Việc thêm Type 2 vào domain cần một contract change riêng và không nằm trong phase này.

## 7. Tests

Focused Phase 1:

    .\.venv\Scripts\python.exe -m pytest tests\test_data_pipeline -q

Kết quả:

    8 passed in 11.34s

Relevant regression:

    .\.venv\Scripts\python.exe -m pytest tests\test_domain tests\test_simulation tests\test_optimization tests\test_network_offers -q

Kết quả:

    151 passed in 11.50s

    .\.venv\Scripts\python.exe -m pytest tests\test_runtime tests\test_product -q

Kết quả:

    68 passed in 102.28s

Lint/format:

    .\.venv\Scripts\ruff.exe check src\data_pipeline tests\test_data_pipeline
    .\.venv\Scripts\ruff.exe format src\data_pipeline tests\test_data_pipeline

Đã chạy compileall và ruff cho module/test mới. Không chạy toàn bộ repository test suite trong phase này.

## 8. Current Limitations

Chưa triển khai:

- ACN live API/download và raw snapshot.
- ACN normalization hoặc empirical session templates.
- Calibrated arrival/dwell/energy/deadline generation.
- NREL/ElaadNL ingestion.
- OSM snapshot, OSRM routing và cached travel matrix.
- Reliability literature calibration.
- VinUni internal data.
- OCPP/telemetry, streaming, database hoặc realtime.
- CLI orchestration và generated scenario JSON output xuống data/generated/.
- Product/benchmark migration sang CatalogBackedScenarioProvider.

Trong phase này:

- Behavior vẫn PURE_SYNTHETIC.
- Travel matrix vẫn synthetic deterministic.
- Site power cap vẫn profile-controlled PURE_SYNTHETIC.
- Vehicle/charger catalog là curated normalized facts, chưa có web scraper.
- Product fixture và legacy test fixtures vẫn giữ nguyên.
- M5.3 không được bật hoặc thay đổi bởi data pipeline.

## 9. Next Phase

Thứ tự đề xuất:

1. DATA-09: downloader/manifest cho ACN, giữ raw local và checksum.
2. DATA-10: normalize connectionTime, disconnectTime, doneChargingTime, kWhRequested, kWhDelivered, requestedDeparture và minutesAvailable.
3. DATA-11: quality/missingness report và empirical templates.
4. DATA-12: calibrated workload profile nhưng vẫn output ScenarioConfig hiện tại.
5. DATA-13: offline OSM/OSRM matrix adapter với cached test fixture.
6. DATA-14: reliability/fault profile, không biến literature thành local hazard.
7. DATA-15/16: optional provider injection vào benchmark/Product sau golden regression.

Không bắt đầu ACN hoặc OSM ingestion trong phase hiện tại.
