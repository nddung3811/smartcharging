# SmartCharging Mobile Charging Page — Codex Implementation Prompt

Hãy redesign **trang `Sạc` mobile hiện có** theo bộ reference trong thư mục này.

## Đọc trước khi sửa

Bắt buộc đọc:
- `reference-tab-hien-tai.png`
- `reference-tab-lich-sac.png`
- `reference-tab-lich-su.png`
- `reference-vehicle-selector.png`
- `UX_STATE_RULES.md`
- `API_DATA_MAPPING.md`
- `current-state/`
- `assets/`

Reference là **visual direction**, không phải yêu cầu copy pixel hoặc text sai do image generation.

Source of truth về nghiệp vụ:
1. code/API hiện tại;
2. `API_DATA_MAPPING.md`;
3. `UX_STATE_RULES.md`;
4. reference image.

---

## Mục tiêu

Biến Charging Page hiện tại từ một trang dài kiểu web/dashboard thành trải nghiệm mobile app:

`Hiện tại | Lịch sạc | Lịch sử`

Người dùng phải phân biệt ngay:
- kế hoạch sạc;
- phiên realtime;
- kết quả sạc thực tế.

Không duplicate cùng một nghiệp vụ thành nhiều card.

---

## 1. Giữ backend và business logic hiện tại

Không sửa backend trong task này nếu không có lỗi contract bắt buộc.

Dùng:
- `GET /charging-schedules/mine`
- `GET /charging-sessions/mine/history`
- realtime/active-session service hiện có.

Không phát minh endpoint mới.

Nếu reference có field mà backend không có:
- bỏ field đó;
- hoặc dùng mock service riêng nếu thật sự cần demo;
- KHÔNG hard-code mock trong component.

---

## 2. Tạo 3-tab information architecture

Top page:

- title `SẠC`
- subtitle ngắn
- segmented tabs:
  - `Hiện tại`
  - `Lịch sạc`
  - `Lịch sử`
- vehicle context `Xe đang dùng` + `Đổi xe`

Tab state phải rõ và usable bằng touch.

---

## 3. Tab `Hiện tại`

### Có active session
- render realtime hero card;
- ưu tiên SoC, progress, power, energy, elapsed/remaining time, temporary cost;
- label cost phải là `Tạm tính`;
- schedule info nằm trong accordion `Kế hoạch ban đầu`;
- không render duplicate active schedule full card.

### Không có active session
- compact empty state;
- `Tìm trạm`;
- `Lập kế hoạch`.

---

## 4. Tab `Lịch sạc`

- chỉ schedule data;
- `proposed` + `confirmed` → `Lịch sắp tới`;
- active schedule có realtime session → compact bridge tới tab `Hiện tại`;
- `no_show` → temporary/dismissible notice theo rules;
- không để no_show cũ tồn tại vô hạn;
- không đưa no_show vào actual history.

Label cost = `Chi phí dự kiến`.

---

## 5. Tab `Lịch sử`

Chỉ:
`GET /charging-sessions/mine/history`

Card compact, dễ scan:
- date/time;
- vehicle/station;
- energy;
- duration;
- total actual cost.

Label cost = `Tổng chi phí thực tế`.

Tap → detail.

Không render card cao kiểu form hiện tại.

---

## 6. Vehicle selector

Redesign theo `reference-vehicle-selector.png`.

- bottom sheet/list;
- không carousel 3D;
- không pagination dots;
- chọn row;
- selected state rõ;
- CTA `Sử dụng xe này`;
- chỉ commit sau CTA.

Không thay logic selection hiện có.

---

## 7. Xóa/giảm các pattern không phù hợp mobile

Không giữ:
- floating car thumbnail ở góc trang;
- hero vehicle showcase khổng lồ;
- grid 2 cột gồm quá nhiều schedule fields;
- `Làm mới` button lớn nếu có thể dùng action nhỏ / existing refresh;
- duplicated active schedule + realtime session;
- huge history cards.

---

## 8. Responsive / mobile quality

Kiểm tra nếu môi trường cho phép:
- 320px
- 360px
- 375px
- 390px
- 430px

Bắt buộc:
- không horizontal overflow;
- text không bị cắt;
- tab không vỡ;
- CTA >= touch target hợp lý;
- content có bottom padding để không bị bottom nav che;
- selector usable ở màn hình thấp.

---

## 9. Bottom navigation

Giữ:

`Trang chủ | Trạm | Trợ lý | Sạc | Hồ sơ`

- `Sạc` active.
- `Trợ lý` center action xanh đậm.
- Không floating chat button trùng chức năng.

---

## 10. Validation + report

Sau khi implement:
1. build;
2. lint;
3. tests phù hợp;
4. responsive validation nếu tooling hỗ trợ;
5. cập nhật report theo `REPORTING_GUIDELINE.md`.

Không claim PASS nếu chưa chạy.

## Kết quả trả về

Chỉ báo ngắn:
- files chính đã sửa;
- component/tab mới;
- mapping API thật;
- mock nếu có;
- cách xử lý active/no_show/history;
- validation;
- version report.

Không chỉ phân tích. Hãy thực sự sửa code.
