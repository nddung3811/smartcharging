# SmartCharging Mobile Register — Implementation Prompt

Hãy sửa **Mobile Register Page** theo:

- `reference-design.png`
- `assets/`
- `assets/design-tokens.json`

## Mục tiêu

Register Page phải đồng nhất với Mobile Login Page:
- cùng branding, background, card, input, button, spacing và typography;
- mobile-first;
- không thay đổi register/auth business logic.

## Yêu cầu

### Header
- Back button bên trái.
- Logo sấm sét + `SmartCharging`.
- Không tạo navigation thừa.

### Background
- Nền mint rất nhạt.
- Có thể dùng `assets/bg-city-ev.svg`.
- Card trắng phải tách rõ khỏi background.

### Heading
- `ĐĂNG KÝ`
- `Tạo tài khoản`
- `Bắt đầu hành trình sạc thông minh của bạn.`

### Form
- Họ tên → `Nhập họ và tên của bạn` → `assets/icon-user.svg`
- Email → `Nhập email của bạn` → `assets/icon-email.svg`
- Mật khẩu → `Tạo mật khẩu` → `assets/icon-lock.svg`
- Nhập lại mật khẩu → `Nhập lại mật khẩu` → `assets/icon-lock.svg`
- Dùng `assets/icon-eye.svg` cho password visibility.
- Giữ label riêng.
- Không đổi validation hiện tại.

### CTA
- `Đăng ký →`
- Cùng style với nút `Đăng nhập` của Login Page.

### Footer
- `Đã có tài khoản? Đăng nhập`
- `Đăng nhập` dẫn về Login Page.

### Security note
- Dùng `assets/icon-shield.svg`.
- Nội dung:
  `Thông tin của bạn được bảo mật và chỉ sử dụng cho mục đích tạo tài khoản.`

### Responsive
Kiểm tra nếu môi trường cho phép:
- 320px
- 360px
- 375px
- 390px
- 430px

Không được có:
- horizontal scroll;
- input/button overflow;
- card chạm mép;
- text bị cắt.

### Desktop safety
- Không phá desktop.
- Không thay đổi routing/auth/business logic ngoài UI cần thiết.
- Tái sử dụng component/style của Login Page nếu có thể.

## Thực hiện

1. Đọc frontend hiện tại.
2. Xác định đúng Register Page/component.
3. Implement theo reference.
4. Dùng assets đã cung cấp khi phù hợp.
5. Chạy build/lint/test phù hợp.
6. Kiểm tra responsive nếu môi trường cho phép.
7. Cập nhật report theo `SMARTCHARGING_REGISTER_UI_REPORTING_GUIDELINE.md`.

Không chỉ phân tích. Hãy thực sự sửa code.

Khi xong chỉ báo:
- files chính đã sửa;
- thay đổi chính;
- validation;
- version report mới.
