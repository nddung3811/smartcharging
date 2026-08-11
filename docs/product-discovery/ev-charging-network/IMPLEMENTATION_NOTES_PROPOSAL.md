> **Status: PROPOSAL — NOT FOR IMPLEMENTATION**
>
> Các ghi chú này chỉ mô tả nguyên tắc kỹ thuật được đề xuất. Chúng chưa phải chỉ dẫn viết code khi milestone M0 chưa hoàn thành.

# IMPLEMENTATION_NOTES_PROPOSAL.md

# Coding notes cho Codex

## Thứ tự đọc

1. `PROJECT_CONTEXT_PROPOSAL.md`
2. `TECHNICAL_SPEC_PROPOSAL.md`
3. `PRODUCT_OVERVIEW_PROPOSAL.md`
4. `IMPLEMENTATION_NOTES_PROPOSAL.md`

## Không tự mở rộng scope

Không tự thêm:
- V2G;
- blockchain;
- MARL;
- full dynamic pricing;
- map routing engine;
- hardware protocol;
- autonomous car control.

## Không hard-code số trạm

Sai:
```python
for station_id in range(5):
    ...
```

Đúng:
```python
for station in network_state.stations:
    ...
```

## Không để Agent thay optimizer

Sai:
```text
LLM decides charger power
```

Đúng:
```text
Agent selects workflow
-> optimizer computes
-> validator checks
```

## Typed models

Ưu tiên:
- dataclass;
- Pydantic;
- enums;
- explicit schemas.

Tránh dict không schema trong core domain.

## Tách domain khỏi infrastructure

Core logic không phụ thuộc trực tiếp FastAPI, DB driver, dashboard hoặc LLM SDK.

## Simulator không chứa policy

Sai:
```python
class Simulator:
    def choose_best_station(...):
        ...
```

Đúng:
```python
state = simulator.get_state()
decision = policy.decide(state)
simulator.apply(decision)
```

## Reproducibility

Mọi random generator cần seed.

Ví dụ:
```yaml
seed: 42
simulation_hours: 24
arrival_profile: peak_evening
failure_profile: one_dc_failure
```

## Logging

Structured logs nên có:
```text
event
timestamp
request_id
station_id
policy
optimizer_status
latency_ms
decision_id
```

Không log secret.

## Fallback bắt buộc

- forecast lỗi -> reactive optimization;
- optimizer timeout -> heuristic;
- LLM lỗi -> deterministic controller + optimizer vẫn chạy.

## Validation

Mọi plan phải qua deterministic validator trước apply.

## Khi requirement chưa rõ

1. đọc docs;
2. không tự mở scope;
3. tạo TODO hoặc hỏi lại;
4. nếu cần assumption nhỏ, ghi rõ trong code/test.

## Definition of Done

Một module nên có:
- typed interface;
- implementation;
- unit tests;
- error handling;
- logging nếu cần;
- boundary rõ;
- documentation ngắn.

## Cấu trúc gợi ý

```text
domain/
simulator/
optimization/
forecasting/
agent/
services/
evaluation/
configs/
tests/
```

## Implementation sequence

```text
domain schemas
-> simulator core
-> network state
-> metrics
-> baselines
-> local scheduling
-> network optimization
-> recommendation/reservation
-> events
-> forecasting
-> agent orchestration
-> API/dashboard
```
