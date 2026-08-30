# M13A.1 — Bulk demo provisioning và benchmark reliability

Ngày chạy: 2026-08-30. Phạm vi local-only; không AWS, deploy, database người dùng hoặc routing/geocoding provider live.

## Môi trường và provenance

- Host: Windows 10 `10.0.26200`, 12 logical CPU; Python 3.11.9; Node.js 22.17.0.
- Database: PostgreSQL 16.15 trong container cô lập `p036-m13a-postgres16`, bind loopback `127.0.0.1:55432`; mỗi profile/benchmark dùng database fresh riêng và migrate tới `f03600000011`.
- Raw source: `source/interim/clean_supply.csv`, 19.181 CSV record, SHA-256 `703BAD238075C3620E3E368065B0721CF85ED1907F6CCCC77166211B420CE953`; file không bị sửa.
- Runtime subset: 5.850 station ID, registry SHA-256 `EEF0788CCDD01432FE91AA7E29893C55CA989BABEF61ECE14E5E48ED33052992`; subset CSV tạm SHA-256 `D0CDA81CE30A983739D25292250D8378FDC9B81792B890C8FB5F965BEA9248CF`.
- Parser/importer/profile: `csv.DictReader(utf-8-sig, newline='')`, `import_discovery_dataset`, `p036-demo-capability-v1`, `profile_demo_discovery_provisioning` và benchmark version `m13a1-local-station-discovery-v2`.
- Routing benchmark tiếp tục dùng deterministic in-process stub; không gọi Mapbox/OSRM và contract unavailable giữ distance/ETA `null`.

Artifact JSON nhỏ:

- `m13a1_provisioning_baseline_1000.json`
- `m13a1_provisioning_optimized_1000.json`
- `m13a1_station_discovery_5850.json`
- `m13a1_station_discovery_19181.json`

## Nguyên nhân bottleneck đã đo

Profile cùng 1.000 record, batch 100, PostgreSQL fresh; `tracemalloc` được bật cho cả hai lượt nên thời gian này dùng để phân tích, không thay thế wall-time benchmark full:

| Metric | Per-station path cũ | Bulk path mới |
|---|---:|---:|
| Wall time có profiler | 56,841 s | 13,281 s |
| SQL statements | 14.370 | 82 |
| SQL / 100 station | 1.437,0 | 8,2 |
| SQL / 1.000 station | 14.370,0 | 82,0 |
| `SELECT` / `INSERT` / `UPDATE` | 8.138 / 4.232 / 2.000 | 32 / 40 / 10 |
| SQL + parameter bytes xấp xỉ | 10.027.740 | 3.248.713 |
| DB execution time do profiler ghi | 24,518 s | 4,704 s |
| Peak `tracemalloc` | 6.166.459 bytes | 9.749.384 bytes |

Path cũ gọi `StationService.provision()` 1.000 lần: 1.000 code lookup, 1.116 template lookup, 3.116 flush và 1.000 `get_design()` reload. Thời gian cộng dồn đáng kể gồm reload 19,452 s, flush 16,408 s, station create/refresh 7,071 s. Mỗi batch 100 mất 5,34–5,96 s khi profiler hoạt động.

Path mới không gọi single-station service theo record. Với batch 100, mỗi batch thực tế dùng khoảng 8,2 statement gồm page select, template/prefetch, bốn multi-row insert, discovery link update và commit. Peak memory tăng khoảng 3,6 MB vì giữ row dictionaries của đúng một batch; full benchmark giới hạn batch 250, tối đa 250 station, 295 charger, 590 connector, 250 pricing và 250 link trong memory/transaction.

## Thiết kế và invariant

`StationService.provision()` vẫn là API cho một station. Cả single và bulk path dùng chung `station_provisioning.py` cho:

- canonical station code;
- charger-mix validation và canonical connector normalization;
- charger/connector sequence, power và status;
- canonical pricing values.

Bulk path thực hiện theo batch:

1. Validate toàn bộ capability rule với published charger template trước mutation.
2. Prefetch `provisioning_key` và canonical station code một lần.
3. Phân loại replay/key conflict/code conflict theo từng record.
4. `INSERT ... ON CONFLICT DO NOTHING ... RETURNING` cho station, sau đó multi-row insert charger, connector và pricing.
5. Chỉ link `StationDiscoveryRecord.operational_station_id` và `provisioned_demo` trong cùng transaction với equipment/pricing.
6. Commit từng batch; `--max-batches` cho phép intentional stop, invocation sau keyset-scan và resume idempotently.

Invariant do code bảo vệ: profile/template khớp chính xác, connector canonical, positive mix, station code, D-020 `ROUND_HALF_EVEN`, deterministic equipment profile, provenance và production guard. Database bảo vệ cuối cho station code/provisioning key, charger code, connector `(charger_id, connector_number)`, FK và check vật lý hiện có. W-042 ghi rõ hai check constraint pricing có trong ORM model nhưng thiếu trong migration lịch sử; bulk writer không nhận pricing từ input và luôn dùng canonical backend value.

## Fresh benchmark trước–sau

Hai lượt mới đều bắt đầu từ database chưa migrate/provision, dùng import interrupt sau 1.000 row, provisioning interrupt sau hai batch/500 station, rồi resume và full rerun.

| Metric | Baseline M13A 5.850 | M13A.1 5.850 | Baseline M13A 19.181 | M13A.1 19.181 |
|---|---:|---:|---:|---:|
| Import resume | 2,919 s | 2,439 s | 9,184 s | 8,457 s |
| Import rerun | 0,908 s | 0,794 s | 2,520 s | 2,227 s |
| Provision first-run | 226,849 s | 14,291 s | 12.994,988 s | 45,603 s |
| Provision speed-up | — | 15,87× | — | 284,96× |
| Provision rerun | 0,618 s | 0,565 s | 1,753 s | 2,226 s |
| Linked sau intentional stop | chưa đo | 500 | chưa đo | 500 |
| Created sau resume | 5.850 | 5.850 tổng | 19.181 | 19.181 tổng |
| Conflict/reject/duplicate | 0 | 0 | 0 | 0 |

Full 19.181 resume phase mất 44,651 s: existing lookup 11,008 s; station insert 6,956 s; charger 5,812 s; connector 7,918 s; pricing 4,824 s; commit 4,457 s; template validation 0,232 s. Database cuối có 19.181 discovery, 19.181 demo-provisioned station, 21.490 charger, 42.980 connector; `charging_stations=19.182` do `LEGACY-SITE` inactive. Database size 104.776.207 bytes.

Capability counts full giữ nguyên: 13.174 `ac_only`, 3.541 `dc`, 2.309 `mixed`, 157 `missing_power_fallback`. Runtime subset 5.850 gồm 3.541 `dc` và 2.309 `mixed`.

## Benchmark reliability và query/API

W-041 được sửa bằng PostgreSQL fixture tạo snapshot thật 1.000 row, chạy `ANALYZE`, rồi EXPLAIN đúng snapshot đó. Full benchmark dùng snapshot import thật; plan 5.850 chọn `ix_discovery_snapshot_latitude_id` (0,208 ms), plan 19.181 chọn `ix_discovery_snapshot_longitude_id` (1,348 ms), shared read block bằng 0 ở lượt warm.

Harness chọn dense bbox có ít nhất 201 item. Cả hai quy mô dùng `limit=100`: trang đầu 100 item và `has_more=true`, trang hai 100 item; 200 ID ghép lại đúng bằng direct page `limit=200`, không duplicate hoặc gap. Bbox response lần đầu vẫn tối đa 100 item, lightweight projection, không nested equipment hoặc full registry.

Mỗi metric ghi một lượt `coldish` rồi 15 warm repetition bằng session mới. Không flush OS/PostgreSQL cache, vì vậy `coldish` chỉ là first-call process measurement, không phải disk-cold benchmark.

| Warm p95 | 5.850 | 19.181 |
|---|---:|---:|
| Dense bbox page, 100 item | 43,123 ms | 17,974 ms |
| Radius page | 15,153 ms | 19,704 ms |
| Connector + capability filter | 17,779 ms | 20,139 ms |
| Cursor first / next | 41,032 / 86,250 ms | 23,779 / 18,498 ms |
| Unfiltered full-snapshot summary | 61,868 ms | 129,682 ms |
| Bbox summary | 56,073 ms | 51,295 ms |
| Detail | 6,298 ms | 4,642 ms |
| Verified shortlist, provider-isolated | 41,206 ms | 50,429 ms |

Unfiltered summary trả 5.850/19.181; bbox summary trả 358/1.051. Bbox payload cùng 100 item là 44.662/47.002 bytes. Concurrent 12 bbox request có wall time 238,538/330,854 ms. Verified adapter chỉ gửi tối đa 24 destination vào routing stub và chọn 5 station state; provider unavailable vẫn trả null/unavailable, không tạo khoảng cách giả.

## Engineering budget và gate local

Budget được owner chốt cho fresh 19.181 local provisioning là tối đa 15 phút trên cùng máy/container. Kết quả 45,603 giây đạt budget với biên lớn; đây là engineering rehearsal budget, không phải SLA, benchmark production hoặc claim AWS.

Reference budget local cho regression tiếp theo:

- fresh provision 5.850: 14,291 s;
- fresh provision 19.181: 45,603 s;
- full rerun 19.181: 2,226 s;
- SQL round-trip: khoảng 8,2 statement/batch 100 trong profile, không tăng nhiều query theo từng station;
- peak rows/transaction ở batch 250: 250 station, 295 charger, 590 connector, 250 pricing/link.

Không đặt hard pass/fail cho API latency từ một máy local; M13B phải ghi instance/RDS class, cache state và query plan rồi giải thích regression so với các số đo này.

## Lệnh tái lập

Thiết lập `APP_ENV=testing`, `DATABASE_URL=<isolated-postgres-url>` và provider key placeholder local; không đọc `.env` hoặc dùng credential thật.

```powershell
alembic upgrade head
python -m scripts.benchmark_station_discovery `
  --source <clean_supply.csv> `
  --runtime-subset data/runtime/vgreen_station_registry.jsonl `
  --dataset-size 19181 `
  --dataset-version m13a1-local-19181 `
  --batch-size 500 `
  --provision-batch-size 250 `
  --repetitions 15 `
  --concurrency 12 `
  --output docs/benchmarks/m13a1_station_discovery_19181.json

python -m scripts.profile_demo_discovery_provisioning `
  --dataset-name <dataset-name> `
  --dataset-version <dataset-version> `
  --batch-size 100 `
  --output <small-profile.json>

python -m scripts.provision_demo_discovery_network `
  --dataset-version <dataset-version> `
  --batch-size 250 `
  --max-batches 2
```

## Giới hạn và điều kiện M13B

- License raw dataset vẫn unknown (W-009); AWS staging chỉ được dùng theo phạm vi dữ liệu đã được owner/pháp lý cho phép và chưa đủ điều kiện production publication.
- Routing là stub deterministic; chưa đo provider latency/cost/rate-limit và không được suy diễn từ local result.
- Frontend contract/payload không đổi trong M13A.1 nên không chạy lại frontend benchmark/build; M13A đã xác minh clustered GeoJSON và hai DOM marker đặc biệt.
- W-042 cần corrective migration riêng trước production nếu mọi writer phải được DB chặn pricing âm/version không dương.
- Container/database benchmark được giữ lại để review; chưa chạy lệnh cleanup.

Kế hoạch M13B, chỉ là tài liệu: tạo PostgreSQL/RDS staging mới; chụp logical backup/schema + cấu hình restore; migrate tới đúng head; chạy explicit import với checksum/version; chạy provisioning theo batch có `--max-batches` rehearsal và resume; xác minh count/profile/provenance/index/readiness; theo dõi DB storage/CPU/IO/locks; rollback bằng restore database staging hoặc loại bỏ database staging cô lập. Không import trong startup/migration, không bundle dataset vào image/frontend, không dùng database benchmark local làm nguồn staging và không chạm production trước license/backup/owner gate.

Trạng thái local: `M13_PARTIAL — M13A.1_PROVISIONING_OPTIMIZED — AWS_STAGING_READY`.
