> **Status: PROPOSAL — UNVERIFIED**
>
> Tài liệu do AI sinh và được nhập vào repo để phục vụ product discovery. Đây không phải source of truth và không cho phép triển khai khi milestone M0 chưa được xác nhận.

# PROJECT_CONTEXT_PROPOSAL.md

## Mục đích

Đây là bản đề xuất ngữ cảnh sản phẩm để nhóm review.

Dự án là **một sản phẩm/hệ thống phần mềm**, không phải một đề tài nghiên cứu thuần túy.

Nếu nội dung xung đột với đặc tả đã được nhóm xác nhận, ưu tiên đặc tả đã xác nhận và ghi lại điểm xung đột để review.

# Bài toán sản phẩm

Một operator quản lý **một mạng gồm nhiều trạm sạc EV**.

Các trạm có thể khác nhau về:
- vị trí;
- số charger;
- loại charger;
- công suất;
- site power cap;
- queue;
- trạng thái thiết bị;
- reservation;
- chi phí điện;
- nhu cầu theo thời gian và khu vực.

Các EV gửi yêu cầu sạc với:
- vị trí;
- SOC;
- dung lượng pin;
- target SOC hoặc required energy;
- connector;
- max charging power;
- max wait;
- deadline;
- max detour.

Nếu mỗi trạm hoạt động độc lập, có thể xảy ra:
- một số trạm quá tải;
- queue dài;
- trạm khác còn dư tài nguyên;
- operator mất request;
- chi phí điện hoặc peak load kém tối ưu.

Sản phẩm cần hỗ trợ operator vận hành toàn bộ mạng như một hệ thống thống nhất.

# Không cố định số lượng trạm

Không hard-code dự án thành “5 trạm”.

Số lượng trạm là **tham số cấu hình**:

```text
stations = M
```

Demo có thể dùng một số trạm cụ thể, nhưng architecture và code không được phụ thuộc vào số lượng cố định.

# Người dùng

## Operator
Operator cần:
- xem trạng thái toàn mạng;
- xem queue, utilization, power;
- xem demand forecast;
- xem cảnh báo;
- xem recommendation;
- chạy what-if;
- xem giải thích quyết định;
- override khi cần.

## Người lái EV
Người lái nhận:
- candidate stations;
- travel time;
- expected wait;
- expected charging time;
- estimated cost;
- alternatives.

**Hệ thống recommend, không force-route người dùng.**

# Mục tiêu sản phẩm

KPI chính:
1. giảm average waiting time;
2. giảm rejected/unserved requests;
3. cải thiện operator profit;
4. giảm electricity cost khi có thể;
5. cân bằng tải tốt hơn;
6. giảm overload cục bộ;
7. hard constraint violations = 0.

KPI phụ:
- utilization;
- load-balance CV;
- network peak;
- detour;
- solver latency;
- event-to-replan latency;
- incident recovery time.

# Kiến trúc khái niệm

```text
EV Requests / Station Telemetry / Events / Tariffs
                        |
                        v
                Network State Manager
                        |
          +-------------+-------------+
          |                           |
          v                           v
  Demand Forecasting             Event Monitor
          |                           |
          +-------------+-------------+
                        |
                        v
                 AI Orchestrator
                        |
                        v
               Network Optimizer
                        |
                        v
             Station Recommendation
                        |
                  User Acceptance
                        |
                        v
              Reservation Manager
                        |
                        v
               Local Scheduler
                        |
                        v
                 Safety Guard
                        |
                        v
                Station Plan
```

# Phân vai

## Forecasting
Forecasting dự báo nhu cầu ngắn hạn như:
- expected arrivals;
- expected energy demand;
- congestion risk.

Forecasting không trực tiếp điều khiển hệ thống.

Nếu forecasting lỗi:
```text
forecast unavailable -> reactive optimization
```

## Optimizer
Optimizer là lõi numerical decision-making.

Network level:
```text
EV request -> station recommendation
```

Station level:
```text
accepted EV -> charger + time slot + charging power
```

Optimizer chịu trách nhiệm:
- feasibility;
- charger compatibility;
- occupancy;
- site power cap;
- energy requirement;
- time window;
- reservation commitments;
- objective optimization.

## AI Agent
Agent **không phải solver**.

Agent chịu trách nhiệm orchestration:
```text
Sense
-> Understand event/context
-> Select tools
-> Call forecast/optimizer/simulator
-> Apply workflow
-> Observe result
-> Re-plan if needed
```

Agent có thể:
- xử lý operator request;
- xác định workflow;
- tìm reservation bị ảnh hưởng;
- gọi local optimizer;
- gọi network optimizer;
- chạy what-if;
- giải thích quyết định;
- notify operator/user;
- theo dõi outcome.

Agent không được:
- tự sinh power set-point;
- sửa hard constraint;
- bỏ qua validator;
- thay numerical optimizer.

## Safety Guard
Safety guard deterministic, không dùng LLM.

# Product flow chính

## Normal request
```text
EV request
-> network state
-> forecast nếu có
-> network optimizer
-> Top-K recommendations
-> user accept/reject
-> reservation
-> local scheduling
-> validation
-> plan
```

## Charger failure
```text
charger failure
-> mark unavailable
-> find impacted reservations
-> local reschedule
-> if insufficient capacity:
     network re-optimization
-> alternatives
-> notify
-> reservation update
-> monitor recovery
```

# Core MVP

MVP cần có:
- configurable multi-station simulator;
- EV request generator;
- station/charger state;
- network state manager;
- baseline policies;
- network optimizer;
- local scheduler;
- recommendation service;
- reservation manager;
- event handling;
- basic forecasting;
- Agent orchestration;
- dashboard/API đủ để demo;
- KPI recorder.

Không cần trong MVP:
- hardware control thật;
- V2G;
- full grid power-flow;
- autonomous vehicle control;
- full dynamic retail pricing;
- production traffic routing;
- LLM trực tiếp điều khiển công suất.

# Baselines

- Nearest Station
- Least Loaded
- Earliest Estimated Completion

# Scenarios

- normal demand;
- uneven demand;
- peak hour;
- station overload;
- charger failure;
- demand surge;
- price spike;
- inaccurate forecast;
- cancellation;
- no-show.

# Quyết định thiết kế hiện tại

- Đây là product/system project.
- Không cố định 5 trạm.
- Recommendation, không force-route.
- Numerical optimizer là lõi quyết định.
- Agent là orchestration layer.
- Forecasting là optional predictive input.
- Dynamic pricing không thuộc core MVP.
- Simulator tách khỏi algorithm.
- Hệ thống phải degrade gracefully.

# Nguyên tắc Codex

1. Không hard-code số trạm.
2. Không đưa LLM vào physical constraint logic.
3. Không trộn simulator với policy.
4. Mọi random experiment cần seed.
5. Mọi plan cần validator.
6. Mọi Agent tool phải structured/typed.
7. Forecasting phải có fallback.
8. Optimizer phải có timeout/fallback.
9. Code ưu tiên modularity và testability.

# Cấu trúc repository khuyến nghị

```text
project/
├── app/
├── domain/
├── simulator/
├── forecasting/
├── optimization/
│   ├── network/
│   └── station/
├── agent/
│   ├── tools/
│   └── workflows/
├── policies/
├── evaluation/
├── configs/
├── tests/
└── docs/
```

# Trạng thái hiện tại

Ưu tiên hiện tại:
```text
Problem definition
-> Product scope
-> System architecture
-> Mathematical formulation
-> Module contracts
-> Implementation plan
```

Không nên bắt đầu bằng UI hoặc LLM Agent trước khi các phần lõi được chốt.
