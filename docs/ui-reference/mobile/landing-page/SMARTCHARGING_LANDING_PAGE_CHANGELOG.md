# SmartCharging Mobile Landing Page — Changelog

## v0.1 — 2026-08-31

### Changes
- Triển khai Landing Page mobile-first theo `reference-design.png` với header compact, hero mint/green và một CTA chính.
- Dùng asset logo, hero wave, radar map và bộ icon được cung cấp cho benefit, trạng thái trạm/xe và feature card.
- Đổi ba benefit sang đúng wording yêu cầu; giữ mỗi nhãn trên một dòng bằng horizontal scroll/snap ở màn hình hẹp.
- Thiết kế lại visual “12 trạm gần bạn” và ba feature card theo dạng app surface compact.
- Giữ CTA phụ và bố cục hai cột hiện tại trên desktop; không thay đổi route `/login`, auth flow hoặc business logic.
- Bổ sung Playwright coverage cho năm viewport mobile, asset loading, overflow, touch target, benefit wrapping và desktop composition.

### Files Changed
- `frontend/app/page.js`
- `frontend/app/smartcharging.css`
- `frontend/playwright.config.mjs`
- `frontend/e2e/landing-mobile.spec.js`
- `frontend/public/mobile-landing/*.svg`

### Validation
- Build: PASS
- Lint: PASS
- Unit tests: PASS — 36/36
- Desktop composition: PASS — 1280px
- 320px: PASS
- 360px: PASS
- 375px: PASS
- 390px: PASS
- 430px: PASS

### Known Issues
- Không có lỗi đã biết trong phạm vi Landing Page. Benefit dùng cuộn ngang có snap trên mobile để bảo toàn cỡ chữ và nhãn một dòng.

## v0.2 — 2026-08-31

### Changes
- Tạo component `BrandLogo` dùng chung từ đúng asset sấm sét hiện có.
- Đồng bộ Landing và Login dùng cùng logo, kích thước và tỷ lệ icon/text trên mobile.
- Giữ nguyên form đăng nhập, auth flow và bố cục Login hai cột trên desktop.
- Bổ sung Playwright coverage so sánh trực tiếp asset/kích thước branding giữa Landing và Login.

### Files Changed
- `frontend/components/BrandLogo.js`
- `frontend/app/page.js`
- `frontend/app/login/page.js`
- `frontend/app/smartcharging.css`
- `frontend/e2e/login-branding-mobile.spec.js`

### Validation
- Build: PASS
- Lint: PASS
- Unit tests: PASS — 38/38
- Landing regression: PASS — 6/6
- Login branding and desktop safety: PASS — 6/6
- 320px: PASS
- 360px: PASS
- 375px: PASS
- 390px: PASS
- 430px: PASS

### Known Issues
- Không có lỗi đã biết trong phạm vi branding Landing/Login.

## v0.3 — 2026-08-31

### Changes
- Hợp nhất màu Landing và ứng dụng bằng semantic tokens cho brand, action, status, mint, text, surface và border.
- Giữ `#0AA368` cho logo/illustration/accent lớn; dùng `#1F7A4D/#17623D` cho CTA và text cần tương phản.
- Đổi gradient CTA Landing sang action colors để chữ trắng đạt WCAG AA.
- Xóa cụm token màu riêng của Landing và thay các mã xanh hard-code trong CSS dùng chung bằng semantic tokens.
- Đồng bộ logo sấm sét vào Register, sidebar, trạng thái sidebar thu gọn và mobile AppShell header.
- Bổ sung Playwright test cho computed tokens, CTA colors và shared logo trên public/authenticated screens.

### Files Changed
- `frontend/app/globals.css`
- `frontend/app/smartcharging.css`
- `frontend/app/register/page.js`
- `frontend/components/AppShell.js`
- `frontend/components/Icons.js`
- `frontend/e2e/brand-color-system.spec.js`
- `docs/ui-reference/mobile/landing-page/assets/design-tokens.json`

### Validation
- Build: PASS
- Lint: PASS
- Unit tests: PASS — 38/38
- Semantic color and shared logo: PASS — 2/2
- Mobile UI regression: PASS — 13/13
- 320px: PASS
- 360px: PASS
- 375px: PASS
- 390px: PASS
- 430px: PASS

### Known Issues
- Không có lỗi đã biết trong phạm vi đồng bộ màu và branding.

## v0.4 — 2026-08-31

### Changes
- Giữ CTA header “Đăng nhập” dẫn đến `/login` cho người dùng hiện có.
- Chuyển CTA chính “Bắt đầu sử dụng” sang route đăng ký cư dân hiện có `/register`.
- Bổ sung kiểm thử click-through và browser Back cho cả hai hành trình, không thay đổi visual hoặc auth flow.

### Files Changed
- `frontend/app/page.js`
- `frontend/e2e/landing-mobile.spec.js`

### Validation
- Build: PASS
- Lint: PASS
- Unit tests: PASS — 38/38
- Landing navigation regression: PASS — 7/7
- Desktop composition: PASS — 1280px
- 320px: PASS
- 360px: PASS
- 375px: PASS
- 390px: PASS
- 430px: PASS

### Known Issues
- Không có lỗi đã biết trong phạm vi điều hướng CTA Landing Page.

## v0.5 — 2026-08-31

### Changes
- Thay horizontal scroll benefit bằng một card full-width gồm ba hàng luôn hiển thị đầy đủ trên mobile.
- Bổ sung title, description, icon tile và divider theo update `benefits-layout-v2`; không thêm interaction hoặc chevron.
- Dùng ba SVG update qua CSS mask để giữ đúng màu brand và khả năng tái sử dụng.
- Giữ nguyên nội dung benefit desktop, các section Landing khác, routing và auth flow.

### Files Changed
- `frontend/app/page.js`
- `frontend/app/smartcharging.css`
- `frontend/e2e/landing-mobile.spec.js`
- `frontend/public/mobile-landing/benefits-v2/`

### Validation
- Build: PASS
- Lint: PASS
- Unit tests: PASS — 38/38
- Landing regression: PASS — 7/7
- Desktop composition: PASS — 1280px
- 320px: PASS
- 360px: PASS
- 375px: PASS
- 390px: PASS
- 430px: PASS

### Known Issues
- Không có lỗi đã biết trong phạm vi Benefit Section v2.
