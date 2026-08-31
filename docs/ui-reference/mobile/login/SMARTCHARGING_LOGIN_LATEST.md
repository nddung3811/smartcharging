# SmartCharging Mobile Login — Current State

## Current Version
v0.4

## Current Design
- Header: nút quay lại Landing riêng, logo sấm sét và wordmark SmartCharging cân giữa trên mobile.
- Background: nền mint nhẹ kết hợp minh họa city/EV từ bộ asset tham chiếu.
- Login Card: card trắng bo 28px, shadow nhẹ, khoảng cách mobile-first và không tràn ngang.
- Form: tiêu đề rõ ràng, input 56px có icon, nút hiện mật khẩu 44px, CTA và trạng thái tương tác dùng chung `action-green`/`action-green-dark`, divider, đăng ký và ghi chú token có icon shield.
- Description: mobile hiển thị “Tiếp tục hành trình sạc thông minh của bạn.”; desktop giữ nội dung cũ.
- Navigation: quay lại `/`, đăng ký tại `/register`; auth flow và redirect theo role giữ nguyên.
- Desktop safety: giao diện hai cột, placeholder, icon hiện mật khẩu và CTA desktop được giữ nguyên; các chi tiết Mobile Login chỉ hiển thị từ 760px trở xuống.

## Validation
- Build: PASS
- Responsive: PASS

## Known Issues
- Không có lỗi đã biết trong phạm vi Mobile Login Page.
