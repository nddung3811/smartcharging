---
title: "P-036 Data Pipeline Phase 3: OSM/OSRM Implementation"
description: "Offline OSM/OSRM travel matrix, cache, provenance và scenario integration"
date: 2026-08-22
status: "approved"
weight: 13
---

## 1. Implemented

Phase 3 bổ sung travel-data lane offline, không thay đổi business logic của Simulator, Optimizer, Verifier, Runtime hoặc Network Offers.

```text
Coordinate catalog / OSM snapshot metadata
        ↓
Recorded hoặc offline OSRM Table response
        ↓
CanonicalTravelTimeMatrix
        ↓
CachedTravelMatrixProvider
        ↓
Existing TravelTimeMatrix (integer minutes)
        ↓
Existing ScenarioConfig
        ↓
Simulator / M3
```

Đã thêm `CoordinateRecord`, `CoordinateCatalog`, `OSMSnapshotManifest`, `OSRMConfig`, `OSRMClient`, canonical travel matrix, cache provider và profile `acn_osrm_smoke`.

## 2. OSM Snapshot Strategy

Chưa tải live OSM trong môi trường hiện tại. `record_osm_snapshot()` kiểm tra PBF bằng SHA-256, copy vào snapshot directory không ghi đè và ghi `manifest.json`.

Raw PBF dự kiến nằm tại:

```text
data/raw/osm/<snapshot_id>/source.pbf
```

`data/raw/` vẫn bị gitignore. Không có PBF hoặc OSRM graph lớn được commit. Test dùng coordinate fixture nhỏ, không tuyên bố đó là inventory chính xác của VinUni.

## 3. Coordinate Model

Coordinates dùng WGS84 với validation `latitude ∈ [-90, 90]` và `longitude ∈ [-180, 180]`. Coordinates nằm ngoài `Station` và `EVRequest` domain objects.

Trong fixture Phase 3, station/origin coordinates là fixture có kiểm soát. Nếu được sinh từ scenario thì provenance là `PURE_SYNTHETIC`; OSM road snapshot là `REAL`; route duration do OSRM tính là `DERIVED`.

## 4. OSRM Integration

`OSRMClient.table()` gọi Table API ở preparation time, không phải trong request path của Product, Simulator hay M3. Endpoint lấy từ:

```text
OSRM_BASE_URL           # default example: http://localhost:5000
OSRM_ROUTING_PROFILE    # default: driving
OSRM_TIMEOUT_SECONDS    # default: 10.0
```

Response parser yêu cầu `code == "Ok"`, kiểm tra kích thước ma trận và reject `null` duration bằng `MissingTravelPairError`. HTTP failure/timeout không bị biến thành route unreachable.

OSRM duration là static road-network-derived duration, không phải observed traffic time. Phase này không thêm congestion multiplier giả.

## 5. Travel Matrix Contract

Canonical matrix lưu `matrix_id`, `osm_snapshot_id`, routing engine/version/profile, `generated_at`, origin/station IDs, distance, duration, provenance và quality flags.

Domain hiện tại chỉ cần integer minutes. Policy chuyển đổi deterministic:

```text
travel_minutes = ceil(travel_seconds / 60)
```

Không truncate và không thay missing pair bằng `0`, `999` hoặc random value. Matrix phải rectangular và complete cho toàn bộ origin × station được yêu cầu.

## 6. Cache Strategy

`write_travel_matrix_cache()` ghi JSON nhỏ, còn `load_travel_matrix_cache()` đọc lại canonical matrix.

Matrix identity được hash bằng SHA-256 từ:

```text
osm_snapshot_id
routing_engine_version
routing_profile
sorted origin coordinates
sorted station coordinates
```

Khi coordinate set thay đổi, identity phải thay đổi. Cache lớn/raw routing artifacts không commit.

## 7. Provenance

Matrix có `provenance_type = DERIVED`, `source_type = OSRM_TABLE`, source name, OSM snapshot ID, OSRM version và transformation metadata. Scenario manifest ghi `travel_time = DERIVED`.

ACN behavior vẫn là `CALIBRATED_SYNTHETIC`; hai provenance không bị trộn thành `REAL`.

## 8. Scenario Integration

`CatalogBackedScenarioProvider` được mở rộng bằng `TravelMatrixProvider`:

- `catalog_smoke`: `SyntheticTravelMatrixProvider`, giữ nguyên behavior.
- `acn_calibrated_smoke`: ACN behavior + synthetic travel, giữ backward compatibility.
- `acn_osrm_smoke`: ACN behavior + `CachedTravelMatrixProvider`, travel provenance `DERIVED`.

Provider vẫn trả existing `ScenarioConfig`, không tạo simulation config mới. Profile OSRM yêu cầu matrix ID tương ứng với profile để tránh feed nhầm cache.

## 9. Simulator / M3 Integration

Integration test chạy flow:

```text
recorded OSRM response
    → canonical matrix
    → domain TravelTimeMatrix
    → acn_osrm_smoke ScenarioConfig
    → run_scenario()
    → recommend_initial_network()
```

M3 chỉ nhận `StationTravelTime` lấy từ `TravelTimeMatrix`; không biết OSRM response schema. Verifier vẫn chạy thông qua M3 coordinator.

## 10. Rerouting Integration

Không sửa rerouting implementation. Rerouting tiếp tục nhận `TravelTimeMatrix` qua ScenarioConfig/network request. Vì vậy matrix OSRM có thể được dùng cho reroute khi caller cấp profile/cache này; fault timing và recovery vẫn là synthetic runtime state.

Product hardcoded matrix chưa được migrate trong phase này để giữ regression. Product migration là phase riêng.

## 11. Tests

Đã chạy:

```text
.\.venv\Scripts\ruff.exe check src\data_pipeline tests\test_data_pipeline
# passed

.\.venv\Scripts\python.exe -m pytest tests\test_data_pipeline -q
# 21 passed
```

Coverage gồm coordinate/OSM manifest contract, OSRM Table parser, unreachable route, seconds-to-minutes ceiling, completeness, cache round-trip, deterministic provider, provenance và Simulator/M3 integration. Không test nào gọi live OSRM.

## 12. Existing Regression

Các suite Phase 2 đã pass trước khi Phase 3 mở rộng additive:

```text
tests/test_data_pipeline: 14 passed (Phase 2 baseline)
domain/simulation/optimization/network_offers/runtime/product: 219 passed
```

Phase 3 không sửa các consumer business module. Các suite regression này cần được chạy lại trong CI/review sau khi merge.

## 13. Remaining Synthetic Data

Trong `acn_osrm_smoke`, các thành phần sau vẫn synthetic hoặc runtime-derived:

```text
driver origin coordinate fixture       PURE_SYNTHETIC
station topology/archetype             PURE_SYNTHETIC
site power cap                         PURE_SYNTHETIC
station preference                     PURE_SYNTHETIC
fault timing/recovery                  PURE_SYNTHETIC / runtime-generated
traffic/congestion                     chưa mô phỏng
```

Vehicle và charger catalog vẫn `REAL`; ACN request behavior vẫn `CALIBRATED_SYNTHETIC`.

## 14. Limitations

- Live OSM download chưa chạy trong môi trường hiện tại.
- Live OSRM service chưa được dùng trong test; adapter dùng endpoint cấu hình được.
- OSRM duration không phải traffic-observed duration.
- OSM coverage không chứng minh station inventory hoặc operational status chính xác của VinUni.
- Profile OSRM hiện dùng recorded coordinate/response fixture.
- Product demo vẫn dùng travel matrix hardcoded.
- Chưa có distance-aware optimization; distance chỉ nằm ở canonical/cache metadata.

## 15. Files Added / Modified

### Added

```text
src/data_pipeline/geography.py
src/data_pipeline/travel.py
src/data_pipeline/adapters/osm.py
src/data_pipeline/adapters/osrm.py
tests/fixtures/osrm/table_response.json
tests/test_data_pipeline/test_phase3_travel.py
tests/test_data_pipeline/test_phase3_integration.py
docs/plans/DATA_PIPELINE_PHASE3_OSM_OSRM_IMPLEMENTATION.md
```

### Modified

```text
src/data_pipeline/profiles.py
src/data_pipeline/scenario_generator.py
src/data_pipeline/__init__.py
src/data_pipeline/adapters/__init__.py
data/manifests/profiles.json
```

Không sửa `src/simulation`, `src/optimization`, `src/runtime` hoặc `src/network_offers`.

## 16. Next Phase

Phase tiếp theo nên là **Reliability / Fault Calibration**. Không triển khai phase đó trong lượt này. Live OSM acquisition và Product migration chỉ nên làm sau khi snapshot/license/configuration được review.
