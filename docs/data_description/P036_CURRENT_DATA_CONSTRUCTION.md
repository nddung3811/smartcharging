---
title: "P-036 Current Data Construction and Provenance"
description: "Mô tả cách P-036 xây dựng dữ liệu, scenario, provenance và benchmark artifacts"
date: 2026-08-22
status: "approved"
weight: 1
---

## 1. Data Flow Tổng Thể

Flow thực tế của các profile data-pipeline-backed:

```text
Curated catalogs / recorded fixtures / manifests
        ↓
Canonical data contracts
        ↓
ScenarioProfile
        ↓
CatalogBackedScenarioProvider
        ↓
Existing ScenarioConfig
        ↓
Simulator + M3 comparison
        ↓
Raw benchmark records
        ↓
Aggregated benchmark results
```

| Bước | Implementation thực tế |
|---|---|
| Canonical contracts | `src/data_pipeline/contracts.py` |
| Vehicle/charger catalog | `src/data_pipeline/catalogs/vehicle.py`, `src/data_pipeline/catalogs/charger.py` |
| Profile configuration | `data/manifests/profiles.json` |
| ACN normalization | `src/data_pipeline/adapters/acn.py` |
| Empirical templates | `src/data_pipeline/templates.py` |
| OSRM matrix parsing | `src/data_pipeline/travel.py` |
| Offline composition | `src/data_pipeline/consumer_scenarios.py` |
| Scenario generation | `src/data_pipeline/scenario_generator.py` |
| Canonical to domain mapping | `src/data_pipeline/domain_mapping.py` |
| Domain boundary | `src/domain/scenario.py` |
| Benchmark materialization | `src/evaluation/benchmark.py` |
| Official artifacts | `data/generated/benchmark/official_benchmark_v1/` |

`Simulator`, optimizer và M3 chỉ nhận `ScenarioConfig`. Chúng không đọc ACN, OSRM, catalog hay reliability manifest trực tiếp.

## 2. Inventory Toàn Bộ Data

| Data domain | Field chính | Nguồn ban đầu | Cách xử lý/sinh | Provenance | File lưu trữ | Consumer |
|---|---|---|---|---|---|---|
| Vehicle | model, battery, AC/DC max power, connectors | Curated VinFast specs | Catalog lookup, seeded selection | `REAL` catalog fact | `src/data_pipeline/catalogs/vehicle.py` | Request mapper |
| Station | ID, site cap, chargers | Scenario profile | Tạo `station-001...` | `PURE_SYNTHETIC` topology | Generated config | Simulator/M3 |
| Charger | ID, connector, power, status | Charger catalog + synthetic station | Catalog hardware gắn vào station | Hardware `REAL`; placement synthetic | Charger catalog, generated config | Simulator/M3 |
| Site cap | `site_power_cap_kw` | Profile constant | Copy vào từng station | `PURE_SYNTHETIC` | `data/manifests/profiles.json` | Optimizer/verifier |
| Connector | Type2, CCS2, CHAdeMO | Catalog/domain | Explicit mapping | Catalog fact hoặc synthetic legacy | Catalog/config | Compatibility checks |
| Charging request | ID, energy, power, time, origin | ACN template + vehicle + profile | Seeded composition | Mixed | Generated config | Simulator/M3 |
| Arrival | minute | ACN connection time hoặc RNG | Joint resampling/random | Calibrated hoặc pure synthetic | Workload | Simulator |
| Required energy | kWh | ACN `kWhRequested` hoặc RNG | Joint resampling/uniform | Calibrated hoặc pure synthetic | Workload | Scheduling |
| Deadline | minute | ACN requested availability | arrival + availability | `CALIBRATED_SYNTHETIC` | Workload | Verifier |
| Maximum wait | minutes | Profile constant, hiện là 30 | Direct copy | `PURE_SYNTHETIC` | Workload | Evaluation |
| Driver origin | `origin-001...` | Scenario generator | `origin_rng` | `PURE_SYNTHETIC` | Workload | Travel lookup |
| Travel | integer minutes | Recorded OSRM response hoặc RNG | `ceil(seconds / 60)` | `DERIVED` hoặc pure synthetic | Travel matrix | M3/reroute |
| Fault | charger, station, minute | Reliability taxonomy + RNG | Existing-resource selection | Mixed | ScenarioConfig + sidecar | Runtime/simulator |
| Recovery | charger, minute | Fixed profile duration | fault minute + 60 | `PURE_SYNTHETIC` | ScenarioConfig | Runtime |
| Acceptance | request to bool | Benchmark control | `Random(config.seed)` tại p=0.5 | `PURE_SYNTHETIC` | Raw benchmark record | Four-policy comparison |
| Runtime state | statuses, sessions, delivered/remaining energy | Scenario + policy transitions | Simulator/runtime evolution | Derived runtime outcome | In memory/results | M3/Product |
| Benchmark result | statuses, waits, violations | Policy execution | Aggregation | `DERIVED` | CSV/JSON artifacts | Reports |

## 3. Dữ Liệu Trạm Sạc

### 3.1 Profile-backed scenarios

Các profile `catalog_smoke`, `acn_calibrated_smoke`, `acn_osrm_smoke` và `acn_osrm_fault_smoke` đều cấu hình:

- 3 stations;
- 1 charger/station;
- charger catalog ID `DC_60`;
- charger power 60 kW;
- connector CCS2;
- site cap 60 kW/station;
- 6 requests.

Station và charger ID được tạo theo cấu trúc:

```text
station-001
  └── station-001-DC_60
station-002
  └── station-002-DC_60
station-003
  └── station-003-DC_60
```

ID station được tạo trong `CatalogBackedScenarioProvider.generate()`. Charger ID được tạo trong `map_station()` bằng `{station_id}-{charger_catalog_id}`.

Charger power không random trong đường profile-backed. Catalog hiện có:

| Catalog ID | Rated power | Connector |
|---|---:|---|
| AC_11 | 11 kW | Type2 AC |
| DC_30 | 30 kW | CCS2 |
| DC_60 | 60 kW | CCS2 |
| DC_150 | 150 kW | CCS2 |
| DC_300 | 300 kW | CCS2 |

`site_power_cap_kw=60` là profile control. Nó không được đọc từ VinUni và không được suy từ tổng charger power, dù trong profile hiện tại hai số tình cờ bằng nhau.

### 3.2 CONGESTION legacy

Family CONGESTION dùng builder riêng trong `src/evaluation/benchmark.py`:

- 3 stations;
- 2 chargers/station;
- 50 kW/charger;
- 100 kW site cap;
- connector CCS2/CHAdeMO được chọn bằng `Random(seed)`.

Đây là hardware/topology `PURE_SYNTHETIC`, không dùng charger catalog.

### 3.3 Ví dụ seed 1

| Family | Station topology |
|---|---|
| NORMAL | 3 x `DC_60`, CCS2, 60 kW charger, 60 kW site cap |
| CONGESTION | 3 stations x 2 chargers, 50 kW mỗi charger, 100 kW cap |
| FAULT_RECOVERY | Giống NORMAL; `station-001-DC_60` fault tại phút 522 |

CONGESTION seed 1 có:

- `station-001`: 2 CCS2;
- `station-002`: 1 CHAdeMO, 1 CCS2;
- `station-003`: 2 CHAdeMO.

**Kết luận về station:** đây không phải inventory trạm VinUni thật. ID, số trạm, số charger và topology là scenario construction. Chỉ mức công suất/connector của `DC_60` trong đường catalog-backed được lấy từ curated hardware catalog.

`Station` domain hiện không có latitude/longitude.

## 4. Charging Request

Request profile-backed được sinh trong `CatalogBackedScenarioProvider.generate()`:

| Field | Cách sinh |
|---|---|
| Request ID | `{profile_id}-request-{001..006}` |
| Vehicle | Seeded choice từ VF5/VF6/VF7/VF8 |
| Connector requirement | Generator hiện yêu cầu CCS2 DC |
| Max charging power | Max DC power của vehicle catalog |
| Arrival | ACN template hoặc synthetic RNG |
| Required energy | ACN `kWhRequested` hoặc uniform profile range |
| Deadline | arrival + requested available time |
| Max waiting | Profile constant, 30 phút |
| Origin | Seeded `origin-001..003` |

Max request power có thể lớn hơn charger power. Ví dụ VF8 request có `max_charge_power_kw=149`, trong khi charger là 60 kW. Đây là giới hạn của xe; công suất vật lý thực tế sau đó bị giới hạn bởi charger và site constraints.

Vehicle catalog hiện có:

| Vehicle | Published battery | Usable battery | Max AC | Max DC |
|---|---:|---:|---:|---:|
| VF5 | 37.23 kWh | 37.23 kWh | 6.6 kW | 50 kW |
| VF6 Plus | 59.60 kWh | `None` | 7.2 kW | 100 kW |
| VF7 Eco | 59.60 kWh | `None` | 7.2 kW | 110 kW |
| VF8 Standard | 87.70 kWh | `None` | 11 kW | 149 kW |

Phân biệt bắt buộc:

- **Battery capacity:** giới hạn vật lý từ vehicle catalog.
- **Required energy:** nhu cầu của một lần sạc, lấy từ `kWhRequested` hoặc synthetic range.
- **Delivered energy:** năng lượng thực tế đã giao trong ACN/runtime.

Generator chỉ dùng battery capacity để loại pairing template/vehicle không khả thi; không dùng capacity làm demand và không silently clamp.

## 5. ACN-Calibrated Behavior

Fixture thực tế đang được consumer dùng là `data/demo/acn/minimal_sessions.jsonl`, không phải live ACN API dump.

Nó có 4 records:

- `acn-001`: requested 20 kWh, delivered 18 kWh;
- `acn-002`: thiếu requested energy và done-charging time;
- `acn-003`: requested 30 kWh, delivered 28 kWh;
- `acn-004`: intentionally invalid timestamp order.

Normalizer:

- parse timezone-aware timestamps;
- giữ connection/disconnect/done/departure riêng;
- giữ missing là `None`;
- gắn quality flags cho missingness/anomaly;
- không sửa anomaly để làm timestamps giống nhau.

Joint template chỉ nhận session có valid connection/disconnect order, positive `kWhRequested`, cùng requested departure hoặc `minutesAvailable`.

Với fixture hiện tại, hai observation hữu dụng chính là:

| Session | Arrival | Physical dwell | Requested availability | Required energy |
|---|---:|---:|---:|---:|
| acn-001 | 480 | 120 min | 150 min | 20 kWh |
| acn-003 | 540 | 180 min | 150 min | 30 kWh |

Template giữ cả tuple làm một observation, thay vì sample arrival, dwell và energy độc lập. Generated `EVRequest` chỉ materialize arrival, required energy và deadline. Physical dwell vẫn nằm trong template sidecar vì domain `EVRequest` chưa có dwell field.

Request mới là `CALIBRATED_SYNTHETIC` vì:

- nó là một request mới;
- vehicle và origin được chọn lại;
- session observation được bootstrap/resample;
- nó không phải replay nguyên một ACN session.

Các field vẫn hoàn toàn synthetic gồm station topology, station count, site cap, origin, max wait, exact fault timing, recovery duration và acceptance decision.

## 6. Travel Data

Profile-backed NORMAL/FAULT sử dụng recorded OSRM response tại `data/demo/osrm/table_response.json`. Consumer đọc fixture này trong `src/data_pipeline/consumer_scenarios.py`.

Conversion sang domain:

```python
travel_minutes = ceil(travel_seconds / 60)
```

Seed không thay đổi cached matrix. Matrix dùng trong official profile-backed benchmark là:

| Origin | station-001 | station-002 | station-003 |
|---|---:|---:|---:|
| origin-001 | 0 | 11 | 20 |
| origin-002 | 11 | 0 | 31 |
| origin-003 | 21 | 30 | 0 |

Có một hạn chế lineage quan trọng: current official builder không truyền station/origin coordinates vào `build_osrm_matrix`. `ScenarioConfig` cũng không lưu coordinates. Vì vậy benchmark có recorded route durations nhưng không chứa bằng chứng tọa độ trạm thực hay OSM PBF tương ứng.

Travel được gọi là `DERIVED` vì nó là static route-engine duration, không phải thời gian lái xe quan sát thực tế và không có live traffic.

CONGESTION không dùng OSRM. Nó dùng `Random(seed).randint(5, 30)` và do đó là `PURE_SYNTHETIC`.

## 7. Fault Và Recovery

Profile fault trong `data/manifests/fault_profiles.json`:

```text
fault_count              1
fault_mode               POWER_DELIVERY_FAILURE
severity                 SERVICE_BLOCKING
fault window             minute 500..540
recovery duration        60 minutes
collision policy         FORBID_OVERLAP
```

Category/severity dựa trên public reliability taxonomy metadata trong `data/manifests/reliability_sources.json`. Nguồn này nói rõ không phải VinUni-specific failure distribution và không thiết lập hazard rate.

Fault generator:

- derive RNG seed bằng SHA-256 từ scenario seed + fault profile;
- chọn target bằng `rng.sample()` từ charger đang tồn tại;
- chọn minute bằng `rng.randint(500, 540)`;
- recovery = fault minute + 60;
- tạo deterministic fault schedule identity.

Provenance:

- category/severity: `CALIBRATED_SYNTHETIC`;
- exact count/time: `PURE_SYNTHETIC`;
- recovery 60 phút: `PURE_SYNTHETIC` sensitivity control.

Trong benchmark, scenario được generate một lần/seed rồi cùng `ScenarioConfig` và fault schedule được dùng cho cả bốn policies.

## 8. Profile Comparison

| Profile/Family | Stations | Chargers | Requests | Behavior | Travel | Fault | Site cap | Mục đích |
|---|---:|---:|---:|---|---|---|---|---|
| catalog_smoke | 3 | 3 | 6 | Pure synthetic | Pure synthetic | Không | 60 synthetic | Phase 1 smoke |
| acn_calibrated_smoke | 3 | 3 | 6 | ACN calibrated | Pure synthetic | Không | 60 synthetic | Phase 2 smoke |
| acn_osrm_smoke | 3 | 3 | 6 | ACN calibrated | OSRM derived | Không | 60 synthetic | Phase 3 smoke |
| acn_osrm_fault_smoke | 3 | 3 | 6 | ACN calibrated | OSRM derived | 1 seeded | 60 synthetic | Phase 4 smoke |
| NORMAL official | 3 | 3 | 6 | ACN calibrated | OSRM derived | Không | 60 synthetic | Normal family |
| CONGESTION official | 3 | 6 | 6 | Pure synthetic | Pure synthetic | Không | 100 synthetic | Uneven origin/load |
| FAULT_RECOVERY official | 3 | 3 | 6 | ACN calibrated | OSRM derived | 1 + recovery | 60 synthetic | Fault comparison |

Official benchmark dùng 10 seeds/family, tổng cộng 30 instances và 120 policy-runs.

## 9. Determinism

Scenario identity hash bao gồm:

```text
dataset_snapshot_id
generator_version
profile_id
scenario_name
seed
stations
workload
travel matrix
```

Implementation dùng SHA-256.

| Stream | Dùng cho |
|---|---|
| `vehicle_rng` | Vehicle selection |
| `session_rng` | ACN observation hoặc synthetic arrival/energy |
| `origin_rng` | Origin assignment |
| `travel_rng` | Synthetic travel profiles |
| Fault RNG riêng | SHA-256 seed + fault profile |

`preference_rng` không tồn tại trong generator hiện tại. Preference được biểu diễn gián tiếp qua origin/travel.

Không tìm thấy Python `hash()` dùng cho scenario-critical identity. Generator, fault schedule và benchmark identity đều dùng SHA-256. Legacy CONGESTION dùng `Random(seed)`, vẫn deterministic nhưng không dùng named streams.

## 10. Raw Benchmark Artifacts

| File | Nội dung |
|---|---|
| `manifest.json` | Frozen experiment design, commit, policies, seeds, profiles, settings, source hashes |
| `execution_status.json` | Completion counts, failures, validation, durations, artifact hashes |
| `runs.csv` | 120 policy-run rows; config JSON, acceptance, identities, metrics |
| `summary.csv` | Aggregate toàn benchmark theo policy |
| `family_summary.csv` | Aggregate theo family + policy |
| `paired_comparison.csv` | P-036 vs từng baseline theo paired seeds |
| `raw/*/benchmark.json` | Full family report, canonical configs, runs, metrics |
| `raw/*/benchmark.csv` | Flattened policy-run records; canonical config embedded |

Các file chứa đầy đủ station, charger, request, travel, fault/recovery và metrics là:

- `raw/*/benchmark.json`;
- `raw/*/benchmark.csv` qua `canonical_config_json`;
- combined `runs.csv`.

`manifest.json` không chứa full scenario domain data. Summary files không chứa stations/requests/travel.

## 11. Field-Level Provenance

| Field | Cách lấy/sinh | Provenance đúng |
|---|---|---|
| Vehicle max power | Curated VinFast catalog | `REAL` catalog fact |
| Charger power | Curated hardware catalog trong profile-backed | `REAL` catalog fact |
| Station topology | Generator tạo 3 station IDs | `PURE_SYNTHETIC` |
| Charger placement/count | Một `DC_60` gắn vào mỗi synthetic station | `PURE_SYNTHETIC` |
| Site cap | Profile constant 60/legacy 100 | `PURE_SYNTHETIC` |
| Arrival | Resample ACN observation | `CALIBRATED_SYNTHETIC` |
| Required energy | Resample ACN `kWhRequested` | `CALIBRATED_SYNTHETIC` |
| Deadline | Arrival + ACN requested availability | `CALIBRATED_SYNTHETIC` |
| Maximum wait | Constant 30 | `PURE_SYNTHETIC` |
| Origin ID | `origin_rng` hoặc forced `origin-001` | `PURE_SYNTHETIC` |
| Travel time | Recorded OSRM duration to ceil minutes | `DERIVED` |
| CONGESTION travel | Random 5-30 | `PURE_SYNTHETIC` |
| Fault category | Literature-bounded taxonomy | `CALIBRATED_SYNTHETIC` |
| Fault time/count | Seeded scenario control | `PURE_SYNTHETIC` |
| Recovery | Fixed 60-minute sensitivity | `PURE_SYNTHETIC` |
| Acceptance | Shared seeded Bernoulli decision | `PURE_SYNTHETIC` |
| Runtime result | Simulator/policy transitions | `DERIVED`, not field-tagged |

## 12. Những Gì Chưa Phải Dữ Liệu Thật

| Dữ liệu | Trạng thái |
|---|---|
| VinUni station inventory thật | **Không có** |
| VinUni charger inventory thật | **Không có** |
| VinUni site power cap thật | **Không có** |
| Historical VinUni sessions | **Không có** |
| VinUni driver origins | **Không có** |
| Live OCPP telemetry | **Không có** |
| Observed traffic/travel time | **Không có** |
| Real charger fault event logs | **Không có** |
| Local failure/recovery distribution | **Không có** |
| Actual VinUni station coordinates | **Không được materialize trong official config** |
| ACN live snapshot | **Không dùng; benchmark dùng 4-row recorded fixture** |
| OSM PBF trong benchmark | **Không dùng trực tiếp; chỉ recorded OSRM response** |
| Telemetry replay | Test fixture `PURE_SYNTHETIC`, không nằm trong official policy benchmark |

Phase 6 report xác nhận không có approved VinUni source snapshot.

## 13. Scenario Hoàn Chỉnh: FAULT_RECOVERY Seed 1

Identity:

```text
profile             acn_osrm_fault_smoke
scenario identity   9516f78c16372f0a36045b22c2a0eb084ed42bb57d163585aeac3a835ee3f9c8
config identity     a6e246b35eefa9466a937d981c03039e91294ce3e024197484ad28f05e0aed2b
fault schedule ID   52b5abe1d4c2d9877c95a7a5ef437526e6a1d126b0fa791d8f98dd7bf5644ca0
seed                1
```

Stations:

```text
station-001: site cap 60, station-001-DC_60, CCS2, 60 kW
station-002: site cap 60, station-002-DC_60, CCS2, 60 kW
station-003: site cap 60, station-003-DC_60, CCS2, 60 kW
```

Requests:

| ID suffix | Arrival | Deadline | Energy | Vehicle max DC reflected | Origin |
|---|---:|---:|---:|---:|---|
| 001 | 540 | 690 | 30 | 149 kW | origin-002 |
| 002 | 480 | 630 | 20 | 50 kW | origin-003 |
| 003 | 480 | 630 | 20 | 100 kW | origin-002 |
| 004 | 480 | 630 | 20 | 110 kW | origin-003 |
| 005 | 540 | 690 | 30 | 100 kW | origin-001 |
| 006 | 540 | 690 | 30 | 149 kW | origin-001 |

Travel matrix:

```text
origin-001  -> [0, 11, 20]
origin-002  -> [11, 0, 31]
origin-003  -> [21, 30, 0]

station-001 -> [0, 11, 21]
station-002 -> [11, 0, 31]
station-003 -> [21, 31, 0]
```

Fault/recovery:

```text
fault:
  station-001 / station-001-DC_60
  minute 522

recovery:
  same station/charger
  minute 582
```

Provenance:

- Vehicle/charger limits: catalog `REAL`;
- station topology và site caps: `PURE_SYNTHETIC`;
- arrival/energy/deadline: `CALIBRATED_SYNTHETIC`;
- origin: `PURE_SYNTHETIC`;
- travel: `DERIVED` từ recorded OSRM fixture;
- fault category: `CALIBRATED_SYNTHETIC`;
- exact fault/recovery timing: `PURE_SYNTHETIC`.

Full evidence nằm trong `data/generated/benchmark/official_benchmark_v1/raw/fault_recovery/benchmark.json`.

## 14. Đánh Giá Cuối Cùng

### 14.1 Data hiện tại được xây dựng từ những nguồn nào?

Curated VinFast/V-Green catalog, 4-row ACN demo fixture, recorded OSRM table fixture, public reliability metadata và scenario controls.

### 14.2 Phần nào là REAL?

Chủ yếu là curated vehicle/charger specification facts. ACN fixture records được pipeline xử lý như source observations, nhưng không phải live/production ACN snapshot.

### 14.3 Phần nào là DERIVED?

OSRM durations chuyển thành integer travel minutes; runtime và benchmark outcomes.

### 14.4 Phần nào là CALIBRATED_SYNTHETIC?

ACN-resampled arrival, required energy, deadline; fault category/severity.

### 14.5 Phần nào là PURE_SYNTHETIC?

Station topology, site caps, origins, max wait, request/station counts, acceptance, fault timing/count, recovery duration; toàn bộ CONGESTION input gần như synthetic.

### 14.6 Station hiện tại có phải station thực không?

Không. Chúng là `station-001..003` do generator tạo. Charger rating có catalog grounding nhưng placement và inventory không thực.

### 14.7 Benchmark hiện tại mô phỏng điều gì?

Mạng nhỏ 3 trạm, 6 request, bốn policies, 10 seeds/family, với normal, uneven congestion và deterministic fault/recovery.

### 14.8 Benchmark hiện tại chưa đại diện cho điều gì?

Mạng VinUni thật, local demand distribution, traffic quan sát, actual site caps, real failure rate, live telemetry hoặc production scale.

### 14.9 Muốn chuyển sang dữ liệu VinUni thật cần thay những đầu vào nào?

Cần thay station/charger inventory, site caps, station coordinates, historical sessions/template source, và nếu có thì driver origins cùng actual telemetry/fault source. Các thay đổi nằm ở adapter, manifest, catalog/profile và prepared data artifacts.

### 14.10 Business logic nào không cần sửa?

Nếu canonical/domain contract được giữ nguyên thì `ScenarioConfig`, Simulator, optimizer, verifier, network coordinator, runtime và Agent/Product consumption path không cần đổi business logic. VinUni inventory mới chỉ cần được map thành existing `Station`, `Charger`, `EVRequest` và `TravelTimeMatrix`; M3 tiếp tục nhận cùng typed input.

## Kết Luận

Repository có dữ liệu trạm và thông số charger, nhưng hiện là sự kết hợp giữa **hardware catalog facts** và **synthetic station topology**, không phải inventory vận hành thực tế của VinUni.
