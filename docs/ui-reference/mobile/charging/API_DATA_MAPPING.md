# SmartCharging Charging Page — API & Domain Mapping

## 1. Charging schedules — kế hoạch / đặt chỗ

API:

`GET /charging-schedules/mine`

Đây KHÔNG phải kết quả sạc thực tế.

Các trạng thái UI:

| Backend | UI |
|---|---|
| `proposed` | `ĐỀ XUẤT` |
| `confirmed` | `ĐÃ XÁC NHẬN` |
| `active` | `ĐANG THỰC HIỆN` |
| `cancelled` + `release_reason=no_show` | notification tạm `LỊCH ĐÃ GIẢI PHÓNG` |
| `completed` | không hiển thị trong danh sách lịch chính |
| `superseded` | không hiển thị |
| `cancelled` thông thường | không hiển thị trong lịch chính |

Lịch sạc có thể chứa:
- thời gian cần đến trạm;
- thời gian giữ chỗ / check-in buffer;
- bắt đầu/kết thúc dự kiến;
- khoảng cách/thời gian di chuyển;
- năng lượng dự kiến;
- SoC dự kiến;
- chi phí dự kiến.

### `no_show`

Không được để một card `no_show` tồn tại lâu trong `Lịch sạc`.

Rule frontend:
1. Luôn loại `cancelled + release_reason=no_show` khỏi danh sách `LỊCH SẮP TỚI`.
2. Nếu response có timestamp phù hợp (`updated_at`, `released_at`, hoặc field tương đương):
   - chỉ hiển thị một dismissible notice nếu event đủ mới;
   - mặc định cửa sổ UI: 24 giờ.
3. Nếu không có timestamp đáng tin:
   - không giữ notice vĩnh viễn;
   - không đưa item vào `Lịch sắp tới`;
   - có thể đặt vào section collapsed `Lịch đã kết thúc` nếu product hiện có nhu cầu audit.
4. Không đưa `no_show` vào `Lịch sử sạc thực tế`, vì không có phiên sạc thực tế.

---

## 2. Charging history — phiên sạc thực tế đã kết thúc

API:

`GET /charging-sessions/mine/history`

Chỉ dùng cho tab `Lịch sử`.

Các field có thể gồm:
- xe;
- trạm;
- charger;
- thời gian thực tế;
- SoC đầu/cuối;
- điện năng thực tế;
- tiền điện;
- phí giữ trụ;
- tổng chi phí thực tế.

Không trộn dữ liệu history vào tab `Lịch sạc`.

---

## 3. Active charging session — realtime

Giữ data source/service realtime hiện tại của project.

Tab `Hiện tại` phải ưu tiên data này:
- SoC realtime;
- công suất hiện tại;
- điện năng đã nạp;
- thời gian;
- chi phí tạm tính;
- trạng thái phiên;
- mục tiêu / ETA nếu có.

### Tránh duplicate với schedule `active`

Nếu một schedule `active` tương ứng với một active charging session:
- KHÔNG render thêm một full schedule card ở tab `Lịch sạc`.
- Tab `Lịch sạc` chỉ hiển thị compact bridge:
  `Phiên sạc đang diễn ra → Xem tại Hiện tại`.

Nếu schedule `active` nhưng chưa có realtime session tương ứng:
- cho phép hiển thị một compact `ĐANG THỰC HIỆN`;
- không giả dữ liệu realtime.

---

## 4. Cost labels

Bắt buộc phân biệt:

- Schedule → `CHI PHÍ DỰ KIẾN`
- Active realtime session → `TẠM TÍNH`
- History → `TỔNG CHI PHÍ THỰC TẾ`

Không dùng một label `Chi phí` chung cho cả ba loại dữ liệu.
