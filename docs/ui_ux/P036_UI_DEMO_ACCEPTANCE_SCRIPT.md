---
title: "P-036 UI Demo Acceptance Script"
description: "Kịch bản demo durable Driver → tối ưu → Operator"
status: "Active"
date: "2026-08-24"
---

# Kịch bản demo P-036

Kịch bản này chỉ dùng API v2 và dữ liệu bền vững. Không reset state bằng DevTools, không dùng trạm A/B/C và không dùng `/api/product/snapshot` làm nguồn dữ liệu nghiệp vụ.

## Chuẩn bị

1. Backend, worker và frontend đang chạy; `/health` trả `200`.
2. Database đã `alembic upgrade head` và đã import station registry.
3. OSRM/geocoder được cấu hình. Nếu nền OSM không tải được do mạng, marker vẫn phải giữ đúng tọa độ và UI phải báo trạng thái trung thực.
4. Mở hai cửa sổ: `/driver` và `/operator/requests`.

## Luồng demo chính

1. Ở Driver, chọn xe, mức pin hiện tại, pin mục tiêu và hạn hoàn tất có cả ngày lẫn giờ.
2. Bấm **Tạo yêu cầu sạc**. Xác nhận yêu cầu mới có mã riêng và vẫn còn sau reload.
3. Nhập một phần địa chỉ, ví dụ `Bà Triệu`, chọn gợi ý từ registry rồi bấm **Tìm trạm theo địa chỉ**. Có thể thay bằng **Dùng vị trí trình duyệt** khi trình duyệt cho phép.
4. Quan sát overlay nổi: tiêu đề nêu số trạm có thể phục vụ trước hạn; mỗi card chỉ chứa thông tin quét nhanh, tiền theo định dạng Việt Nam và thời lượng theo giờ/phút.
5. Chọn một card và kiểm tra marker tương ứng trên bản đồ. Bấm **Chỉ đường**; URL Google Maps phải có cả điểm xuất phát và tọa độ đích.
6. Bấm **Xem chi tiết** để kiểm tra địa chỉ, giờ đến/bắt đầu/xong, bộ sạc, đầu nối, công suất, khoảng cách và chi phí.
7. Bấm **Tại sao phương án này?**. Giải thích phải bám đúng bằng chứng của phương án, không tự bịa số và không thay đổi kết quả solver.
8. Bấm **Chọn trạm** trên một phương án đã xác minh. Reload Driver và xác nhận lựa chọn vẫn còn.
9. Sang Operator, tìm đúng mã yêu cầu. Kiểm tra trạng thái, nhu cầu kWh, deadline, trạm được chọn, thời gian tối ưu, số phương án, chính sách so sánh và timeline sự kiện.
10. Ngắt kết nối API tạm thời hoặc dừng backend. Operator phải giữ dữ liệu gần nhất và báo gián đoạn; sau khi backend trở lại, bấm **Kết nối lại** để đồng bộ.

## Kiểm tra responsive

- Driver: 1440×1000 và 390×844.
- Operator: 1440×1000 và 390×844.
- Không có cuộn ngang, modal không vượt viewport, hành động chính vẫn chạm được bằng bàn phím.

## Bằng chứng hiện hành

Ảnh desktop/mobile nằm ở `docs/ui_ux/evidence/p10/`. Bộ Playwright mặc định kiểm tra accessibility, responsive, keyboard, polling recovery và việc request detail không còn phụ thuộc snapshot mô phỏng.

## Điều kiện dừng

Không che lỗi provider bằng dữ liệu giả. Nếu OSRM/geocoder không sẵn sàng, ghi nhận dependency failure và chuyển sang môi trường đã cấu hình; không tuyên bố pass cho route/map production khi chưa có bằng chứng staging.
