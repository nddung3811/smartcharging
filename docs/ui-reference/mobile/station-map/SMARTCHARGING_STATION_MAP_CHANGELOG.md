# SmartCharging Station Map Changelog

## v1.2 — 2026-09-01

### Changes

- Thay marker điểm tròn bằng icon sạc/tia sét tối giản, thống nhất trong Mapbox image layer; icon có viền trắng để rõ trên nền bản đồ.
- Giữ kích thước marker compact (khoảng 21–27px theo zoom); không hiển thị chồng lấp trực tiếp khi Mapbox collision detection còn có hiệu lực.
- Áp dụng xanh cho còn trống, cam cho đang bận và xám slate cho hết chỗ/không khả dụng/chưa rõ; tia sét trắng là tín hiệu hình dạng bổ sung ngoài màu sắc.
- Trạm được chọn vẫn dùng chính icon này, chỉ tăng nhẹ kích thước và thêm ring/shadow; clustering, click-to-expand và business logic không thay đổi.
- Tạo image data bằng canvas nội bộ thay vì tải SVG qua Mapbox `loadImage`, tương thích với Mapbox runtime và không cần thay đổi backend hoặc mock API.

### Files Changed

- `frontend/components/MapPicker.js`
- `frontend/tests/station-discovery.test.js`
- `docs/ui-reference/mobile/station-map/SMARTCHARGING_STATION_MAP_CHANGELOG.md`
- `docs/ui-reference/mobile/station-map/SMARTCHARGING_STATION_MAP_LATEST.md`

### Validation

- Build: PASS (`npm.cmd run build`)
- Lint: PASS (`npm.cmd run lint`)
- Tests: PASS (Vitest 47/47)
- Map E2E: PASS (3/3)
- Mobile map E2E: PASS (320/360/375/390/430px)

## v1.1 — 2026-09-01

### Changes

- Loại bỏ khoảng trắng giữa mobile header, search/filter và map bằng flex flow tự nhiên; controls không còn `position:absolute`, fixed height hoặc đẩy map bằng `margin-top`.
- Chuyển station rendering từ một DOM marker cho mỗi trạm sang Mapbox GeoJSON source/layer.
- Bật clustering với radius 52px trên mobile, cluster count và click-to-expand; chỉ tách hoàn toàn marker sau zoom 15.
- Thay marker hình pin/tia sét bằng circle marker tối giản 4.5–6.5px; selected station dùng marker 8px với ring 12px.
- Dùng xanh cho available, cam cho busy, xám cho full/unavailable/unknown; giữ status text trong card để không phụ thuộc riêng vào màu.
- Ẩn cluster count khi viewport API báo dữ liệu bị truncate để không công bố số lượng không đầy đủ.
- Bổ sung E2E assertions cho khoảng cách header/controls/map, chiều cao map, clustering, selected station và responsive 320–430px.

### Files Changed

- `frontend/app/dashboard/page.js`
- `frontend/app/smartcharging.css`
- `frontend/components/MapPicker.js`
- `frontend/lib/station-discovery.js`
- `frontend/tests/station-discovery.test.js`
- `frontend/tests/station-discovery-benchmark.test.js`
- `frontend/e2e/station-discovery-map.spec.js`
- `frontend/e2e/station-map-mobile.spec.js`
- `docs/ui-reference/mobile/station-map/SMARTCHARGING_STATION_MAP_CHANGELOG.md`
- `docs/ui-reference/mobile/station-map/SMARTCHARGING_STATION_MAP_LATEST.md`

### Data Sources

- Real API: không đổi; tiếp tục dùng station discovery theo viewport, nearby/detail/routing và state hiện có.
- Mock API: không đổi; chỉ `rating` và `amenities` qua mock service riêng.

### Validation

- Build: PASS (`npm.cmd run build`)
- Lint: PASS (`npm.cmd run lint`)
- Tests: PASS (Vitest 47/47)
- Map E2E: PASS (cluster expansion, pan, selected state, provider failure)
- Responsive: PASS (Playwright tại 320/360/375/390/430px; không gap, không horizontal scroll, map > 500px tại viewport cao 844px)

### Known Issues

- Discovery projection chưa luôn có live connector availability; trạng thái `UNKNOWN` dùng marker xám và không bị cộng vào busy/full statistics.
- Cluster count được ẩn khi API trả `has_more=true`; người dùng cần zoom vào để tải viewport hẹp hơn và có số lượng đầy đủ.
- `rating` và `amenities` vẫn là mock trình bày cho tới khi backend có contract thật.

## v1.0 — 2026-09-01

### Changes

- Thiết kế lại màn hình Trạm mobile theo `reference-target.png` với search, filter chips và bố cục map-first.
- Giữ Mapbox và toàn bộ luồng discovery/detail/routing/verified offer hiện có.
- Thay panel dọc trên mobile bằng bottom sheet có trạng thái thu gọn/mở rộng, thống kê và station card.
- Chuẩn hóa marker theo trạng thái: còn trống (xanh), đang bận/chưa rõ (cam), hết chỗ/không khả dụng (đỏ).
- Giữ nút recenter; CTA chỉ đường dùng luồng route hiện có trên bản đồ.
- Dùng API thật cho dữ liệu vận hành; tách mock deterministic cho `rating` và `amenities` chưa có ở backend.
- Bổ sung accessibility labels, touch target tối thiểu 44–48px, reduced motion và kiểm tra responsive 320–430px.

### Files Changed

- `frontend/app/dashboard/page.js`
- `frontend/app/smartcharging.css`
- `frontend/components/MapPicker.js`
- `frontend/components/MobileStationMapControls.jsx`
- `frontend/components/MobileStationSheet.jsx`
- `frontend/lib/mobile-station-map.js`
- `frontend/lib/mobile-station-mock.js`
- `frontend/public/mobile-station-map/*.svg`
- `frontend/tests/mobile-station-map.test.js`
- `frontend/tests/station-discovery.test.js`
- `frontend/e2e/station-map-mobile.spec.js`
- `docs/ui-reference/mobile/station-map/SMARTCHARGING_STATION_MAP_CHANGELOG.md`
- `docs/ui-reference/mobile/station-map/SMARTCHARGING_STATION_MAP_LATEST.md`

### Data Sources

- Real API: station discovery theo viewport, nearby stations, station detail, routing, geocoding; tên, ID, tọa độ, loại cổng, công suất, số cổng, trạng thái và khoảng cách được giữ từ API/state hiện có.
- Mock API: chỉ `rating` và `amenities`, qua `frontend/lib/mobile-station-mock.js`; deterministic và có `TODO backend`.

### Validation

- Build: PASS (`npm.cmd run build`)
- Lint: PASS (`npm.cmd run lint`)
- Tests: PASS (Vitest 47/47)
- Responsive: PASS (Playwright tại 320/360/375/390/430px)

### Known Issues

- Discovery projection chưa luôn có trạng thái cổng realtime; UI hiển thị “chưa có dữ liệu trống” và không cộng bản ghi `UNKNOWN` vào số trạm đang bận/hết chỗ.
- `rating` và `amenities` vẫn là dữ liệu trình bày mock cho tới khi backend cung cấp contract tương ứng.
- Chưa bật clustering vì implementation marker hiện tại chưa dùng source/layer clustering; viewport API vẫn giới hạn dữ liệu hiển thị.
