# Product Spec — P-036 Multi-Station Operator Coordination

Trạng thái: `APPROVED`

Ngày xác nhận: 2026-08-11

Nguồn xác nhận: chỉ dẫn của product owner trong task hiện tại.

Tài liệu này là source of truth được Git track cho phạm vi sản phẩm đã chốt. Nó thay thế các proposal/draft khi có mâu thuẫn. `.codex-local/SPEC.md` là bản ghi local hỗ trợ, không thay thế tài liệu này cho team.

## 1. Bài toán

Operator quản lý một mạng gồm nhiều trạm sạc EV có cấu hình và trạng thái khác nhau. Khi nhu cầu phân bố không đều hoặc charger gặp sự cố, một trạm có thể quá tải trong khi trạm khác còn tài nguyên. Hệ thống phải hỗ trợ operator tạo station recommendation có kiểm tra ràng buộc để giảm thời gian chờ và số yêu cầu không được phục vụ.

Hệ thống recommendation cho người lái, không force-route và không điều khiển phần cứng thật.

## 2. Người dùng và actor

- **Người dùng chính:** operator, theo dõi network state, recommendation, cảnh báo, KPI và kết quả xử lý sự cố.
- **Actor phụ:** người lái EV gửi charging request, nhận Top-K station recommendation và phản hồi accept/reject được mô phỏng.

MVP không bao gồm driver application hoàn chỉnh.

## 3. Phạm vi M1 đã duyệt

M1 xây dựng một vertical slice chạy trên dữ liệu mô phỏng:

```text
EV request
-> configurable stations
-> tính wait/capacity đơn giản
-> Top-K recommendation
-> simulated driver accept
-> deterministic validator
-> KPI
```

### In scope

- Mạng có số trạm configurable; demo dùng ít nhất hai trạm.
- Station, charger và EV request được biểu diễn bằng typed model trong memory.
- Workload mô phỏng có random seed và dữ liệu travel time/capacity đơn giản.
- Ba baseline:
  - `Nearest Station`;
  - `Least Loaded`;
  - `Earliest Estimated Completion`.
- Top-K recommendation với reason code và estimation cần thiết. Contract chi tiết baseline/scheduling M1.3 nằm tại [M1.3 contract](../plans/M1.3.md).
- Simulated initial accept/reject, commitment exact candidate, recovery/replan sau charger failure và scenario/KPI orchestration thuộc M1.4; chi tiết tại [M1.4 contract](../plans/M1.4.md). Cơ chế `commit_candidate` của M1.2 không tự làm thỏa simulated driver behavior.
- Deterministic validator kiểm tra connector compatibility, charger availability, charger/request power limit và site power cap trước khi plan được áp dụng. Contract chi tiết M1.2 được ghi tại [M1.2 contract](../plans/M1.2.md).
- Ba scenario đánh giá: `normal demand`, `uneven demand`, `charger failure`.
- KPI: average waiting time, unserved/rejected request rate và hard constraint violations, với semantics M1.4 tại [M1.4 contract](../plans/M1.4.md).
- Test đơn vị và integration/scenario test tương ứng.

### Out of scope

- PostgreSQL, Alembic, migration, auth, user management và persistence production.
- Tariff, electricity-cost/profit optimization và dynamic pricing.
- Forecasting, LP/MILP, rolling horizon và optimizer nâng cao.
- LLM Agent, LangGraph workflow, dashboard hoặc driver application.
- Hardware/OCPP, telemetry thật, routing/map platform, V2G và grid power-flow.

## 4. Contract M1

### Input tối thiểu

- `Station`: identifier, vị trí/travel-time mô phỏng, site power cap và danh sách charger.
- `Charger`: identifier, connector type, max power, availability và trạng thái faulted/available.
- `EVRequest`: identifier, vị trí mô phỏng, connector cần dùng, năng lượng cần nạp hoặc SOC/battery/target SOC, max charge power, deadline và max wait.
- `NetworkState`: stations, active/queued requests, committed plans và thời gian mô phỏng.
- `ScenarioConfig`: workload, seed và charger failure event nếu có.

### Output tối thiểu

- Top-K `StationRecommendation`: station id, rank, estimated travel/wait/charge/finish, feasibility, reason codes.
- `AcceptedPlan`: allocation đã được M1.4 accept và M1.2 validation pass, gồm charger/slot/power đơn giản. Candidate infeasible không tạo `AcceptedPlan`; lý do feasibility/validation nằm trong output tương ứng.
- `ValidationResult`: pass/fail và từng constraint bị vi phạm.
- `RequestOutcome`: final status, total wait, replan count và immutable committed-plan history cho một workload request.
- `ScenarioResult`: scenario kind, policy, seed, k, acceptance probability, immutable outcomes và KPI theo M1.4.

### Quy tắc tính đơn giản cho M1

- `Nearest Station` xếp hạng theo travel time mô phỏng.
- `Least Loaded` xếp hạng theo số committed plans tại station có `end_minute > current_minute`; queued requests không được tính vì chưa có station assignment.
- `Earliest Estimated Completion` xếp hạng theo travel time + estimated wait + estimated charging time.
- Chỉ recommendation/plan qua feasibility filter và validator mới được trả về là khả thi. Trong M1.2, `AcceptedPlan` chỉ bảo đảm allocation đã qua hard physical constraints; max wait, deadline và đủ năng lượng yêu cầu thuộc candidate generation/scheduling của M1.3.
- Charger failure khiến charger không khả dụng; M1.4 re-evaluate affected request trên toàn network. Failed charger bị loại theo M1.2, nhưng charger compatible AVAILABLE khác tại cùng failed station vẫn có thể được dùng. M1.2 chỉ đánh dấu charger faulted, trả affected request IDs và giữ nguyên committed plans/active requests.

## 5. Acceptance criteria M1

1. Cùng config, workload và seed cho kết quả tái lập.
2. Có ít nhất hai cấu hình network khác nhau mà code không hard-code số trạm.
3. Cả ba baseline tạo Top-K recommendation trên cùng một network state.
4. Validator phát hiện connector mismatch, charger unavailable, power limit exceeded và site power cap violation.
5. Simulated accept chỉ tạo plan khi validator pass.
6. Ba scenario `normal demand`, `uneven demand`, `charger failure` đều chạy và xuất KPI.
7. `hard constraint violations = 0` cho mọi plan được áp dụng.
8. Test bao phủ domain, baseline, validator và scenario integration; Ruff, mypy và pytest đạt.

## 6. Quyết định còn mở sau M1

Ranh giới M2 API/application được điều chỉnh bởi [M2 API Contract](M2_API_CONTRACT.md). M2 D01–D18, M2.1 D01–D12, M2.2 D01–D14 và M2.3 D01–D10 đã `APPROVED`; M2 và M2.1–M2.4 đều `COMPLETED`. Chỉ các mục `OPEN/TODO` còn lại trong contract đó chưa chốt về M2 API/application.

- Độ dài time slot, cách phân phối workload và network demo chuẩn.
- Policy/optimizer vượt quá ba baseline.
- Persistence, UI, Agent, forecasting và các integration thật.
- Ngưỡng định lượng để kết luận policy cải thiện KPI.

## 7. Roadmap sau M2 — không thuộc implementation M1/M2

Status: `APPROVED` roadmap / future milestone direction
Approver: Product Owner
Approval date: 2026-08-14

Approval này chỉ áp dụng cho future roadmap direction; không thay đổi bất kỳ M1/M2 contract hoặc semantics nào.

Năng lực bắt buộc ở milestone sau là joint charging optimization cấp station; multi-station coordination đơn thuần là chưa đủ. Đây là roadmap kiến trúc, không thay đổi API/semantics M1/M2 đã chốt:

- Khi kết nối bình thường, EV giữ charger assignment đã lock; chỉ future charging power được re-optimize. Charger reassignment chỉ qua recovery/failure workflow explicit.
- Charging completion không đồng nghĩa charger release: electrical power có thể về zero nhưng charger/parking bay vẫn `OCCUPIED`; chỉ vehicle/session release hoặc event kiểu `VEHICLE_DEPARTED` mới làm charger available.
- Past execution là immutable; accepted session hiện có là protected obligation. `M2.3 committed_plans` vẫn là current `NetworkState` allocations, không phải history/session model.
- Optimizer tương lai cần internal session/optimization state riêng, gồm remaining energy, deadline/departure, max power, connector và execution/occupancy status.
- Solver sở hữu numerical optimization; deterministic validator sở hữu physical feasibility; Agent chỉ bounded orchestration/communication, không đưa numerical charging decision.
- Tariff/idle-fee là deterministic subsystem. Agent sau này có thể gửi predicted-completion, grace-period hoặc idle-fee alert nhưng không tự đặt/invent fee.
- Hard constraint của driver, như `allowed_station_ids`, không được Agent tương lai silently override.

M3.1 Station Optimization Core: `COMPLETED` theo contract v2.1 `APPROVED` và
solver spike PASS 8/8; closeout evidence nằm tại [M3.1 plan](../plans/M3.1.md).
M3.2 Runtime Reoptimization: `COMPLETED`; chi tiết/evidence tại [M3.2 plan](../plans/M3.2.md).
M3.3 Multi-station Verified Offers & Rerouting: `COMPLETED`; chi tiết/evidence tại [M3.3 plan](../plans/M3.3.md).
Parent M3: `COMPLETED` — core engine complete. Aggregate pytest, Ruff, format,
full mypy baseline review và `git diff --check` đã được ghi nhận trong
[M3 parent closeout](../plans/M3.md). MVP completion, Agent/M4 và final MVP
acceptance vẫn là công việc về sau.

M4 v1.1 Solver-Grounded Operations Agent: `READY`, theo
[M4 Agent Contract](M4_AGENT_CONTRACT.md) và [M4 plan](../plans/M4.md). M4 là
solver-grounded operations layer phía trên M3; không thay thế authority của
optimizer, verifier hoặc runtime state machine. M4 MVP chưa có runtime write
authority; notification qua deterministic adapter là side effect duy nhất.
M4 là milestone bắt buộc trước final MVP acceptance/closeout.

## 8. Tài liệu liên quan

- [Kế hoạch M1](../plans/M1.md)
- [Kế hoạch M2](../plans/M2.md)
- [Quy ước làm việc](../../CONTRIBUTING.md)
- [Proposal nguồn](../product-discovery/ev-charging-network/README.md)
