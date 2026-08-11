# M1.1 — Domain Contract và Fixture

Trạng thái: `APPROVED`

Ngày xác nhận: 2026-08-11

Nguồn xác nhận: chỉ dẫn của product owner trong task M1.1.

Tài liệu này ghi các quyết định domain contract đã được duyệt cho M1.1. Phạm vi M1 dùng chung vẫn được xác định bởi [Product Spec](PRODUCT_SPEC.md).

## Ranh giới module

Pure EV domain nằm trong `src/domain/`:

- `charging.py`: `Station`, `Charger`, `EVRequest`, `NetworkState`, connector và charger status.
- `recommendation.py`: `StationRecommendation`, `AcceptedPlan`, `ValidationResult` và các enum/kết quả liên quan.
- `scenario.py`: `ScenarioConfig`, `TravelTimeMatrix`, scenario kind và charger failure event.

Domain không phụ thuộc API, database, Agent, simulator loop, baseline hay validator service.

## Quyết định dữ liệu đã duyệt

- `EVRequest.required_energy_kwh` là charging demand canonical. Core domain M1 không đồng thời hỗ trợ `battery_capacity_kwh`, `initial_soc` và `target_soc`.
- Thời gian và duration dùng `int` simulation minute tính từ đầu scenario. Estimated finish là absolute simulation minute.
- `ConnectorType` M1 chỉ gồm `CCS2` và `CHADEMO` (CHAdeMO). Đây là vocabulary mô phỏng, không phải claim về hardware integration.
- Travel time tách khỏi `Station`; `TravelTimeMatrix` biểu diễn lookup `origin_id -> station_id -> minutes`.
- `ScenarioConfig` chứa workload đã materialize bằng `tuple[EVRequest, ...]` và seed của scenario.
- `AcceptedPlan` chỉ đại diện plan đã được accept và validation pass. Các field `request_id`, `station_id`, `charger_id`, `start_minute`, `end_minute` và `allocated_power_kw` đều required; type này không có `is_feasible`.
- Failure/infeasibility được biểu diễn bằng `ValidationResult`, không tạo `AcceptedPlan` không hợp lệ.

## Fixture test

Fixture thuộc `tests/fixtures/`, không phải public domain contract. Factory nhận seed và scale parameters; mặc định `seed=42`, 3 station, 2 charger mỗi station và 6 EV request. Các số này chỉ là test defaults, không hard-code topology, workload hoặc seed vào domain.

Factory phải dùng RNG cục bộ theo seed và thứ tự identity ổn định để cùng input tạo cùng workload materialized.
