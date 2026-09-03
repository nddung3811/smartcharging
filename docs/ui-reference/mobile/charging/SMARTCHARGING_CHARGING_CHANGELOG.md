# SmartCharging Mobile Charging — Changelog

## v1.2 — 2026-09-01

### Changes
- Thêm quick action `Lập kế hoạch sạc` cố định bên trong chatbot khi feature flag form được bật.
- Quick action mở lại `ChargingRequestForm` hiện có; không tạo form hoặc API nghiệp vụ thứ hai.
- Khi form trả recommendation, chatbot lưu selection theo contract map hiện tại, đóng và chuyển người dùng tới bản đồ để xem phương án.
- Bổ sung focus restoration, touch target và presentation phù hợp mobile cho entry point mới.

### Files Changed
- `frontend/components/chat/ChatWidget.js`
- `frontend/app/smartcharging.css`
- `frontend/e2e/charging-request-form-quickfix.spec.js`
- `docs/ui-reference/mobile/charging/SMARTCHARGING_CHARGING_CHANGELOG.md`
- `docs/ui-reference/mobile/charging/SMARTCHARGING_CHARGING_LATEST.md`

### API/Data Mapping
- Dùng nguyên `ChargingRequestForm`, `POST /charging-requests` và verified recommendation API hiện có.
- Không thêm endpoint và không dùng mock runtime.

### UX State Handling
- Form chỉ xuất hiện trong chatbot khi `NEXT_PUBLIC_ENABLE_CHARGING_REQUEST_FORM=true`.
- Recommendation tiếp tục dùng `smartcharging:agent-stations` và event `smartcharging:stations-highlighted`.
- Các trạng thái active/no-show/history và cost labels không thay đổi.

### Validation
- Build với feature flag bật: PASS.
- Lint: PASS.
- Unit/component tests: PASS — 53/53.
- Chat planning targeted E2E: PASS — 2/2 trên desktop-chromium và mobile-chromium.

### Known Issues
- Một số case cũ trong `charging-request-form-quickfix.spec.js` vẫn dựa trên trigger map đã bị ẩn ở mobile và giả định cũ của form tạo xe; không thuộc entry point chatbot mới.

## v1.1 — 2026-09-01

### Changes
- Bỏ title lớn `SẠC` khỏi đầu Mobile Charging Page.
- Giữ mô tả `Theo dõi và quản lý quá trình sạc`, đưa sát segmented tabs hơn.
- Giảm top padding mobile từ 18px xuống 12px và cân lại khoảng cách header–tabs.
- Không thay đổi tab state, API mapping hoặc các section nội dung.

### Files Changed
- `frontend/app/dashboard/charging/page.js`
- `frontend/app/smartcharging.css`
- `frontend/e2e/charging-mobile.spec.js`
- `docs/ui-reference/mobile/charging/SMARTCHARGING_CHARGING_CHANGELOG.md`
- `docs/ui-reference/mobile/charging/SMARTCHARGING_CHARGING_LATEST.md`

### API/Data Mapping
- Không thay đổi.

### UX State Handling
- Không thay đổi active/realtime, no-show, cost labels hoặc vehicle selector.

### Validation
- Lint: PASS.
- Unit/component tests: PASS — 53/53.
- Charging responsive E2E: PASS — 12/12.
- 320px: PASS.
- 360px: PASS.
- 375px: PASS.
- 390px: PASS.
- 430px: PASS.

### Known Issues
- Không có issue mới trong phạm vi tinh chỉnh header.

## v1.0 — 2026-09-01

### Changes
- Chuyển Charging Page sang ba tab `Hiện tại`, `Lịch sạc`, `Lịch sử` với nội dung và empty state riêng.
- Thay hero xe cỡ lớn bằng realtime card ưu tiên SoC, tiến độ, công suất, điện năng, thời gian và tạm tính.
- Đưa schedule của phiên realtime vào accordion `Kế hoạch ban đầu`; tab lịch chỉ hiển thị bridge ngắn cho schedule active đã có session.
- Chuyển schedule sắp tới và lịch sử thực tế sang card mobile ngắn, dễ quét.
- Giới hạn no-show thành thông báo có thể đóng trong cửa sổ 24 giờ khi API có timestamp tin cậy.
- Thay vehicle carousel 3D và thumbnail nổi bằng bottom sheet/list; lựa chọn chỉ được commit sau CTA.

### Files Changed
- `frontend/app/dashboard/charging/page.js`
- `frontend/app/smartcharging.css`
- `frontend/components/AppShell.js`
- `frontend/components/ScheduleCard.jsx`
- `frontend/components/VehicleSwitcher.js`
- `frontend/lib/charging-page.js`
- `frontend/tests/charging-page-state.test.js`
- `frontend/tests/schedule-card.test.jsx`
- `frontend/e2e/charging-mobile.spec.js`
- `docs/ui-reference/mobile/charging/SMARTCHARGING_CHARGING_CHANGELOG.md`
- `docs/ui-reference/mobile/charging/SMARTCHARGING_CHARGING_LATEST.md`

### API/Data Mapping
- Schedules: real — `GET /charging-schedules/mine`.
- Active session: real — service `GET /charging-sessions/mine` và summary hiện có.
- History: real — `GET /charging-sessions/mine/history`.
- Station/vehicle context: real — API station và vehicle hiện có.
- Mock: không có trong runtime component/service.

### UX State Handling
- active + realtime: đối chiếu bằng `session.schedule_id`; realtime card ở `Hiện tại`, compact bridge ở `Lịch sạc`, không có full schedule card trùng lặp.
- no_show: không vào lịch sắp tới hoặc lịch sử thực tế; chỉ hiện notice khi `released_at`/`updated_at` nằm trong 24 giờ và cho phép dismiss trong phiên trình duyệt.
- cost labels: schedule dùng `Chi phí dự kiến`; realtime dùng `Tạm tính`; history dùng `Tổng chi phí thực tế`.
- vehicle selector: bottom sheet/list với radio state, Escape/backdrop close, scroll lock và CTA xác nhận trước khi commit.

### Validation
- Build: PASS — `npm.cmd run build`.
- Lint: PASS — `npm.cmd run lint`.
- Unit/component tests: PASS — 53/53.
- Charging responsive E2E: PASS — 12/12 trên desktop-chromium và mobile-chromium.
- 320px: PASS.
- 360px: PASS.
- 375px: PASS.
- 390px: PASS.
- 430px: PASS.

### Known Issues
- API schedule hiện không trả trực tiếp vehicle context; UI không suy diễn hoặc mock quan hệ xe cho schedule.
- Việc chống duplicate chính xác phụ thuộc `charging_session.schedule_id` do backend hiện có cung cấp.
