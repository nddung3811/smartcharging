# SmartCharging Mobile Home — Default Vehicle Only Update

Hãy cập nhật **Home Page mobile hiện có**, không tạo Home Page mới.

## Reference

- `reference-active-charging.png`
- `reference-no-active-charging.png`
- `REFERENCE_NOTES.md`
- `DATA_RULES.md`

Hai reference dùng chung một design system.
Điểm cần chốt mới: section **XE CỦA TÔI chỉ hiển thị xe mặc định**.

---

## 1. Section `XE CỦA TÔI`

Trên Home, luôn chỉ hiển thị **1 xe mặc định**, bất kể tài khoản có 1, 2 hay nhiều xe.

Card hiển thị:
- badge `Mặc định`;
- tên xe;
- ảnh xe nếu có;
- SoC / pin nếu có;
- quãng đường ước tính nếu có;
- CTA `Xem chi tiết`.

Không hiển thị:
- xe thứ 2, thứ 3;
- carousel danh sách xe;
- `+N xe`;
- toàn bộ garage trên Home.

CTA `Xem chi tiết`:
- điều hướng tới trang phụ `Xe của tôi` / vehicle page hiện có;
- trang phụ này mới hiển thị toàn bộ xe, thêm/sửa xe và đổi xe mặc định.

Nếu chưa có xe mặc định:
- hiển thị compact empty state `Thêm xe để bắt đầu`;
- dùng route/add-vehicle flow hiện có.

**Quan trọng:** section `XE CỦA TÔI` phải giữ cùng layout ở mọi trạng thái sạc.

---

## 2. Trạng thái A — Không có xe đang sạc

Phần đầu Home:
- hiển thị `LỊCH SẠC TIẾP THEO`;
- nếu chưa có lịch: dùng empty state `Chưa có lịch sạc` + `Lập kế hoạch`;
- nếu đã có lịch: hiển thị lịch gần nhất bằng dữ liệu hiện có.

Sau đó:
1. `XE CỦA TÔI` — chỉ xe mặc định.
2. `GỢI Ý TỪ TRỢ LÝ`.
3. `TRẠM GẦN BẠN`.

---

## 3. Trạng thái B — Có xe đang sạc

Phần đầu Home đổi thành:
- `ĐANG SẠC`;
- hiển thị các phiên đang sạc hiện tại từ data thật;
- giữ CTA tới màn `Sạc` / chi tiết phiên.

Sau đó vẫn giữ nguyên:
1. `XE CỦA TÔI` — chỉ xe mặc định.
2. `GỢI Ý TỪ TRỢ LÝ`.
3. `TRẠM GẦN BẠN`.

Không thay đổi cấu trúc `XE CỦA TÔI` chỉ vì có nhiều xe đang sạc.

---

## 4. Bottom navigation

Giữ cố định:

`Trang chủ | Trạm | Trợ lý | Sạc | Hồ sơ`

- `Trợ lý` ở giữa, nền xanh đậm, icon/text trắng.
- `Thông báo` nằm ở icon chuông trên header.
- Không thêm lại tab `Xe`.
- Không dùng floating chat button nếu đã có tab `Trợ lý`.

---

## 5. Data

Đọc backend/API hiện có trước khi sửa.

Ưu tiên:
`Real API > existing frontend state > mock service`

- Có API thật → dùng API thật.
- Chưa có backend → dùng mock service riêng theo `DATA_RULES.md`.
- Không hard-code mock data trực tiếp trong component.
- Không thay đổi backend nếu task chỉ cần UI.

---

## 6. Responsive

Kiểm tra nếu môi trường cho phép:
- 320px
- 360px
- 375px
- 390px
- 430px

Không được có:
- horizontal page scroll;
- card xe bị tràn;
- bottom nav che nội dung;
- thay đổi layout `XE CỦA TÔI` giữa hai trạng thái.

---

## 7. Phạm vi sửa

- Giữ design system Home hiện tại.
- Không sửa các section khác nếu không cần thiết.
- Không thay đổi auth/business logic.
- Tái sử dụng component và route hiện có.

Sau khi hoàn thành:
- chạy build/lint/test phù hợp;
- cập nhật CHANGELOG và LATEST của Home theo reporting guideline hiện có.

Không chỉ phân tích. Hãy thực sự sửa code.
