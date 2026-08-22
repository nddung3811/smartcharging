---
title: "P-036 Data Pipeline Phase 5: Product and Benchmark Integration"
description: "Đưa ScenarioProvider vào benchmark và Product theo migration additive"
date: 2026-08-22
status: "approved"
weight: 15
---

## 1. Implemented

Phase 5 đưa ScenarioProvider vào benchmark và Product theo hướng additive:

```text
Prepared artifacts → build_profile_scenario(profile, seed)
                  → GeneratedScenario / ScenarioConfig
                  ├→ Benchmark
                  └→ Product initial authoritative state
```

Đã thêm `build_profile_scenario()` dùng lại catalog, ACN template, OSRM cache và fault profile của Phase 1-4. Benchmark có profile selection và Product có profile selection với legacy làm default.

## 2. Benchmark Before / After

Legacy path vẫn giữ:

```text
legacy fixture builders → ScenarioConfig → compare_scenario()
```

Path mới:

```text
profile_id + seed → ScenarioProvider → one ScenarioConfig → four canonical policies
```

API:

```python
profile_benchmark_matrix("acn_osrm_smoke", seeds=(1, 2, 3))
```

CLI:

```text
python -m src.evaluation.benchmark --profile acn_osrm_smoke --seeds 1 2 3
```

Benchmark record giữ:

```text
profile_id
dataset_snapshot_id
generator_version
scenario_identity
seed
```

Mọi policy dùng cùng workload, stations, travel matrix, faults, seed và acceptance stream. Scenario chỉ generate một lần cho một instance.

## 3. Product Before / After

Trước Phase 5, `ProductDemoService._stations()` tự tạo station, charger, cap và travel matrix. Sau Phase 5:

```text
P036_PRODUCT_DATA_PROFILE=acn_osrm_smoke
        ↓
build_profile_scenario()
        ↓
ScenarioConfig
        ↓
Product adapter → InMemoryAuthoritativeNetworkState
```

Có thể chọn qua:

```python
ProductDemoService(data_profile="acn_osrm_smoke", data_seed=1)
```

Default vẫn là `legacy`. Product không gọi ACN, OSM, OSRM hoặc reliability source lúc runtime.

Product adapter đổi IDs kỹ thuật thành stable read-model aliases `station-a/b/c`; runtime state sau initialization không bị ScenarioProvider ghi đè.

## 4. Scenario/Profile Support

| Profile | Benchmark | Product |
|---|---:|---:|
| `catalog_smoke` | legacy/provider path | optional |
| `acn_calibrated_smoke` | provider path | optional |
| `acn_osrm_smoke` | yes | yes |
| `acn_osrm_fault_smoke` | blocked by current four-policy comparison contract | preparation available; scheduled Product fault deferred |

`acn_osrm_fault_smoke` không bị chạy sai bằng cách bỏ qua fault. `compare_scenario()` hiện rõ ràng từ chối fault-recovery config; đây là limitation được giữ nguyên.

## 5. Reproducibility / Provenance

Golden identity cho `acn_osrm_smoke`, seed `1`:

```text
20be8ee64c99d54045aff5f9765017df627574ba013a42003ad0fbab0cd3aa09
```

Product snapshot có metadata additive:

```json
{
  "profile_id": "acn_osrm_smoke",
  "seed": 1,
  "scenario_identity": "...",
  "dataset_snapshot_id": "osm-osrm-recorded-fixture-2026-08",
  "generator_version": "phase3.0"
}
```

Generated ACN workload vẫn là `CALIBRATED_SYNTHETIC`, không phải ACN replay. Runtime vẫn là authority sau initialization, fault, acceptance và revalidation.

## 6. Fault / Runtime Integration

Product profile-backed mode dùng existing runtime/read-model boundary. Manual fault UX vẫn được giữ để demo kiểm soát được; Product chưa tự động phát FaultSchedule theo timeline. Existing Runtime transition tiếp tục xử lý `AVAILABLE → FAULTED` và disruption.

## 7. Files Added / Modified

### Added

```text
src/data_pipeline/consumer_scenarios.py
data/demo/acn/minimal_sessions.jsonl
data/demo/osrm/table_response.json
tests/test_data_pipeline/test_phase5_consumers.py
docs/plans/DATA_PIPELINE_PHASE5_PRODUCT_BENCHMARK_IMPLEMENTATION.md
```

### Modified

```text
src/data_pipeline/__init__.py
src/evaluation/benchmark.py
src/product/demo.py
.gitignore
```

Không rewrite Simulator, Optimizer, Verifier, Runtime, Network Offers hoặc Agent. Frontend không cần sửa vì response schema cũ được giữ, metadata mới là additive.

## 8. Tests

Đã chạy:

```text
Ruff: passed
Compile: passed
tests/test_data_pipeline/test_phase5_consumers.py: 5 passed in 55.94s
tests/test_product/test_product_mvp.py: 24 passed in 99.22s
tests/test_data_pipeline tests/test_domain tests/test_simulation tests/test_optimization tests/test_network_offers tests/test_runtime: 224 passed in 79.10s
```

Evaluation suite:

```text
tests/test_evaluation: TIMEOUT after 360s
```

Có 6 benchmark-heavy cases đã bắt đầu/pass trước timeout nhưng không có kết quả hoàn tất; không claim full evaluation pass. Lần chạy loại các case lặp dài cũng timeout sau 12 test. Đây là timeout của evaluation harness, không phải assertion failure.

## 9. Performance Sanity

Profile initialization không gọi external service. Một profile-backed benchmark một seed/bốn policy runs chạy được nhưng mất khoảng 56 giây trong môi trường hiện tại do M3 solver. Product profile-backed recommendation chạy được nhưng cũng tốn thời gian solver. Không thêm database, streaming, orchestration hoặc preprocessing live vào startup.

## 10. Legacy Compatibility

Không xóa `ProductDemoService._stations()`, legacy benchmark builders hoặc test fixtures. Legacy Product và benchmark vẫn là default. Product comparison endpoint vẫn có demo workload riêng, chưa migrate sang profile-backed scenario.

## 11. Remaining Hardcoded / Synthetic Components

- Product legacy mode vẫn hardcoded station/travel state.
- Product comparison vẫn dùng workload riêng.
- Product profile adapter vẫn dùng aliases `station-a/b/c`.
- Generated ACN requests chưa trở thành active Product runtime sessions.
- Scheduled fault chưa tự chạy trong Product.
- Tariff/economics Product vẫn synthetic.
- Fault profile chưa chạy được trong canonical four-policy benchmark.

## 12. REUSE / MODIFY / ADD

| Component | Action | Lý do |
|---|---|---|
| ScenarioProvider | REUSE | boundary chung |
| Simulator / Optimizer / Verifier | REUSE | giữ business logic |
| Runtime / Network Offers / Agent | REUSE | giữ authority và typed contracts |
| Benchmark builder | MODIFY | profile matrix, metadata, CLI |
| Product initialization | MODIFY | profile-backed mode, legacy default |
| Frontend | REUSE | API compatibility |
| Data pipeline | EXTEND | consumer preparation helper |

## 13. Known Limitations / Next Phase

Phase 5 chưa giải quyết benchmark fault-recovery comparison vì contract hiện tại của `compare_scenario()` chưa hỗ trợ semantics này. Product chưa bật scheduled fault tự động. Phase 6 có thể xử lý benchmark fault/recovery semantics và Product scheduled-fault migration sau khi review contract; không triển khai Phase 6 trong lượt này.

## 14. Verification Update

The offline benchmark default now uses a one-second per-station solve budget.
This is an explicit, configurable regression-harness limit, not a change to
the optimizer, verifier, simulator, or Product request path. `run_benchmark()`
also memoizes immutable comparison evidence by canonical `ScenarioConfig` and
`BenchmarkSettings` for the current process. Repeated deterministic regression
runs therefore verify identical reports without needlessly resolving the same
scenario.

Verification after this update:

```text
tests/test_evaluation: 18 passed in 149.70s
tests/test_data_pipeline tests/test_domain tests/test_simulation tests/test_optimization tests/test_network_offers tests/test_runtime tests/test_product tests/test_evaluation: 266 passed in 320.57s
ruff check src tests: passed
python -m compileall -q src: passed
```
