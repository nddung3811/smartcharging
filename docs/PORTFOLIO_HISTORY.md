# Lịch sử phát triển SmartCharging

`main` tích hợp ứng dụng từ nhánh `main` của dự án nhóm P-036 tại `1fe81b5`, vốn đã chứa bản `final` tại `f402b6e`. Đây là điểm vào cho ứng dụng. Thư mục `portfolio-demo/` giữ bản mô phỏng độc lập chạy bằng Python.

Các nhánh nguồn giữ nguyên hash, tác giả và ngày commit. Những nhánh phân kỳ vẫn có thể tra cứu và so sánh ở các ref sau.

| Ref | Nội dung |
| --- | --- |
| `p036/local/developer1` | Luồng sản phẩm và cải tiến tiếp nhận yêu cầu hội thoại trong checkout tích hợp |
| `p036/local/feature/m4-agent` | Nền tảng agent, đề xuất, phê duyệt, tái xác minh và đánh giá |
| `p036/local/feature/location-station-discovery` | Tìm trạm theo vị trí và cô lập ngữ cảnh đề xuất |
| `p036/local/feature/m5-cost-aware-solver` | Tối ưu chi phí và xếp hạng đề xuất |
| `p036/local/feature/m0-m3-foundations` | Tích hợp các thay đổi nền tảng, giao diện đặt lịch và cấu hình deploy |
| `p036/github/final` | Nhánh `final` trên GitHub của nhóm tại thời điểm nhập |

Các ref `p036/local/` đến từ checkout P-036 trên máy. Các ref `p036/github/` phản ánh nhánh trên GitHub của nhóm. `p036/cached/` giữ snapshot remote-tracking cũ khi nó có đầu nhánh riêng. `p036/deploy/` lưu nhánh mirror triển khai để tra cứu. Workflow mirror cũ nằm trong [tài liệu tham chiếu](upstream-workflows/mirror-deploy-repo.yml).
