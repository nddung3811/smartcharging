# SmartCharging Mobile Register — Current State

## Current Version
v0.2

## Current Design
- Header: nút quay lại Landing riêng, logo sấm sét và wordmark SmartCharging cân giữa trên mobile.
- Background: nền mint nhẹ với minh họa city/EV dùng chung Mobile Login.
- Register Card: card trắng bo 28px, shadow nhẹ, khoảng cách mobile-first và không tràn ngang.
- Form: bốn field cao 56px có icon secondary đồng nhất ở trạng thái mặc định, hai nút hiện mật khẩu 44px, CTA “Đăng ký →”, divider, liên kết đăng nhập và security note.
- Navigation: quay lại `/`, đăng nhập tại `/login`; register/auth flow và redirect giữ nguyên.
- Desktop safety: layout hai cột và presentation cũ được giữ nguyên; thành phần Register mới chỉ hiển thị từ 760px trở xuống.

## Validation
- Build: PASS
- Responsive: PASS

## Known Issues
- Không có lỗi đã biết trong phạm vi Mobile Register Page.
