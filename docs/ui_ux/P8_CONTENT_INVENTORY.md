# P8 Content Inventory — primary product surfaces

Ngày kiểm kê: `2026-08-24`  
Nguồn kiểm tra: live Browser desktop/mobile, DOM accessibility snapshot và source hiện hành.

## Nguyên tắc

- Primary surface chỉ phục vụ quyết định tiếp theo của Driver/Operator.
- ID, enum, provenance, source version và log payload chỉ xuất hiện trong disclosure kỹ thuật.
- Một trạng thái nghiệp vụ chỉ có một bề mặt chính; không lặp lại bằng nhiều card/rail.
- Simulation controls không chen vào luồng Driver và không được trình bày như runtime thật.

## Driver

| Bề mặt | Quyết định | Lý do / hành động |
| --- | --- | --- |
| Header + lịch sử yêu cầu | Giữ, thu gọn | Cho biết vai trò và đổi request đã lưu; không lặp trạng thái chi tiết. |
| Xe, pin, hạn, vị trí | Giữ | Là input chuẩn hóa trước khi chạy tối ưu. |
| “P-036 đã hiểu yêu cầu” | Giữ và gộp | Là cầu nối hội thoại → form; một CTA “Dùng thông tin này”. |
| Hội thoại | Giữ | Nhớ context theo request; sau khi có kết quả thì collapse. |
| Recommendation Overlay + dock | Giữ làm decision surface chính | Top 3 offer, tối đa 10 candidate, map, giải thích, chỉ đường và chọn trạm. |
| CurrentDecision + workflow rail | Chỉ hiện khi có operational request/recovery | Không render khi request còn là draft; tránh card trạng thái vô nghĩa. |
| `<details>` không có summary và text `0` | Xóa | Lỗi cấu trúc React đã được sửa ở P8-01. |
| Điều khiển tình huống thử nghiệm | Chuyển cuối trang, collapse | Không cạnh tranh với form và kết quả. |
| Raw technical evidence | Giữ trong disclosure | Không đưa `PASS`, provenance, source version lên card quét nhanh. |

## Operator

| Bề mặt | Quyết định | Lý do / hành động |
| --- | --- | --- |
| KPI + hàng chờ ưu tiên | Giữ | Focal point của vận hành nhiều yêu cầu. |
| Request hero + 3 offer | Giữ, giảm copy lặp | Một nơi cho demand/deadline/selection; offer dùng format Việt Nam. |
| Activity feed | Giữ | Chỉ nhãn nghiệp vụ; event code/payload nằm trong disclosure. |
| Trợ lý theo request | Giữ | Conversation durable, read-only, evidence-bound. |
| So sánh chính sách | Giữ khi có artifact cùng snapshot | Không dựng baseline hoặc load giả. |
| “tải hiện tại chưa có nguồn runtime” trên từng offer | Gộp thành một notice | Tránh lặp câu kỹ thuật ba lần; vẫn nói rõ data gap. |
| Request/station detail legacy | Giữ tạm để đối chiếu | P8-08 xóa adapter/component cũ chỉ sau parity test. |
| Simulation Lab | Giữ route tách biệt | Không nhập A/B/C hoặc fixture vào live queue. |

## Acceptance cho các task P8 tiếp theo

- Không còn English/Vietnamese mix trên primary cards.
- Không có khoảng trắng do grid dành cho component không render.
- Không có default browser copy hoặc literal `0` do conditional JSX.
- Desktop `1440×1000`, tablet `768×1024`, mobile `390×844` không cuộn ngang/đè sticky rail.
- Keyboard có thể tạo yêu cầu, mở/đóng overlay, xem chi tiết và chọn/chỉ đường.
