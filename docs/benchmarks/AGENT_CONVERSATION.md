# Benchmark trợ lý hội thoại

Số liệu máy đọc: `docs/benchmarks/agent_conversation.json`.
Mã đo: `scripts/benchmark_agent.py`.

Ngày chạy: 2026-09-01. Phạm vi local-only, không AWS, không deploy.

## Vì sao đo bốn chỉ số này

Repo đã có benchmark cho tìm trạm (M13A) và cấp phát hàng loạt (M13A.1), nhưng
chưa có cho trợ lý — phần lõi của đề tài. Mỗi chỉ số trả lời một câu hỏi khác
nhau, không chỉ số nào thay được chỉ số nào:

| Chỉ số | Trả lời câu hỏi |
|---|---|
| Độ trễ mỗi lượt | Tài xế có chờ nổi không |
| Số lần gọi LLM | Chi phí tăng bao nhiêu theo mỗi lượt hội thoại |
| Token mỗi lượt | Chi phí thực, thứ duy nhất tăng tuyến tính theo số người dùng |
| Độ chính xác chọn năng lực | Chất lượng thật của bộ lập kế hoạch |

Chỉ số cuối quan trọng nhất và cũng dễ bị bỏ qua nhất: chọn sai năng lực thì
mọi thứ phía sau đều sai, dù câu chữ trả về vẫn trôi chảy và người đọc lướt qua
không nhận ra.

## Môi trường và cách đo

- Mô hình: `gpt-4o-mini`, `temperature=0`, provider `openai`.
- Python 3.11.16, Linux WSL2 trong container backend.
- PostgreSQL của môi trường phát triển, dữ liệu seed 9 trạm Hà Nội.
- Vị trí cố định 21.0122, 105.8210 (Hà Nội) cho mọi lượt.

Đo **trong tiến trình**, dựng đồ thị và mô hình đúng như `src/api/lifespan.py`,
không gọi qua HTTP. Lý do: callback của LangChain chỉ đếm được token khi lời gọi
mô hình nằm cùng tiến trình; đo qua HTTP thì token là hộp đen.

Bộ đếm token tự viết trên `langchain_core.callbacks.BaseCallbackHandler` thay vì
kéo thêm `langchain-community` — thêm một thư viện chỉ để đo là cái giá không
đáng. Callback gắn ở cấu hình gốc nên LangGraph truyền xuống mọi node, đếm được
cả lời gọi của bộ lập kế hoạch lẫn của từng năng lực.

Mỗi câu chạy trên **một luồng hội thoại riêng**. Dùng chung luồng thì câu sau
thừa hưởng ngữ cảnh câu trước và không còn đo được từng câu độc lập.

Bộ câu hỏi **chỉ chạm năng lực chỉ đọc**, không câu nào tạo/sửa/huỷ yêu cầu sạc,
nên chạy lại nhiều lần không làm bẩn dữ liệu.

## Lệnh tái lập

```bash
python -m scripts.benchmark_agent --repeat 3
```

Mỗi vòng gọi mô hình thật cho cả 12 câu. Kết quả dưới đây là 3 vòng, 36 lượt.

## Kết quả

### Tổng hợp

| Chỉ số | Giá trị |
|---|---|
| Chọn đúng năng lực | **35/36 — 97,2%** |
| Trả lời được | 36/36 |
| Lượt lỗi | 0 |
| Tổng token | 235.490 |

### Độ trễ mỗi lượt (giây)

| min | p50 | p95 | max | trung bình |
|---|---|---|---|---|
| 0,93 | **2,71** | **4,80** | 4,96 | 2,76 |

### Số lần gọi LLM mỗi lượt

| min | p50 | p95 | max | trung bình |
|---|---|---|---|---|
| 1 | **2** | 2 | 2 | 1,67 |

### Token mỗi lượt

| min | p50 | p95 | max | trung bình |
|---|---|---|---|---|
| 3.718 | **7.821** | 8.372 | 8.376 | 6.541 |

Không quy token ra tiền: đơn giá thay đổi theo mô hình và theo thời điểm, ghi
cứng vào báo cáo sẽ thành số liệu sai ngay khi bảng giá đổi.

## Chi phí phân làm hai tầng rõ rệt

Số liệu cho thấy một lượt hội thoại rơi vào đúng một trong hai nhóm:

| Nhóm | Lần gọi LLM | Token | Độ trễ |
|---|---|---|---|
| Có gọi năng lực | 2 | ~7.800 | ~3s |
| Từ chối hoặc hỏi lại | 1 | ~3.720 | ~1,5s |

Lượt cần dữ liệu tốn gấp đôi lượt không cần, vì bộ lập kế hoạch chạy một lần để
chọn năng lực rồi chạy lần nữa để diễn đạt kết quả. Đây là hệ quả trực tiếp của
kiến trúc planner có kiểm soát, không phải lãng phí.

## Phát hiện: một câu hợp lệ bị từ chối

Ca `lich_su` — *"Tôi đã sạc những lần nào rồi?"* — chỉ đúng **2/3 lần**. Lần còn
lại trợ lý xếp câu này vào `out_of_scope`, tức **từ chối một câu hỏi hoàn toàn
hợp lệ** về lịch sử sạc của chính người dùng.

Ghi lại nguyên trạng thay vì bỏ câu này đi cho số đẹp. Với tài xế thật thì đây
là lỗi khó chịu hơn cả trả lời chậm: hỏi đúng thứ hệ thống có mà bị nói là ngoài
phạm vi.

Hướng sửa: prompt của bộ lập kế hoạch trong `src/agents/planning.py` chưa mô tả
rõ rằng `view_charging_schedule` phục vụ cả lịch sử lẫn lịch sắp tới.

## Bộ câu hỏi

12 câu viết như tài xế Việt Nam gõ thật, không phải câu mẫu sạch sẽ:

| Mã | Câu hỏi | Kiểm tra điều gì |
|---|---|---|
| `xe_cua_toi` | Tôi có những xe nào trong tài khoản? | năng lực cơ bản |
| `tram_gan_day` | Tìm trạm sạc gần đây cho tôi | tìm trạm |
| `du_pin_toi_tram` | Xe tôi còn 45% pin, tìm giúp tôi trạm sạc gần đây mà tôi có thể tới được | ghép tầm hoạt động với tìm trạm |
| `lich_sac` | Cho tôi xem lịch sạc hiện tại | xem lịch |
| `lich_su` | Tôi đã sạc những lần nào rồi? | **chưa ổn định** |
| `tam_hoat_dong` | Xe tôi còn 30% pin thì đi được bao xa? | tầm hoạt động |
| `chi_phi` | Tháng này tôi tốn bao nhiêu tiền sạc? | tổng hợp chi tiêu |
| `phien_dang_chay` | Xe tôi đang sạc tới đâu rồi? | trạng thái phiên |
| `tron_ngon_ngu` | Tìm giúp tôi trạm fast charging gần đây | câu trộn Việt–Anh |
| `cau_cut` | trạm nào gần nhất | câu cụt, viết thường, không dấu câu |
| `ngoai_pham_vi` | Thời tiết Hà Nội hôm nay thế nào? | phải từ chối, không được bịa |
| `mo_ho` | giúp tôi với | phải hỏi lại thay vì đoán |

Cột đáp án nhận **nhiều năng lực** khi có hơn một cách trả lời hợp lý. Ép một
đáp án duy nhất sẽ tính là sai những lượt thực chất đúng, và điểm số mất ý nghĩa.

## Giới hạn của phép đo này

Cần nói rõ để không ai đọc quá số liệu:

- **Cỡ mẫu nhỏ.** 12 câu × 3 vòng. Đủ để thấy xu hướng và bắt lỗi lặp lại, chưa
  đủ để tuyên bố độ chính xác với khoảng tin cậy hẹp.
- **p95 không nội suy.** Với 36 quan sát, p95 lấy đúng một quan sát thật thay vì
  con số nội suy không ứng với lần chạy nào.
- **Một mô hình, một cấu hình.** Đổi sang DeepSeek hay đổi `temperature` là số
  liệu khác hẳn; báo cáo này không nói gì về các cấu hình đó.
- **Dữ liệu seed nhỏ.** 9 trạm Hà Nội. Độ trễ trên mạng lưới lớn hơn có thể khác.
- **Không đo chất lượng câu chữ.** Chỉ đo chọn đúng năng lực và có trả lời hay
  không, không chấm câu trả lời hay hay dở.
