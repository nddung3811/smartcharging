# Prompt triển khai Mobile UI — SmartCharging

Bạn là **Senior Mobile Web/PWA UI Engineer + Frontend UX Engineer**.

Hãy đọc code hiện tại của project SmartCharging, xác định component/page tương ứng với màn hình Landing/Welcome trước đăng nhập, sau đó chỉnh giao diện **mobile-first** theo đúng thiết kế tham chiếu và asset pack đi kèm.

## File tham chiếu

- Thiết kế mục tiêu: `reference-design.png`
- Assets: thư mục `assets/`
- Design tokens: `assets/design-tokens.json`

Hãy dùng các file này làm **source of truth về visual direction**. Không tự thay icon hoặc phong cách khác nếu không có lý do kỹ thuật.

---

# 1. Mục tiêu thiết kế

Màn hình cần có cảm giác như **một app/PWA mobile thực thụ**, không phải desktop website bị co nhỏ.

Phong cách:
- hiện đại, sạch, premium nhưng không phô trương;
- nền trắng + mint rất nhạt;
- xanh lá là màu nhấn chính;
- hierarchy rõ;
- ít chữ, dễ scan bằng mắt;
- touch target lớn;
- card mềm, bo góc vừa phải;
- spacing chặt chẽ hơn desktop;
- ưu tiên cảm giác “app surface” thay vì “marketing website dài”.

Không copy máy móc mọi pixel của ảnh. Hãy giữ đúng **cấu trúc, tỷ lệ, hierarchy, spacing, visual language và cảm giác sử dụng**.

> Lưu ý: ảnh tham chiếu có thanh trạng thái iOS ở trên cùng để minh họa mockup. **Không được render fake status bar (9:41, Wi‑Fi, pin) trong website/PWA.**

---

# 2. Header mobile

Chỉ giữ:
- Logo/icon SmartCharging bên trái.
- Text `SmartCharging`.
- Nút `Đăng nhập` bên phải.

Yêu cầu:
- Không có hamburger/menu 3 gạch nếu hệ thống hiện tại không có menu thực sự.
- Header compact, không quá cao.
- Canh giữa theo trục dọc.
- Nút đăng nhập đủ touch target, tối thiểu khoảng 44px chiều cao.
- Không để logo, text hoặc button sát mép màn hình.
- Không làm nút đăng nhập quá lớn như desktop CTA.

---

# 3. Hero section

Giữ hierarchy:

`MẠNG LƯỚI SẠC ĐÔ THỊ`

`Tìm trạm và sạc xe`
`dễ dàng hơn.`

Phần `dễ dàng hơn.` dùng xanh thương hiệu để tạo điểm nhấn.

Subtitle:
`Xem trạm gần bạn, kiểm tra cổng trống, lập lịch phù hợp và theo dõi quá trình sạc trong một ứng dụng.`

Yêu cầu:
- Hero compact, không chiếm gần hết viewport.
- Headline lớn nhưng phù hợp mobile.
- Line-height chặt, xuống dòng tự nhiên.
- Subtitle tối đa khoảng 2–3 dòng ở viewport phổ biến.
- Có thể dùng `clamp()` cho font headline.
- Không dùng fixed height lớn để ép bố cục.
- Có thể dùng `assets/hero-wave.svg` làm background decoration rất nhẹ.
- Decoration không được làm giảm khả năng đọc text.

---

# 4. CTA chính

Chỉ giữ **một CTA chính**:

`Bắt đầu sử dụng`

Yêu cầu:
- Full-width theo content container.
- Cao khoảng 52–56px.
- Nút xanh thương hiệu.
- Text rõ, tương phản tốt.
- Không giữ CTA phụ `Khám phá hệ thống`.
- Không thêm action giả hoặc nút không có chức năng.

---

# 5. Ba giá trị chính

Ngay dưới CTA, hiển thị 3 benefit/chip/card:

1. `Tối ưu phương án sạc`
2. `Theo dõi tức thời`
3. `Chủ động quyết định`

Yêu cầu rất quan trọng:
- **Không để text của từng benefit bị xuống dòng.**
- Mỗi benefit phải nằm trên **một dòng duy nhất**.
- Có icon tương ứng từ assets:
  - `assets/icon-optimize.svg`
  - `assets/icon-realtime.svg`
  - `assets/icon-control.svg`
- Ở màn hình đủ rộng, ưu tiên 3 card trên một hàng.
- Ở màn hình hẹp, vẫn phải giữ text một dòng; hãy giảm padding/gap/icon size/font-size hợp lý trước khi đổi layout.
- Nếu 320px không thể giữ 3 card một hàng mà vẫn dễ đọc, cho phép chuyển thành horizontal scroll/snap hoặc layout 1 hàng cuộn ngang, **không wrap chữ bên trong card**.
- Không để card tràn viewport.

Không dùng:
`Tối ưu chi phí`
`Bạn giữ quyền quyết định`

Sử dụng đúng wording:
`Tối ưu phương án sạc`
`Theo dõi tức thời`
`Chủ động quyết định`

---

# 6. Khối visual “Trạm gần bạn”

Đây là visual chính của màn hình, không phải một đoạn text dài.

Dùng `assets/radar-map.svg` làm nền/visual base hoặc tái tạo bằng CSS/SVG nếu implementation hiện tại phù hợp hơn.

Nội dung:
- Trung tâm: `12`
- Label: `TRẠM GẦN BẠN`
- Card trái: `CỔNG ĐANG TRỐNG` / `8 cổng sẵn sàng`
- Card phải: `XE CỦA BẠN` / `72% pin`

Assets liên quan:
- `assets/icon-station.svg`
- `assets/icon-car.svg`

Yêu cầu:
- Card visual phải nằm hoàn toàn trong viewport.
- Không sát mép.
- Không tạo khoảng trắng lớn vô nghĩa.
- Không cần fake map chính xác; mục tiêu là biểu diễn “network awareness”.
- Visual phải gọn hơn desktop nhưng vẫn là điểm nhấn.
- Tránh animation nặng; nếu có motion, tôn trọng `prefers-reduced-motion`.

---

# 7. Section “Vì sao nên chọn SmartCharging?”

Tiêu đề:
`Vì sao nên chọn SmartCharging?`

Hiển thị 3 feature card, mỗi card gồm icon + title + 1 câu mô tả:

### 01 — Lập lịch thông minh
`Tự động chọn khung giờ và công suất phù hợp với mục tiêu của bạn.`

Asset:
`assets/icon-calendar.svg`

### 02 — Trợ lý sạc
`Gửi nhu cầu bằng ngôn ngữ tự nhiên và nhận phương án dễ hiểu.`

Asset:
`assets/icon-assistant.svg`

### 03 — Bạn giữ quyền quyết định
`Mọi thay đổi quan trọng đều cần bạn xác nhận trước khi thực hiện.`

Asset:
`assets/icon-shield-user.svg`

Yêu cầu:
- Card compact.
- Icon đặt trong tile mint nhạt.
- Title nổi bật hơn description.
- Description chỉ 1–2 dòng nếu có thể.
- Không để mỗi feature chiếm gần một viewport.
- **Không thêm chevron/mũi tên/dropdown icon nếu card không có interaction.**
- Nếu hiện tại có mũi tên nhưng không có action, hãy bỏ nó.
- Không biến các card thành accordion nếu không có nội dung mở rộng thật.

---

# 8. Spacing và layout mobile

Ưu tiên:
- horizontal padding: khoảng 16–20px;
- section gap: khoảng 24–36px;
- gap trong card: 8–16px;
- border radius theo `assets/design-tokens.json`;
- tránh các khoảng trắng lớn kiểu desktop;
- tránh fixed margin/padding theo pixel quá lớn.

Viewport cần kiểm tra:
- 320px
- 360px
- 375px
- 390px
- 430px

Không được có:
- horizontal page scroll;
- text overflow;
- CTA tràn màn hình;
- chip/card chạm mép;
- chữ benefit xuống dòng;
- headline bị cắt;
- visual map bị crop sai;
- khoảng trắng bất thường.

---

# 9. Typography

Ưu tiên font hiện có của project. Nếu project chưa có typography system phù hợp, dùng system stack hoặc Inter.

Visual hierarchy:
- Headline: mạnh, bold, compact.
- Subtitle: màu secondary.
- Section title: rõ nhưng nhỏ hơn hero.
- Feature title: medium/semibold.
- Description: nhẹ hơn, dễ đọc.

Không được làm body text quá nhỏ chỉ để ép layout.

---

# 10. Desktop safety

Đây là task tối ưu mobile.

- Không phá giao diện desktop hiện tại.
- Hạn chế thay đổi DOM/business logic nếu không cần thiết.
- Ưu tiên media query / responsive utility / existing breakpoint system.
- Tái sử dụng component hiện có.
- Không duplicate component chỉ để tạo một bản mobile nếu có thể giải quyết bằng responsive styling.
- Giữ nguyên routing, auth flow và hành vi của nút đăng nhập / bắt đầu sử dụng.

---

# 11. Accessibility / mobile UX

Đảm bảo:
- button/link có accessible name;
- contrast đủ rõ;
- touch target khoảng 44x44px trở lên cho interactive controls;
- focus state vẫn tồn tại;
- không dùng icon-only interaction mà không có aria-label;
- hỗ trợ keyboard ở mức hợp lý;
- không vô hiệu hóa zoom;
- không thêm fake mobile chrome/status bar.

---

# 12. Cách thực hiện

Trước khi sửa:
1. Đọc cấu trúc frontend.
2. Xác định file/component của Landing/Welcome page.
3. Xác định framework/style system đang dùng.
4. Xác định breakpoint hiện có.
5. Xác định asset/icon hiện tại có thể tái sử dụng.

Sau đó:
1. Implement UI theo reference.
2. Dùng assets đã cung cấp.
3. Không thay đổi nghiệp vụ.
4. Chạy app.
5. Kiểm tra các viewport mobile.
6. Nếu có Playwright/responsive test thì chạy.
7. Nếu có visual regression thì cập nhật/chạy theo đúng convention của repo.

---

# 13. Acceptance criteria

Task chỉ được coi là hoàn thành khi:

- Mobile page nhìn giống một app/PWA được thiết kế riêng.
- Header chỉ có brand + đăng nhập.
- Không có hamburger vô nghĩa.
- Không còn CTA `Khám phá hệ thống`.
- Có duy nhất CTA chính `Bắt đầu sử dụng`.
- Ba benefit dùng đúng wording:
  - `Tối ưu phương án sạc`
  - `Theo dõi tức thời`
  - `Chủ động quyết định`
- Ba benefit **không bị xuống dòng bên trong item**.
- Visual `12 trạm gần bạn` gọn và cân đối.
- Feature cards không có chevron nếu không interactive.
- Không horizontal scroll toàn trang.
- Không phá desktop.
- Không thay đổi business logic.
- Không fake status bar của iOS.
- UI hoạt động tốt tại 320/360/375/390/430px.

Cuối cùng, báo cáo ngắn:
- file nào đã sửa;
- component nào đã thay đổi;
- responsive strategy đã dùng;
- assets nào đã dùng;
- test nào đã chạy;
- có điểm nào khác reference vì constraint kỹ thuật hay không.
