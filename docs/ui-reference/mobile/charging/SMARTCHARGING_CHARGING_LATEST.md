# SmartCharging Mobile Charging — Current State

## Current Version
v1.2

## Information Architecture
- Header mobile chỉ giữ mô tả ngắn sát segmented tabs; không còn title `SẠC` cỡ lớn.
- Hiện tại: vehicle context, realtime charging card hoặc compact empty state; schedule liên quan nằm trong `Kế hoạch ban đầu`.
- Lịch sạc: upcoming proposed/confirmed schedules, bridge cho active session và no-show notice tạm thời.
- Lịch sử: chỉ actual completed sessions, compact list và dialog chi tiết.

## Data Sources
- `GET /charging-sessions/mine` và session summary hiện có cho realtime.
- `GET /charging-schedules/mine` cho kế hoạch/đặt chỗ.
- `GET /charging-sessions/mine/history` cho kết quả sạc thực tế.
- API station/vehicle hiện có cho tên trạm, bộ sạc và xe.
- Không có mock runtime và không thêm endpoint.

## Vehicle Selector
- Bottom sheet/list thay cho carousel 3D.
- Row hiển thị ảnh, tên xe, SoC, quãng đường ước tính khi đủ dữ liệu và selected check state.
- Tap row chỉ đổi lựa chọn tạm; CTA `Sử dụng xe này` mới ghi lựa chọn hiện hành.
- Trên Charging Page không còn floating vehicle thumbnail.

## Chat Planning Entry Point
- Chatbot có quick action `Lập kế hoạch sạc` khi feature flag được bật.
- Action mở component form dùng chung, không dùng hội thoại thuần túy cho dữ liệu pin/thời gian/vị trí cần validation.
- Recommendation thành công chuyển sang Station Map bằng selection/event hiện có.

## Validation
- Build và lint: PASS.
- Unit/component tests: 53/53 PASS.
- Responsive E2E: 12/12 PASS trên 320, 360, 375, 390 và 430 px ở desktop/mobile Chromium projects.
- Chat planning targeted E2E: 2/2 PASS trên desktop/mobile Chromium.
- Không phát hiện horizontal overflow ở các viewport đã kiểm tra.

## Known Issues
- Schedule API chưa có vehicle context trực tiếp, nên UI giữ nguyên dữ liệu contract thay vì tự gán xe.
- Active schedule chỉ được ghép với realtime session khi có `schedule_id` tương ứng.
