# M13B — AWS staging rollout và benchmark

Ngày thực hiện: 2026-08-30. Phạm vi chỉ gồm AWS demo/staging; không deploy frontend, không gọi routing provider live, không merge/push và không triển khai production.

## Môi trường và provenance

- AWS profile/region: `p036-staging` / `ap-southeast-1`.
- Compute: EC2 `i-031946b63fded543b`, Linux ARM64, SSM Online.
- Database target: RDS PostgreSQL 17.10 `smartcharging-db`, Alembic `f03600000011`.
- Rollback database: `smartcharging-db-m13b-rollback-03048120`, PostgreSQL 17.10, trạng thái `available`, deletion protection bật.
- Pre-change snapshot: `smartcharging-db-m13b-pre-03048120-20260830-0148`, trạng thái `available`.
- Source commit/image tag: `03048120d647bb63cbbbe8492821079ee8e24777`.
- Target ECR index digest: `sha256:213a8c23a89da9a21665f32f814ed594cbc903dc68f1a8d7389cc6e1fb9672a9`; ARM64 runtime manifest/config được Docker resolve riêng nên local container image ID không trùng index digest.
- Known-good rollback image: tag `a467bd626fd6e180594b6dea8d021012c337866c`, digest `sha256:3ad67cbd5f78683a2f66f4366a284d633c277853f4ac654351e00508510c036e`.
- Raw dataset: 19.181 CSV record, SHA-256 `703BAD238075C3620E3E368065B0721CF85ED1907F6CCCC77166211B420CE953`.
- Importer/profile: repository importer tại target commit, `p036-demo-capability-v1`; one-off container chạy bằng image `USER` mặc định `appuser` (UID 1000), không dùng `--user root`.

Không có secret, `.env`, connection string hoặc provider key nào được ghi vào evidence. LLM gate chỉ kiểm tra boolean presence của provider/model và key tương ứng.

## Backup, rollout và rollback

Runbook đã thực hiện:

1. Tạo manual RDS snapshot và chờ `available`.
2. Build/push immutable ARM64 image theo commit tag; không dùng `latest`.
3. Chuyển CSV qua bucket S3 private, block-public-access, SSE-S3 và kiểm tra checksum.
4. Migrate offline target database từ `f03600000004` đến `f03600000011`.
5. Khi dry-run đầu tiên lỗi do command ad-hoc ép `--user root`, rollback public runtime về image/database known-good; không sửa/xóa dữ liệu thủ công.
6. Tiếp tục validation trên offline target bằng image user mặc định; import, provision, aggregate validation hoàn tất trước cutover.
7. Cutover có rollback trap sang target image + original database; chỉ bỏ trap sau health/readiness/Alembic/OpenAPI gate.
8. Xóa bucket S3 tạm sau khi evidence đã được lưu. Rollback RDS, snapshot và image cũ vẫn được giữ.

Nếu runtime target lỗi, rollback dùng chính cấu hình known-good đã lưu trên host để quay lại image cũ và rollback RDS; không migrate ngược hoặc sửa dữ liệu thủ công. Không xóa rollback assets trước quyết định riêng của owner.

## Import, provisioning và aggregate validation

| Gate | Kết quả |
|---|---:|
| Dry-run | 19.181 valid, 0 rejected, 3 s |
| Import lần đầu | 19.181 created, 14 s |
| Import rerun | 19.181 unchanged, 5 s |
| Provision rehearsal | 2 batch × 250 = 500 station, 4 s |
| Resume provisioning | 18.681 created + 500 unchanged, 48 s |
| Provision rerun | 19.181 unchanged, 0 conflict, 4 s |

Aggregate gate đọc trực tiếp schema/payload canonical và hard-fail nếu thiếu key evidence. Typo cũ `invalid_station_metata` được thay bằng key thật `invalid_station_metadata`; missing key không được coi là pass.

| Evidence | Kết quả |
|---|---:|
| Discovery records / distinct source identity | 19.181 / 19.181 |
| Linked records / distinct station links | 19.181 / 19.181 |
| Demo operational stations | 19.181 |
| AC-only / DC / mixed / fallback | 13.174 / 3.541 / 2.309 / 157 |
| Demo chargers | 21.490 |
| Type 2 / CCS2 connectors | 31.280 / 11.700 |
| Pricing policies | 19.181 |
| Invalid record provenance | 0 |
| Invalid station metadata | 0 |
| Conflicted records | 0 |
| Snapshot valid / rejected | 19.181 / 0 |

Toàn bộ 19.181 discovery record có `operational_station_id` và trạng thái `provisioned_demo`. Charger/connector/pricing khớp deterministic capability profile; generated equipment vẫn giữ provenance demo, không được gắn thành external verified equipment.

## Cutover và smoke

Sau aggregate gate và presence-only LLM gate:

- container target `healthy`;
- `/health`: HTTP 200, process `ok`;
- `/readiness`: HTTP 200, reason `ready`;
- readiness counts: 19.206 operational station, 43.258 connector và 43.258 verified-supported connector;
- Alembic: `f03600000011 (head)`;
- `/openapi.json`: HTTP 200;
- station-discovery unauthenticated request: HTTP 401 đúng auth boundary.

Database có 19.207 `charging_stations` tổng cộng trong benchmark, còn readiness chỉ đếm 19.206 station operational; chênh một record là `LEGACY-SITE` không operational, đúng corrective bootstrap contract.

## Provider-isolated AWS benchmark

Harness tái sử dụng các read-only benchmark function hiện có. Mỗi metric gồm một first-call `coldish` và 15 warm repetition; không flush OS/RDS cache nên đây không phải disk-cold benchmark. Concurrency là 12. Routing dùng deterministic stub và tuyệt đối không gọi Mapbox/OSRM live.

| Query/API contract | Items | Payload | p50 | p95/max |
|---|---:|---:|---:|---:|
| Dense bbox page | 100 | 47.262 B | 16,456 ms | 19,971 ms |
| Radius page | 100 | 47.414 B | 22,997 ms | 90,314 ms |
| Connector + mixed filter | 100 | 45.666 B | 17,108 ms | 108,193 ms |
| Cursor page 1 | 100 | 47.262 B | 14,973 ms | 15,393 ms |
| Cursor page 2 | 100 | 47.789 B | 15,412 ms | 16,986 ms |
| Unfiltered summary | 19.181 | 274 B | 56,253 ms | 63,493 ms |
| Bbox summary | 1.051 | 263 B | 26,652 ms | 30,578 ms |
| Detail | 1 | 1.154 B | 2,924 ms | 3,568 ms |
| Verified shortlist | 5 selected | 56 B | 49,508 ms | 60,664 ms |

- Cursor page 1 và 2 không duplicate; ghép hai trang không thiếu item so với direct `limit=200`.
- Hard server limit là 250; initial viewport chỉ trả 100 lightweight projection, không full-load 19.181 record và không nested equipment.
- Concurrent 12 bbox request có wall time 243,919 ms.
- Database size tại thời điểm đo: 128.063.155 byte.
- Bbox plan dùng index scan, 100 row, execution 2,496 ms; shared hit 1.612, shared read 0 ở lượt warm.
- Routing shortlist chỉ gửi 24 destination vào deterministic stub và chọn 5 station state. Provider-unavailable trả `distance=null`, `duration=null`, source `unavailable`; không tạo distance/ETA giả.

Đây là staging engineering evidence, không phải SLA hoặc claim thương mại. Frontend không được deploy trong M13B; viewport/cluster contract giữ theo M13A/M13A.1 và backend smoke chỉ xác minh API/OpenAPI/auth boundary.

## SSM evidence

| Mục | Command ID | Kết quả |
|---|---|---|
| Import dry-run/import/rerun | `7290b13d-3349-4212-a2a7-d62888ac7aa6` | Success |
| Provision rehearsal/resume/rerun | `c652969c-12d9-4071-9e65-2d7d6ef82aed` | Success |
| Aggregate validation | `c514e045-e75f-4adb-83cc-92c6af4ad8ae` | Success |
| Presence-only LLM gate | `3edfe41f-2275-44df-8656-a125e9ec1d8b` | Success |
| Guarded cutover | `3f324786-dcb5-462d-a93b-ad187a771e5a` | Success |
| Provider-isolated benchmark | `af3f2447-652f-4c80-b1a8-a8b422d87847` | Success |
| Final runtime verification | `f66b651b-df12-4eb8-8d02-0ff141a749e4` | Success |

Hai failed harness attempts trước aggregate success được giữ trong SSM audit: lỗi đầu là typo evidence key; lần kế là thiếu `/app` trong `sys.path` của one-off harness. Cả hai xảy ra khi public runtime vẫn ở known-good image/database và không làm data assertion pass giả.

## Chi phí và cleanup

- Existing EC2 `t4g.micro`: mức quan sát từ AWS Pricing API khoảng USD 0,0106/giờ.
- Existing RDS `db.t4g.micro`: khoảng USD 0,025/giờ, chưa gồm storage, backup, I/O, thuế và discount/credit theo account.
- Rollback RDS đang được giữ sẽ tiếp tục phát sinh khoảng USD 0,60/ngày hoặc USD 18,25/730 giờ tiền compute theo mức trên, cộng storage/backup. Đây là estimate vận hành, không phải hóa đơn.
- Snapshot và hai ECR image tiếp tục phát sinh storage theo pricing/account policy. Bucket S3 chuyển dữ liệu tạm đã xóa sau khi lưu evidence.

## Rủi ro và điều kiện trước production

- W-009 vẫn mở: license của raw dataset chưa xác định; staging validation không cấp quyền production publication.
- W-042 vẫn mở: ORM pricing constraints chưa đồng nhất hoàn toàn với migration lịch sử.
- Rollback RDS/snapshot/image cũ phải có owner-approved retention/cleanup date để tránh phí kéo dài.
- Chưa benchmark routing provider live, rate limit hoặc chi phí provider; provider-isolated evidence không thay thế production routing rehearsal.
- Chưa deploy/smoke frontend trên AWS trong M13B theo phạm vi owner đã khóa.
- Không production rollout trước license/provenance, security debt, backup retention và owner approval riêng.

Trạng thái closeout: `M13_PARTIAL — M13B_AWS_STAGING_VALIDATED — PRODUCTION_PENDING`.
