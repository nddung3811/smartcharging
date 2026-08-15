# M3.1 Station Optimization Contract v2.1

Trạng thái: `APPROVED`

Approver: Product Owner / user  
Approval date: 2026-08-14

Tài liệu này là source of truth cho M3.1. M1/M2 semantics, đặc biệt `NetworkState.committed_plans` là current allocation chứ không phải optimizer session state, vẫn giữ nguyên.

## D01–D03 — scope và input (`APPROVED`)

Mỗi call tối ưu đúng một `Station`; existing session là protected obligation, còn tối đa một candidate request là optional và chưa protected. Không có multi-station coordination, rerouting, recovery/reassignment, public optimizer API hay Agent/LLM trong M3.1.

`StationOptimizationInput` gồm `current_minute`, `horizon_end_minute`, `slot_minutes`, `station`, `existing_sessions`, `candidate_request | None`. `current_minute >= 0`, `horizon_end_minute > current_minute`, và `slot_minutes` chỉ là `5`, `10`, hoặc `15`.

`CandidateRequest` gồm `request_id`, `station_id`, `connector_type`, `earliest_start_minute`, `energy_deadline_minute`, `required_energy_kwh`, `max_power_kw`. ID phải unique với existing session; station phải đúng station đang tối ưu; earliest start không trước current minute; deadline lớn hơn earliest start và không vượt horizon; energy/max power dương. Candidate không connected, không có charger assignment và không protected.

M3.1 dùng internal optimization/session model riêng, không thay đổi hoặc diễn giải lại M2.3 `committed_plans`.

## D04 — canonical time partition (`APPROVED`)

Breakpoint canonical là union đã sort/unique của `current_minute`, regular grid theo `slot_minutes` bắt đầu tại `current_minute`, mọi earliest start/deadline liên quan và `horizon_end_minute`. Segment là half-open `[t0, t1)`. Không floor/ceil silent boundary hợp lệ, không tạo sub-segment tùy ý để cải thiện objective. `ChargingSlice` chỉ dùng breakpoint canonical và power constant trong segment. Completion là END breakpoint đầu tiên nơi normalized cumulative energy đạt target trong energy tolerance; kWh dùng actual segment duration.

## D05–D09 — session, occupancy, lock và fault (`APPROVED`)

`FlexibleSession` gồm `request_id`, `station_id`, `connector_type`, `earliest_start_minute`, `energy_deadline_minute`, `expected_departure_minute | None`, `remaining_energy_kwh`, `max_power_kw`, `phase`, `charger_id | None`. Phase là `WAITING`, `CONNECTED_CHARGING`, `CONNECTED_COMPLETE`; existing session tự protected, không có boolean protected set tự do.

Integrity: existing request ID unique và cùng station; WAITING không charger, earliest start không trước current; CONNECTED_CHARGING có charger tồn tại/compatible, earliest start đúng current và remaining energy vượt tolerance; CONNECTED_COMPLETE có charger tồn tại, remaining energy không vượt tolerance và không nhận positive power. Không hai connected session cùng charger. Session incomplete có deadline `(current, horizon]`; expected departure nếu có không nhỏ hơn energy deadline.

`energy_deadline_minute` là hạn hoàn thành năng lượng; `expected_departure_minute` chỉ forecast/context, không release charger. Completion không phải release. Connected session chiếm charger đến `horizon_end_minute`; WAITING/candidate khi được assign cũng chiếm từ `occupancy_start_minute` đến horizon. M3.1 không xử lý `VEHICLE_DEPARTED`.

Connected charger assignment bị lock. FAULTED charger không có positive slice và không available cho WAITING/candidate. CONNECTED_CHARGING trên charger FAULTED vẫn lock/occupy, nhận zero power và làm protected obligations `INFEASIBLE`; CONNECTED_COMPLETE trên charger FAULTED là input hợp lệ, zero power nhưng vẫn occupy.

## D10–D12 — output và hard constraints (`APPROVED`)

`ChargingSlice` là electrical output: `request_id`, `station_id`, `charger_id`, `start_minute`, `end_minute`, `allocated_power_kw`. `SessionAssignment` là physical occupancy: `request_id`, `station_id`, `charger_id`, `occupancy_start_minute`; không có invented release minute.

Hard constraints gồm protected obligations, connector compatibility, FAULTED/lock restrictions, một physical occupant mỗi charger, EV/charger power cap, station site cap, canonical eligibility, protected incomplete target trước deadline, CONNECTED_COMPLETE zero power, non-release on completion và immutable past execution. Chúng không phải reward penalty.

Candidate là all-or-nothing. Candidate rejection khác model infeasibility: khi protected feasible nhưng candidate không serve được, model không `INFEASIBLE`. `candidate_served=false` chỉ publish khi Stage 1 đã proven optimal value `0`; time limit không được suy luận candidate infeasible.

## D13 — lexicographic objective (`APPROVED`)

Không weighted-sum tùy ý. Stage 0 là protected feasibility hard constraint. Stage 1 maximize candidate served. Nếu candidate served, Stage 2 minimize candidate completion. Stage 3 minimize tổng completion minute của incomplete protected session. Stage 4 canonical assignment tie-break theo request_id/charger_id stable.

Canonical power profile chạy segment start tăng dần, rồi request_id, charger_id: maximize total energy của segment sớm, freeze optimum; lexicographically maximize per-session power theo stable request order, freeze; rồi sang segment sau. Không random/epsilon soup, không overcharge. Protected và served candidate phải đạt target trong tolerance. Plan churn ngoài scope vì chưa có approved `reference_future_schedule`.

## D14–D16 — numerical pipeline, result và verifier (`APPROVED`)

Configuration cố định: `power_tolerance_kw=1e-6`, `energy_tolerance_kwh=1e-6`, `normalization_decimals=6`. Pipeline bắt buộc: raw solver → safe extraction → canonical normalization → derive normalized assignment/slice/completion → independent verifier normalized result → publish chỉ khi `PASS`. Normalized output phải tự thỏa constraints; normalization gây violation là `INVALID_RESULT`.

`StationOptimizationResult` có `status`, `candidate_served`, `candidate_completion_minute | None`, `assignments`, `charging_slices`, `verification_status`, `solver_metadata`. Status: `OPTIMAL`, `FEASIBLE`, `INFEASIBLE`, `TIME_LIMIT`, `ERROR`, `INVALID_RESULT`; verification: `PASS`, `FAIL`, `NOT_RUN`. Metadata record termination reason và highest proven stage: `PROTECTED_FEASIBILITY`, `CANDIDATE_SERVICE`, `CANDIDATE_COMPLETION`, `EXISTING_COMPLETION`, `CANONICAL_SOLUTION`.

`OPTIMAL` chỉ khi toàn bộ objective/canonical phase proven và verifier PASS. `OPTIMAL`/`FEASIBLE` phản ánh proof depth, độc lập với `candidate_served`: nếu candidate tồn tại, Stage 1 proven optimum `candidate_served=0`, mọi phase áp dụng còn lại proven đến `CANONICAL_SOLUTION`, và verifier normalized PASS, result phải là `OPTIMAL` với false candidate/completion None. `FEASIBLE` false candidate chỉ khi Stage 1 proven 0, existing plan publish được, nhưng một hoặc nhiều phase sau chưa proven hoàn toàn. `FEASIBLE` served candidate publish được khi protected pass dù global optimum chưa proven. Time limit trước Stage-1 proof với incumbent không serve candidate: `TIME_LIMIT`, false candidate, completion None, empty allocation. `INFEASIBLE` là protected obligation infeasible; `ERROR` backend failure; `INVALID_RESULT` là normalized publish form fail verifier; ba case này không publish allocation. No-candidate có false candidate/completion None. True candidate iff candidate exists, assigned, normalized target satisfied và completion present.

Verifier độc lập kiểm input/session integrity, assignment/occupancy, connector, fault, lock, all power caps, canonical eligibility, energy/deadline, protected/candidate claim, past immutability và tolerance. Verifier chứng minh feasibility, không chứng minh global optimality.

## D17 — determinism (`APPROVED`)

Determinism áp dụng cho normalized input, backend/version/config/tolerance như nhau. Input ordering, partition, assignment tie-break, power-profile phases, deterministic solver config khi supported, normalization và output sorting đều fixed. Output sort `(request_id, charger_id, start_minute, end_minute)`. Không cam kết bit-identical giữa solver version/hardware khác nhau; không mutation input.

## D18 — conditional backend authorization (`APPROVED`)

Backend là CVXPY + HiGHS, conditionally approved. Trước khi sửa dependency manifest hoặc production optimizer, spike phải PASS 8/8: Python 3.11 clean install/import; CVXPY use HiGHS; binary assignment + continuous power solve; time-limit/incumbent/termination map được D15; repeated deterministic normalized result; exact pins; compatible license; repo/CI/runtime install acceptable.

PASS 8/8 tự activate approval và cho phép tiếp tục cùng task. Bất kỳ gate fail nào phải dừng, không thêm dependency/production core, không thay solver và báo Product Owner.

## Explicit non-goals

Không multi-station optimized coordination, reroute, `VEHICLE_DEPARTED`, fault recovery/reassignment, Agent/LLM, MARL, tariff/idle-fee/notification, persistence/database, public optimizer API, pricing hoặc M1/M2 change.
