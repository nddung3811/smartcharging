# SmartCharging Home + Navigation — Changelog

## v0.9 — 2026-09-01

### Changes
- Căn `TRẠM GẦN BẠN` và `Xem bản đồ` theo cùng baseline.
- Chuẩn hóa station card thành icon trái và ba dòng nội dung cố định bên phải: tên trạm, `khoảng cách · thời gian`, `số cổng trống · công suất`.
- Giới hạn tên trạm một dòng với ellipsis; cố định chiều cao card và nhịp dòng để các card thẳng hàng.
- Thu vùng icon mint từ 40px xuống 34px; chỉ dùng brand green cho trạng thái cổng trống, còn thông tin mô tả dùng màu text secondary.
- Giữ horizontal scroll, tăng gap lên 14px, bổ sung scroll padding, overscroll containment và snap theo từng card.
- Không thay đổi API, data flow, routing hoặc business logic.

### Files Changed
- `frontend/app/dashboard/home/page.js`
- `frontend/app/smartcharging.css`
- `frontend/e2e/home-mobile.spec.js`
- `docs/ui-reference/mobile/home/SMARTCHARGING_HOME_CHANGELOG.md`
- `docs/ui-reference/mobile/home/SMARTCHARGING_HOME_LATEST.md`

### Validation
- Build: PASS — `npm run build`.
- Lint: PASS — `npm run lint`.
- Unit test: PASS — Vitest 43/43.
- Responsive/Home E2E: PASS — Playwright 24/24, gồm 320, 360, 375, 390 và 430px.
- Station card assertions: PASS — baseline, chiều cao/dòng thẳng hàng, ellipsis, icon compact, khoảng cách và scroll snap.
- Desktop safety: PASS — Home desktop tại 1280px vẫn được kiểm tra trong bộ E2E.

## v0.8 — 2026-09-01

### Changes
- Bỏ CTA `Xem chi tiết` khỏi card xe mặc định để card chỉ còn badge, tên xe, ảnh xe, pin và quãng đường ước tính.
- Thêm CTA `Xem tất cả` cùng hàng với tiêu đề `XE CỦA TÔI`, canh phải và dẫn tới `/dashboard/vehicles`.
- Thu gọn chiều cao card sau khi bỏ CTA nội bộ, giữ nguyên bố cục tên trái/ảnh phải và metrics cùng hàng.
- Không biến toàn bộ card thành link vì routing hiện tại chưa có route chi tiết xe theo ID; tránh tạo hành vi điều hướng sai nghĩa.
- Không thay đổi data flow, API hoặc business logic.

### Files Changed
- `frontend/app/dashboard/home/page.js`
- `frontend/app/smartcharging.css`
- `frontend/e2e/home-mobile.spec.js`
- `docs/ui-reference/mobile/home/SMARTCHARGING_HOME_CHANGELOG.md`
- `docs/ui-reference/mobile/home/SMARTCHARGING_HOME_LATEST.md`

### Data Sources
- Real API: không thay đổi.
- Mock API: không thay đổi.

### Validation
- Build: PASS — `npm run build`.
- Lint: PASS — `npm run lint`.
- Unit test: PASS — Vitest 43/43.
- Responsive: PASS — Playwright/Chrome tại 320, 360, 375, 390 và 430px.
- Navigation: PASS — `Xem tất cả` dẫn tới `/dashboard/vehicles`; card không chứa CTA/link dư.
- Desktop safety: PASS — shell desktop còn hiển thị tại 1280px.

### Known Issues
- Chưa có route chi tiết xe dạng `/dashboard/vehicles/[vehicleId]`, nên card mặc định chưa hỗ trợ click toàn card.

## v0.7 — 2026-09-01

### Changes
- Tinh chỉnh trạng thái không có phiên/lịch sạc: giữ title `Lịch sạc tiếp theo`, rút eyebrow thành `SẠC XE` để tránh lặp wording.
- Thêm calendar icon nhỏ cho empty state `Chưa có lịch sạc` và giữ CTA `Lập kế hoạch` compact.
- Cân lại card xe mặc định trên mobile thành ba hàng: tên xe trái/ảnh xe phải, pin và quãng đường cùng một hàng, CTA `Xem chi tiết` ở cuối card.
- Tăng bottom padding và scroll safe-area để section `GỢI Ý TỪ TRỢ LÝ` không bị bottom navigation che khi đưa vào vùng xem.
- Giữ nguyên các section, data flow, route và business logic khác.

### Files Changed
- `frontend/app/dashboard/home/page.js`
- `frontend/app/smartcharging.css`
- `frontend/public/mobile-home/icon-calendar.svg`
- `frontend/e2e/home-mobile.spec.js`
- `docs/ui-reference/mobile/home/SMARTCHARGING_HOME_CHANGELOG.md`
- `docs/ui-reference/mobile/home/SMARTCHARGING_HOME_LATEST.md`

### Data Sources
- Real API: không thay đổi.
- Mock API: không thay đổi và không thêm mock mới.

### Validation
- Build: PASS — `npm run build`.
- Lint: PASS — `npm run lint`.
- Unit test: PASS — Vitest 43/43.
- Responsive empty state: PASS — Playwright/Chrome tại 360, 375, 390 và 430px; kiểm tra thêm 320px.
- Layout: PASS — xác nhận tên trái/ảnh phải, metrics cùng hàng, CTA cuối card và không horizontal overflow.
- Safe-area: PASS — card Trợ lý hiển thị hoàn toàn phía trên bottom navigation khi được đưa vào vùng xem.
- Desktop safety: PASS — shell desktop còn hiển thị tại 1280px.

### Known Issues
- Không có issue mới trong phạm vi tinh chỉnh UI này.

## v0.6 — 2026-09-01

### Changes
- Tinh chỉnh thuần UI cho section `ĐANG SẠC`: mỗi phiên là một row rõ ràng với ảnh xe, tên xe, tên trạm, công suất hiện tại, SoC, progress bar và thời gian còn lại khi response có dữ liệu.
- Không render địa chỉ trạm trên Home; chuyển CTA `Xem tất cả phiên sạc` xuống cuối card phiên sạc theo reference.
- Tăng kích thước ảnh và typography dữ liệu trong card xe mặc định, cân lại tỷ lệ ảnh/nội dung/CTA trên mobile và giữ badge `Mặc định`.
- Tăng khoảng cách giữa các section chính, giữ horizontal padding nhất quán và tăng bottom safe-area để bottom navigation không che nội dung cuối trang.
- Giữ card Trợ lý compact nhưng có đủ khoảng cuộn để toàn bộ card nằm phía trên bottom navigation.
- Không thay đổi data loader, API, route hoặc business logic.

### Files Changed
- `frontend/app/dashboard/home/page.js`
- `frontend/app/smartcharging.css`
- `frontend/e2e/home-mobile.spec.js`
- `docs/ui-reference/mobile/home/SMARTCHARGING_HOME_CHANGELOG.md`
- `docs/ui-reference/mobile/home/SMARTCHARGING_HOME_LATEST.md`

### Data Sources
- Real API: không thay đổi; UI dùng `current_soc`, `current_power_kw` và thông tin xe/trạm đã có trong Home data.
- Mock API: không thay đổi và không thêm mock mới.

### Validation
- Build: PASS — `npm run build`.
- Lint: PASS — `npm run lint`.
- Unit test: PASS — Vitest 43/43.
- Responsive: PASS — Playwright/Chrome tại 360, 375, 390 và 430px; kiểm tra thêm 320px.
- Charging UI: PASS — xác nhận không có địa chỉ trạm, có công suất, SoC, progress bar, thời gian còn lại khi có và CTA cuối section.
- Overflow/safe-area: PASS — không horizontal page overflow; card Trợ lý có thể hiển thị hoàn toàn phía trên bottom navigation.
- Desktop safety: PASS — shell desktop còn hiển thị tại 1280px.

### Known Issues
- API Home hiện chưa cung cấp thời gian còn lại; UI đã hỗ trợ hiển thị khi response có `remaining_minutes`, `estimated_remaining_minutes` hoặc `estimated_completion_at`.

## v0.5 — 2026-09-01

### Changes
- Home chỉ hiển thị một xe mặc định trong section `XE CỦA TÔI`; ưu tiên field mặc định từ API nếu có, nếu chưa có thì dùng xe đang được chọn theo state hiện hữu và fallback ổn định về xe đầu tiên.
- Card xe mặc định dùng layout full-width nhất quán ở cả trạng thái có và không có phiên sạc, gồm badge `Mặc định`, ảnh xe, SoC/quãng đường khi có dữ liệu và CTA `Xem chi tiết` tới `/dashboard/vehicles`.
- Đưa trạng thái sạc/lịch sạc lên đầu nội dung; dùng toàn bộ phiên đang sạc từ API thật để quyết định `ĐANG SẠC`, còn khi không có phiên thì hiển thị lịch tiếp theo hoặc empty state `Chưa có lịch sạc`.
- Giữ trang `Xe của tôi` và API danh sách xe nguyên vẹn; không đưa danh sách, carousel hay `+N xe` lên Home.
- Thêm asset battery, range và chevron từ bộ reference; giữ bottom navigation và các section Trợ lý/Trạm hiện hữu.

### Files Changed
- `frontend/app/dashboard/home/page.js`
- `frontend/lib/home-dashboard.js`
- `frontend/app/smartcharging.css`
- `frontend/public/mobile-home/icon-battery.svg`
- `frontend/public/mobile-home/icon-range.svg`
- `frontend/public/mobile-home/icon-chevron-right.svg`
- `frontend/tests/home-dashboard.test.js`
- `frontend/e2e/home-mobile.spec.js`
- `docs/ui-reference/mobile/home/SMARTCHARGING_HOME_CHANGELOG.md`
- `docs/ui-reference/mobile/home/SMARTCHARGING_HOME_LATEST.md`

### Data Sources
- Real API: `/vehicles`, `/charging-sessions/mine`, `/charging-schedules/mine`, `/charging-requests`, `/charging-sessions/mine/history`, `/stations/nearby` và `/stations/{id}`.
- Frontend state: `smartcharging:selected-vehicle` tiếp tục là logic xe hiện tại/mặc định khi backend chưa có field mặc định.
- Mock API: không thay đổi; chỉ fallback copy Trợ lý hiện hữu tại `frontend/lib/mocks/home-dashboard.js`.

### Validation
- Build: PASS — `npm run build`.
- Lint: PASS — `npm run lint`.
- Unit test: PASS — Vitest 43/43.
- Responsive: PASS — Playwright với Chrome tại 320, 360, 375, 390 và 430px; xác nhận một xe mặc định, CTA garage, bottom nav và không horizontal page overflow.
- Charging states: PASS — Playwright kiểm tra riêng trạng thái có phiên đang sạc tại 390px và thứ tự `ĐANG SẠC` → `XE CỦA TÔI` → `GỢI Ý TỪ TRỢ LÝ` → `TRẠM GẦN BẠN`.
- Desktop safety: PASS — Playwright xác nhận sidebar và Home còn hiển thị tại 1280px.

### Known Issues
- Backend hiện chưa có field xe mặc định; Home đang dùng lựa chọn xe hiện hữu trong localStorage và fallback deterministic về xe đầu tiên từ API.

## v0.4 — 2026-09-01

### Changes
- Home tự tải lại dữ liệu xe sau khi cư dân xác nhận một quan sát SoC mới.
- Thêm UI cập nhật pin trong `Xe của tôi`, với input 0–100%, thông tin lần ghi nhận gần nhất và lỗi từ backend.
- Thêm nguồn/thời điểm quan sát SoC và API riêng; chặn cập nhật thủ công trong phiên sạc.
- Sửa hội thoại khi dữ liệu cũ là 100%: giữ target và hỏi lại pin hiện tại thay vì chặn xe vĩnh viễn.

### Files Changed
- `frontend/app/dashboard/home/page.js`
- `frontend/app/dashboard/vehicles/page.js`
- `frontend/components/VehicleSwitcher.js`
- `frontend/lib/api/domain.js`
- `frontend/app/smartcharging.css`
- `src/agents/nodes/charging_request.py`
- `src/api/routes/vehicles.py`
- `src/db/models/vehicle.py`
- `src/schemas/vehicle.py`
- `src/services/charging_session.py`
- `src/services/vehicle.py`
- `migrations/versions/f03600000012_add_vehicle_soc_observation.py`

### Data Sources
- Real API: thêm `PATCH /vehicles/{vehicle_id}/soc` cho quan sát thủ công đã xác nhận.
- Mock API: không thay đổi.

### Validation
- Build: PASS — frontend production build.
- Lint: PASS — frontend ESLint và Ruff trên toàn bộ file backend đã sửa.
- Responsive: PASS — Playwright/Chrome tại 375px cho luồng cập nhật 100% → 35%, touch target và horizontal overflow.
- Backend tests: PASS — 733 passed, 9 skipped.
- Frontend unit tests: PASS — 40 passed.

### Known Issues
- Mypy không có trong backend image nên không chạy được.

## v0.3 — 2026-09-01

### Changes
- Điều chỉnh responsive font-size của headline `Hôm nay bạn muốn đi đâu?` để luôn nằm trên một dòng trên mobile.
- Giữ nguyên nội dung, font-weight, hierarchy và toàn bộ layout xung quanh.

### Files Changed
- `frontend/app/smartcharging.css`
- `frontend/e2e/home-mobile.spec.js`
- `docs/ui-reference/mobile/home/SMARTCHARGING_HOME_CHANGELOG.md`
- `docs/ui-reference/mobile/home/SMARTCHARGING_HOME_LATEST.md`

### Data Sources
- Real API: không thay đổi.
- Mock API: không thay đổi.

### Validation
- Build: PASS — `npm run build`.
- Lint: PASS — `npm run lint`.
- Responsive: PASS — Playwright đo headline đúng một dòng, không overflow tại 320, 360, 375, 390 và 430px.

### Known Issues
- Không có.

## v0.2 — 2026-09-01

### Changes
- Làm nổi bật toàn bộ tab trung tâm `Trợ lý` bằng nền brand green đậm, icon và nhãn trắng.
- Tăng độ bo góc, elevation và focus ring nhưng giữ nguyên grid 5 cột, touch target, thứ tự và routing.

### Files Changed
- `frontend/app/smartcharging.css`
- `docs/ui-reference/mobile/home/SMARTCHARGING_HOME_CHANGELOG.md`
- `docs/ui-reference/mobile/home/SMARTCHARGING_HOME_LATEST.md`

### Data Sources
- Real API: không thay đổi.
- Mock API: không thay đổi.

### Validation
- Build: PASS — `npm run build`.
- Lint: PASS — `npm run lint`.
- Responsive: PASS — Playwright/Chrome tại 320, 360, 375, 390 và 430px; kiểm tra thêm màu nền, màu chữ, bo góc và không horizontal overflow.

### Known Issues
- Không có.

## v0.1 — 2026-09-01

### Changes
- Thêm trang Home cho Resident tại `/dashboard/home`, ưu tiên xe hiện tại, phiên/lịch sạc, gợi ý Trợ lý, trạm gần và tổng quan sạc.
- Thêm bottom navigation dùng chung gồm `Trang chủ`, `Trạm`, `Trợ lý`, `Sạc`, `Hồ sơ`; đưa Thông báo lên header và bỏ nút chat nổi trên mobile.
- Dùng lại ChatWidget hiện có cho tab Trợ lý và giữ nguyên các route, API contract, auth/business logic hiện tại.
- Giữ nguyên auth redirect và sidebar desktop; Home mới được truy cập qua bottom navigation/header trên mobile.
- Thêm loading, empty, error và trạng thái thiếu quyền vị trí; đảm bảo touch target, safe area và reduced motion.

### Files Changed
- `frontend/app/dashboard/home/page.js`
- `frontend/components/AppShell.js`
- `frontend/components/MobileBottomNav.js`
- `frontend/lib/home-dashboard.js`
- `frontend/lib/mocks/home-dashboard.js`
- `frontend/public/mobile-home/*.svg`
- `frontend/app/smartcharging.css`
- `frontend/tests/home-dashboard.test.js`
- `frontend/e2e/home-mobile.spec.js`
- `docs/ui-reference/mobile/home/SMARTCHARGING_HOME_CHANGELOG.md`
- `docs/ui-reference/mobile/home/SMARTCHARGING_HOME_LATEST.md`

### Data Sources
- Real API: `/vehicles`, `/charging-sessions/mine`, `/charging-sessions/mine/history`, `/charging-schedules/mine`, `/charging-requests`, `/stations/nearby`, `/stations/{id}`, `/notifications`.
- Frontend state: xe được chọn, vị trí gần nhất và verified offers lưu trong localStorage bởi các luồng hiện có.
- Mock API: chỉ có nội dung hướng dẫn Trợ lý khi chưa có verified offer; nằm tại `frontend/lib/mocks/home-dashboard.js`, deterministic và được gắn nhãn nội dung mẫu trên UI.

### Validation
- Build: PASS — `npm run build`.
- Lint: PASS — `npm run lint`.
- Unit test: PASS — toàn bộ 40 tests (12 files), gồm 2 tests mới trong `tests/home-dashboard.test.js`.
- Responsive: PASS — Playwright/Chrome tại 320, 360, 375, 390 và 430px; kiểm tra không horizontal overflow, nav cố định đủ 5 mục và không che viewport.
- Desktop safety: PASS — Playwright xác nhận sidebar desktop và Home vẫn hiển thị tại 1280px.

### Known Issues
- Backend chưa có endpoint gợi ý riêng cho Home; fallback Trợ lý hiện là nội dung hướng dẫn mẫu, không phải offer thật.
- Trạm gần chỉ được tải khi trình duyệt có vị trí hợp lệ; khi thiếu quyền, UI chuyển sang CTA mở bản đồ/tìm thủ công.
