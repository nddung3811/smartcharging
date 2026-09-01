# SmartCharging Mobile Home + Bottom Navigation — Implementation Prompt

Hãy triển khai **Trang chủ mobile mới** và chuẩn hóa **bottom navigation dùng chung**.

## Reference

- `reference-home.png`
- `assets/`
- `MOCK_API_CONTRACT.md`

Không copy máy móc từng pixel; bám hierarchy, spacing và visual language của reference.

---

## 1. Bottom navigation mới

Dùng cố định trên các màn hình mobile:

`Trang chủ | Trạm | Trợ lý | Sạc | Hồ sơ`

Yêu cầu:
- `Trợ lý` ở chính giữa và được nhấn mạnh nhẹ.
- Active tab dùng brand green.
- Inactive tab dùng màu secondary.
- Thứ tự tab không thay đổi giữa các màn hình.
- Bỏ `Thông báo` khỏi bottom navigation.
- Chuyển `Thông báo` thành icon chuông trên header; có badge nếu có unread count.
- Không giữ floating chat button nếu `Trợ lý` đã có tab riêng.
- Bottom nav phải dùng component chung, không duplicate ở từng page.

Routing:
- `Trang chủ` → Home mới.
- `Trạm` → màn Map/Station hiện có.
- `Trợ lý` → Assistant/Chat hiện có.
- `Sạc` → Charging/Schedule hiện có.
- `Hồ sơ` → Profile hiện có.

Hãy đọc router hiện tại và dùng route thật; không tự tạo route trùng nếu đã tồn tại.

---

## 2. Trang chủ mobile mới

Mục tiêu: dashboard ngắn gọn, cho người dùng biết ngay trạng thái quan trọng và đi tới tác vụ chính.

### Header
- SmartCharging branding.
- Notification bell.
- Avatar/profile shortcut.
- Không nhồi quá nhiều action.

### Vehicle summary
Hiển thị xe hiện tại / xe mặc định:
- tên xe;
- SoC;
- battery/range nếu backend có;
- ảnh xe nếu đã có asset/data;
- click để mở màn `Xe của tôi` hoặc vehicle detail hiện có.

### Charging status / next session
Ưu tiên:
- phiên đang sạc nếu có;
- nếu không, hiển thị lịch sạc tiếp theo;
- nếu không có lịch, dùng compact empty state + CTA phù hợp.

### Gợi ý từ Trợ lý
Một card ngắn:
- suggestion chính;
- CTA xem chi tiết / mở Trợ lý.

### Trạm gần bạn
Hiển thị 2–3 trạm gần nhất:
- tên;
- khoảng cách;
- công suất;
- số cổng trống nếu có.
Có CTA `Xem bản đồ`.

### Quick stats
Chỉ hiển thị nếu có dữ liệu thật hoặc mock rõ ràng.
Không tự claim dữ liệu thật.

Có thể gồm:
- điện năng đã sạc;
- tổng thời gian sạc;
- số lần sạc;
- chi phí tiết kiệm.

Nếu backend chưa có:
- dùng mock service theo `MOCK_API_CONTRACT.md`;
- không hard-code trực tiếp trong component;
- ghi TODO rõ để thay bằng API thật sau.

---

## 3. Data strategy

Trước khi code:
1. Kiểm tra backend/API hiện có.
2. Mapping field nào có dữ liệu thật.
3. Chỉ mock field chưa có backend.

Ưu tiên thứ tự:
`Real API > existing frontend state > mock service`

Không sửa backend chỉ để phục vụ task này nếu không cần thiết.

---

## 4. Mobile UX

Kiểm tra nếu môi trường cho phép:
- 320px
- 360px
- 375px
- 390px
- 430px

Không được có:
- horizontal page scroll;
- text/button overflow;
- bottom nav che nội dung;
- floating assistant button trùng với tab Trợ lý;
- notification vừa ở bottom nav vừa ở header.

Dùng safe-area padding cho bottom navigation nếu project hỗ trợ PWA/mobile viewport.

---

## 5. Desktop safety

- Không phá desktop.
- Không thay đổi business logic/routing ngoài navigation cần thiết.
- Tái sử dụng component, token và API service hiện có.

---

## 6. Thực hiện

1. Đọc frontend/router/API hiện tại.
2. Tạo/chuẩn hóa shared mobile bottom nav.
3. Tạo Home Page mobile.
4. Kết nối real API nếu có.
5. Dùng mock service cho phần backend chưa có.
6. Chạy build/lint/test phù hợp.
7. Kiểm tra responsive.
8. Cập nhật report theo `REPORTING_GUIDELINE.md`.

Không chỉ phân tích. Hãy thực sự sửa code.

Khi xong chỉ báo:
- files chính đã sửa;
- route/navigation đã thay đổi;
- phần nào dùng API thật;
- phần nào đang dùng mock;
- validation result;
- version report mới.
