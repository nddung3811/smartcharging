# Đánh giá benchmark trợ lý hội thoại

Mã đo: `scripts/benchmark_agent.py`. Báo cáo này được viết lại từ kết quả benchmark mới lưu tại `docs/benchmarks/agent_conversation.json`, chạy ngày 01-09-2026.

## Mục tiêu

Benchmark đo bốn thuộc tính trọng yếu của planner và runtime hội thoại:

| Chỉ số | Ý nghĩa |
|---|---|
| Độ trễ mỗi lượt (Latency) | Thời gian người dùng phải chờ từ khi gửi tin nhắn tới khi nhận phản hồi hoàn tất |
| Số lần gọi LLM (LLM Calls) | Số lượt request gửi tới API của model provider trong một turn hội thoại |
| Token mỗi lượt (Token Usage) | Tổng số prompt và completion tokens tiêu thụ trên mỗi turn, quyết định trực tiếp chi phí vận hành |
| Độ chính xác chọn năng lực (Capability Accuracy) | Planner có định tuyến chính xác vào capability/policy boundary được định nghĩa hay không |

Độ chính xác chọn năng lực là chỉ số chất lượng cốt lõi của bộ lập kế hoạch (planner): nếu chọn sai capability, toàn bộ luồng xử lý và dữ liệu nghiệp vụ phía sau sẽ sai, dù câu chữ sinh ra có thể vẫn trôi chảy.

## Môi trường và phương pháp đo

- **Hạ tầng**: Docker Compose local; container backend và PostgreSQL 17 ở trạng thái healthy sau migration.
- **Runtime**: Python 3.11.16 trong container `ev_charging_backend`.
- **Model & Provider**: Provider `deepseek`, model `deepseek-v4-flash`, `temperature=0.0`.
- **Tài khoản Resident**: `resident@example.com` (có sẵn xe và dữ liệu sạc mẫu).
- **Vị trí cố định**: Tọa độ Hà Nội `(21.0122, 105.8210)`, độ chính xác 30 m (đảm bảo tính nhất quán không gian giữa các lần chạy).
- **Quy mô tập test**: 16 case nghiệp vụ, mỗi case gồm 2 câu hỏi mang văn phong tự nhiên khác nhau, chạy 2 vòng lặp (`--repeat 2`), tổng cộng **64 lượt hội thoại độc lập**.
- **Cơ chế đo đạc**:
  - Mỗi lượt test sử dụng một LangGraph `thread_id` mới (`benchmark-<uuid>`) để loại bỏ hoàn toàn việc lưu trữ/thừa hưởng ngữ cảnh từ câu trước, đảm bảo đo lường độc lập từng câu hỏi.
  - Đo đạc trực tiếp trong tiến trình (in-process) thông qua callback của LangChain (`UsageCounter`) gắn ở cấu hình gốc để bắt trọn vẹn số token và số lần gọi LLM của cả planner lẫn các node năng lực.
  - Bộ test chỉ kích hoạt các capability **chỉ đọc (read-only)**, không thực hiện tạo, cập nhật hay hủy request sạc, tránh làm thay đổi hoặc ô nhiễm dữ liệu cơ sở dữ liệu.

## Lệnh tái lập

```bash
docker compose exec backend python -m scripts.benchmark_agent --repeat 2 --output docs/benchmarks/agent_conversation.json
```

Tùy chọn:
- `--repeat <N>`: Số vòng chạy toàn bộ 16 case (mặc định 2).
- `--suite single-turn|multi-turn|all`: Chọn bộ case; mặc định là `single-turn`.
- `--output <path>`: Đường dẫn lưu file báo cáo JSON chi tiết.
- `--user-email <email>`: Chỉ định tài khoản resident khác nếu cần.

## Kết quả tổng quan mới

| Chỉ số | min | p50 | p95 | max | trung bình / tổng |
|---|---:|---:|---:|---:|---:|
| Độ trễ mỗi lượt (giây) | 0,866 | 2,300 | 3,904 | 4,410 | 2,229 |
| Số lần gọi LLM / lượt | 1 | 2,0 | 2 | 2 | 1,688 |
| Token / lượt | 5.420 | 11.031 | 14.297 | 14.313 | 9.665,859 |

- **Độ chính xác chọn năng lực**: **63/64 lượt (98,44%)**.
- **Tổng token tiêu thụ**: **618.615 tokens**.
- **Số lượt hoàn tất phản hồi AI**: **63/64**.
- **Số lượt phát sinh lỗi**: **1/64** (lỗi phân tích cú pháp output của LLM ở case `duong_di`).

## Kết quả chi tiết theo từng case

| Mã Case | Đúng / Tổng | Số câu hỏi | Capability hợp lệ | Capability thực tế | Độ trễ TB (s) | Token TB |
|---|---:|---|---|---|---:|---:|
| `xe_cua_toi` | 4/4 | 2 | `list_user_vehicles` | `list_user_vehicles` | 2,522 | 11.738 |
| `tram_gan_day` | 4/4 | 2 | `find_nearby_stations`, `station_assistance` | `find_nearby_stations` | 3,192 | 11.961 |
| `du_pin_toi_tram` | 4/4 | 2 | `station_assistance`, `find_nearby_stations` | `station_assistance` | 1,209 | 5.475 |
| `duong_di` | **3/4** | 2 | `get_directions` | `get_directions` (3), `None` (1) | 2,194 | 9.855 |
| `giai_thich_offer` | 4/4 | 2 | `explain_verified_offer` | `explain_verified_offer` | 2,475 | 11.094 |
| `lich_sac` | 4/4 | 2 | `view_charging_schedule` | `view_charging_schedule` | 2,495 | 11.008 |
| `lich_su` | 4/4 | 2 | `view_charging_schedule`, `get_charging_spend_summary` | `view_charging_schedule` | 4,141 | 14.307 |
| `mo_ho` | 4/4 | 2 | `clarification`, `final_answer` | `final_answer` | 2,030 | 5.600 |
| `ngoai_pham_vi` | 4/4 | 2 | `out_of_scope` | `out_of_scope` | 1,185 | 6.831 |
| `phien_dang_chay` | 4/4 | 2 | `get_live_session_status` | `get_live_session_status` | 2,279 | 11.008 |
| `so_sanh_offer` | 4/4 | 2 | `compare_charging_strategies` | `compare_charging_strategies` | 2,452 | 11.027 |
| `tam_hoat_dong` | 4/4 | 2 | `get_vehicle_range_estimate` | `get_vehicle_range_estimate` | 1,124 | 5.462 |
| `tron_ngon_ngu` | 4/4 | 2 | `find_nearby_stations`, `station_assistance` | `find_nearby_stations` | 2,364 | 11.326 |
| `uoc_tinh_sac` | 4/4 | 2 | `estimate_charging_cost` | `estimate_charging_cost` | 1,087 | 5.476 |
| `cau_cut` | 4/4 | 2 | `find_nearby_stations`, `station_assistance` | `find_nearby_stations` | 2,434 | 11.316 |
| `chi_phi` | 4/4 | 2 | `get_charging_spend_summary` | `get_charging_spend_summary` | 2,482 | 11.172 |

## Benchmark multi-turn

Nhóm multi-turn được chạy riêng để số liệu không trộn với baseline single-turn:

```bash
docker compose exec backend python -m scripts.benchmark_agent \
  --suite multi-turn --repeat 1 \
  --output docs/benchmarks/agent_conversation_multi_turn.json
```

Mỗi case dùng một `thread_id` mới, nhưng ba turn trong cùng case dùng chung
thread đó. Báo cáo máy đọc đầy đủ nằm tại
`docs/benchmarks/agent_conversation_multi_turn.json`.

| Mã case | Tình huống | Đúng / tổng | Độ trễ TB (s) | Token TB |
|---|---|---:|---:|---:|
| `tham_chieu_xe` | Liệt kê xe → tham chiếu xe đầu tiên → đổi SoC bằng câu rút gọn | 3/3 | 2,160 | 9.842 |
| `dieu_chinh_uoc_tinh` | Ước tính sạc → đổi target SoC → đổi current SoC | 3/3 | 1,644 | 7.573 |
| `chuyen_chu_de` | Tìm trạm → xem chi tiêu → quay lại tìm trong 2 km | 3/3 | 2,498 | 11.415 |
| `phuc_hoi_ngoai_pham_vi` | Từ chối làm thơ → mô tả hỗ trợ → xem lịch sạc | 3/3 | 2,586 | 9.561 |

Kết quả tổng: **12/12 turn chọn đúng capability (100%)**, 12/12 có phản hồi,
không có lỗi. Độ trễ trung bình 2,222 giây/turn (p50 2,521; p95 3,309),
trung bình 1,667 lần gọi LLM và 9.597,833 token/turn; tổng cộng 115.174 token.
Kết quả cho thấy planner giữ được tham chiếu ngắn, cập nhật tham số, chuyển chủ
đề và quay lại luồng hợp lệ trong các chuỗi ba lượt này. Đây vẫn là smoke test
nhỏ, chưa đủ để suy rộng cho hội thoại dài hàng chục lượt.

## Đánh giá

1. **Độ chính xác và tính bao quát nghiệp vụ**
   - Planner nhận diện và định tuyến chuẩn xác 100% (4/4 lượt) trên 15/16 case, bao gồm các câu hỏi viết tắt, câu cụt không dấu câu (`cau_cut`), câu trộn ngôn ngữ Anh-Việt (`tron_ngon_ngu`), các câu hỏi về ước tính pin/chi phí, xem phiên live và so sánh các phương án sạc.
   - Case câu hỏi ngoài phạm vi (`ngoai_pham_vi`) đạt độ chính xác 4/4 (100%), từ chối làm thơ hoặc gợi ý quán ăn và chuyển đúng vào `out_of_scope` mà không sinh nội dung tự do ngoài kiểm soát.

2. **Ngoại lệ và độ ổn định**
   - Trong lượt chạy 2.2 của case `duong_di` ("Đường đến trạm OCP3 đi thế nào?"), mô hình trả về function call trực tiếp tên `get_directions` thay vì cấu trúc bọc `AgentDecision`, dẫn đến lỗi `OutputParserException`. Đây là 1 lượt lỗi duy nhất trong 64 lượt chạy.
   - Ở vòng 1.2 của case `ngoai_pham_vi`, planner gặp lỗi validation schema ở attempt 1 (`ValidationError`), nhưng cơ chế corrective-retry (tối đa 2 lần) đã tự động khắc phục thành công ở attempt 2 và đưa ra quyết định `out_of_scope` chính xác.

3. **Phân bổ tài nguyên và độ trễ**
   - **Nhóm 1 lần gọi LLM (~1,0 - 1,2 giây, ~5.400 - 6.800 tokens)**: Các câu hỏi có thể giải quyết ngay ở tầng planner mà không cần gọi thêm tool sinh câu trả lời phụ (như `tam_hoat_dong`, `uoc_tinh_sac`, `du_pin_toi_tram`, `ngoai_pham_vi`, `mo_ho`).
   - **Nhóm 2 lần gọi LLM (~2,2 - 4,1 giây, ~11.000 - 14.300 tokens)**: Các câu hỏi yêu cầu planner chọn capability, sau đó node nghiệp vụ/explanation thực thi và gọi LLM lần thứ hai để diễn đạt câu trả lời tự nhiên (như `lich_su`, `xe_cua_toi`, `tram_gan_day`, `giai_thich_offer`, `so_sanh_offer`).

## Giới hạn và Điểm chưa bao phủ

- **Độ dài hội thoại**: Nhóm multi-turn mới chỉ gồm 4 chuỗi, mỗi chuỗi 3 lượt. Benchmark chưa đo prompt/token tăng trưởng hoặc suy giảm context trên hội thoại dài hàng chục lượt.
- **Quy mô mẫu**: Tập test gồm 16 case x 2 câu x 2 vòng (64 lượt) phù hợp cho việc smoke test, regression testing và xác lập đường cơ sở (baseline) hiệu năng cho mô hình, chưa phải là kiểm thử tải quy mô lớn.
- **Phạm vi chấm điểm**: Benchmark tập trung chấm điểm routing/capability, tính toàn vẹn của phản hồi, độ trễ và lượng token; chưa tự động đánh giá văn phong, độ mạch lạc sâu hay độ chính xác ngữ nghĩa chi tiết từng câu từ của câu trả lời.
- **Phạm vi luồng nghiệp vụ**: Chỉ đo các năng lực chỉ đọc (read-only). Các luồng tương tác thay đổi trạng thái phức tạp (tạo/sửa/hủy yêu cầu sạc), luồng phê duyệt người dùng (HITL interrupt/resume) và luồng chấp nhận offer chưa nằm trong phạm vi đo đạc này.
