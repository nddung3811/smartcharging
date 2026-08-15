# Đề xuất sản phẩm: điều phối mạng trạm sạc EV

## Trạng thái

`PROPOSAL — UNVERIFIED`

Bộ tài liệu này được nhập từ `D:\Downloads\codex_context_bundle` ngày 2026-08-10. Nội dung do AI sinh, dùng làm đầu vào cho milestone M0 (chốt đề bài và phạm vi MVP), không phải source of truth và không cho phép bắt đầu implementation.

## Ý tưởng được đề xuất

Một operator theo dõi và điều phối mạng nhiều trạm sạc EV. Hệ thống đề xuất trạm cho yêu cầu sạc, quản lý reservation và lập lịch cục bộ; numerical optimizer chịu trách nhiệm quyết định định lượng, AI Agent chỉ điều phối workflow và giải thích kết quả.

## Thứ tự đọc

1. `PROJECT_CONTEXT_PROPOSAL.md`
2. `PRODUCT_OVERVIEW_PROPOSAL.md`
3. `TECHNICAL_SPEC_PROPOSAL.md`
4. `IMPLEMENTATION_NOTES_PROPOSAL.md`

## Điểm hợp lý để tiếp tục discovery

- Tách numerical optimizer khỏi AI Agent và deterministic validator.
- Số trạm là cấu hình, simulator tách khỏi policy, thí nghiệm có seed.
- Có fallback khi forecast, optimizer hoặc LLM không khả dụng.
- Luồng recommendation cần user acceptance, không force-route.

## Điểm cần xác minh hoặc sửa trước khi phê duyệt

- Phạm vi “Core MVP” hiện quá rộng so với một milestone đầu: simulator, forecasting, hai tầng optimization, reservation, event handling, Agent, API và dashboard đều đang được coi là bắt buộc.
- Chưa chốt một target user chính; operator là người vận hành nhưng driver lại tham gia acceptance, reservation và notification.
- Chưa có nguồn dữ liệu đã xác minh cho travel time/detour, SOC, tariff, demand forecast, revenue và charger/network telemetry.
- KPI `operator_profit` và objective liên quan revenue/cost chưa có business model hay dữ liệu đầu vào tương ứng.
- Mô hình toán mới là phác thảo: energy requirement, no-overcharge và time-window constraints chưa được đặc tả đầy đủ; ký hiệu và quan hệ giữa network assignment, reservation và local scheduling cần review.
- Rolling-horizon MILP chỉ là một phương án đề xuất, chưa có benchmark về quy mô, solver, latency hoặc heuristic fallback.
- Forecasting vừa được mô tả là optional, vừa nằm trong Core MVP; cần thống nhất phạm vi.
- Cấu trúc repository gợi ý không khớp cấu trúc starter đã xác minh (`src/`, `tests/`) và không được dùng để tái cấu trúc repo khi chưa phê duyệt.

## Ba quyết định M0 cần chốt trước khi viết code

1. Vấn đề quan sát được, target user chính và ranh giới tương tác của driver.
2. Đúng ba chức năng MVP ưu tiên cùng một user flow chính và phần bị loại khỏi MVP.
3. Input/output demo, nguồn dữ liệu hoặc dữ liệu mô phỏng, và KPI có thể kiểm tra.
