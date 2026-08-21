# M5 Economic / Cost Optimization Contract — DRAFT

Status: `DRAFT — D01–D13 APPROVED`

Milestones: `M5.1 IMPLEMENTED / M5.2 IMPLEMENTED / M5.3.1 DESIGN APPROVED / M5.3.2 IMPLEMENTED — PENDING TARGETED REVIEW / M5.3.3 IMPLEMENTED — PENDING CLOSEOUT / M5.3.4 IMPLEMENTED — PENDING NARROW REVIEW / M5.4 NOT STARTED`

Date: 2026-08-20

Tài liệu này mô tả M5.1/M5.2, ghi nhận D01–D13 đã được Product Owner phê duyệt
và giữ ranh giới M5.2 ngoài M3. Nó không thay đổi contract `APPROVED` của
M1–M4. Independent technical review đã deny M5.3.2 coding authority; design
repair phải qua targeted technical re-review trước implementation.

## Task contract của foundation hiện tại

### Mục tiêu

Tạo một evaluator deterministic, read-only để chấm chi phí điện của một
allocation đã tồn tại dựa trên actual `ChargingSlice`, cùng metric scheduled
site peak và demand-cost component tùy chọn.

### Non-goals

- Không chọn, xếp hạng, commit hoặc sửa allocation.
- Không thay objective/canonical partition của M3.
- Không thay verifier, runtime authority, network-offer hoặc E2E/KPI semantics.
- Không monetize waiting, unserved request hoặc service quality.
- Không thêm driver-facing price, revenue, profit, dynamic pricing hoặc tariff
  mặc định.
- Không tuyên bố dữ liệu synthetic là tariff vận hành của VinFast, V-Green hoặc
  VinUni.

### Phạm vi file

- `src/economics/`: typed inputs/results và pure evaluator.
- `tests/test_economics/`: synthetic fixtures và focused verification.
- Tài liệu draft này.

### Input và output

Input là immutable/read-only slice shape tương thích trực tiếp với M3
`ChargingSlice`, một `TariffSchedule | None`, và một
`DemandChargeInput | None`. Output là `OperatingCostEvaluation` chứa energy
breakdown, scheduled site peak, optional demand contribution, total của các
component đã được cung cấp và provenance.

### Acceptance criteria

Foundation phải chứng minh conversion kW/minute sang kWh, flat/TOU/boundary
tariff, actual allocated power, missing tariff, optional peak cost, provenance,
non-mutation và consumption của canonical M3 output. M5.1 vẫn là read-only
evaluation; M5.2 được Product Owner kích hoạt riêng ngày 2026-08-20. M5.3.1
design đã được duyệt; M5.3 implementation vẫn chưa bắt đầu.

## A. Current economic-data inventory

| Nguồn canonical | Dữ liệu hiện có | Có thể dùng kinh tế ở Phase 1 |
|---|---|---|
| `Station` | `site_power_cap_kw`, chargers | Physical cap/context; không phải tariff hoặc demand charge |
| `Charger` | connector, `max_power_kw`, status | Physical nameplate/availability; không được dùng thay allocated power |
| `EVRequest` / M3 candidate | required/remaining kWh, EV max kW, arrival/earliest start, deadline | Service demand và feasibility context |
| M3 `ChargingSlice` | station/request/charger, `[start_minute, end_minute)`, `allocated_power_kw` | Đủ để tính scheduled energy bằng actual power và duration |
| M3 `SessionAssignment` | charger và occupancy start | Physical occupancy; không tự tạo energy hoặc cost |
| M3.2 `ReferencePlan` | future assignments và charging slices | Có thể chấm offline một future reference schedule |
| M3.2 runtime session | remaining kWh, deadline, max power, phase/status/lock | Protected/runtime authority; evaluator không mutate hoặc reinterpret |
| M3.3 `StationOffer` | exact verified candidate assignment/slices | Có thể chấm offline offer evidence; offer vẫn không phải reservation |
| M1/E2E evaluation | wait, served/rejected/unserved, hard violations | KPI service hiện hành; không phải monetary fields |

M3 có đủ actual scheduled electrical power và interval để tính scheduled
charging energy. Các slice đồng thời tại cùng station cũng đủ để tính peak của
chính charging schedule. `site_power_cap_kw` chỉ là hard physical upper bound;
nó không phải observed peak và không phải giá điện.

## B. Missing economic inputs

Repository hiện không có các input canonical sau:

- electricity procurement tariff, currency, effective version hoặc nguồn dữ
  liệu vận hành;
- mapping từ simulation minute sang real billing calendar/time zone;
- metered site import, charging loss/efficiency và non-EV auxiliary/base load;
- utility demand interval, billing-period maximum, ratchet, tier, fixed fee,
  tax hoặc công thức demand charge;
- driver-facing charging price, idle fee, discount, tax, payment hoặc revenue;
- station fixed/variable operating costs ngoài electricity procurement;
- approved exchange-rate/currency-conversion semantics.

Do đó scheduled energy cost không phải utility invoice, và scheduled charging
peak không phải billed site demand khi chưa có meter/base-load/billing rules.

## C. Offline evaluator architecture

`src/economics` là pure namespace độc lập với solver và API:

```text
existing canonical slice-shaped allocation
        + explicit tariff or None
        + optional explicit demand coefficient
        -> validate evaluation input shape
        -> split slices at tariff boundaries
        -> energy and energy-cost contributions
        -> concurrent scheduled charging peak
        -> optional demand contribution
        -> typed OperatingCostEvaluation
```

`ScheduledPowerSlice` là structural read-only protocol. Vì vậy M1
`AcceptedPlan`, M3 `ChargingSlice`, M3.2 `ReferencePlan.charging_slices` và
M3.3 verified candidate slices có thể được đưa vào evaluator mà economics
không import solver backend hoặc mutate canonical state.

Public Phase-1 surface không nhận `Station`, không đọc charger nameplate, không
gọi optimizer/verifier và không có ranking function.

## D. Energy-cost semantics

- Thời gian dùng absolute simulation minute và half-open interval
  `[start_minute, end_minute)`.
- Mỗi contribution dùng `Decimal(str(allocated_power_kw))` và:

```text
duration_hours = (end_minute - start_minute) / 60
energy_kwh = allocated_power_kw * duration_hours
energy_cost = energy_kwh * price_per_kwh
```

- Slice giao nhiều tariff window được split đúng tại từng boundary; không đổi
  physical allocation.
- Tariff window không được overlap. Gap trong coverage trả
  `UNAVAILABLE / TARIFF_COVERAGE_GAP`; evaluator không publish partial total.
- `tariff=None` trả `UNAVAILABLE / TARIFF_NOT_SUPPLIED`; không có tariff mặc
  định hoặc giá suy đoán.
- Tariff supplied phải có currency tường minh. Evaluator không tự convert
  currency.
- Giá hữu hạn có thể âm; foundation không tự đặt business rule cấm một market
  signal âm. Nguồn và tính hợp lệ vận hành vẫn thuộc D04.

## E. Peak-demand semantics

Current M3 slice semantics đủ để tính:

```text
scheduled_site_peak_kw
= max(total allocated charging power active in each half-open segment)
```

Metric này dùng actual scheduled power, không dùng tổng charger nameplate và
không dùng `site_power_cap_kw` làm observed peak.

Không có demand coefficient thì peak metric vẫn available, còn cost component
là `DISABLED / DEMAND_COEFFICIENT_NOT_SUPPLIED`. Nếu caller cung cấp explicit
`coefficient_per_peak_kw`, evaluator tính prototype contribution:

```text
demand_contribution = scheduled_site_peak_kw * coefficient_per_peak_kw
```

Đây chỉ là caller-supplied offline coefficient, không tuyên bố là utility
demand-charge formula. Một công thức billing thật cần D05 cùng meter/base load,
demand interval và billing-period semantics.

## F. Revenue and profit support assessment

Repository không có driver-facing charging price, transaction/payment,
discount/tax, idle-fee revenue hoặc operating-cost ledger. Electricity
procurement cost không được đồng nhất với driver tariff hoặc charging revenue.

**A PROFIT-BASED OBJECTIVE IS OUT OF SCOPE.**

Phase 1 chỉ đánh giá electricity procurement cost cộng optional peak
contribution được caller cung cấp. Một phase profit-based chỉ có thể được đề
xuất lại sau khi có dữ liệu driver pricing/revenue và accounting semantics.

## G. Provenance

Economic inputs dùng đúng vocabulary:

- `REAL`;
- `DERIVED`;
- `CALIBRATED_SYNTHETIC`;
- `PURE_SYNTHETIC`.

`TariffSchedule` và `DemandChargeInput` mang provenance; output giữ provenance
của từng component và tập provenance input. Prototype fixtures dùng
`PURE_SYNTHETIC`, currency `TEST_CURRENCY`, và chỉ tồn tại trong test. Enum
provenance không tự chứng minh nguồn dữ liệu; production ingestion về sau còn
cần source identifier, effective version và audit evidence.

## H. Synthetic test fixtures

Focused test fixtures gồm:

- flat tariff `0.20 TEST_CURRENCY/kWh`;
- TOU tariff `0.10` trước minute 30 và `0.20` từ minute 30;
- một slice đi qua minute 30;
- hai allocation được M3 verifier xác nhận feasible nhưng nằm ở hai price
  window khác nhau;
- concurrent slices tạo scheduled peak;
- missing tariff và tariff-coverage gap.

Mọi giá trị trên là `PURE_SYNTHETIC`; chúng không phải dữ liệu vận hành hoặc
benchmark evidence.

## Current KPI boundary

M1 và current E2E comparison tiếp tục có đúng service/safety KPI hiện hành:
average wait, unserved/rejected rate và hard-constraint violations. M5 Phase 1
không thêm monetary KPI vào `ScenarioMetrics`, không đổi denominator/status và
không thay four-policy E2E comparison.

## Phased roadmap

### M5.1 / PHASE 1 — Offline cost evaluation (`IMPLEMENTED`)

Implemented by this foundation: read-only scoring of an existing allocation.
Không có allocation decision hoặc canonical objective change.

### M5.2 / PHASE 2 — Cost-aware verified-offer ranking (`IMPLEMENTED`)

Đây là một opt-in economic ranking layer nằm ngoài M3, chỉ nhận exact canonical
offers đã `VERIFIED_FEASIBLE`, gọi offline evaluator, gắn economic evidence và
tạo một thứ tự kinh tế riêng cho comparison set được caller cung cấp. M5.2
không sửa M3 coordinator, frozen M3.3 D13, `StationOffer`,
`NetworkRecommendationResult`, M4 hoặc E2E public contracts.

### M5.3 / PHASE 3 — Cost-aware optimization inside M3 (`M5.3.2 IMPLEMENTED / REVIEW PENDING`)

M5.3.1 design và D08–D13 đã được Product Owner phê duyệt. Exact repaired
M5.3.2 contract và public-contract boundary được ghi trong
[`M5_COST_AWARE_SOLVER_CONTRACT_DRAFT.md`](M5_COST_AWARE_SOLVER_CONTRACT_DRAFT.md).

- M5.3.2: opt-in M3.1 station solver only; implemented under Product Owner
  authorization ngày 2026-08-21 and pending targeted review.
- M5.3.3: additive M5-owned initial-network wrapper evaluates the complete
  canonical M3.3 verified-offer set, then uses M5.2 ranking before applying
  Top-K. M3.3 remains the rolling-runtime physical/verifier authority; this
  wrapper does not replace its station solver with M5.3.2 because their state
  contracts differ. Missing/incomparable tariffs preserve canonical order with
  explicit M5.2 evidence.
- M5.3.4: additive M5-owned future-plan wrapper over the existing M3.2 rolling
  model. It never invokes Transaction A/B or installs a plan; M3.2 transition
  authority remains unchanged. The wrapper returns M5.1 evidence and fails
  closed for missing coverage/input. It does not claim `PROVEN_OPTIMAL` until
  the rolling backend exposes the M5.3.2 raw-incumbent certificate data.
- Product/M4/E2E/API/UI exposure cần phase và approval riêng.

D09 giữ nguyên canonical grid. TOU tariff được compile từ exact Decimal thành
exact rational coefficient, rồi common-scale/GCD-reduced integer objective chỉ
khi có order/backend certificate; không thêm tariff breakpoint vào grid.

### M5.4 / PHASE 4 — Optional revenue/accounting objective (`NOT STARTED`)

Future only và chỉ khi có canonical driver-pricing/revenue data, accounting
semantics và D06 được approve.

## J. Approved M5.3.2 integration point — not implemented

Thay đổi nhỏ nhất là thêm một M5-owned explicit opt-in wrapper cho M3.1 station
optimization và một private cost-aware M3.1 objective path. Legacy
`optimize_station` không nhận tariff và giữ exact behavior. Mỗi canonical slot
dùng exact rational tổng `overlap_duration_hours * tariff_price`; một positive
common scale và GCD reduction tạo integer solver coefficients. Context chỉ được
admit khi certificate chứng minh order preservation, exact integer-to-double
representation và backend-safe magnitude/scaling. M5.1 giữ nguyên Decimal
operation order trên normalized slices và vẫn là published economic truth.

Pipeline authority phải giữ nguyên:

```text
hard protected obligations / physical locks / deadlines / availability / site cap
-> solver candidate and approved objective chain
-> canonical normalization
-> independent physical verifier
-> publish only verified allocation
-> optional offline economic evidence
```

Cost không phải hard-constraint penalty và không được làm plan invalid trở
thành acceptable. `UNRESOLVED` vẫn là `UNRESOLVED`; runtime Transaction A/B,
reference/fallback authority, connected-EV lock, immutable past và verifier
authority không đổi.

Ở network level, M5.2 có thể nhận cost evidence từ exact verified
`StationOffer` allocation theo D07 mà không sửa M3.3. Verified offer vẫn không
phải reservation.

## K. PRODUCT OWNER DECISIONS D01–D13

Metadata chung: Product Owner / user phê duyệt D01–D13 ngày 2026-08-20.
Alternative bị loại chung là weighted aggregate objective không có calibrated
coefficients. Các quyết định này định hướng M5; chúng không sửa ngược frozen
M3/M4/E2E contracts và không tự cấp quyền implementation.

### D01 — Objective formulation: `APPROVED`

Chọn lexicographic objective theo đúng thứ tự:

1. physical feasibility / safety;
2. protected obligations;
3. hard deadline satisfaction;
4. maximize served requests / avoid unserved;
5. minimize operator electricity procurement cost;
6. minimize waiting / instability among economically equivalent plans.

Không dùng weighted tổng trong phase hiện tại. Lý do là project chưa có dữ
liệu đủ để calibration các hệ số khác đơn vị; lexicographic ordering giữ được
priority có thể giải thích và kiểm chứng. Impact: M5.2 chỉ áp dụng cost sau khi
offer đã verified; M5.3.2 design đặt cost sau proven served-request optimum và
trước completion/waiting objectives, nhưng implementation chưa được kích hoạt.

### D02 — Cheaper energy versus waiting: `APPROVED`

Cho phép trade-off waiting để giảm cost chỉ sau khi physical constraints,
protected obligations, hard deadlines và served-request priority đã được thỏa.
Waiting không được monetized bằng hệ số giả; giữa các plan có cùng economic
cost, waiting/stability là phase sau. Impact: M5.2 có thể ưu tiên offer rẻ hơn
trong tập comparison hợp lệ dù completion/wait khác nhau nhưng vẫn đạt hard
deadline; M5.3 solver implementation chưa được kích hoạt.

### D03 — Deadline/service dominance: `APPROVED`

Service obligations và deadline luôn lexicographically dominate cost. Cost
không được làm một request trễ deadline, làm giảm số request được phục vụ hoặc
vi phạm site cap/hard constraint. Impact: economic evidence không phải penalty
cho feasibility và không thay verifier authority.

### D04 — Tariff source/provenance: `APPROVED`

Hỗ trợ đúng bốn provenance class `REAL`, `DERIVED`,
`CALIBRATED_SYNTHETIC`, `PURE_SYNTHETIC`. Nếu chưa có tariff thật, MVP economic
demo dùng một tariff được caller cung cấp rõ và gắn `PURE_SYNTHETIC`; không có
silent default và không claim tariff vận hành thật. Production source owner,
currency/calendar mapping, effective version, refresh/staleness và audit
evidence vẫn phải được supplied trong một ingestion/public contract tương lai;
M5.2 không được tự invent các dữ liệu này.

### D05 — Peak-demand charging semantics: `APPROVED`

Scheduled site peak được đánh giá như metric. Demand-charge contribution là
optional và chỉ enabled khi caller cung cấp explicit coefficient/rule. Không
invent tariff demand charge thật và không đưa demand charge vào initial
canonical optimization objective khi chưa có tariff definition được supplied.
Impact: M5.2 chỉ so sánh total có demand component khi toàn comparison set dùng
cùng một explicit component mode; nếu không, scheduled peak chỉ là evidence.

### D06 — Operator cost versus profit: `APPROVED`

M5 tối ưu operator electricity procurement cost. Mọi objective dựa trên profit
nằm ngoài scope cho tới khi có driver-facing pricing, revenue và các accounting
input cần thiết. Tài liệu, code và UI hiện tại không được claim rằng M5 tối ưu
profit.

### D07 — Network-level offer ranking: `APPROVED`

Trong first cost-aware integration phase, economic cost chỉ rank/tie-break giữa
các alternative đã `VERIFIED_FEASIBLE` và có comparison hợp lệ. Cost không thể
chuyển `UNRESOLVED`, `PROVEN_INFEASIBLE` hoặc `INVALID_RESULT` thành feasible
offer. M5.2 là lớp ranking explicit ngoài M3; canonical M3 order vẫn nguyên vẹn
và là fallback/tie-break khi cost bằng nhau hoặc không thể so sánh.

### D08 — Solver surface: `APPROVED`

M5.3 là opt-in; initial implementation chỉ áp dụng cho M3.1 station
optimization. Economic mode disabled giữ exact legacy M3.1 behavior, objective
chain, status và deterministic output mà không cần tariff. Không wire M5.3.2
vào M3.2, M3.3, M4, E2E hoặc Product API/UI.

### D09 — Tariff breakpoints: `APPROVED`

Không alter/refine canonical optimization grid vì tariff boundary. Compiler
dùng exact half-open interval overlap và exact Decimal-to-rational conversion để
tạo coefficient cho mỗi canonical slot có constant allocated power. Solver chỉ
nhận common-scaled/GCD-reduced integer coefficients sau objective-order/backend
certificate. Không interpolation hoặc silent quantization. M5.1 post-solve
evaluation vẫn là authoritative published economic calculation.

### D10 — Cost coverage: `APPROVED`

Economic solve yêu cầu complete tariff coverage cho mọi economically relevant
decision interval. Missing coverage không được thành zero/infinity, bị ignore
hoặc thêm physical prohibition làm đổi feasibility.

### D11 — Invalid input and fallback: `APPROVED`

Explicit economic request với invalid/incomplete/incompatible input phải fail
closed qua narrow M5.3 typed surface, không silent fallback sang legacy
objective. Economic mode disabled vẫn chạy legacy bình thường. Không đổi M3
public status nếu additive wrapper có thể giữ boundary.

### D12 — Numeric reconciliation: `APPROVED`

Binary64 solver arithmetic chỉ là implementation detail; admitted tariff
coefficients phải có exact rational-to-integer order certificate. Allocation
sau solve phải được M5.1 Decimal evaluator chấm lại. Không dùng fixed absolute/relative
currency tolerance. Reconciliation dùng analytic, actual-model bounds cho dot
product, ULP, freeze row, normalization và M5.1 operation order; admitted integer
coefficient conversion có zero coefficient error. Bounds không đổi tariff,
feasibility, business equality hoặc economic tie semantics. Mismatch không được
claim economic proof.

### D13 — Economic proof and timeout: `APPROVED`

Chỉ claim economic optimum khi preceding service stages và cost stage đều có
required `OPTIMAL` proof, cost đã freeze trước later objectives, physical
verification pass và M5.1 reconciliation pass. Economic proof còn yêu cầu exact
objective-order certificate, complete raw incumbent và exact publication guard
không cho later plan đắt hơn stored economic snapshot. Timeout trước cost proof
là economic `UNPROVEN`; timeout sau proven/frozen cost chỉ giữ proof nếu final
hoặc fallback snapshot verified/reconciled. `UNRESOLVED`/`TIME_LIMIT` không trở
thành infeasibility.

## L. M5.2 PLAN — COST-AWARE VERIFIED-OFFER RANKING

### A. Updated D01–D07 status

D01–D07 đều `APPROVED` theo section K. Product Owner kích hoạt implementation
M5.2 ngày 2026-08-20. M5.3 solver objective và mọi public integration vẫn chưa
được phép triển khai.

### B. Exact M5.2 boundary

```text
caller-selected canonical M3.3 offers in existing order
-> require every input offer to be VERIFIED_FEASIBLE
-> evaluate each exact candidate_charging_slices allocation offline
-> establish whether the whole comparison set is economically comparable
-> attach immutable economic evidence without changing StationOffer
-> if comparable, return a separate cost-aware order
-> otherwise preserve canonical input order with explicit unavailable reason
```

M5.2 không evaluate station, không gọi solver/verifier, không tạo offer, không
lọc/reclassify diagnostics, không mutate allocation và không commit/reserve.
Nó chỉ rank comparison set được caller cung cấp; output phải ghi rõ scope/count
và không claim network-global cheapest nếu input đã bị M3 Top-K truncate.

### C. Required input fields

- một ordered tuple các exact canonical `StationOffer`, trong M3 order hiện có;
- với mỗi offer: existing `station_id`, `status`, `candidate_assignment`,
  `candidate_charging_slices`, `travel_minutes`, `completion_minute` và proof /
  verification metadata; M5.2 không tạo bản allocation thay thế;
- explicit `TariffSchedule` cho từng station được so sánh, gồm currency,
  windows và provenance;
- optional `DemandChargeInput` cho từng station chỉ khi explicit rule được
  supplied;
- comparison context ghi canonical policy/order và phạm vi offer caller đã
  supplied để evidence không bị hiểu là toàn-network optimum.

MVP demo có thể truyền explicit `PURE_SYNTHETIC` tariff. Missing input không
được tự fallback sang synthetic hoặc zero price.

### D. Economic evidence output

Một M5-owned immutable result/wrapper, không thêm field vào `StationOffer`, cần
giữ tối thiểu:

- exact original offer reference/identity và `station_id`;
- canonical rank và economic rank nếu available;
- `OperatingCostEvaluation`: total energy, energy-cost contributions, scheduled
  site peak, optional demand contribution, total cost và currency;
- input provenance và demand-component enabled/disabled state;
- comparison status/reason, comparison-set size và ordering key đã áp dụng;
- statement rằng offer vẫn non-binding và chỉ `VERIFIED_FEASIBLE` từ M3.

### E. Ranking semantics

1. Reject toàn M5.2 call nếu input chứa offer không phải
   `VERIFIED_FEASIBLE`, missing exact allocation hoặc verifier status không
   `PASS`; không filter im lặng.
2. Economic comparison chỉ valid khi mọi offer có evaluated energy cost, cùng
   currency và cùng component mode (demand disabled cho tất cả hoặc supplied
   explicit cho tất cả).
3. Khi valid, sort ascending theo exact `Decimal total_cost`.
4. Khi total cost bằng nhau, giữ canonical M3 rank; canonical order đã có final
   deterministic station-id tie-break theo M3.3 D13.
5. Khi bất kỳ offer nào unavailable/not comparable, không đẩy offer đó xuống
   cuối vì đây sẽ là implicit economic claim; trả canonical order nguyên vẹn và
   explicit comparison-unavailable evidence cho toàn set.
6. Empty/singleton set giữ nguyên; không claim có economic advantage.

### F. Interaction with current canonical ranking

Default M3.3 ranking theo `EARLIEST_COMPLETION`, `SHORTEST_TRAVEL` hoặc
`PREFERRED_STATION` không đổi. M5.2 tạo secondary opt-in result riêng ngoài M3;
canonical rank luôn được giữ trong evidence và dùng làm equal-cost/fallback
order. M4, E2E và caller hiện tại tiếp tục nhận canonical
`NetworkRecommendationResult` cho tới khi có integration contract riêng.

### G. Public-contract changes, if any

Không cần public-contract change để triển khai một pure internal/offline M5.2
ranker theo boundary này. Việc thay default M3 return order, thêm economic field
vào `StationOffer`/`NetworkRecommendationResult`, expose qua HTTP/UI/M4 hoặc
đưa cost vào pre-Top-K coordinator flow đều là public/frozen-contract change và
không thuộc M5.2 plan này.

### H. Files implemented

- `src/economics/ranking.py` — pure validation/comparison/ranking layer;
- `src/economics/models.py` — M5-owned comparison input/evidence/result types;
- `src/economics/__init__.py` — explicit internal exports;
- `tests/test_economics/test_ranking.py` — focused M5.2 contract tests;
- `docs/spec/M5_ECONOMIC_OPTIMIZATION_CONTRACT_DRAFT.md` — decision/plan
  evidence;
- `.codex-local/LOG.md` — local status and verification evidence.

Không đề xuất sửa `src/network_offers/`, `src/agents/`, `src/application/`, API
schema hoặc E2E code trong M5.2 internal boundary.

### I. Tests implemented

- reject non-verified, missing allocation và verifier-not-pass input;
- cheaper comparable offer ranks first và exact offer/allocation is preserved;
- equal exact `Decimal` cost preserves canonical rank;
- flat/TOU tariffs and per-station schedules produce expected evidence;
- missing tariff/coverage, mixed currency hoặc mixed demand-component mode
  preserve canonical order với explicit unavailable reason;
- demand contribution chỉ tham gia khi supplied cho toàn comparison set;
- all four provenance classes pass through without upgrading trust;
- empty/singleton behavior, deterministic repeatability và total non-mutation;
- regression: M3.3 three-policy canonical ranking/Top-K remains byte-for-byte
  semantically unchanged;
- scoped Ruff, format, mypy, economics/M3.3 tests, full pytest và
  `git diff --check` khi implementation task được kích hoạt.

Implementation evidence ngày 2026-08-20, reconciled trên Product MVP base
`32fe1ae165478cbd20407dc59f8693314404e1b5`:

- M5.2 ranking focused: `21 passed`;
- full economics: `33 passed`;
- full M3.3 network offers, gồm canonical coordinator ranking: `72 passed`;
- full backend: `724 passed`;
- Ruff check: `PASS`; Ruff format check: `147 files already formatted`;
- scoped mypy `src/economics`: `PASS` (`4 source files`);
- tracked và untracked `git diff --check`: `PASS`.

### J. Blocker requiring Product Owner approval

Không có blocker cho pure internal/offline ranker đúng boundary B–G. Cần dừng
và xin Product Owner approval nếu implementation muốn:

- thay frozen M3.3 D13/default Top-K order hoặc chen cost trước M3 Top-K;
- thêm economic fields/result vào M3, M4, E2E, HTTP hoặc UI public contract;
- gọi M5.2 là network-global cheapest khi comparison set không đầy đủ;
- đưa demand charge vào canonical objective mà chưa có explicit tariff rule;
- tự bắt đầu M5.3 solver code khi targeted technical review chưa cấp authority,
  hoặc bắt đầu profit/revenue optimization.

## Risks and fallback

- Tariff thiếu/gap: trả typed unavailable, không fallback sang synthetic price.
- Currency mismatch: reject input; không tự convert.
- Thiếu billed-demand semantics: chỉ publish scheduled charging peak.
- Thiếu driver pricing: không tính revenue/profit.
- M5.3.2 coding authority đã bị independent technical review deny: không sửa
  optimizer trước targeted technical re-review verdict.
- Economic input không comparable: giữ canonical order và trả explicit
  unavailable evidence; không suy diễn missing cost thành đắt/rẻ.

## M. M5.2 implementation and usage

Implementation nằm hoàn toàn trong `src/economics/`:

- `rank_verified_offers_by_cost(...)` nhận ordered canonical offers, tariff map,
  explicit `EconomicComparisonContext` và optional demand-charge map;
- `EconomicOfferEvidence`, `EconomicallyRankedOffer` và
  `EconomicRankingResult` wrap exact `StationOffer` mà không sửa type M3;
- toàn set chỉ được reorder khi mọi offer comparable; nếu không, result có
  `ranking_applied = False`, explicit unavailable reason và giữ canonical order;
- sort key duy nhất là `(Decimal(total_cost), canonical_rank)`.

Ví dụ offline với tariff test synthetic:

```python
from decimal import Decimal

from src.economics import (
    EconomicComparisonContext,
    EconomicInputProvenance,
    TariffSchedule,
    TariffWindow,
    rank_verified_offers_by_cost,
)
from src.network_offers import NetworkPolicy

tariffs = {
    offer.station_id: TariffSchedule(
        currency="TEST_CURRENCY",
        windows=(TariffWindow(0, 24 * 60, Decimal("0.20")),),
        provenance=EconomicInputProvenance.PURE_SYNTHETIC,
    )
    for offer in canonical_result.offers
}

economic_result = rank_verified_offers_by_cost(
    canonical_result.offers,
    tariffs_by_station=tariffs,
    context=EconomicComparisonContext(
        currency="TEST_CURRENCY",
        canonical_policy=NetworkPolicy.EARLIEST_COMPLETION,
    ),
)
```

`TEST_CURRENCY` và `PURE_SYNTHETIC` ở đây chỉ là demo evidence, không phải giá
vận hành của VinFast, V-Green hoặc VinUni. `canonical_result` vẫn nguyên vẹn;
economic order/evidence chỉ nằm trong `economic_result`.

M5.2 IMPLEMENTED — READY FOR INDEPENDENT REVIEW
