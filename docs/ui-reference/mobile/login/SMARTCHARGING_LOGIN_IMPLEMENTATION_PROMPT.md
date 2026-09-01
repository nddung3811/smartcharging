# SmartCharging Mobile Login — Implementation Prompt

Hãy sửa giao diện **Mobile Login Page** của SmartCharging theo reference và assets trong thư mục này.

## Source of truth

- `reference-design.png`
- `assets/`
- `assets/design-tokens.json`

## Mục tiêu

Thiết kế phải có cảm giác như một màn hình đăng nhập app/PWA thực thụ:
- sạch, hiện đại, chuyên nghiệp;
- đồng nhất branding với Landing Page;
- ưu tiên mobile-first;
- không thay đổi auth logic.

## Yêu cầu

### Header
- Dùng nút back rõ ràng ở góc trái để quay về Landing Page.
- Dùng cùng logo sấm sét + text `SmartCharging`.
- Logo chỉ dùng cho branding, không bắt người dùng đoán rằng phải bấm logo để quay lại.
- Không thêm nút `Quay về trang chủ` ở cuối trang nếu nút back đã có.

### Background
- Dùng nền mint rất nhạt.
- Có thể dùng `assets/bg-city-ev.svg` làm decoration phía trên.
- Phải tạo tương phản rõ với card đăng nhập.
- Mép trên của card không được hòa vào nền làm card trông méo hoặc mất viền.

### Login card
- Card trắng, bo góc mềm, shadow nhẹ.
- Không quá rộng, không sát mép màn hình.
- Nội dung theo thứ tự:
  - `Chào mừng trở lại`
  - `Đăng nhập`
  - mô tả ngắn
  - Email
  - Mật khẩu
  - `Quên mật khẩu?` nếu chức năng hiện có
  - CTA `Đăng nhập`
  - divider `HOẶC`
  - `Chưa có tài khoản? Đăng ký cư dân`
  - security note

### Form
- Dùng:
  - `assets/icon-email.svg`
  - `assets/icon-lock.svg`
  - `assets/icon-eye.svg`
- Input cao khoảng 52–56px.
- Touch target tối thiểu khoảng 44px.
- Không làm thay đổi validation/auth behavior hiện có.

### Security note
- Dùng `assets/icon-shield.svg`.
- Giữ thông tin ngắn gọn, secondary hierarchy.

### Responsive
Kiểm tra nếu môi trường cho phép:
- 320px
- 360px
- 375px
- 390px
- 430px

Không được có:
- horizontal page scroll;
- text/input/button overflow;
- card chạm mép;
- text bị cắt;
- fake iOS status bar;
- duplicate navigation về Landing Page.

### Desktop safety
- Không phá giao diện desktop.
- Không thay đổi routing/auth/business logic ngoài phần cần thiết cho UI.
- Ưu tiên tái sử dụng component hiện có.

## Thực hiện

1. Đọc frontend hiện tại.
2. Xác định đúng Login Page/component.
3. Implement theo reference.
4. Dùng assets đã cung cấp khi phù hợp.
5. Chạy build/lint/test phù hợp.
6. Kiểm tra responsive nếu môi trường cho phép.
7. Cập nhật report theo `SMARTCHARGING_LOGIN_UI_REPORTING_GUIDELINE.md`.

Không chỉ phân tích. Hãy thực sự sửa code.

Khi xong, chỉ báo ngắn:
- files chính đã sửa;
- thay đổi chính;
- validation;
- version report mới.
