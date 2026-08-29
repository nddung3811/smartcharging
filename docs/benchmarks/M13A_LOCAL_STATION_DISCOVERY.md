# M13A — Local benchmark station discovery

Follow-up M13A.1 đã tối ưu bulk provisioning và sửa benchmark reliability; xem `M13A1_BULK_DEMO_PROVISIONING.md`.

Ngày chạy: 2026-08-29/30. Phạm vi là local-only; không có AWS, deploy, Mapbox/OSRM hay database người dùng.

## Môi trường và provenance

- Host: Windows 10 `10.0.26200`, 12 logical CPU; Python 3.11.9.
- Database: PostgreSQL 16.15 trong container cô lập `p036-m13a-postgres16`, bind loopback `127.0.0.1:55432`; hai database fresh riêng cho 5.850 và 19.181. Alembic chạy tới `f03600000011`.
- Raw source thực tế: `D:\Vin\PRJ\P-036-location\.cache\vgreen\source\interim\clean_supply.csv` (W-039), không sửa file nguồn.
- Raw CSV: 19.181 record, SHA-256 `703BAD238075C3620E3E368065B0721CF85ED1907F6CCCC77166211B420CE953`.
- Runtime subset: 5.850 station ID từ `data/runtime/vgreen_station_registry.jsonl`, SHA-256 `EEF0788CCDD01432FE91AA7E29893C55CA989BABEF61ECE14E5E48ED33052992`. Harness lọc CSV bằng `station_id` rồi tạo file tạm; subset CSV checksum `D0CDA81CE30A983739D25292250D8378FDC9B81792B890C8FB5F965BEA9248CF`.
- Parser/importer: `csv.DictReader(utf-8-sig, newline='')` và `import_discovery_dataset`; capability profile `p036-demo-capability-v1`; provisioner `provision_demo_discovery_network`.
- Routing benchmark dùng stub deterministic `mapbox_driving`; không phát sinh request provider. Contract unavailable được giữ `distance_km=null`, `duration_minutes=null`, `source=unavailable`.

JSON machine-readable nhỏ:

- `docs/benchmarks/m13a_station_discovery_5850.json`
- `docs/benchmarks/m13a_station_discovery_19181.json`
- `docs/benchmarks/m13a_frontend_geojson.json`

## Lệnh tái lập

Thiết lập các biến `APP_ENV=testing`, `DATABASE_URL=<isolated-postgres-url>`, `LLM_PROVIDER=deepseek`, `DEEPSEEK_API_KEY=<local-placeholder>`, `MAPBOX_API_KEY=<local-placeholder>`; không dùng hoặc đưa `.env` vào lệnh.

```powershell
alembic upgrade head
python -m scripts.benchmark_station_discovery `
  --source <clean_supply.csv> `
  --runtime-subset data/runtime/vgreen_station_registry.jsonl `
  --dataset-size 5850 `
  --dataset-version m13a-local-5850 `
  --output docs/benchmarks/m13a_station_discovery_5850.json

python -m scripts.benchmark_station_discovery `
  --source <clean_supply.csv> `
  --runtime-subset data/runtime/vgreen_station_registry.jsonl `
  --dataset-size 19181 `
  --dataset-version m13a-local-19181 `
  --output docs/benchmarks/m13a_station_discovery_19181.json

$env:P036_BENCHMARK_OUTPUT = "$PWD/docs/benchmarks/m13a_frontend_geojson.json"
npm.cmd test -- tests/station-discovery-benchmark.test.js
```

Harness cố ý ngắt sau hai batch đã commit (1.000 record), resume bằng cùng importer/snapshot, rồi import lần ba để kiểm tra idempotency. Batch import là 500; batch provision là 250.

## Kết quả backend/database

| Metric | 5.850 runtime subset | 19.181 full registry |
|---|---:|---:|
| Import resume | 2.919 s / 2.004,06 rows/s | 9.184 s / 2.088,55 rows/s |
| Record đã bền trước resume | 1.000 | 1.000 |
| Resume result | 4.850 created, 1.000 unchanged, 0 conflict | 18.181 created, 1.000 unchanged, 0 conflict |
| Import rerun | 5.850 unchanged, 0 duplicate/conflict, 0.908 s | 19.181 unchanged, 0 duplicate/conflict, 2.520 s |
| Provision lần đầu | 5.850 created, 226.849 s | 19.181 created, 12.994,988 s |
| Provision rerun | 5.850 unchanged, 0.618 s | 19.181 unchanged, 1.753 s |
| Discovery rows | 5.850 | 19.181 |
| Demo-provisioned station | 5.850 | 19.181 |
| `charging_stations` total | 5.851 | 19.182 |
| Charger / connector total | 8.159 / 16.318 | 21.490 / 42.980 |
| Database size | 40.401.943 bytes | 100.015.127 bytes |

`charging_stations` total nhiều hơn một do `LEGACY-SITE` migration row; đây không phải station demo được benchmark. Full capability profile: 13.174 `ac_only`, 3.541 `dc`, 2.309 `mixed`, 157 `missing_power_fallback`; không có record rejected.

## API/query measurements

Mỗi metric chạy 15 lần qua service/schema thật, dùng session mới; list projection không có nested equipment. Bbox được neo vào record thực để đo viewport local, `limit=100`; API hard limit vẫn là 250.

| Metric (p50 / p95 / max ms) | 5.850 | 19.181 |
|---|---:|---:|
| Bbox page | 16.141 / 19.632 / 19.632 | 9.993 / 12.848 / 12.848 |
| Center/radius page | 18.136 / 22.916 / 22.916 | 10.077 / 21.211 / 21.211 |
| Connector + capability filter | 12.215 / 13.785 / 13.785 | 7.492 / 10.096 / 10.096 |
| Cursor first page | 15.363 / 30.408 / 30.408 | 9.608 / 12.117 / 12.117 |
| Cursor next page | 12.864 / 14.547 / 14.547 | empty (local bbox had 58 item) |
| Summary | 22.762 / 28.009 / 28.009 | 17.227 / 23.897 / 23.897 |
| Detail | 4.723 / 7.094 / 7.094 | 3.830 / 5.650 / 5.650 |
| Verified shortlist, stub routing | 36.162 / 159.298 / 159.298 | 29.165 / 65.108 / 65.108 |

Payload bbox page là 44.898 bytes (5.850, 100 item) và 27.855 bytes (19.181, 58 item). Concurrent 12 bbox request có wall time lần lượt 240.034 ms và 198.953 ms. Verified adapter gửi đúng 24 destination vào routing stub, rồi chỉ chọn 5 station cho state; không có fan-out theo 19.181 record.

`EXPLAIN (ANALYZE, BUFFERS)` dùng index range hiện có:

- 5.850: `Bitmap Index Scan ix_discovery_snapshot_longitude_id`, execution 1.076 ms.
- 19.181: `Index Scan ix_discovery_snapshot_latitude_id`, execution 0.740 ms.

List response bị server cap; benchmark không có initial API response chứa toàn registry, và `StationDiscoveryListItem` không chứa `demo_equipment`/charger/connector lồng nhau.

## Frontend

Benchmark Vitest/JSDOM đo chính hàm clustered GeoJSON source-data; Next.js production build được chạy ở gate riêng. Đây không phải GPU/Mapbox raster benchmark.

| Fixture | Create p50 / p95 ms | Update p50 / p95 ms | GeoJSON bytes | Initial 250-item payload |
|---|---:|---:|---:|---:|
| 5.850 | 1.259 / 6.285 | 0.972 / 2.021 | 1.335.699 | 29.675 bytes |
| 19.181 | 5.543 / 14.264 | 6.795 / 12.953 | 4.414.976 | 29.675 bytes |

`MapPicker` dùng GeoJSON source `cluster: true`; source có đúng hai site tạo `new mapboxgl.Marker` (current location và selected station), không tạo marker theo số station. Existing browser E2E vẫn kiểm tra viewport/debounce, stale abort, lazy detail, recommendation highlight và provider failure.

## Budget M13A và bottleneck

Các con số p95 ở trên là **reference budget local của máy/container này**, không phải SLA/claim production. Regression M13B cần ghi checksum/môi trường và giải thích nếu vượt baseline tương ứng; không tự đặt ngưỡng thương mại hoặc extrapolate sang AWS.

Bottleneck là first bulk demo provisioning: 19.181 station mất 12.994,988 s (~3 giờ 36 phút 35 giây), trong khi import 9,184 s. Nguyên nhân đã xác minh từ luồng hiện hữu: mỗi record đi qua `StationService.provision` để kiểm tra idempotency/code, validate charger type, flush charger/connector, pricing policy và reload design. Điều này giữ invariant/transaction nhưng tạo nhiều DB round-trip. M13A không thay thế bằng bulk SQL/pipeline thứ hai; mọi tối ưu cần phase được phê duyệt với benchmark lại và giữ idempotency/restart semantics.

## Giới hạn và điều kiện M13B

- License raw dataset vẫn unknown (W-009); không được publish production.
- Routing dùng deterministic stub; không có latency/cost/evidence của provider thật và không fabricate road distance/ETA.
- Frontend metric là GeoJSON preparation trên JSDOM; browser E2E/production build xác minh integration nhưng chưa là GPU benchmark.
- W-040/W-041 ghi riêng: pytest Windows cần selector loop trước psycopg import; test plan random snapshot không chứng minh index trên table không có data. Benchmark plan trên snapshot thật là bằng chứng hiện tại.

Kế hoạch tài liệu cho M13B/AWS, chưa thực thi: tạo DB staging mới, backup logical/schema trước import, chạy explicit job với checksum/version đã duyệt, xác minh snapshot/report/count/index plan, và rollback bằng cách dừng job + restore backup hoặc deactivate snapshot/promotion theo audit. Không import lúc startup, không bundle dataset vào image/frontend, không dùng database benchmark này làm nguồn staging.

Cleanup local sau khi không còn cần evidence:

```powershell
docker stop p036-m13a-postgres16
docker rm p036-m13a-postgres16
```

Không chạy hai lệnh trên trước khi hoàn thành đọc/commit report; không đụng `ev_charging_postgres`.
