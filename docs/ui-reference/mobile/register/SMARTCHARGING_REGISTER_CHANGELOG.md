# SmartCharging Mobile Register — Changelog

## v0.2 — 2026-08-31

### Changes
- Đổi icon Họ tên ở trạng thái mặc định từ brand green sang secondary `#667085`, đồng nhất với Email và Mật khẩu.
- Giữ nguyên SVG geometry, kích thước, vị trí, spacing, component structure và register logic.
- Bổ sung assertion kiểm tra asset không còn dùng brand green ở trạng thái mặc định.

### Files Changed
- `frontend/public/mobile-register/icon-user.svg`
- `frontend/e2e/register-mobile-reference.spec.js`

### Validation
- Build: PASS
- Lint: PASS
- 320px: PASS
- 360px: PASS
- 375px: PASS
- 390px: PASS
- 430px: PASS

### Known Issues
- Không có lỗi đã biết trong phạm vi đồng bộ màu icon input.

## v0.1 — 2026-08-31

### Changes
- Triển khai Register mobile-first theo `reference-design.png`, đồng nhất header, background, card, typography và CTA với Mobile Login.
- Bổ sung icon cho Họ tên, Email, Mật khẩu, nút hiện mật khẩu và security note; tái sử dụng asset Login cho các asset dùng chung.
- Giữ nguyên validation mật khẩu, payload đăng ký, API, lưu phiên và redirect hiện tại.
- Cô lập toàn bộ nội dung/trang trí mới trong breakpoint mobile; giữ layout desktop hai cột, heading, placeholder và icon cũ.
- Bổ sung regression test cho responsive, overflow, touch target, asset, desktop safety, validation và request contract.

### Files Changed
- `frontend/app/register/page.js`
- `frontend/app/smartcharging.css`
- `frontend/public/mobile-register/icon-user.svg`
- `frontend/e2e/register-mobile-reference.spec.js`

### Validation
- Build: PASS
- Lint: PASS
- 320px: PASS
- 360px: PASS
- 375px: PASS
- 390px: PASS
- 430px: PASS

### Known Issues
- Không có lỗi đã biết trong phạm vi Mobile Register Page.
