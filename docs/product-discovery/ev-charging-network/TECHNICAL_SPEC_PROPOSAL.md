> **Status: PROPOSAL — NOT FOR IMPLEMENTATION**
>
> Tài liệu do AI sinh, còn thiếu validation về requirement, dữ liệu và mô hình toán. Không dùng làm implementation spec trước khi milestone M0 hoàn thành và các quyết định liên quan được phê duyệt.

# TECHNICAL_SPEC_PROPOSAL.md

# Đặc tả kỹ thuật hệ thống điều phối mạng trạm sạc EV

## 1. Mục tiêu

Tài liệu này dùng để review đề xuất kỹ thuật. Đọc `PROJECT_CONTEXT_PROPOSAL.md` trước và đối chiếu các vấn đề mở trong `README.md` của thư mục này.

## 2. Domain entities

### Station
```yaml
station_id: string
location:
  lat: float
  lon: float
site_power_cap_kw: float
current_power_kw: float
status: ONLINE | DEGRADED | OFFLINE
electricity_price_per_kwh: float
chargers: list[Charger]
queue: list[QueueItem]
reservations: list[Reservation]
```

### Charger
```yaml
charger_id: string
station_id: string
charger_type: AC | DC_FAST | OTHER
connector_types: list[string]
max_power_kw: float
status: AVAILABLE | OCCUPIED | RESERVED | FAULTED | OFFLINE
current_session_id: string | null
```

### EVRequest
```yaml
request_id: string
vehicle_id: string
request_time: datetime
location:
  lat: float
  lon: float
soc: float
battery_kwh: float
target_soc: float | null
required_energy_kwh: float | null
max_charge_kw: float
connector_type: string
latest_finish: datetime | null
max_wait_min: float | null
max_detour_min: float | null
```

### Recommendation
```yaml
recommendation_id: string
request_id: string
created_at: datetime
expires_at: datetime
options:
  - rank: int
    station_id: string
    estimated_travel_min: float
    estimated_wait_min: float
    estimated_charge_min: float
    estimated_finish: datetime
    estimated_cost: float
    reason_codes: list[string]
```

### Reservation
```yaml
reservation_id: string
request_id: string
station_id: string
status: PENDING | CONFIRMED | ARRIVED | CANCELLED | EXPIRED | COMPLETED
created_at: datetime
expires_at: datetime
planned_arrival: datetime | null
```

### ChargingSession
```yaml
session_id: string
vehicle_id: string
station_id: string
charger_id: string
start_time: datetime
end_time: datetime | null
energy_delivered_kwh: float
current_power_kw: float
status: ACTIVE | COMPLETED | INTERRUPTED
```

### Event
```yaml
event_id: string
event_type: string
timestamp: datetime
station_id: string | null
charger_id: string | null
vehicle_id: string | null
payload: object
severity: INFO | WARNING | CRITICAL
```

## 3. Network state

```yaml
timestamp: datetime
stations: list[Station]
active_requests: list[EVRequest]
active_reservations: list[Reservation]
active_sessions: list[ChargingSession]
recent_events: list[Event]
```

Snapshot được dùng chung cho forecasting, optimizer, Agent, dashboard và evaluation.

## 4. Forecasting interface

Input:
```yaml
network_state: NetworkState
history_window: duration
forecast_horizon: duration
resolution: duration
```

Output:
```yaml
generated_at: datetime
horizon_end: datetime
stations:
  station_id:
    intervals:
      - start: datetime
        expected_arrivals: float
        expected_energy_kwh: float
        uncertainty:
          p50: float | null
          p90: float | null
```

Forecast unavailable:
```text
forecast = null -> reactive optimizer
```

## 5. Recommendation

Input:
```text
EVRequest + NetworkState + Forecast(optional)
```

Output: Top-K candidate stations.

Feasibility filters:
- connector compatible;
- station online;
- reachable;
- deadline feasible;
- detour feasible.

## 6. Reservation

```text
recommendation
-> user acceptance
-> reservation
```

Reservation cần:
- TTL;
- expiration;
- cancellation;
- no-show handling.

Reservation là future commitment của optimizer.

## 7. Local scheduling

Input:
```text
station state
+ accepted EVs
+ reservations
+ active sessions
+ horizon
+ tariff
```

Output:
```text
charger assignment
+ time slots
+ power schedule
```

## 8. Mathematical model

Sets:
```math
V = EV requests
S = stations
C_s = chargers of station s
T = time slots
```

Vehicle parameters:
```math
a_i
SOC_i
SOC_i^{target}
B_i
E_i^{req}
\bar p_i
d_i
\tau_{is}
F_{is}
```

Station parameters:
```math
\bar P_s
\bar P_c
A_{c,t}
c_{s,t}^{energy}
r_{s,t}
```

Forecast:
```math
\hat\lambda_{s,t}
\hat E_{s,t}^{future}
```

Decision variables:
```math
x_{is} \in \{0,1\}
y_{i,c,t} \in \{0,1\}
p_{i,c,t} \ge 0
u_i \ge 0
q_i \in \{0,1\}
W_i \ge 0
```

Objective:
```math
max Pi_adj
=
Revenue
- EnergyCost
- PeakCost
- WaitingPenalty
- UnservedPenalty
- RejectionPenalty
```

Core constraints:
```math
\sum_s x_{is} \le 1
```

```math
x_{is} \le F_{is}
```

```math
\sum_i y_{i,c,t} \le A_{c,t}
```

```math
\sum_c y_{i,c,t} \le 1
```

```math
0 \le p_{i,c,t} \le \min(P_c,p_i)y_{i,c,t}
```

```math
\sum_{i,c \in C_s} p_{i,c,t} \le P_s
```

Energy requirement, no-overcharge và time-window constraints phải được model rõ khi implement optimizer.

Nếu charger faulted:
```math
A_{c,t}=0
```

## 9. Rolling horizon

Ví dụ config:
```text
horizon = 60 min
time_slot = 5 min
periodic_replan = 5 min
```

Ngoài periodic trigger, critical events có thể replan ngay.

## 10. Events

Các event:
- CHARGER_FAULT;
- STATION_OFFLINE;
- DEMAND_SURGE;
- RESERVATION_ACCEPTED;
- RESERVATION_CANCELLED;
- RESERVATION_EXPIRED;
- USER_NO_SHOW;
- PRICE_CHANGE;
- QUEUE_THRESHOLD_EXCEEDED.

## 11. Agent tools

```text
get_network_state()
get_impacted_reservations(event)
forecast_demand(horizon)
estimate_station_wait(station_id)
optimize_network(requests)
schedule_station(station_id)
reserve_slot(request_id, station_id)
cancel_reservation(reservation_id)
move_reservation(reservation_id, station_id)
simulate_what_if(scenario)
validate_plan(plan_id)
notify_driver(...)
notify_operator(...)
explain_decision(decision_id)
```

Tools phải structured/typed.

## 12. Charger failure workflow

```text
1. Receive CHARGER_FAULT
2. Update state
3. Get impacted reservations/sessions
4. Run local reschedule
5. Validate
6. If infeasible:
   - run network optimization
   - build alternatives
   - notify affected users
7. Update reservations
8. Store decision trace
9. Monitor recovery
```

## 13. Fallback

Forecast failure:
```text
reactive optimizer
```

Optimizer timeout:
```text
heuristic fallback
```

Agent/LLM unavailable:
```text
state manager + event controller + optimizer + validator vẫn chạy
```

## 14. Baselines

Nearest:
```text
argmin travel_time
```

Least Loaded:
```text
argmin current_load_or_queue
```

Earliest Completion:
```text
argmin(travel + wait + charge_time)
```

## 15. Simulator

Station count configurable qua config.

Simulator sinh:
- arrivals;
- SOC;
- battery;
- target SOC;
- connector;
- max power;
- deadline;
- detour tolerance;
- fault;
- tariff.

Mọi randomness cần seed.

## 16. Evaluation

KPI recorder tối thiểu:
```text
average_waiting_time
rejected_request_rate
operator_profit
electricity_cost
station_utilization
load_balance_cv
network_peak
average_detour
solver_latency
event_to_replan_latency
constraint_violations
```

Các policy phải chạy trên cùng workload/seed.

## 17. API logic dự kiến

```text
GET  /network/state
POST /requests
POST /recommendations
POST /recommendations/{id}/accept
POST /reservations
POST /events
GET  /forecast
POST /optimize/network
POST /optimize/station/{station_id}
POST /what-if
GET  /decisions/{id}
```

## 18. Logging/persistence

Lưu:
- requests;
- recommendations;
- user decisions;
- reservations;
- sessions;
- events;
- forecasts;
- optimizer results;
- Agent tool calls;
- validator results;
- KPI outputs.

Decision trace:
```text
input state
-> forecast version
-> optimizer version
-> Agent workflow
-> output plan
-> validation
-> outcome
```

## 19. Testing

Unit:
- feasibility;
- power caps;
- compatibility;
- reservation expiry;
- queue update;
- event transitions;
- fallback.

Integration:
- normal request;
- reservation;
- failure replan;
- forecast unavailable;
- optimizer timeout;
- Agent unavailable.

Scenario:
- normal;
- peak;
- overload;
- uneven demand;
- charger failure;
- demand surge;
- inaccurate forecast.

## 20. Implementation order

```text
1. Domain models
2. Simulator
3. Network State Manager
4. KPI recorder
5. Baselines
6. Local scheduler
7. Network optimizer
8. Recommendation + reservation
9. Event system
10. Forecasting
11. Agent tools/workflows
12. API
13. Dashboard
14. Full scenario evaluation
```

Không làm Agent trước khi state model và optimizer ổn định.
