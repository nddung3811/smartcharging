# Reference Notes

## `reference-active-charging.png`
Reference chính cho trạng thái **có phiên đang sạc**.

Phần `XE CỦA TÔI` trong ảnh này là direction cần dùng:
- chỉ 1 xe mặc định;
- 1 card full-width;
- CTA `Xem chi tiết`.

## `reference-no-active-charging.png`
Dùng để tham khảo:
- trạng thái `LỊCH SẠC TIẾP THEO`;
- empty state khi chưa có lịch;
- vị trí các section còn lại.

Lưu ý: reference này là bản cũ và còn hiển thị nhiều xe trong `XE CỦA TÔI`.
**Không copy phần nhiều xe đó.**
Hãy dùng section `XE CỦA TÔI` giống `reference-active-charging.png`: chỉ xe mặc định.

## Source of truth khi có khác biệt

1. `UPDATE_PROMPT.md`
2. `reference-active-charging.png` cho section `XE CỦA TÔI`
3. `reference-no-active-charging.png` cho trạng thái không sạc
