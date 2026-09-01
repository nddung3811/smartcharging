# SmartCharging Mobile Station Map — Latest

Phiên bản: **v1.2**  
Cập nhật: **2026-09-01**

## Trạng thái hiện tại

Màn hình `/dashboard` trên mobile dùng flow liên tục `header → search/filter → map`, không có spacer hoặc fixed-height controls. Map dùng toàn bộ phần viewport còn lại và bottom sheet overlay từ đáy map. Header và bottom navigation vẫn dùng AppShell hiện có.

## Hành vi chính

- Search ưu tiên khớp tên/địa chỉ từ state thật; khi không có station match, dùng geocoding API hiện có và đưa camera Mapbox tới vị trí kết quả.
- Filter `Tất cả`, `DC nhanh`, `AC thường`, `Còn trống` lọc cả marker và danh sách theo dữ liệu thật.
- Trạm được render bằng Mapbox GeoJSON source/layer với icon sạc/tia sét nhỏ, đồng nhất và viền trắng: xanh cho available, cam cho busy, xám slate cho full/unavailable/unknown. Icon không bị chồng lấp trực tiếp khi điểm còn dày.
- Mapbox clustering gom điểm trong radius 52px trên mobile, hiển thị count và zoom vào khi chọn cụm. Marker riêng chỉ tách hoàn toàn sau zoom 15 để giảm mật độ.
- Selected station tách khỏi clustered source, dùng cùng icon, phóng nhẹ và có ring/shadow nên vẫn nhận biết được mà không che bản đồ.
- Cluster count được ẩn nếu viewport response bị truncate (`has_more=true`) để tránh hiển thị số đếm không đầy đủ.
- Bottom sheet thu gọn hiển thị tổng số trạm và số lượng trạng thái đã biết; mở rộng hiển thị station cards.
- Chọn card tải detail/routing theo luồng hiện có. CTA chỉ đường thu gọn sheet và hiển thị tuyến trên chính Mapbox.
- Header, controls và map nối liền nhau với sai lệch tối đa 1px trong E2E; map cao hơn 500px ở viewport 844px.
- Bottom sheet kết thúc phía trên bottom navigation và không tạo horizontal page scroll từ 320px đến 430px.

## Data strategy

1. Real API: station discovery, nearby, station detail, routing và geocoding.
2. Existing state: recommendation/verified offer, vị trí hiện tại, station cache và user preferences.
3. Mock service: `rating` và `amenities` duy nhất; deterministic, tách khỏi component và được đánh dấu `TODO backend`.

Không có thay đổi backend và không thay map provider.

## Validation gần nhất

- Next.js production build: PASS, 19 routes.
- ESLint: PASS.
- Vitest: PASS, 13 files / 47 tests.
- Playwright map behavior: PASS cho cluster expansion, pan, selected-state persistence và provider failure.
- Playwright responsive: PASS tại 320, 360, 375, 390 và 430px.

## Known issues

- Station discovery projection không phải lúc nào cũng có live connector availability; UI giữ trạng thái `UNKNOWN`, không suy diễn thành 0 cổng trống.
- Rating/amenities là mock tạm cho đến khi backend có dữ liệu thật.
- Khi API trả viewport bị truncate, cluster vẫn hoạt động nhưng count bị ẩn có chủ đích; zoom vào sẽ tải vùng hẹp hơn.
