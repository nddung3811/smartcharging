# SmartCharging Landing Page — Benefit Section Update

Hãy chỉnh **cụm 3 benefit ngay dưới nút `Bắt đầu sử dụng`** theo `reference-design.png`.

## Hiện trạng

Ba benefit đang dùng horizontal scroll/carousel nên:
- phải kéo ngang mới xem đủ;
- item ở mép bị cắt;
- không phù hợp vì đây là 3 giá trị cốt lõi cần nhìn thấy ngay.

## Yêu cầu

1. Bỏ horizontal scroll/carousel của cụm benefit.
2. Thay bằng **một card full-width chứa 3 hàng**.
3. Hiển thị đầy đủ cả 3 hàng ngay trên màn hình:

### Tối ưu phương án sạc
`Đề xuất trạm sạc phù hợp nhất cho bạn.`

Icon:
`assets/icon-optimize.svg`

### Theo dõi tức thời
`Cập nhật trạng thái sạc theo thời gian thực.`

Icon:
`assets/icon-realtime.svg`

### Chủ động quyết định
`Kiểm soát hành trình và chi phí sạc của bạn.`

Icon:
`assets/icon-control.svg`

4. Mỗi hàng:
- icon tile bên trái;
- title + description bên phải;
- divider nhẹ giữa các hàng;
- không có chevron;
- không có interaction.

5. Title của từng benefit phải giữ trên một dòng ở viewport phổ biến.
6. Không giảm font quá nhỏ để ép layout.
7. Không được có horizontal page scroll.
8. Bám `assets/benefit-design-tokens.json` nếu phù hợp với design system hiện tại.
9. Giữ nguyên các section khác của Landing Page.
10. Không thay đổi routing/business logic.

## Responsive

Kiểm tra nếu môi trường cho phép:
- 320px
- 360px
- 375px
- 390px
- 430px

Ở 320px:
- card vẫn full-width trong content container;
- icon có thể giảm nhẹ;
- title vẫn phải đọc rõ;
- description được phép xuống dòng tự nhiên;
- không dùng horizontal carousel trở lại.

## Reporting

Sau khi sửa, cập nhật report theo:

`docs/ui-reference/mobile/landing-page/SMARTCHARGING_MOBILE_UI_REPORTING_GUIDELINE.md`

Không chỉ phân tích. Hãy thực sự sửa code và chạy validation phù hợp.
