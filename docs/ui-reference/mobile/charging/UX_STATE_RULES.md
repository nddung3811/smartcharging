# SmartCharging Charging Page — UX State Rules

## Page IA

Trang `Sạc` có đúng 3 tab:

`Hiện tại | Lịch sạc | Lịch sử`

Header và bottom navigation giữ cùng design system với Home/Station Map.

Bottom nav:

`Trang chủ | Trạm | Trợ lý | Sạc | Hồ sơ`

`Sạc` là active tab.
`Trợ lý` vẫn là center action màu xanh đậm.

---

# Tab 1 — Hiện tại

## Có active charging session

Hiển thị:
- vehicle context / `Xe đang dùng`;
- một hero realtime card;
- SoC lớn;
- progress;
- điện năng đã nạp;
- công suất hiện tại;
- thời gian;
- `Tạm tính`;
- ETA / mục tiêu nếu data có;
- CTA kết thúc phiên nếu business logic hiện có cho phép.

Thông tin schedule chỉ là secondary context:
- accordion `Kế hoạch ban đầu`;
- collapsed mặc định;
- mở ra mới xem dữ liệu dự kiến.

Không render một card `Lịch sạc đang thực hiện` độc lập cạnh realtime card.

## Không có active charging session

Hiển thị compact empty state:
- `Chưa có phiên sạc đang diễn ra`
- CTA `Tìm trạm`
- CTA `Lập kế hoạch`

Không dùng hero car card khổng lồ.

---

# Tab 2 — Lịch sạc

Chỉ hiển thị dữ liệu từ schedule API.

Sections:

## `LỊCH SẮP TỚI`
- proposed;
- confirmed.

Card compact:
- trạng thái;
- trạm;
- ngày/giờ;
- loại/công suất sạc;
- SoC dự kiến;
- năng lượng dự kiến;
- chi phí dự kiến;
- `Xem chi tiết`.

## `ĐANG DIỄN RA`
Nếu active schedule đã có realtime session:
- chỉ compact bridge row;
- bấm chuyển Tab `Hiện tại`.

## `THÔNG BÁO`
No-show recent notice:
- dismissible;
- không thành full schedule card;
- không tồn tại vĩnh viễn trên main screen.

Có thể dùng collapsed section:
`Lịch đã kết thúc (N)`
cho audit schedule nếu project cần, nhưng không trộn với actual charging history.

---

# Tab 3 — Lịch sử

Chỉ dùng actual charging session history.

List card compact:
- trạng thái `HOÀN TẤT`;
- ngày/giờ;
- trạm;
- charger power;
- điện năng;
- thời lượng;
- tổng chi phí thực tế;
- chevron.

Tap card → detail.

Không show tất cả field trong list.
Detail mới show:
- SoC đầu;
- SoC cuối;
- điện năng;
- tiền điện;
- phí giữ trụ;
- tổng thực tế;
- started_at / ended_at.

---

# Vehicle selector

Thay carousel/modal showcase hiện tại bằng mobile bottom sheet/list.

Header:
`Chọn xe` + close.

Mỗi row:
- ảnh xe;
- tên xe;
- SoC;
- quãng đường nếu có;
- badge `Mặc định` nếu applicable;
- radio/check state.

Interaction:
1. Tap row → chọn xe.
2. selected row có border/check xanh.
3. CTA sticky `Sử dụng xe này`.
4. Chỉ sau khi nhấn CTA mới commit selection.
5. Không dùng pagination dots.

Giữ logic chọn xe hiện tại; chỉ redesign presentation.
