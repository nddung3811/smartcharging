# SmartCharging Mobile Login — Changelog

## v0.4 — 2026-08-31

### Changes
- Đổi mô tả Mobile Login thành “Tiếp tục hành trình sạc thông minh của bạn.”
- Giữ nguyên mô tả, layout và presentation Login trên desktop.

### Files Changed
- `frontend/app/login/page.js`
- `frontend/app/smartcharging.css`
- `frontend/e2e/login-mobile-reference.spec.js`

### Validation
- Build: PASS
- Lint: PASS
- 320px: PASS
- 360px: PASS
- 375px: PASS
- 390px: PASS
- 430px: PASS

### Known Issues
- Không có lỗi đã biết trong phạm vi thay đổi nội dung Mobile Login.

## v0.3 — 2026-08-31

### Changes
- Cô lập icon và chi tiết trang trí của Mobile Login trong breakpoint `max-width: 760px`.
- Khôi phục placeholder Email/Mật khẩu và icon hiện mật khẩu cũ trên desktop.
- Ẩn dấu điều hướng đăng ký mobile trên desktop.
- Bổ sung regression assertions cho layout, placeholder, icon, CTA và các thành phần mobile bị ẩn ở 1280px.

### Files Changed
- `frontend/app/login/page.js`
- `frontend/app/smartcharging.css`
- `frontend/components/PasswordField.jsx`
- `frontend/e2e/login-mobile-reference.spec.js`

### Validation
- Build: PASS
- Lint: PASS
- 320px: PASS
- 360px: PASS
- 375px: PASS
- 390px: PASS
- 430px: PASS

### Known Issues
- Không có lỗi đã biết trong phạm vi cô lập Mobile Login khỏi desktop.

## v0.2 — 2026-08-31

### Changes
- Đồng bộ CTA đăng nhập, focus input, welcome text và liên kết đăng ký với semantic `action-green`/`action-green-dark` đang dùng trên Landing và app shell.
- Giữ `brand-green` cho logo và minh họa nhận diện, tránh trộn màu nhận diện với màu thao tác.
- Bổ sung assertion xác nhận gradient CTA Login dùng đúng hai token action chung.

### Files Changed
- `frontend/app/smartcharging.css`
- `frontend/e2e/brand-color-system.spec.js`

### Validation
- Build: PASS
- Lint: PASS
- 320px: PASS
- 360px: PASS
- 375px: PASS
- 390px: PASS
- 430px: PASS

### Known Issues
- Không có lỗi đã biết trong phạm vi đồng bộ màu Mobile Login.

## v0.1 — 2026-08-31

### Changes
- Triển khai bố cục Login mobile-first theo `reference-design.png` với header có nút quay lại riêng, branding SmartCharging dùng chung và nền minh họa city/EV.
- Thiết kế lại login card, hierarchy nội dung, trường nhập có icon, CTA, divider, liên kết đăng ký và ghi chú bảo mật.
- Giữ nguyên hàm submit, API đăng nhập, điều hướng theo role và layout desktop hai cột.
- Bổ sung kiểm thử responsive, touch target, overflow, asset, password visibility và desktop safety.

### Files Changed
- `frontend/app/login/page.js`
- `frontend/app/smartcharging.css`
- `frontend/components/PasswordField.jsx`
- `frontend/public/mobile-login/`
- `frontend/e2e/login-mobile-reference.spec.js`
- `frontend/e2e/login-branding-mobile.spec.js`

### Validation
- Build: PASS
- Lint: PASS
- 320px: PASS
- 360px: PASS
- 375px: PASS
- 390px: PASS
- 430px: PASS

### Known Issues
- Không có lỗi đã biết trong phạm vi Mobile Login Page.
