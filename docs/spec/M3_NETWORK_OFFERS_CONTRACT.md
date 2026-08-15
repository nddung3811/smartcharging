# M3.3 Multi-station Verified Offers & Rerouting Contract v1.2

Status: `APPROVED`

Approver: Product Owner / user

Approval date: 2026-08-15

Đây là source of truth đã frozen cho M3.3 D01–D16. Contract này xây trên
[M3.1 Station Optimization Contract](M3_STATION_OPTIMIZATION_CONTRACT.md) và
[M3.2 Runtime Reoptimization Contract](M3_RUNTIME_REOPTIMIZATION_CONTRACT.md),
không thay đổi semantics M1, M2, M3.1 hoặc M3.2.

## D01 — Scope và ranh giới

M3.3 nhận một network request và một coherent network snapshot, tạo
hypothetical candidate cho từng station đủ điều kiện, lấy verified station
offers, xếp hạng deterministic và trả Top-K. Cùng boundary này hỗ trợ reroute
recommendation cho session `DISRUPTED`.

M3.3 không có Agent/NLP, reservation, physical vehicle movement, tariff,
database, MARL hoặc mutation của station runtime thật. M3.3 không thêm public
HTTP API.

## D02 — Coherent network snapshot và thời gian

`NetworkSnapshot` có:

- `current_minute`;
- tập station runtime states.

Mọi station runtime state phải có `current_minute` bằng
`NetworkSnapshot.current_minute`; mọi station ID phải unique. Request phải có
`request_minute == NetworkSnapshot.current_minute`. Vi phạm coherence là
invalid input của toàn request, không phải station infeasibility.

## D03 — Station constraints và preference

`allowed_station_ids` có semantics:

- `None`: mọi station trong snapshot đều được phép;
- tuple rỗng: invalid input;
- tuple có giá trị: ID phải unique và mọi ID phải tồn tại trong snapshot.

`preferred_station_id`, nếu có, phải tồn tại trong snapshot.

Policy `PREFERRED_STATION` bắt buộc có `preferred_station_id`, và preferred
station phải thuộc tập station được evaluate. Với policy khác, preferred
station được bỏ qua; nó có thể nằm ngoài `allowed_station_ids` nhưng vẫn phải
là station đã biết. Coordinator không được silently broaden
`allowed_station_ids`.

## D04 — Travel, arrival và horizon

Chỉ station thực sự được evaluate mới bắt buộc có `travel_minutes`; giá trị
phải là số phút không âm. Thiếu travel của một evaluated station làm toàn
request invalid. Travel key trỏ tới station không tồn tại cũng invalid. Entry
dư cho station tồn tại nhưng không được evaluate là hợp lệ và bị bỏ qua.

Với mỗi station:

```text
arrival_minute = request_minute + travel_minutes
candidate earliest start = arrival_minute
```

Nếu `arrival_minute >= candidate deadline`, station là
`PROVEN_INFEASIBLE` với reason `ARRIVAL_NOT_BEFORE_DEADLINE`; coordinator
không gọi solver cho station đó.

Offer horizon là giá trị lớn nhất của:

- rolling base horizon của station;
- deadline của mọi existing incomplete `PROTECTED` session;
- candidate deadline.

## D05 — Network identity và reroute source

Với initial request, request ID phải vắng mặt trong mọi active runtime session
trên toàn network. Active request IDs phải unique trên toàn network.

Với reroute request:

- request ID phải tồn tại đúng một lần tại source station;
- source session phải có service status `DISRUPTED`;
- target station không được chứa cùng request ID;
- source station bị loại khỏi target set vì same-station recovery thuộc M3.2.

Nếu sau khi loại source không còn target đủ điều kiện, result phải có
`offers = ()`, `diagnostics = ()` và
`result_reason = NO_ELIGIBLE_TARGET_STATION`.

## D06 — Hypothetical evaluation và non-mutation

Mỗi station được evaluate bằng một immutable hypothetical view chứa
`CandidateRequest` cùng prior/reference cần thiết. Evaluation không được:

- phát `SessionAdmitted`;
- tăng event sequence;
- clear hoặc thay reference;
- mutate physical phase hoặc service status;
- mutate network snapshot hay bất kỳ station runtime state nào.

Input state trước và sau recommendation phải equality-identical.

## D07 — Optional all-or-nothing candidate

Mọi existing `PROTECTED` obligation vẫn là hard constraint. Candidate là
optional all-or-nothing `CandidateRequest`, chưa phải protected obligation.
Không serve candidate không làm model tự thân infeasible và không được hy sinh
existing protected obligations để phục vụ candidate.

## D08 — Lexicographic station objective

Station evaluation dùng các phase riêng, freeze optimum của phase trước trước
khi sang phase sau; không dùng weighted sum:

0. chứng minh feasibility của existing protected obligations;
1. maximize `candidate_served`;
2. nếu candidate được serve, minimize candidate completion;
3. minimize tổng completion của existing incomplete protected sessions;
4. minimize assignment churn;
5. minimize activity churn;
6. canonical assignment;
7. canonical power profile.

`candidate_served = false` chỉ là kết luận proven khi Stage 1 đã chứng minh
optimum bằng 0. Time limit trước proof này không được diễn giải là candidate
infeasible.

## D09 — Station status và proof semantics

Mỗi evaluated station có đúng một trong ba public status:

- `VERIFIED_FEASIBLE`;
- `PROVEN_INFEASIBLE`;
- `UNRESOLVED`.

`VERIFIED_FEASIBLE` yêu cầu một incumbent phục vụ candidate đầy đủ, normalized
candidate allocation và independent verifier `PASS`. Không bắt buộc toàn bộ
lexicographic chain đã optimal; incumbent có thể được publish sau time limit
nếu đã normalize và verify thành công.

Kết quả phải giữ `optimization_status`, `highest_proven_stage` và
`verification_status` để thể hiện solver/proof progress.

`PROVEN_INFEASIBLE` chỉ dùng khi:

- existing protected obligations được chứng minh infeasible;
- Stage 1 chứng minh optimum `candidate_served = false`; hoặc
- một deterministic pre-solve impossibility được contract quy định.

`UNRESOLVED` dùng cho time limit trước proof khi chưa có verified served
incumbent, backend `ERROR`, hoặc `INVALID_RESULT`. Caller không được diễn giải
`UNRESOLVED` là candidate infeasible.

## D10 — Reason vocabulary

M3.3 reason vocabulary gồm đúng:

- `ARRIVAL_NOT_BEFORE_DEADLINE`;
- `CANDIDATE_PROVEN_INFEASIBLE`;
- `EXISTING_OBLIGATIONS_INFEASIBLE`;
- `TIME_LIMIT_UNRESOLVED`;
- `SOLVER_ERROR`;
- `INVALID_SOLVER_RESULT`;
- `NO_ELIGIBLE_TARGET_STATION`.

Reason phải giữ distinction giữa điều đã chứng minh là bất khả thi và điều
optimizer chưa xác định được.

## D11 — Exact StationOffer evidence

`StationOffer` có:

- `station_id`;
- `status`;
- `reason_code` hoặc `None`;
- `travel_minutes`;
- `arrival_minute`;
- `candidate_assignment: SessionAssignment | None`;
- `candidate_charging_slices: tuple[ChargingSlice, ...]`;
- `planned_charger_id` hoặc `None`;
- `charging_start_minute` hoặc `None`;
- `completion_minute` hoặc `None`;
- `optimization_status`;
- `verification_status`;
- `highest_proven_stage`.

Với `VERIFIED_FEASIBLE`, exact candidate assignment và charging slices là bắt
buộc. Summary fields phải được derive từ chính normalized verified allocation;
không re-solve hoặc recompute một allocation khác.

Với `PROVEN_INFEASIBLE` hoặc `UNRESOLVED`, `candidate_assignment = None`,
`candidate_charging_slices = ()`, và các summary allocation fields là `None`.

## D12 — Offer không phải reservation

Verified offer tại thời điểm `t` không reserve charger hoặc power và không tự
commit candidate. Khi user accept, caller phải lấy station state mới nhất và
revalidate/re-solve tại snapshot/thời điểm mới; chỉ verified result mới được
đưa qua `SessionAdmitted` và trở thành `PROTECTED`. Không được blind-commit một
stale offer.

## D13 — Deterministic evaluation và ranking

Coordinator evaluate mọi eligible station theo `station_id` tăng dần; không
dừng sau khi tìm đủ K. Chỉ `VERIFIED_FEASIBLE` station được đưa vào Top-K.

Ranking keys:

- `EARLIEST_COMPLETION`: `(completion_minute, travel_minutes, station_id)`;
- `SHORTEST_TRAVEL`: `(travel_minutes, completion_minute, station_id)`;
- `PREFERRED_STATION`:
  `(is_not_preferred, completion_minute, travel_minutes, station_id)`.

Preferred station chỉ thắng khi nó cũng `VERIFIED_FEASIBLE`. Proof depth không
được cộng bonus vào ranking.

## D14 — Network result và diagnostics

`NetworkRecommendationResult` có:

- `offers`: verified Top-K offers;
- `diagnostics`: một `StationDiagnostic` cho mọi station thực sự được evaluate,
  kể cả feasible station;
- `result_reason: NetworkResultReason | None`.

Nếu `k` lớn hơn số verified offers thì trả toàn bộ. Không có verified offer thì
`offers = ()`. Diagnostics phải cho phép caller phân biệt all-proven-infeasible
với unresolved station; coordinator không được thay energy, deadline hoặc
allowed station constraints để tạo offer.

Nếu không có eligible target station sau source exclusion thì dùng network-level
`NO_ELIGIBLE_TARGET_STATION` theo D05. Nếu có ít nhất một station thực sự được
evaluate thì `result_reason = None`; lý do nằm tại từng `StationDiagnostic`.

## D15 — Reroute request semantics

Reroute candidate lấy authoritative source `DISRUPTED` session fields, gồm:

- request ID;
- remaining energy;
- connector;
- maximum charging power;
- original deadline;
- source station;
- current/origin location;
- hard station constraints.

`request_minute` bằng network current minute; target arrival bằng
`current_minute + travel_minutes`; source station bị loại. Việc tìm được offer
tại station B không departure, release hoặc move xe khỏi station A; các physical
event tương ứng vẫn thuộc runtime workflow bên ngoài.

Arrival calculation giả định xe có thể rời source ngay tại request minute.
Offer không tạo departure. Nếu user accept muộn, D12 bắt buộc evaluate lại bằng
snapshot và thời điểm mới.

## D16 — Cumulative per-station solve budget

`per_station_solve_limit_seconds` phải lớn hơn 0 và được áp dụng như nhau cho
mỗi station. Một station evaluation có một deadline cumulative chung cho toàn
bộ Stage 0–7; mỗi backend solve chỉ được dùng phần thời gian còn lại. Budget
không reset theo stage.

Khi hết budget, evaluator giữ incumbent tốt nhất hiện có nhưng chỉ được trả
`VERIFIED_FEASIBLE` sau normalization và verifier `PASS`. Nếu chưa có verified
served incumbent và chưa chứng minh candidate infeasible thì status là
`UNRESOLVED`, không phải `PROVEN_INFEASIBLE`.

Benchmark đo tổng thời gian evaluate một station, gồm solve chain,
normalization và verification. Wall-clock timing không được coi là deterministic
giữa các máy. Determinism chỉ được yêu cầu với cùng backend/version/config,
tolerance và environment class; ranking vẫn deterministic đối với các status
thực tế đã nhận. Deterministic work/node budget là future hardening, không thuộc
M3.3.

## Public failure boundary

Malformed network request/snapshot/travel/preference data là invalid input và
phải fail toàn call trước khi publish partial offers. Station-level physical or
solver conclusions dùng status/reason theo D09–D10; không chuyển `UNRESOLVED`
thành infeasible.

Unexpected coordinator/backend invariant failure không được silently hạ thành
empty result hoặc business infeasibility.

## Non-goals

- Không commit/reserve offer hoặc mutate station runtime.
- Không triển khai same-station recovery thay M3.2.
- Không thay M1/M2 API hoặc domain semantics.
- Không thêm public HTTP endpoint.
- Không Agent/LLM, tariff, database, MARL hoặc cross-station joint solver.
- Không dynamic relaxation energy/deadline/allowed-station constraints.

## OPEN items không được tự APPROVE

D01–D16 không frozen exact Python module ownership, concrete exception classes,
serialization schema hoặc HTTP surface. Những chi tiết này phải nằm trong task
implementation riêng hoặc decision được Product Owner duyệt nếu chúng ảnh hưởng
public architecture/contract. Không được dùng implementation để thay đổi
semantics đã approved ở trên.
