# SmartCharging Mobile Station Map — Implementation Prompt

Hãy thiết kế lại **trang Trạm/Bản đồ mobile hiện có** theo `reference-target.png`. Không tạo page mới nếu route/component hiện tại đã tồn tại.

## Source of truth
- `reference-target.png` — visual target.
- `reference-current.png` — giao diện hiện tại.
- `MOCK_API_CONTRACT.md`
- `assets/`

## Yêu cầu

1. **Giữ map provider/library hiện có.** Không đổi backend hoặc map provider chỉ để làm UI.
2. Header đồng bộ Home: logo + SmartCharging + chuông thông báo + avatar.
3. Thêm search `Tìm vị trí, trạm sạc...` + nút `Bộ lọc`.
4. Filter chips: `Tất cả`, `DC nhanh`, `AC thường`, `Còn trống`.
5. Map chiếm phần lớn viewport; **bỏ panel trắng dọc bên phải hiện tại**.
6. Marker trạng thái: available xanh, busy cam, full/unavailable đỏ. Nếu marker quá nhiều, dùng clustering của map library hiện có nếu hỗ trợ.
7. Giữ current-location/recenter control; thêm CTA điều hướng nếu phù hợp.
8. Thay panel dọc bằng **bottom sheet mobile**:
   - collapsed: tổng số trạm gần + còn trống/đang bận/hết chỗ;
   - expanded: danh sách station card.
9. Station card ưu tiên: tên → khoảng cách → `x/y cổng trống` → `AC/DC + kW` → CTA chỉ đường. Không để địa chỉ dài chiếm nhiều dòng.
10. Rating/amenities/travel time chỉ dùng nếu API thật có; nếu chưa có thì mock service theo `MOCK_API_CONTRACT.md`.
11. Bottom nav giữ cố định: `Trang chủ | Trạm | Trợ lý | Sạc | Hồ sơ`; `Trạm` active, `Trợ lý` ở giữa nền xanh đậm; không dùng floating chat button riêng.
12. Data strategy: `Real API > existing frontend state > mock service`. Không hard-code mock trong component. Không sửa backend cho task này nếu API hiện tại chưa có — dùng mock service tạm thời.
13. Responsive: 320/360/375/390/430px nếu môi trường cho phép; không horizontal page scroll, không panel desktop-style, bottom sheet/bottom nav không che nhau.
14. Chạy build/lint/test phù hợp và cập nhật report theo `REPORTING_GUIDELINE.md`.

Không chỉ phân tích. Hãy thực sự sửa code.
