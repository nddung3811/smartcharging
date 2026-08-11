> **Status: PROPOSAL — UNVERIFIED**
>
> Tài liệu do AI sinh và được nhập vào repo để phục vụ product discovery. Các actor, phạm vi, KPI và roadmap bên dưới chưa được nhóm phê duyệt.

# PRODUCT_OVERVIEW_PROPOSAL.md

# Báo cáo tổng quan sản phẩm
## Hệ thống AI Agent điều phối và tối ưu mạng trạm sạc xe điện

## 1. Tổng quan

Dự án hướng tới xây dựng một hệ thống hỗ trợ vận hành mạng nhiều trạm sạc xe điện như một tài nguyên thống nhất. Thay vì để từng trạm tự xử lý nhu cầu tại chỗ, hệ thống tổng hợp trạng thái toàn mạng, dự báo nhu cầu trong ngắn hạn và phối hợp các quyết định recommendation, reservation và charging scheduling.

Vấn đề cốt lõi xuất hiện khi nhu cầu sạc phân bố không đều theo không gian và thời gian. Một trạm có thể hình thành hàng chờ dài trong khi trạm khác vẫn còn charger và công suất khả dụng. Nếu người dùng chỉ chọn trạm gần nhất hoặc từng trạm tối ưu độc lập, operator không khai thác được tính linh hoạt của toàn mạng.

Sản phẩm được thiết kế theo ba lớp:
```text
Forecasting
+ Optimization
+ AI Agent Orchestration
```

Forecasting giúp nhìn trước nhu cầu. Optimization tính phương án khả thi và tối ưu. AI Agent điều phối workflow, gọi các công cụ phù hợp và phản ứng với sự kiện.

## 2. Bài toán

Operator quản lý một mạng gồm nhiều trạm sạc. Mỗi trạm khác nhau về vị trí, số lượng charger, loại charger, công suất, site power cap, queue, trạng thái thiết bị và chi phí điện.

Các charging request khác nhau về vị trí, SOC, loại xe, lượng điện cần nạp, thời gian chờ, deadline và compatibility.

Nếu các trạm vận hành độc lập:
- tải có thể mất cân bằng;
- một trạm có thể quá tải trong khi trạm khác còn rảnh;
- quyết định chỉ dựa vào current state có thể tạo hotspot mới;
- charger failure hoặc demand surge có thể cần replanning nhanh.

Bài toán sản phẩm:

> Với trạng thái toàn mạng, charging request và short-term forecast, hệ thống cần hỗ trợ phân phối nhu cầu giữa các trạm, tạo recommendation, quản lý reservation và lập lịch charger/power sao cho toàn mạng vận hành hiệu quả hơn nhưng vẫn thỏa các ràng buộc kỹ thuật.

## 3. Đối tượng sử dụng

### Operator
- theo dõi network state;
- station details;
- queue;
- utilization;
- power;
- forecast;
- alerts;
- recommendations;
- what-if;
- explanations;
- manual override.

### Người lái EV
Nhận:
- candidate stations;
- travel time;
- estimated wait;
- estimated charging time;
- estimated cost;
- alternatives.

Hệ thống recommend, không force-route.

## 4. Mục tiêu

- giảm waiting time;
- giảm rejected requests;
- cải thiện operator profit;
- giảm electricity cost khi có thể;
- hạn chế overload;
- cải thiện load balance;
- phản ứng nhanh khi có incident;
- constraint violations = 0.

## 5. Phạm vi

### In scope
- multi-station network;
- heterogeneous chargers;
- network state;
- charging request;
- station recommendation;
- user acceptance;
- reservation;
- charger/time/power scheduling;
- short-term demand forecasting;
- overload;
- charger failure;
- event-driven replanning;
- operator dashboard;
- AI Agent orchestration.

### Out of scope cho phiên bản đầu
- hardware control thật;
- V2G;
- full distribution-grid optimization;
- autonomous vehicle routing;
- full dynamic retail pricing;
- production traffic platform;
- LLM trực tiếp tạo power control.

Số lượng trạm là configurable.

## 6. Luồng hoạt động

```text
EV Request
    |
    v
Network State
    |
    +--> Demand Forecast
    |
    v
Network Optimization
    |
    v
Top-K Station Recommendations
    |
    v
User Acceptance
    |
    v
Reservation
    |
    v
Station Scheduling
    |
    v
Validation
    |
    v
Execution / Simulation
```

## 7. Các module chính

### Network State Manager
Quản lý:
- stations;
- chargers;
- queue;
- reservations;
- sessions;
- power;
- events.

### Demand Forecasting
Dự báo expected arrivals, expected energy demand và congestion risk.

Forecasting là module hỗ trợ; hệ thống vẫn chạy được nếu forecast unavailable.

### Network Optimizer
Tạo ranked station recommendations.

### Reservation Manager
Tạo commitment sau khi user accept.

### Local Scheduler
Gán charger, time slot và power cho EV đã được commitment.

### Event Monitor
Theo dõi:
- charger fault;
- cancellation;
- no-show;
- overload;
- demand surge;
- tariff change.

### AI Orchestrator
Chọn workflow và tools cần gọi.

### Safety Guard
Kiểm tra deterministic constraints.

### Dashboard
Hiển thị network overview, station detail, forecast, alerts, recommendations, what-if và KPI.

## 8. Forecasting

Reactive:
```text
Current State -> Decision
```

Predictive:
```text
Current State + Forecast -> Decision
```

Forecast giúp tránh việc dồn thêm demand vào trạm hiện đang rảnh nhưng sắp quá tải.

## 9. Optimization

Network level:
```text
EV_i -> ranked station recommendations
```

Station level:
```text
EV_i -> charger + time slot + power
```

Objective có thể dựa trên:
```text
Operator Profit
- Electricity Cost
- Waiting Penalty
- Rejection Penalty
```

Hard constraints:
- compatibility;
- charger availability;
- site power cap;
- power limits;
- time window;
- energy requirement;
- reservation commitments.

Hướng ưu tiên: rolling-horizon MILP.

## 10. AI Agent

Agent không thay optimizer.

Ví dụ charger failure:
```text
Failure detected
-> update network state
-> identify impacted reservations
-> local reschedule
-> if infeasible:
     network re-optimization
-> generate alternatives
-> notify user/operator
-> update reservations
-> monitor outcome
```

Agent vận hành theo:
```text
Sense -> Plan -> Tool Use -> Act -> Observe -> Re-plan
```

## 11. Simulator

Simulator là môi trường phát triển.

Nó sinh:
- EV arrivals;
- SOC;
- energy demand;
- charger status;
- queue;
- tariff;
- failures;
- demand surge.

Flow:
```text
Simulator
-> State Manager
-> Forecast
-> Optimizer
-> Agent
-> Dashboard
```

Về sau có thể thay simulator bằng telemetry/API thật.

## 12. Đánh giá sản phẩm

Baselines:
- Nearest Station;
- Least Loaded;
- Earliest Estimated Completion.

Scenarios:
- normal;
- peak;
- uneven demand;
- overload;
- charger failure;
- demand surge;
- tariff spike;
- inaccurate forecast.

KPI:
- waiting time;
- rejected requests;
- profit;
- electricity cost;
- load balance;
- utilization;
- event recovery time;
- solver latency.

## 13. Sản phẩm cuối dự kiến

Dashboard có:
- Network Overview;
- Station Detail;
- Demand Forecast;
- Recommendation View;
- Agent/Operations Panel;
- KPI View.

## 14. Roadmap

### Phase 1 — Definition
```text
Problem
-> Scope
-> Use cases
-> Requirements
-> Architecture
-> Optimization formulation
```

### Phase 2 — Core Engine
```text
Simulator
-> State Manager
-> Baselines
-> Network Optimizer
-> Local Scheduler
```

### Phase 3 — Intelligence
```text
Forecasting
-> Event Engine
-> Agent Orchestration
```

### Phase 4 — Product
```text
Backend API
-> Dashboard
-> Recommendation Flow
-> Monitoring
```

### Phase 5 — Evaluation
```text
Scenario Testing
-> KPI Comparison
-> Demo
```

## 15. Kết luận

Lõi sản phẩm là hệ thống điều phối ở cấp mạng. Forecasting giúp nhìn trước, optimization bảo đảm phương án khả thi và tối ưu, còn AI Agent quản lý workflow và phản ứng với thay đổi.
