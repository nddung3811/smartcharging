---
title: "P-036 Data Pipeline Phase 2 ACN Implementation"
description: "ACN ingestion, normalization, empirical templates và calibrated workload"
date: 2026-08-22
status: "approved"
weight: 12
---

## 1. Implemented

Phase này triển khai DATA-09 đến DATA-12:

- ACN snapshot manifest với snapshot ID, source, query/site, retrieval time, record count và SHA-256.
- ACN download adapter dùng URL do caller cung cấp và bearer token đọc từ environment.
- Raw snapshot không overwrite thư mục snapshot đã tồn tại.
- CanonicalChargingSession giữ đúng semantics:
  - connection time;
  - done charging time;
  - physical disconnect time;
  - requested energy;
  - delivered energy;
  - requested departure;
  - minutes available.
- Timestamp parser yêu cầu timezone-aware datetime và giữ original timestamp strings.
- Normalization và explicit quality flags cho missing/anomaly.
- Quality report JSON/Markdown.
- Normalized session JSONL output.
- Derived physical dwell = disconnect - connection.
- Empirical joint template giữ cùng observation cho arrival, dwell, deadline window và requested energy.
- Fallback deadline theo minutesAvailable khi requestedDeparture thiếu.
- Profile acn_calibrated_smoke với CALIBRATED_SYNTHETIC behavior.
- CatalogBackedScenarioProvider được mở rộng để consume empirical session template.
- Generated workload có request lineage về template/source session ID.
- Required energy không lấy từ battery capacity và không silently clamp khi vượt physical capacity; provider chọn observation phù hợp với vehicle capacity.
- Calibrated ScenarioConfig chạy qua existing simulator và M3 network coordinator.
- catalog_smoke Phase 1 vẫn giữ nguyên.

Không rewrite simulator, optimizer, verifier, runtime, network offers, Product hoặc Agent.

## 2. ACN Source Access

Live ACN download **chưa được chạy trong environment này**. Không có claim rằng ACN API access đã thành công.

Adapter đã implement:

- URL endpoint do caller cung cấp;
- optional bearer token từ ACN_API_TOKEN;
- immutable output root/data/raw/charging_sessions/acn/<snapshot_id>;
- snapshot manifest;
- SHA-256 checksum;
- refusal khi snapshot directory đã có dữ liệu.

Tests dùng recorded minimal fixture tại tests/fixtures/acn/minimal_sessions.jsonl. Fixture chỉ dùng để test parser/normalizer/template/integration; không được coi là ACN production dump và không chứng minh live ACN availability.

## 3. Raw Data Flow

    ACN official endpoint/client
          |
          v
    download_acn_snapshot(url, snapshot_id, ...)
          |
          +--> data/raw/charging_sessions/acn/<snapshot_id>/records.json
          +--> snapshot_manifest.json
          |
          v
    load_raw_records
          |
          v
    normalize_acn_records
          |
          v
    CanonicalChargingSession
          |
          +--> normalized sessions JSONL
          +--> quality.json / quality.md
          |
          v
    build_empirical_session_template
          |
          v
    CatalogBackedScenarioProvider
          |
          v
    Existing ScenarioConfig -> Simulator / M3

data/raw remains gitignored. No raw ACN data was added to the repository.

## 4. Normalized Schema

CanonicalChargingSession contains:

- session_id;
- site_id and station_id as optional strings;
- connection_time;
- disconnect_time optional;
- done_charging_time optional;
- kwh_requested optional;
- kwh_delivered optional;
- requested_departure optional;
- minutes_available optional;
- ProvenanceRecord;
- quality_flags;
- original_timestamps sidecar.

All timestamp values are timezone-aware. Missing values remain None. No sentinel 0, -1 or UNKNOWN string is injected.

The implementation keeps:

    connection_time != done_charging_time != disconnect_time

when the source provides different values.

It also keeps:

    kwh_delivered != kwh_requested

and never maps battery capacity to required energy.

## 5. Quality / Missingness Results

The recorded minimal fixture contains 4 records. The normalization quality report is designed to emit:

- total_sessions;
- missing kwhRequested;
- missing kwhDelivered;
- missing requestedDeparture;
- missing minutesAvailable;
- missing doneChargingTime;
- invalid timestamp order;
- non-positive energy;
- duplicate session IDs;
- missing connection time;
- usable-for-arrival count;
- usable-for-dwell count;
- usable-for-energy count;
- usable-for-deadline count;
- usable-for-joint-template count.

For the checked-in fixture:

- total sessions: 4;
- missing kwhRequested: 1;
- missing doneChargingTime: 1;
- invalid timestamp order: 1;
- usable for dwell: 3;
- usable for joint template: 2;
- no record is silently repaired.

A session with missing kwhRequested is still usable for dwell analysis. A session with invalid timestamp order is retained with INVALID_TIMESTAMP_ORDER but excluded from dwell and joint-template calibration.

## 6. Derived Session Features

Implemented deterministic derivation:

    physical_dwell_minutes
      = disconnect_time - connection_time

It returns None when disconnect is missing or timestamp order is invalid.

The template uses requested departure when available:

    requested_departure - connection_time

Otherwise it uses minutesAvailable. It does not use physical disconnect as user deadline and does not use doneChargingTime as physical departure.

The current template observation contains:

- source session ID;
- arrival minute-of-day;
- physical dwell minutes;
- requested available minutes;
- requested energy kWh.

All observations in the template retain REAL source provenance. New requests sampled from the template are CALIBRATED_SYNTHETIC.

## 7. Empirical Template Design

The implementation uses empirical joint resampling, not independent Gaussian/Poisson marginals.

Only records satisfying all of these are included:

- valid connection and disconnect;
- valid timestamp order;
- positive kWhRequested;
- requestedDeparture or minutesAvailable available.

The selected observation supplies arrival, requested energy and deadline window together. This preserves correlation among those fields. Dwell is retained in the template for calibration/reporting even though the current EVRequest domain does not contain a dwell field.

The current template ID is acn_caltech_smoke_v1. It is built from the recorded fixture for tests. A production ACN template must use an official downloaded snapshot and a new snapshot/template identity.

## 8. Generated Workload

The new profile is acn_calibrated_smoke:

- behavior provenance: CALIBRATED_SYNTHETIC;
- behavior source: ACN;
- template ID: acn_caltech_smoke_v1;
- vehicle and charger catalogs remain REAL curated facts;
- station topology, site cap, origin, travel matrix and station count remain Phase 2 profile assumptions.

CatalogBackedScenarioProvider chooses:

1. vehicle with vehicle_rng;
2. compatible empirical observation with session_rng;
3. origin with origin_rng;
4. deterministic travel values with travel_rng.

If the sampled requested energy exceeds the selected vehicle physical capacity, that observation is excluded for that vehicle. It is not silently clamped. If no compatible observation exists, generation fails explicitly.

ScenarioManifest provenance now marks arrival, required energy and deadline as CALIBRATED_SYNTHETIC for this profile. Each generated request contains sidecar lineage with:

- behavior source;
- template ID;
- normalized source session ID.

## 9. Provenance / Lineage

Example:

    ACN kWhRequested
      -> normalized CanonicalChargingSession
      -> empirical template observation
      -> session_rng sample
      -> EVRequest.required_energy_kwh

The source session remains REAL. The generated request is CALIBRATED_SYNTHETIC.

Example manifest lineage:

    request_id
      -> template_id: acn_caltech_smoke_v1
      -> source_session_id: acn-001 or acn-003
      -> behavior_source: ACN

No large provenance object was added to EVRequest, Station or Charger. ScenarioManifest carries field-level provenance and request-level lineage.

## 10. Simulator Integration

Test flow:

    recorded normalized fixture
      -> empirical template
      -> acn_calibrated_smoke profile
      -> CatalogBackedScenarioProvider
      -> existing ScenarioConfig
      -> existing run_scenario

The generated ScenarioConfig is accepted by the existing simulator. Existing M1 transitions and metrics remain unchanged. No ACN-specific schema reaches src/simulation/runner.py.

## 11. M3 Integration

The Phase 2 integration test builds a NetworkSnapshotInput from the generated ScenarioConfig and calls the existing M3 entry point recommend_initial_network.

The test asserts a typed offer result whose status is one of:

- VERIFIED_FEASIBLE;
- PROVEN_INFEASIBLE;
- UNRESOLVED.

It does not force every request to be feasible and does not bypass verification. The existing station optimizer/verifier path remains responsible for the result.

## 12. Tests

Focused Phase 2/data pipeline:

    .\.venv\Scripts\python.exe -m pytest tests\test_data_pipeline -q

Result:

    14 passed in 9.24s

Relevant regression:

    .\.venv\Scripts\python.exe -m pytest tests\test_domain tests\test_simulation tests\test_optimization tests\test_network_offers tests\test_runtime tests\test_product -q

Result:

    219 passed in 111.57s

Ruff:

    .\.venv\Scripts\ruff.exe check --fix src\data_pipeline tests\test_data_pipeline
    .\.venv\Scripts\ruff.exe format src\data_pipeline tests\test_data_pipeline

Result: passed after formatting.

The focused tests include normalization, quality report writing, missingness, semantic separation of timestamps/energy, empirical template filtering, calibrated generation, deterministic identity, simulator integration and M3 integration.

No full repository test suite was run.

## 13. Remaining Synthetic Fields

The following remain PURE_SYNTHETIC or profile-controlled:

- station topology;
- site power cap;
- driver origin;
- travel time;
- station preference;
- fault timing;
- recovery;
- request count and station count;
- ACN fixture itself when used in tests.

Vehicle and charger catalog records are curated REAL facts according to their manifest. ACN-derived generated behavior is CALIBRATED_SYNTHETIC, not REAL.

No NREL, JPL, ElaadNL, OSM, OSRM, reliability, VinUni internal, OCPP or telemetry data was integrated.

## 14. Files Added or Modified

Added:

- src/data_pipeline/adapters/acn.py;
- src/data_pipeline/adapters/__init__.py;
- src/data_pipeline/templates.py;
- tests/fixtures/acn/minimal_sessions.jsonl;
- tests/test_data_pipeline/test_acn_phase2.py;
- tests/test_data_pipeline/test_phase2_integration.py;
- docs/plans/DATA_PIPELINE_PHASE2_ACN_IMPLEMENTATION.md.

Modified:

- src/data_pipeline/contracts.py;
- src/data_pipeline/profiles.py;
- src/data_pipeline/scenario_generator.py;
- src/data_pipeline/manifests.py;
- src/data_pipeline/__init__.py;
- data/manifests/profiles.json.

No raw ACN file was added under data/raw.

## 15. Next Phase

Recommended next work:

1. DATA-13: OSM/OSRM offline snapshot and cached travel matrix.
2. DATA-14: reliability evidence and seeded fault profile.

ACN live source governance, NREL/JPL/ElaadNL validation and VinUni internal data can follow after the offline normalization/template contract is reviewed.

OSM/OSRM and reliability calibration were not implemented in this phase.
