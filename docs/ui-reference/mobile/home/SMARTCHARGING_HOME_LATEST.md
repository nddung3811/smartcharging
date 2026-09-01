# SmartCharging Mobile Home — Current State

## Current Version
v0.9

## Navigation
- Mobile dùng bottom navigation cố định 5 mục: `Trang chủ`, `Trạm`, `Trợ lý`, `Sạc`, `Hồ sơ`.
- `Trợ lý` là action trung tâm dạng pill xanh đậm với icon/nhãn trắng và mở ChatWidget hiện có ngay tại ngữ cảnh hiện tại.
- Thông báo nằm trong header với unread badge; avatar mở menu Hồ sơ, chuyển role (nếu có) và Đăng xuất.
- Nút chat nổi được giữ trên desktop nhưng ẩn trên mobile để không trùng hành động.

## Home Sections
- Lời chào theo người dùng với headline luôn hiển thị trên một dòng ở viewport mobile phổ biến.
- `ĐANG SẠC` đứng đầu khi API trả về ít nhất một phiên đang hoạt động; nếu không có phiên, Home hiển thị lịch sạc tiếp theo hoặc empty state lập kế hoạch.
- Mỗi phiên đang sạc hiển thị dạng row compact gồm ảnh xe, tên xe/trạm, công suất, SoC, progress bar và thời gian còn lại khi có; địa chỉ trạm không xuất hiện trên Home.
- CTA `Xem tất cả phiên sạc` nằm ở cuối card phiên sạc.
- Khi không có phiên/lịch sạc, section dùng eyebrow `SẠC XE`, title `Lịch sạc tiếp theo` và empty state calendar compact.
- `XE CỦA TÔI` chỉ hiển thị một xe mặc định trong card full-width, không hiển thị garage/carousel/`+N xe`; CTA `Xem chi tiết` mở trang `/dashboard/vehicles` có toàn bộ danh sách và chức năng quản lý xe.
- Card xe mobile đặt tên xe bên trái, ảnh xe bên phải và hai metrics cùng một hàng.
- CTA quản lý xe là `Xem tất cả` trên section header và dẫn tới `/dashboard/vehicles`; card không còn CTA nội bộ.
- Xe mặc định ưu tiên field `isDefault`/`is_default` nếu backend cung cấp; hiện tại dùng xe được chọn theo logic project và fallback ổn định về phần tử đầu tiên của `/vehicles`.
- Card xe hiển thị badge `Mặc định`, ảnh xe và chỉ hiện SoC/quãng đường khi API có dữ liệu.
- SoC tự làm mới sau khi cư dân cập nhật quan sát pin trong màn hình `Xe của tôi`.
- Gợi ý Trợ lý có phân biệt verified cache và nội dung hướng dẫn mẫu.
- Tối đa ba trạm gần lấy theo vị trí hiện tại; trên mobile dùng card ngang đồng chiều cao với icon compact, tên một dòng ellipsis, hai dòng dữ liệu cố định và horizontal scroll có snap.
- Tổng năng lượng, thời gian, số phiên và chi phí được tổng hợp từ lịch sử sạc thật.

## Data Sources
- Real API: xe, cập nhật quan sát SoC, yêu cầu sạc, lịch sạc, phiên sạc, lịch sử, chi tiết/trạm gần và thông báo.
- Frontend state: selected vehicle, vị trí và verified offers do các luồng hiện hữu tạo ra.
- Mock API: chỉ fallback copy của thẻ Trợ lý; tách riêng trong mock service và có nhãn `Nội dung hướng dẫn mẫu`.

## Validation
- Frontend lint/build: PASS.
- Frontend Vitest: PASS — 43/43.
- Playwright Home: PASS — 24/24 tại 320/360/375/390/430px, gồm empty state, trạng thái đang sạc, xe mặc định, card Trợ lý, station card alignment/ellipsis/snap, safe-area, bottom nav và horizontal overflow.
- Desktop safety: PASS — sidebar/Home tại 1280px.

## Known Issues
- Backend chưa có field xe mặc định; Home dùng `smartcharging:selected-vehicle` và fallback deterministic về xe đầu tiên từ `/vehicles`.
- API Home chưa có field thời gian còn lại; UI chỉ hiển thị mục này khi dữ liệu thật có sẵn.
- Chưa có route chi tiết xe theo ID nên card mặc định không được biến thành link toàn card.
- Chưa có backend Home assistant endpoint, nên khi không có verified offer UI chỉ hiển thị nội dung hướng dẫn mẫu.
- Không có dữ liệu trạm gần nếu người dùng từ chối vị trí; UI cung cấp đường lui sang bản đồ.
- Backend image hiện không cài Mypy nên chưa chạy type-check bằng Mypy.
