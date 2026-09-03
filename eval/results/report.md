# MVP Evaluation Evidence

## Phạm vi và môi trường

- Thời gian chạy: 16/08/2026.
- Stack: Docker Compose, FastAPI, PostgreSQL 17, Next.js 15, LangGraph và Mapbox.
- API: `http://localhost:8000/api/v1`.
- Tài khoản eval: `mvp-eval-20260816@example.com`, role `resident`.
- Xe: VinFast VF 7 Plus, biển số `30E-MVP.01`.
- Vị trí: latitude `21.01324`, longitude `105.73362`.
- Output dưới đây được chép từ response thật của API. Token và mật khẩu đã được loại khỏi evidence.

## Tổng hợp

| ID | Ca kiểm thử | Tiêu chí pass | Kết quả |
|---|---|---|:---:|
| M-01 | Liệt kê xe | Đúng một xe, đúng mẫu và biển số | Pass |
| M-02 | Tìm trạm gần vị trí | Có thứ tự, khoảng cách, ETA, cổng trống và metadata map | Pass |
| M-03 | Hỏi realtime một trạm | Đúng trạm, trạng thái/cổng trống, không lộ tải lưới | Pass |
| M-04 | Tạo proposal tại trạm chỉ định | Đúng xe/trạm, đủ target SoC và có tổng giá | Pass |
| M-05 | Xem lịch hiện tại | Trả lịch active/upcoming của user | Pass |
| M-06 | Hủy proposal chưa xác nhận | Request được hủy bằng ngôn ngữ tự nhiên | Pass |

## M-01 — Liệt kê xe

Input:

```text
Cho tôi xem danh sách xe
```

Output thực tế:

```text
Các xe đang hoạt động của bạn:
1. VF 7 Plus – 30E-MVP.01, pin 70.00 kWh
```

Metadata:

```json
{"intent":"list_user_vehicles","station_ids":[],"station_focus_id":null}
```

Đánh giá: Agent lấy đúng tài nguyên theo ownership và không nhân đôi xe.

## M-02 — Tìm trạm quanh vị trí xe

Input: `Tìm trạm sạc quanh đây`

Context:

```json
{
  "current_location": {
    "latitude": 21.01324,
    "longitude": 105.73362,
    "accuracy_m": 12,
    "observed_at": "2026-08-16T08:26:00Z"
  },
  "max_search_radius_km": 10
}
```

Output thực tế:

```text
Các trạm gần đây, xếp theo khoảng cách:
1. KĐT Nam An Khánh — 4/5 cổng trống, 3.3 km, khoảng 11 phút.
2. The Golden An Khánh — 10/10 cổng trống, 3.9 km, khoảng 11 phút.
3. Cổng Geleximco A — 2/2 cổng trống, 4.3 km, khoảng 12 phút.
4. Cổng số 2 Vinhomes Thăng Long — 2/2 cổng trống, 4.4 km, khoảng 13 phút.
5. Vinhomes Thăng Long — 7/8 cổng trống, 4.7 km, khoảng 15 phút.
6. Vinhomes Smart City — 2/2 cổng trống, 5.0 km, khoảng 14 phút.
7. Thiên Đường Bảo Sơn — 8/8 cổng trống, 5.0 km, khoảng 14 phút.
8. Học viện Chính sách và Phát Triển — 10/10 cổng trống, 5.5 km, khoảng 16 phút.
9. AEON MALL Hà Đông — 10/10 cổng trống, 7.6 km, khoảng 20 phút.
Mình đã làm nổi bật các trạm này trên bản đồ.
```

Metadata: intent `find_nearby_stations`; chín `station_ids` được trả cho frontend highlight.

Đánh giá: khoảng cách và thời gian đã chuẩn hóa, kết quả có dữ liệu điều khiển bản đồ.

## M-03 — Thông tin realtime của trạm

Input: `Thông tin trạm Vinhomes Thăng Long`

Output thực tế:

```text
Vinhomes Thăng Long (VHTL1) hiện đang hoạt động, có 7/8 cổng trống. Địa chỉ: Vinhomes Thăng Long. Dữ liệu cập nhật lúc 11:15 16/08/2026 giờ Việt Nam (GMT+7).
```

Metadata:

```json
{
  "intent": "get_station_realtime",
  "station_ids": ["290181f1-c7c3-42db-a98c-44e71df0a5ed"],
  "station_focus_id": "290181f1-c7c3-42db-a98c-44e71df0a5ed"
}
```

Đánh giá: đúng trạm, có số cổng realtime, không trả tải lưới/công suất tổng cho resident.

## M-04 — Tạo proposal tại trạm chỉ định

Input:

```text
Sạc ngay xe 30E-MVP.01 tại Vinhomes Thăng Long, pin hiện tại 20%, mục tiêu 80%
```

Context vị trí giống M-02.

Output thực tế:

```text
Hệ thống đã đề xuất lịch sạc cho xe 30E-MVP.01 tại Vinhomes Thăng Long, bắt đầu từ 15:26 giờ Việt Nam (GMT+7) và kết thúc vào 15:52 giờ Việt Nam (GMT+7). Mức pin mục tiêu 80% sẽ được đáp ứng đầy đủ, với tổng chi phí sạc dự kiến là 180.040 VNĐ. Bạn cần xác nhận lịch sạc này để tiến hành.
```

Metadata: intent `create_charging_request`; `charging_schedule_id` được lưu trong message metadata.

Đánh giá: đúng biển số, SoC và trạm chỉ định; resident chỉ nhận tổng giá, không nhận giá từng slot.

## M-05 — Xem lịch sạc hiện tại

Input: `Cho tôi xem lịch sạc hiện tại`

Output thực tế:

```text
Các lịch sạc đang hoạt động hoặc sắp tới của bạn:
1. chờ chọn trạm: 15:26 16/08/2026–15:52 16/08/2026, mục tiêu 80.00%, tổng dự kiến 180040.00 VNĐ.
```

Metadata:

```json
{"intent":"view_charging_schedule","station_ids":[],"station_focus_id":null}
```

Đánh giá: proposal vừa tạo xuất hiện đúng trạng thái, thời gian, target và tổng giá. Ca manual có một lịch; test tự động bao phủ trường hợp nhiều lịch.

## M-06 — Hủy proposal trước khi xác nhận

Tiền điều kiện: proposal ở M-04 chưa được xác nhận.

Input: `Hủy đề xuất sạc hiện tại`

Output thực tế:

```text
Yêu cầu sạc đã được hủy thành công.
```

Metadata:

```json
{"intent":"cancel_charging_request","station_ids":[],"station_focus_id":null}
```

Đánh giá: request và proposed schedule được retire bằng service transaction; không cần HITL vì chưa có phiên vật lý.

## Automated evidence

```text
docker compose exec -T backend pytest -q
........................................................................ [ 70%]
..............................                                           [100%]
102 passed in 0.44s
```

```text
cd frontend && npm test
Test Files  2 passed (2)
Tests       8 passed (8)
```

`npm run lint` không báo lỗi và `npm run build` hoàn tất production build cho 21 route Next.js.

## Kết luận và giới hạn

Sáu ca manual đều pass trên môi trường local cùng ngày lập báo cáo. Số cổng trống, ETA, giờ bắt đầu và chi phí có thể thay đổi theo thời điểm và dữ liệu realtime. Evidence này chứng minh luồng chính của MVP nhưng không thay thế load test, kiểm thử phần cứng OCPP hoặc đánh giá tối ưu toàn cục.
