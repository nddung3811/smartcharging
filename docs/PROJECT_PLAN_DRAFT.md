> **Status: DRAFT**  
> Tài liệu này **chưa phải source of truth cho implementation**.  
> **Chỉ mục có trạng thái `APPROVED` mới được triển khai.** Hiện chưa có mục nào được đánh dấu `APPROVED`.

# Decision Register

Register này là cổng kiểm soát quyết định cho tài liệu. Các mô tả “chốt”, “cuối”, “được chọn” hoặc tương đương trong phần nghiên cứu bên dưới chỉ phản ánh đề xuất tại thời điểm soạn thảo; chúng không thay thế trạng thái trong register này.

| ID | Quyết định cần phê duyệt | Phương án hiện được đề xuất | Trạng thái ban đầu | Bằng chứng/xác nhận còn cần |
|---|---|---|---|---|
| DR-01 | Bài toán sản phẩm | AI Agent hỗ trợ điều phối hàng chờ và phân bổ công suất cho trạm sạc EV mô phỏng | `PROPOSED` | Xác nhận bài toán và người dùng mục tiêu với stakeholder |
| DR-02 | Người dùng chính | Người vận hành trạm | `NEEDS_EVIDENCE` | Phỏng vấn/xác nhận quy trình vận hành và nhu cầu người dùng |
| DR-03 | Phạm vi trạm | Một trạm trong MVP | `PROPOSED` | Xác nhận phạm vi demo và tiêu chí nghiệm thu |
| DR-04 | Mức độ mô phỏng | Mô phỏng thuần, không kết nối phần cứng thật | `PROPOSED` | Xác nhận phạm vi với stakeholder |
| DR-05 | Cấu hình vật lý | 6 cổng DC, một cổng trên mỗi EVSE | `NEEDS_EVIDENCE` | Xác minh cấu hình mục tiêu và mô hình EVSE/connector |
| DR-06 | Công suất tối đa mỗi cổng | 30 kW | `NEEDS_EVIDENCE` | Tài liệu kỹ thuật áp dụng cho thiết bị/xe mục tiêu |
| DR-07 | Giới hạn tổng công suất trạm | 120 kW | `NEEDS_EVIDENCE` | Dữ liệu hạ tầng hoặc xác nhận đây chỉ là tham số kịch bản |
| DR-08 | Chu kỳ lập lịch | 5 phút | `NEEDS_EVIDENCE` | Đo độ nhạy, thời gian phản ứng và chi phí tính toán |
| DR-09 | Dữ liệu SOC, xe đến và deadline | Sinh dữ liệu mô phỏng theo các phân bố đề xuất | `NEEDS_EVIDENCE` | Dataset, quy tắc lấy mẫu, đơn vị và seed tái lập |
| DR-10 | Chính sách hàng chờ cơ sở | FCFS; bổ sung EDF/aging để so sánh | `PROPOSED` | Chốt tập baseline và kịch bản đánh giá starvation/deadline |
| DR-11 | Baseline phân bổ công suất | Max-first và Equal-Share | `PROPOSED` | Định nghĩa chính xác thuật toán và test case chuẩn |
| DR-12 | Thuật toán phân bổ chính | LP hoặc LLF/sLLF | `NEEDS_EVIDENCE` | Giải quyết mâu thuẫn giữa các phần 6–7; benchmark chất lượng và thời gian chạy |
| DR-13 | Hàm mục tiêu và ưu tiên | Giảm năng lượng thiếu hụt, có xét deadline/công bằng | `NEEDS_EVIDENCE` | Công thức, trọng số, horizon và KPI nghiệm thu rõ ràng |
| DR-14 | Quyền hạn của AI Agent | Chỉ truy vấn, giải thích và đề xuất; thay đổi phải qua phê duyệt | `PROPOSED` | Chốt danh sách tool, quyền ghi và luồng Human Approval |
| DR-15 | Kiến trúc UI và lưu trữ | React + REST/polling + SQLite | `NEEDS_EVIDENCE` | Đối chiếu starter hiện có, nhu cầu UI/persistence và chi phí triển khai |

> **Cảnh báo triển khai:** Không sử dụng nội dung đề xuất bên dưới làm yêu cầu implementation cho đến khi ID tương ứng trong Decision Register được chuyển sang `APPROVED` bởi người có thẩm quyền.

# Tóm tắt điều hành  
Đề tài **“AI Agent hỗ trợ điều phối hàng chờ và phân bổ công suất cho trạm sạc xe điện mô phỏng”** yêu cầu xây dựng một hệ thống giả lập trạm sạc với nhiều đầu sạc nhưng giới hạn tổng công suất. Các xe đến sạc có nhu cầu năng lượng và thời hạn rời khác nhau, hệ thống phải quyết định xe nào được phục vụ trước và chia công suất sao cho tối đa hóa hiệu quả (ví dụ: giảm thiểu năng lượng chưa được nạp trước giờ rời). AI Agent sẽ cung cấp giao diện để người vận hành xem trạng thái, hỏi lý do và chạy kịch bản giả định, nhưng **không tự sinh ra công suất hay quyết định**.  

Sau nghiên cứu ba bản kế hoạch đầu và chuẩn hóa các giả định, bản kế hoạch này đề xuất cấu hình cuối: **6 đầu sạc DC 30 kW** (mỗi cổng tối đa 30 kW), **giới hạn tổng nguồn trạm 120 kW**. Hệ thống giả lập hoạt động theo vòng lặp thời gian (ví dụ mỗi 5 phút): có thể có nhiều xe đến, chúng được xếp hàng nếu đầy, rồi từ hàng được chuyển vào các cổng trống. Sau đó, **Bộ phân bổ công suất (Power Allocator)** sẽ chia 120 kW cho các xe đang sạc theo thuật toán đã chọn. Các xe hoàn thành nhu cầu sẽ nhường cổng và rời. Ví dụ minh họa: “Xe A cần 20 kWh, rời sau 1 giờ; Xe B cần 10 kWh, rời sau 20 phút; nếu cả hai cùng nhận 30 kW thì tổng là 60 kW, không vượt giới hạn 120 kW ⇒ tình huống này chưa buộc hệ thống phải cắt giảm công suất”.  

> **Cảnh báo trạng thái:** “cấu hình cuối” và “thuật toán đã chọn” trong phần tóm tắt là ngôn ngữ của bản nghiên cứu cũ. Các nội dung này tương ứng DR-05 đến DR-13 và chưa được phê duyệt.

Hệ thống gồm các thành phần chính: **Simulator** giữ trạng thái hệ (xe, đầu sạc), **Queue Manager** quản lý hàng chờ, **Assignment Engine** gán xe vào cổng, **Power Allocator** chia công suất, **Constraint Validator** kiểm tra ràng buộc, và **Metrics Engine** tính toán KPI. **AI Agent** chỉ gọi các công cụ này và diễn giải kết quả; không trực tiếp thay đổi công suất. Sơ đồ thành phần:  

```mermaid
flowchart LR
    subgraph Khách và Vận hành
        U[Người vận hành / Dashboard]
    end
    U-- HTTP/WebSocket -->API[FastAPI Backend]
    API-- gọi công cụ -->Simulator
    API-- gọi công cụ -->QueueMgr
    API-- gọi công cụ -->PowerAlloc
    API-- gọi công cụ -->Validator
    API-- gọi công cụ -->Metrics
    API-- gọi công cụ -->ExperimentRunner
    API-- định kỳ cập nhật -->Dashboard
    U-- nhập ưu tiên/ phê duyệt -->HumanApproval
    HumanApproval-- ghi tác vụ -->QueueMgr
    subgraph AI Agent
        Agent[Agent Orchestrator (LLM)]
        T1[Tool: Lấy trạng thái]
        T2[Tool: Kiểm tra nguy cơ]
        T3[Tool: Giải thích quyết định]
        T4[Tool: Chạy kịch bản giả định]
        Agent-- gọi --->T1
        Agent-- gọi --->T2
        Agent-- gọi --->T3
        Agent-- gọi --->T4
    end
    API-- cung cấp giao diện -->Agent
```

**Các thuật toán cơ sở (baselines):** FCFS + Cấp tối đa tuần tự (First-Come-First-Served) và FCFS + Chia đều công suất (Equal-Share) được dùng làm chuẩn tham chiếu. **Thuật toán chính đề xuất:** giải LP tuyến tính (**Linear Programming**) lặp lại từng bước để tối đa hóa tổng năng lượng đã cấp (tương đương giảm tổng năng lượng thiếu hụt). **Thuật toán dự phòng:** heuristic “ưu tiên độ khẩn cấp” (ví dụ kết hợp deadline và năng lượng còn thiếu) để phòng trường hợp LP lỗi hoặc quá chậm. Agent và Validator đảm bảo không vi phạm giới hạn vật lý.  

Kế hoạch triển khai **4 tuần** (nhóm 4 người): tuần 1 – quy định phạm vi, thiết kế mô hình dữ liệu và trạng thái, triển khai simulator cơ bản; tuần 2 – phát triển Queue Manager và hai thuật toán baseline cùng Metrics Engine, có thí nghiệm đầu tiên; tuần 3 – thêm LP và Validator, so sánh với baseline; tuần 4 – hoàn thiện Agent, giao diện, tích hợp, thí nghiệm chính thức, báo cáo và demo. Ngoài ra xác định **phạm vi tối thiểu 2 tuần**: chỉ gồm simulator, hàng chờ, 2 phương án baseline và một kịch bản đơn giản, đủ để “chạy được end-to-end”.  

Báo cáo này trình bày từ tổng quan đến chi tiết: (1) Giải thích bài toán với ví dụ minh họa, (2) Phân rã hệ thống thành các module con, (3) Bảng “quyết định cần khóa” để thống nhất thiết kế, (4) Mô hình dữ liệu chi tiết, (5) Máy trạng thái thực thi, (6) Biến quyết định, ràng buộc và hàm mục tiêu đề xuất, (7) So sánh các thuật toán quản lý hàng chờ và phân bổ công suất, (8) Kiến trúc và công nghệ được chọn, (9) Đặc tả từng module, (10) Pseudocode cho các quy trình chính, (11) Kế hoạch triển khai theo tuần và phân công, (12) Kịch bản thí nghiệm và đánh giá, (13) Tài liệu đầu ra cuối cùng (tóm tắt điều hành, bảng quyết định và nhiệm vụ gấp). Mỗi phần kết thúc với **Quyết định chốt, Câu hỏi còn mở, Cách xác minh**.  

## 1. Giải thích tổng quan bài toán  
Một **trạm sạc xe điện** (charging station) gồm nhiều **đầu cắm** (cổng sạc - *connector*) cho phép các xe điện cắm sạc. Chẳng hạn chúng ta xem một ví dụ: trạm có **6 đầu sạc DC, mỗi đầu tối đa 30 kW, tổng công suất danh định 180 kW**. Tuy nhiên do hạn chế hạ tầng (đường dây hoặc biến áp), trạm chỉ được cấp phép **120 kW tổng**. Nhiều xe đến nạp điện với nhu cầu khác nhau (mỗi xe có SOC ban đầu, SOC mục tiêu, dung lượng pin và giờ muốn rời). Ví dụ: “Xe A đến lúc 8h00, cần thêm 20 kWh và hứa trả xe lúc 9h00. Xe B đến lúc 8h10, cần 10 kWh và hứa trả xe lúc 8h30.”  

Trong trường hợp **số xe đến lớn hơn số đầu sạc**, một số xe phải xếp vào hàng chờ (vì chỉ một xe được phục vụ trên một đầu tại một thời điểm theo mô hình EVSE/connector). Trong trường hợp **tổng nhu cầu công suất vượt giới hạn nguồn (180 kW > 120 kW)**, hệ thống không thể cấp tối đa cho tất cả. Ví dụ trên: nếu cả A và B cùng cắm và mỗi bên yêu cầu 30 kW, tổng là 60 kW < 120 kW thì ok. Nhưng nếu 5–6 xe cùng muốn 30 kW, tổng nhu cầu 180 kW, ta phải cắt giảm.  

**Thách thức:** Hệ thống cần **ra quyết định** tại các điểm sau: (1) Có bao nhiêu xe chạy vào trạm? (2) Xe nào vào hàng chờ? (3) Xe nào rời hàng chờ được cấp cổng khi có chỗ trống? (4) Đối với mỗi xe đang sạc, cấp bao nhiêu kW (giữa 0–30) sao cho **độ ưu tiên và deadline** của xe được đảm bảo, đồng thời tổng ≤120 kW. Một số xe có thể sớm rời và chưa được đủ năng lượng; cần giảm thiểu “năng lượng thiếu hụt” khi về giờ hẹn.  

**Tại sao không thể chỉ dùng FCFS hay chia đều đơn giản?** Nếu theo đơn thuần “xe đến trước sạc trước” (FCFS), xe cắm sạc lâu có thể chiếm nguồn nhiều, còn xe gấp deadline đến sau sẽ bị bỏ đói, gây người dùng phàn nàn. Ví dụ: Xe A đã sạc 1 tiếng nhưng chưa đủ 20 kWh, xe B mới đến mà rời trong 20 phút, nếu chia đều 120 kW thì B có thể hoàn thành 10 kWh kịp, A không bị bỏ quá thiếu. Nhưng nếu cho A tiếp 30 kW và B chỉ 20 kW, B sẽ không kịp. Phương án “chia đều” cũng chưa hẳn tối ưu: với nhiều xe, chia đều đôi khi khiến không xe nào đạt mục tiêu (ví dụ 4 xe cùng yêu cầu ngang nhau, hạn 1 giờ, cần 5 kW mỗi xe đủ; nhưng ta có thể ưu tiên 2 xe và lấy 7.5 kW mỗi xe thì hoàn thành 2 xe nhanh hơn).  

**Yêu cầu thông tin:** Để đưa ra quyết định, hệ thống cần biết cho mỗi xe: *(a)* SOC ban đầu (tính theo % hoặc kWh) và SOC mục tiêu, từ đó xác định **năng lượng cần nạp**; *(b)* thời gian đến và giờ dự kiến rời (deadline); *(c)* công suất sạc tối đa xe đó có thể nhận (thường đúng với 30 kW của đầu DC 30kW). Trong mô phỏng, ta sẽ **giả lập** những thông số này (không có API thực tế cung cấp). Ví dụ, mỗi xe có thể được tạo ngẫu nhiên một SOC ban đầu (ví dụ 20%), SOC mục tiêu (80%), từ đó suy ra năng lượng yêu cầu 30 kWh (nếu pin 50 kWh).  

**Vai trò của AI Agent:** AI Agent tại đây là chatbot hỗ trợ người vận hành. Nó **không phải bộ tối ưu**. Thay vào đó, Agent cho phép người dùng (operator) tra cứu thông tin (“hiện có bao nhiêu xe đang chờ?”, “xe nào có nguy cơ chưa đạt mục tiêu?”), hỏi giải thích (“tại sao xe A chỉ được cấp 10 kW?”) và chạy các kịch bản “giả sử…” (“nếu giảm giới hạn trạm xuống 90 kW thì sao?”). Agent *chỉ đưa ra đáp án dựa trên các công cụ (tools) được hệ thống triển khai* chứ không tự động tính toán trực tiếp hay viết thẳng vào hệ thống. Ví dụ, Agent sẽ gọi **Tool** “alert_deadline_risk()” để kiểm tra xe bị bỏ lỡ hạn, hoặc “set_manual_priority(A)” để yêu cầu ưu tiên xe A, sau đó thực thi qua **Human Approval** nếu cần. Agent **không tự thay đổi** công suất xe, không can thiệp vượt quá các Tool đã định nghĩa.  

Kết luận phần này: **Chốt cấu hình:** trạm 6 cổng DC 30kW, tổng nguồn 120kW; phí xạc thử được giả lập; dữ liệu xe (SOC, mục tiêu, giờ về) được sinh ngẫu nhiên theo giả định; Agent chỉ hỗ trợ truy vấn và đề xuất, không làm thay solver. Các thông tin sau cần xác minh về tham số mô phỏng (qua nguồn hoặc yêu cầu nhóm): “nguồn trạm 120 kW” có hợp lý không? “SOC mục tiêu” lấy từ đâu? Các giả định này nằm trong bảng quyết định bên dưới.  

## 2. Phân rã bài toán thành các module con  
Hệ thống được chia thành các **bài toán con/modules** liên quan với nhau. Dưới đây liệt kê ít nhất 13 thành phần, cùng đầu vào, đầu ra, trạng thái, quyết định, ràng buộc, KPI và phụ thuộc của mỗi module. Đánh dấu (*) nếu là phần bắt buộc trong MVP.

1. **Scenario Generator (Trình sinh kịch bản xe)**:  
   - *Đầu vào*: không, hoặc tham số phân phối (tần suất xe đến, SOC ban đầu, SOC mục tiêu, thời gian ở).  
   - *Đầu ra*: danh sách các sự kiện **Xe đến** (mỗi sự kiện gồm thời gian đến, SOC ban đầu, SOC mục tiêu, công suất tối đa xe nhận, thời gian dự kiến rời).  
   - *Trạng thái*: thiết lập chỉ số tạo xe, thống kê.  
   - *Quyết định*: cách tạo dữ liệu cho đa kịch bản (ngẫu nhiên seed).  
   - *Ràng buộc*: phải tạo dữ liệu hợp lý (ví dụ SOC mục tiêu ≥ SOC ban đầu).  
   - *KPI*: phù hợp với phân bố chọn (kiểm tra phân phối).  
   - *Phụ thuộc*: sẽ sinh ảnh hưởng việc kiểm thử, thí nghiệm.  
   - *Trong MVP*: **có** (phải có, dù đơn giản).  

2. **Simulator (Bộ mô phỏng trạm)**:  
   - *Đầu vào*: Sự kiện xe đến, cấu hình trạm (số cổng, công suất max, thông tin xe, limit).  
   - *Đầu ra*: Trạng thái hệ thống theo thời gian (thời điểm, trạng thái từng cổng, ô chờ, năng lượng xe đã nhận).  
   - *Trạng thái*: lưu snapshot hệ (danh sách xe đang chờ, đang sạc, đã hoàn thành).  
   - *Quyết định*: không trực tiếp (cơ bản chỉ gọi Queue Manager, Power Alloc, Validator mỗi bước).  
   - *Ràng buộc*: thực thi theo timeline cố định (ví dụ mỗi 5 phút).  
   - *KPI*: tính toán đúng mô phỏng (so sánh với phiên bản chuẩn).  
   - *Phụ thuộc*: dựa vào Queue Manager, Allocator, Validator.  
   - *MVP*: **có** (xương sống hệ).  

3. **Queue Manager (Quản lý hàng chờ)**:  
   - *Đầu vào*: Danh sách xe vừa đến hoặc vừa rời, trạng thái cổng (cổng nào trống/đang dùng).  
   - *Đầu ra*: Xe được thêm vào hàng chờ, hoặc được chuyển từ hàng chờ vào cổng.  
   - *Trạng thái*: Hàng đợi (các mục queue).  
   - *Quyết định*: Từ hàng chờ, chọn xe nào được cấp cổng mỗi khi có chỗ trống.  
   - *Ràng buộc*: Xe đã rời/nghỉ không ở hàng; ưu tiên tùy chiến lược (FCFS, deadline, v.v.).  
   - *KPI*: Thời gian chờ trung bình/95%, công bằng chờ, số xe chờ tối đa.  
   - *Phụ thuộc*: Ưu tiên chiến lược (cần thông tin deadline, đã chờ lâu).  
   - *MVP*: **có** (quản lý chỗ trống).  

4. **Assignment Engine (Gán cổng sạc)**:  
   - *Đầu vào*: Xe được chọn ra khỏi hàng chờ.  
   - *Đầu ra*: Gán mỗi xe vào một cổng sạc trống cụ thể.  
   - *Trạng thái*: Bản đồ (map) giữa cổng và xe.  
   - *Quyết định*: Chọn cổng cho từng xe (nếu các cổng phân biệt); nếu cổng đồng nhất, chỉ cần đánh dấu “xe này đang sạc”.  
   - *Ràng buộc*: Mỗi cổng chỉ có tối đa 1 xe, xe không cắm nhiều cổng.  
   - *KPI*: Tần suất gán đúng (thiếu error trong mô phỏng).  
   - *Phụ thuộc*: Thông tin cổng trống (từ Simulator).  
   - *MVP*: **có**, nhưng có thể đơn giản gán ngẫu nhiên hoặc lần lượt nếu EVSE đồng nhất.  

5. **Power Allocator (Bộ phân bổ công suất)**:  
   - *Đầu vào*: Danh sách các xe đang sạc, năng lượng yêu cầu còn lại của từng xe, giới hạn nguồn.  
   - *Đầu ra*: Công suất gán cho từng xe (mỗi bước, ví dụ mỗi 5 phút).  
   - *Trạng thái*: Ghi nhận công suất đã cấp hiện tại (có thể được ghi lại trong snapshot).  
   - *Quyết định*: Cách chia 120 kW giữa các xe.  
   - *Ràng buộc*: Tổng ≤ giới hạn trạm (120 kW), mỗi xe ≤ công suất đầu (30 kW) và ≤ khả năng nhận xe.  
   - *KPI*: Mức năng lượng giao hàng, năng lượng thiếu hụt tổng, số xe hoàn thành đúng hạn.  
   - *Phụ thuộc*: Input là xe đang sạc (từ Queue Manager/Assignment). Thuật toán tối ưu hoặc heuristic.  
   - *MVP*: **có** (cốt lõi).  

6. **State Updater (Cập nhật năng lượng/SOC)**:  
   - *Đầu vào*: Công suất cấp cho xe trong khoảng thời gian Δt (ví dụ 5 phút).  
   - *Đầu ra*: Cập nhật SOC/ năng lượng đã nạp của mỗi xe.  
   - *Trạng thái*: Thông tin SOC trong ChargingSession.  
   - *Quyết định*: Nếu xe đã đạt mục tiêu, đánh dấu hoàn thành; nếu xe tới giờ rời, đánh dấu rời (thậm chí nếu chưa đủ sạc).  
   - *Ràng buộc*: Xe không nhận vượt quá mục tiêu. Xe chưa đến hoặc đã rời không nhận.  
   - *KPI*: Độ chính xác cập nhật (kiểm thử).  
   - *Phụ thuộc*: Phải chạy sau Power Allocator mỗi bước.  
   - *MVP*: **có**.  

7. **Completion & Release (Xử lý xe hoàn thành và rời)**:  
   - *Đầu vào*: Danh sách xe đã đạt SOC mục tiêu hoặc tới thời gian rời.  
   - *Đầu ra*: Xóa xe khỏi cổng, giải phóng cổng hoặc xóa khỏi hàng chờ.  
   - *Trạng thái*: Cập nhật các list xe đã hoàn thành, xe rời.  
   - *Quyết định*: Không phân bổ thêm năng lượng cho xe đã hoàn thành.  
   - *Ràng buộc*: Xe đã “HOÀN THÀNH” không vẫn giữ cổng (Release sau khi hỏi người dùng?). Có thể gán xe mới ngay.  
   - *KPI*: Số lần xử lý đúng, độ trễ.  
   - *Phụ thuộc*: Cần biết trạng thái SOC (từ State Updater), thời gian hiện tại.  
   - *MVP*: **có**.  

8. **ETA Estimator (Ước tính thời gian sạc)**:  
   - *Đầu vào*: Năng lượng còn thiếu của mỗi xe, công suất đang cấp.  
   - *Đầu ra*: Ước tính thời gian hoàn thành ở mức công suất hiện tại.  
   - *Trạng thái*: Có thể lưu lược đồ thời gian dự kiến.  
   - *Quyết định*: Không trực tiếp ảnh hưởng đến thuật toán sạc (chỉ để báo động).  
   - *Ràng buộc*: Đưa ra giả định (xe giữ công suất).  
   - *KPI*: Độ chính xác so với thực tế (để Agent tham khảo).  
   - *Phụ thuộc*: Dùng dữ liệu của State Updater và mức công suất hiện hành.  
   - *MVP*: **nên có** (để cảnh báo deadline).  

9. **Risk Detector (Phát hiện nguy cơ không đạt mục tiêu)**:  
   - *Đầu vào*: ETA dự báo, thời gian rời của xe.  
   - *Đầu ra*: Danh sách cảnh báo cho các xe có nguy cơ (hoặc “xe sẽ không kịp đạt mục tiêu”).  
   - *Trạng thái*: Lưu cảnh báo.  
   - *Quyết định*: Khi xác định cần gửi cảnh báo.  
   - *Ràng buộc*: Cảnh báo chỉ dựa trên dự báo (có thể sai).  
   - *KPI*: Độ chính xác dự báo, số cảnh báo đúng.  
   - *Phụ thuộc*: Dữ liệu từ ETA Estimator.  
   - *MVP*: **có**.  

10. **Constraint Validator (Kiểm tra ràng buộc)**:  
    - *Đầu vào*: Kết quả của Power Allocator (lịch sạc), trạng thái cổng và xe.  
    - *Đầu ra*: Xác nhận lịch an toàn hoặc báo lỗi (ví dụ “đã vượt công suất trạm”).  
    - *Trạng thái*: Không cần lưu nhiều (chỉ phát hiện và trả về True/False).  
    - *Quyết định*: Nếu vi phạm, kích hoạt fallback (giảm công suất).  
    - *Ràng buộc*: Kiểm tra tổng công suất, công suất xe, trạng thái cổng.  
    - *KPI*: Phát hiện đúng lỗi, tỷ lệ false positive.  
    - *Phụ thuộc*: Sau Power Allocator, trước khi ghi vào Simulator.  
    - *MVP*: **có** (an toàn là bắt buộc).  

11. **Policy Comparator (So sánh chính sách)**:  
    - *Đầu vào*: Dữ liệu mô phỏng (với các thuật toán khác nhau).  
    - *Đầu ra*: Số liệu KPI (năng lượng thiếu hụt, tỷ lệ hoàn thành, v.v.) theo từng chính sách.  
    - *Trạng thái*: Lưu KPI từng thử nghiệm.  
    - *Quyết định*: Không trực tiếp ảnh hưởng mô phỏng (chỉ dùng khi đánh giá).  
    - *Ràng buộc*: Số liệu phải chính xác.  
    - *KPI*: Khả năng so sánh rõ ràng.  
    - *Phụ thuộc*: Kết quả đầu ra của Simulator.  
    - *MVP*: **có** (cho mục thí nghiệm).  

12. **Agent Tools (Công cụ của Agent)**:  
    - *Đầu vào*: Trạng thái hệ (thông qua IDs, snapshot) khi Agent yêu cầu (giao tiếp qua API).  
    - *Đầu ra*: Dữ liệu có cấu trúc trả về (ví dụ trạng thái hàng chờ, mức công suất, cảnh báo, lịch đề xuất).  
    - *Trạng thái*: Mỗi tool gọi snapshot hiện tại.  
    - *Quyết định*: Không; Agent gọi tool theo yêu cầu.  
    - *Ràng buộc*: Tool chỉ truy vấn (nhiều tool khác nhau đọc dữ liệu); không tool nào ghi đè giới hạn.  
    - *KPI*: Agent trả lời chính xác dữ liệu.  
    - *Phụ thuộc*: Snapshot từ Simulator, gọi View/Report APIs.  
    - *MVP*: **có** (ít nhất 5-10 tool cơ bản).  

13. **Human Approval (Phê duyệt của người vận hành)**:  
    - *Đầu vào*: Yêu cầu ưu tiên/thay đổi do Agent đề xuất hoặc người dùng nhập.  
    - *Đầu ra*: Xác nhận hay từ chối; nếu chấp nhận, thông tin được truyền vào hệ thống (ví dụ ưu tiên xe).  
    - *Trạng thái*: Lưu request đang chờ, kết quả phê duyệt.  
    - *Quyết định*: Người vận hành quyết định chấp nhận/cập nhật thay đổi.  
    - *Ràng buộc*: Tác động tối đa trong giới hạn (ví dụ chỉ ưu tiên không vượt limit).  
    - *KPI*: Không áp dụng (quá trình tương tác).  
    - *Phụ thuộc*: Agent và giao diện cung cấp yêu cầu.  
    - *MVP*: **nên có** (để tính năng AI có ý nghĩa).  

*Chú ý:* Mô-đun như **Metrics Engine** (tính KPI, biểu đồ) hay **Dashboard** có thể xem là mở rộng (thường dùng sau để hiển thị và report). Trong MVP, có thể tính KPI but giao diện tinh giản.

**Lưu ý biểu đồ luồng**: Từ khi xe đến → vào hàng → gán cổng → chia công suất → cập nhật SOC → kết thúc/chuyển tiếp (gọi Agent/Validator ở các bước).

## 3. Bảng “Quyết định cần khóa”  

> **Cảnh báo trạng thái:** Bảng này giữ nguyên nội dung nghiên cứu và các đề xuất MVP để tham khảo. Đây không phải danh sách quyết định đã phê duyệt; trạng thái có hiệu lực chỉ nằm trong Decision Register ở đầu tài liệu.

| Nội dung cần quyết định          | Lựa chọn                               | Ưu/Nhược                                                                                       | Bằng chứng hiện có                 | Thông tin còn thiếu                | Ảnh hưởng                 | Đề xuất (MVP)                       | Cách xác minh                            |
|-------------------------------|--------------------------------------|------------------------------------------------------------------------------------------------|-------------------------------------|-------------------------------------|--------------------------|-------------------------------------|-------------------------------------------|
| **Người dùng chính**          | 1) Tài xế  2) Người vận hành             | Tài xế: giao diện cá nhân, phức tạp. NV: dễ tập trung, nhẹ nhàng.                              | Thường giao cho operator (backend).| -                                   | Tác động UI                 | Người vận hành                      | Tham khảo OCPP và quy trình vận hành.     |
| **Một hay nhiều trạm**        | 1) Một trạm  2) Mạng trạm            | Một: đơn giản, phạm vi MVP. Nhiều: phức tạp (điều phối mức cao).                               | Nhiều trạm ACN (Caltech)| Không phù hợp MVP (phức tạp cao).   | Mô-đun, dữ liệu           | Một trạm                            | Bắt đầu với 1, thêm sau nếu có thời gian. |
| **Số đầu sạc**                | 4, 6, 8, 10…                          | Nhiều: sát thực tế (trạm lớn), phức tạp tính toán. Ít: đơn giản nhưng có ít tình huống.          | Thông tin trạm V-Green có tới 35 trụ| Cần hỏi thầy/nhóm: chọn cỡ nào?    | Quy mô bài toán         | 6 đầu (theo bản 2wk và 4wk)         | Trao đổi nhóm. Điều chỉnh khi test.      |
| **AC hay DC**                 | 1) DC (ví dụ CCS, CHAdeMO) 2) AC     | DC: sạc nhanh, công suất cao, phổ biến trạm ngoài. AC: sạc chậm, phức tạp cổng, không phù hợp mô phỏng công suất cao. | V-Green có cả AC và DC, nhưng xe VinFast chủ yếu CCS (DC).| Cần xác thực loại VinFast dùng.   | Xác định loại đầu sạc     | DC (30 kW)                         | Căn cứ sản phẩm VinFast/V-Green. |
| **Công suất mỗi đầu**         | 30 kW vs 60 kW vs 120 kW             | 30kW: vừa tầm, nhiều cổng được dùng, động cơ; 60kW: ít cổng hơn, phức tạp hơn; 120kW: rất cao (hiếm). | Sản phẩm DC 30kW có 1 cổng; 120kW có 2 cổng.  | Xác thực VinFast dùng công suất nào. | Ảnh hưởng tiêu thụ, thiết kế. | 30 kW (MVP)                         | Dựa vào thông tin kỹ thuật V-Green.       |
| **Tổng giới hạn trạm**        | 120 kW (NVGreen/VinFast?) or khác   | Giả định 120 kW để thử, nhưng chưa biết biến áp. Cao hơn: bài toán dễ; thấp hơn: khó hơn.         | Không thấy thông tin công bố.      | Tình trạng trạm thực (điện hay máy biến áp). | Hiệu suất toàn trạm         | 120 kW (giữ theo gợi ý)           | Hỏi chuyên gia VinFast/V-Green, hoặc đặt làm tham số. |
| **Cột/Đầu cắm**               | 1 cổng (trụ đơn) hay nhiều cổng     | 1 cổng/trụ: rõ ràng, giống VinFast DC30; Nhiều cổng: phức tạp (như 2 cổng 120kW trụ).            | V-Green DC30kW: 1 cổng. | Có cần hỗ trợ trụ 2 cổng?         | Ảnh hưởng model EVSE.    | 1 cổng/trụ (theo 30kW trụ).       | Dựa theo sản phẩm DC30kW.                 |
| **Cổng cùng thiết bị chia nguồn?** | Có/Hay không                      | Thường cổng trên cùng EVSE chia bộ cấp; nếu nhiều EVSE thì riêng lẻ.                           | OCPP: EVSE có thể nhiều cổng nhưng share nguồn.  | VinFast cổng chia/mỗi trụ riêng?   | Cách xét limit một EVSE  | Giả sử mỗi cổng riêng nguồn.     | Xem thiết kế thực tế trạm (vgreen).       |
| **Chu kỳ tính lịch**         | 1, 5, 10 phút                         | Chu kỳ ngắn: động, nhưng tốn CPU. Chu kỳ dài: ổn định nhưng ít linh hoạt.                      | Các thử nghiệm thường 5 phút. | Tìm trade-off chính xác.            | Độ nhạy phản ứng           | 5 phút (MVP).                       | Thử nghiệm với ACN-Sim default 5p.        |
| **Thời gian mô phỏng**       | 1h, 2h, 4h, v.v.                    | Phổ biến 2-4h để có nhiều thay đổi. 1h quá ngắn có ít xe.                                    | Dùng 2-4 tuần, group-lab gợi ý 2w và 4w. | Xác định theo đề.                 | Số thí nghiệm            | 4 giờ (MVP); 2 giờ (tối thiểu).   | Ước lượng dựa mật độ xe.                |
| **Tạo xe đến**               | Ngẫu nhiên Poisson, hay kịch bản cố định | Ngẫu nhiên: thực tế hơn, cần seed kiểm thử. Cố định: dễ tái hiện, ít thực.                     | Nhiều bài dùng Poisson.        | Phân bố đến giờ nào, tần suất.   | Dễ/test                 | Poisson (rate dựa thực tế)        | Dựa ACN-Data thời điểm đến [3].         |
| **SOC ban đầu**              | Đồng đều, ngẫu nhiên [10–80%], etc.  | Phổ ngẫu nhiên: gần thực. Đồng đều: đơn giản nhưng thiếu thực tế.                             | ACN-Data không có SOC. (Nó có kWh nạp) | Cần tính từ năng lượng xe.        | Ảnh hưởng yêu cầu.       | Ngẫu nhiên 20–80%.                | Lấy range theo ACN-Data delivered.      |
| **SOC mục tiêu**             | Cố định vs ngẫu nhiên                | Cố định (80%) đơn giản. Ngẫu nhiên (80–100%) thực tế hơn.                                   | Chưa rõ. Thường cao (80–90%) để có yêu cầu. | Khảo sát user VinFast.              | Ảnh hưởng nhu cầu.         | Ngẫu nhiên 80–100%.                | Xây kịch bản demo.                        |
| **Thời gian rời (deadline)** | Đồng đều, hoặc phân bố (đi làm, sạc xe) | Cố định (vd 1h, 2h) hay ngẫu nhiên dựa theo ACN: bình thường vài giờ.                        | ACN-Data có connection time, disconnect time. | Số liệu thực xin OCPP/V-Green.    | Xác định deadline.       | Giả định rời sau 1–3h (phân bố bình). | Mô phỏng stress test.                    |
| **Giới hạn công suất xe**    | 30 kW cho tất cả (đồng nhất)          | Có thể giả lập xe cũ nhận thấp hơn, nhưng phức tạp hơn.                                      | VinFast DC30 -> 30kW cố định.    | Xe hãng khác?                     | Độ phức tạp.             | Đồng nhất 30 kW.                   | Đơn giản hóa cho MVP.                   |
| **Giảm công suất khi đầy**   | Có (tapering) vs không              | Có: sát pin thật, tính toán phức tạp hơn. Không: đưa tín hiệu ngắt là xong.                  | Nhiều tài liệu ACN-Sim mô phỏng tapering. | Thông số tapering V-Green.       | Độ tin cậy sạc.          | Bỏ qua (tính giả lập tuyến tính). | Tạm thời bỏ để đơn giản.               |
| **Giảm công suất về 0**      | Cho phép or không                    | Nếu xe hoàn thành, cho phép p=0 và nhường cổng. Nếu không: ghost charge.                   | OCPP: có status DISCONNECTED.   | Chi tiết OCPP thông báo mấy lần. | Thống nhất trạng thái.   | Xe hoàn thành, p=0 (giải phóng cổng). | Mặc định trong logic.                 |
| **Xe chiếm cổng sau hoàn thành** | Xử lý hay không                | Có xử lý: đáp ứng thực tế (xe đi sau sửa đồ) nhưng phức tạp. Không: giả định xe rời ngay.   | Nhiều trạm không log thời gian. | Cần khảo sát thói quen khách.     | Độ phức tạp.             | Không (bỏ qua).                    | Giả định nghiệm thu.                    |
| **Dự báo sạc**              | Có (ML) vs Không (chỉ dùng kịch bản)    | Có ML: chất lượng tốt nhưng ngoài scope MVP. Không: dùng kịch bản cố định dựa dữ liệu.      | Bài ACN luận ML & dự đoán [9].   | Dữ liệu VN/ thực nghiệm.         | Complexity.               | Không (MVP).                        | Tích hợp sau, nếu có dư thời gian.     |
| **Tối ưu giá điện**        | Có vs Không                          | Có: thêm chiều giá, khó hơn, có thể ngoài phạm vi. Không: giả định giá cố định.             | Không yêu cầu ban đầu.           | Cần biết giá điện theo giờ.     | Bổ sung.                 | Không (Ngoài scope).                | N/A.                                     |
| **Kết nối phần cứng thật**    | Có vs Không                          | Có: phức tạp, thiết bị, không cần. Không: mô phỏng thuần.                                 | MVP mô phỏng.                   | Bù vào trải nghiệm NV.           | Giới hạn demo.          | Không (chỉ mô phỏng).              | N/A.                                     |
| **AI Agent cho phép làm gì** | Đọc/truy vấn, đề xuất lịch, ưu tiên, phê duyệt | Đọc/cảnh báo: cần. Đề xuất lịch: tốt (nhưng phải qua Validator). Cấm tự áp lịch.      | Có trong bản kế hoạch: Agent không sinh công suất. | Ranh giới chính xác giữa đề xuất & ghi đè? | Vai trò Agent.        | Chỉ truy vấn & đề xuất (không ghi đè vật lý). | Tuân OCPP khuyến cáo.              |
| **Phê duyệt của NV**        | Trong trường hợp nào                 | Ví dụ: Agent đề xuất ưu tiên xe, chỉ thực khi NV duyệt. Không: tự động apply.              | Đề cập trong kế hoạch bốn tuần. | Xác định chi tiết từng tool.      | Kiểm soát an toàn.      | NV phê duyệt mọi sửa đổi ưu tiên.   | Giao diện xác nhận.                     |

*Mỗi dòng trên bảng thể hiện một quyết định thiết kế cần thống nhất ngay.* Ví dụ, ta đã chốt “6 đầu DC 30 kW, tổng 120 kW, 1 cổng/trụ, không mô phỏng tapering, không dự báo giá, Agent không thay đổi công suất mà chỉ đề xuất/thông báo”. Các mục “nội dung còn thiếu” là nơi nhóm cần tự khảo sát hoặc hỏi ý giảng viên.  

## 4. Mô hình hóa dữ liệu  
Dưới đây là mô hình dữ liệu tối thiểu (nhiều trường có thể tinh giản):

- **Station**: (Trạm)  
  - Trường: `station_id` (int, PK), `name`, `location`.  
  - Giới hạn: `total_power_limit` (kW, bắt buộc) = 120.  
  - Tỉ lệ: 1 Station có nhiều ChargerUnit.  

- **ChargerUnit** (hay EVSE): (Thiết bị sạc vật lý)  
  - Trường: `evse_id` (int, PK), `station_id` (FK), `max_power` (kW, bắt buộc, e.g. 30), `status` (Enum: AVAILABLE, OCCUPIED, FAULTED).  
  - Mỗi ChargerUnit có một hoặc nhiều Connector.  
  - Mỗi ChargerUnit tương đương “trụ sạc” trong thực tế (theo OCPP mỗi EVSE chỉ nhận 1 xe).  

- **Connector**: (Cổng sạc)  
  - Trường: `connector_id` (int, PK), `evse_id` (FK), `type` (string, e.g. “CCS” hay “CHAdeMO”), `max_current` (A).  
  - Mỗi EVSE có ≥1 Connector, nhưng chỉ 1 hoạt động.  
  - (Ở MVP, giả sử 1 connector per EVSE).  

- **Vehicle**: (Xe)  
  - Trường: `vehicle_id` (int, PK), `model`, `battery_capacity` (kWh).  
  - Thông tin cố định xe (trong mô phỏng có thể đơn giản).  
  - `desired_energy` (kWh) và `arrival_time`, `departure_time` có thể không lưu ở đây mà ở `ChargingSession` hoặc `QueueEntry`.  

- **ChargingRequest** (Yêu cầu sạc):  
  - Trường: `request_id` (int, PK), `vehicle_id` (FK), `arrival_time`, `target_departure`, `initial_soc` (% hoặc kWh), `target_soc` (%), `max_power` (kW).  
  - Được sinh bởi Scenario Generator khi xe đến.  
  - Tính toán `energy_needed = (target_soc - initial_soc) * capacity`.  

- **ChargingSession** (Phiên sạc):  
  - Trường: `session_id` (int, PK), `connector_id` (FK, null khi chờ), `vehicle_id` (FK), `start_time`, `end_time`, `energy_delivered` (kWh, cập nhật dần).  
  - Trạng thái: Enum {WAITING, ASSIGNED, CHARGING, COMPLETED, DEPARTED_EARLY}.  
  - Mỗi lần xe được cấp cổng, tạo hoặc cập nhật session.  

- **QueueEntry**: (Xe đang chờ)  
  - Trường: `queue_id`, `vehicle_id`, `arrival_time`, `priority` (tăng theo thời gian chờ), `status` (IN_QUEUE, ASSIGNED).  
  - Đầu vào: khi xe đến, thêm 1 QueueEntry.  
  - Đầu ra: khi gán cổng, cập nhật status.  

- **StationSnapshot**: (Ảnh chụp trạng thái toàn trạm mỗi bước)  
  - Trường: `snapshot_id`, `timestamp`, plus thông tin về mỗi ChargerUnit (trạng thái, xe nào cắm), hàng đợi (xe trong queue), và lịch sạc hiện tại.  
  - Dùng để lưu lại trạng thái để Agent và giải thích tham chiếu.  

- **ScheduleDecision**: (Quyết định lập lịch)  
  - Trường: `decision_id`, `snapshot_id` (FK), `allocations` (có thể là JSON gồm {vehicle_id: power}).  
  - Lưu kết quả sau mỗi lần tối ưu để đối chiếu.  

- **Alert** (Cảnh báo):  
  - Trường: `alert_id`, `session_id`, `timestamp`, `type` (e.g. DEADLINE_RISK).  
  - Ghi các cảnh báo do Risk Detector phát sinh.  

- **ApprovalRequest**:  
  - Trường: `approval_id`, `vehicle_id` (được ưu tiên thủ công), `requested_priority` (ví dụ đặt độ ưu tiên mới), `status` (PENDING, APPROVED, REJECTED).  

Quan hệ (Relationships):  
Station 1–n ChargerUnit; ChargerUnit 1–n Connector; Vehicle 1–n ChargingSession; ChargingRequest tạo ra ChargingSession; ChargerUnit 1–1 ChargingSession tại bất kỳ thời điểm (một cổng chỉ gán cho 1 xe). QueueEntry và ChargingSession tham chiếu đến cùng Vehicle.  

Trường sinh/nhập:  
- `Station, ChargerUnit`: do người (nhóm) định nghĩa.  
- `ChargingRequest`: sinh (Simulator/ScenarioGen).  
- `ChargingSession`: sinh (Simulator khi xe nhận cổng).  
- `energy_delivered`, `status`: tính toán cập nhật trong Simulator.  
- `priority`: có thể tính dựa vào thời gian chờ.  
- `Alert, ApprovalRequest`: sinh do logic Agent/Human.  

## 5. Máy trạng thái xe (state machine)  
Mô hình trạng thái tối thiểu cho mỗi phiên sạc (xe) trong trạm:  

```
WAITING → ASSIGNED → CHARGING → COMPLETED → DEPARTED
                     ↘︎DEPARTED_EARLY
```

- **WAITING** (Chờ): Xe đã vào trạm nhưng đang xếp hàng (chưa được gán cổng).  
- **ASSIGNED**: Xe được gán cổng (đã kết nối) nhưng chưa bắt đầu nhận dòng (công suất 0, ví dụ trước khi khởi động). Tuỳ ý, có thể gộp ASSIGNED vào CHARGING nếu không khác biệt.  
- **CHARGING**: Xe đang được cấp điện (công suất >0).  
- **COMPLETED**: Xe đã đạt SOC mục tiêu (năng lượng nạp đủ) nhưng chưa được gỡ cổng hoặc chưa rời. Ở trạng thái này, công suất sẽ giảm về 0 và chờ rời.  
- **DEPARTED**: Xe đã rời trạm sau khi hoàn thành. Kết thúc phiên.  
- **DEPARTED_EARLY**: Xe rời trước khi đạt mục tiêu (không hoàn thành). Giá trị này để ghi nhận kết quả hỏng, cũng ở trạng thái kết thúc.  

Trạng thái **FAULTED** (Cọc hỏng) có thể thêm nếu mô phỏng lỗi thiết bị; **PAUSED** nếu tạm dừng sạc (AC). Trong MVP, ta bỏ qua các ngoại lệ phức tạp. Khi chuyển trạng thái: ví dụ, khi `energy_delivered >= needed`, sang COMPLETED. Khi `current_time >= departure_time` và chưa COMPLETED, sang DEPARTED_EARLY hoặc DEPARTED tuỳ đã đạt mục tiêu hay chưa. Từ COMPLETED → DEPARTED khi xe thực sự rời.  

Máy trạng thái này đảm bảo không có xe nào vừa CHARGING vừa trong hàng đợi, không có một xe ở hai cổng, và công suất chỉ cấp cho xe ở trạng thái CHARGING.  

## 6. Biến quyết định, ràng buộc và hàm mục tiêu  

### Biến quyết định  
Xác định các biến mà thuật toán tối ưu cần chọn:  
- **x_i** = công suất cấp cho xe i tại bước thời gian hiện tại (kW, liên tục giữa 0 và công suất tối đa).  
- Có thể mở rộng sang lịch thời gian tương lai (rolling horizon), nhưng MVP chỉ quyết định cho thời điểm hiện tại (mỗi 5 phút).  
- Biến rời hàng: Về cơ bản Queue Manager chọn một tập EV từ hàng để đưa vào bộ gán cổng; do EVSE nhiều (6 cổng), có thể xem là luôn gán hết 6 nếu có ≥6 xe trong hàng, nên biến này đơn giản là “có bao nhiêu xe được bãi bỏ khỏi queue”. Ở đây, giả sử sau khi Simulator phát hiện cổng trống, QueueMgr sẽ gán ngay (quyết định đơn giản).  

### Ràng buộc chính  
- **Tổng công suất không vượt trạm**: $\sum_{i\in{\rm active}} x_i \le 120\ \rm kW$. (Giới hạn vận hành đỉnh trạm).  
- **Giới hạn xe**: $0 \le x_i \le P^{max}_i$ (Pmax thường 30 kW nếu DC30kW).  
- **Giới hạn cổng**: Với mỗi EVSE/cổng, chỉ có một xe; do đó biến cấp trên EVSE độc lập, không phân bổ cùng một EVSE cho 2 xe. (Mô hình mỗi xe i đã có riêng EVSE, không gắn biến ràng buộc phân chia).  
- **Xuyên thời gian**: Xe chưa đến không có biến. Xe đã hoàn thành (COMPLETED) không tiếp tục nhận x_i>0 (x_i=0). Xe đã rời (DEPARTED) thì biến i không xuất hiện nữa.  
- **Xe không rời (Đang sạc)**: x_i ≥ 0; nếu xe không thể tiếp tục (hoàn thành hoặc fault), biến tự động 0.  
- **Xe chiếm slot mà không xạc**: Không cho vào bài toán (nếu EV đã COMPLETED thì x=0 và cổng sẵn sàng).  

Mô hình còn có thể thêm ràng buộc tùy chọn (ví dụ không cho thay đổi gán cổng giữa phiên sạc, hoặc hạn chế độ dao động công suất giữa 2 bước nếu cần), nhưng **MVP chỉ xét các ràng buộc cơ bản trên**.

### Hàm mục tiêu  
Ưu tiên chính của đề tài: **giảm thiểu năng lượng chưa được nạp cho xe khi tới hạn** (equivalently, tăng tỷ lệ hoàn thành). Có hai dạng mô hình công thức thường gặp:

- **Tối đa hóa số xe hoàn thành**: Ví dụ objective $\max \sum_{i} \mathbf{1}\{ \text{xe }i\text{ hoàn thành}\}$ (nhị phân). Tuy nhiên, cách này thường phức tạp (mixture integer) và có xu hướng “hy sinh xe nặng” để đảm bảo xe gần hoàn thành xong. Không dùng đơn thuần.  

- **Tối đa hóa tổng năng lượng cấp phát (tương đương tối thiểu thiệt hại)**: $\max \sum_i E_{delivered,i}$ hoặc $\min \sum_i (E_{needed,i} - E_{delivered,i})$. Cách này đảm bảo tổng càng nhiều càng tốt, nhưng có thể thiên về xe yêu cầu nhiều.  

Đề xuất cho MVP: **Minimize tổng năng lượng thiếu hụt ở thời điểm các xe rời**. Trong thực tế, vì mô hình trực tuyến từng bước, chúng ta tối đa hóa tổng năng lượng cấp cho các xe đang sạc tại mỗi bước (hoặc tính qua horizon ngắn) dưới các ràng buộc. Ví dụ, dùng LP:

```
Maximize:   \sum_{i \in \text{active}} x_i 
Subject to: \sum_i x_i \le 120,
            0 \le x_i \le P^{max}_i \,.
```

Interpretation: mục tiêu chính là cấp nhiều điện nhất có thể (giảm deficit tổng). Công bằng (không để một xe bỏ đói) có thể được xử lý bằng **ràng buộc bổ sung** hoặc trọng số: ví dụ thêm biến slack w_i cho mỗi xe thiếu, và minimize ∑w_i lớn, hoặc giới hạn mỗi xe phải có ít nhất y% năng lượng đến hạn. Tuy nhiên, để đơn giản, ta sử dụng mục tiêu tuyến tính trên x_i và có thể thêm **trọng số ưu tiên** w_i cho mỗi xe (ví dụ w_i tương ứng độ gấp của deadline hoặc nhu cầu còn lại) để cân bằng.  

Ví dụ chính thức: $$ \max_{x_i} \sum_i w_i\,x_i $$  
với $w_i = 1$ đơn giản hoặc $w_i = \frac{1}{\text{laxity}_i}$ (tăng trọng số xe khẩn cấp). Hay dùng $w_i = E_{needed,i}$ để ưu tiên xe thiếu nhiều. Để tránh giải thuật chỉ chăm xe lớn, có thể chuẩn hóa. Quan trọng là chốt mục tiêu nào: ở đây ta chọn **giảm thiểu năng lượng thiếu hụt** (tương đương tối đa năng lượng phân bổ) làm mục tiêu chính, cùng với ưu tiên deadline làm mục tiêu phụ. Không dùng công thức nhị phân hoàn thành trực tiếp vì LP đơn giản hơn.  

**Ràng buộc an toàn (hard)**: Không bao giờ vượt 120 kW; không ai nhận >30 kW (theo thiết bị); không cấp cho xe không ở trạng thái sạc; (Giả định: không ngắt giữa giờ cho xe, nên gán x mới mỗi bước).  

Kết thúc phần này: Quyết định chốt hàm mục tiêu thành LP tuyến tính: **tối đa hóa tổng điện năng cấp phát $\sum x_i$**, với các trọng số ưu tiên deadline nếu cần (ví dụ $w_i = 1$ ban đầu). Nội dung còn mở: có thể điều chỉnh trọng số để test hiệu quả. Xác minh bằng thí nghiệm: so sánh LP với heuristic để đảm bảo KPI mong đợi (tỷ lệ xe hoàn thành cao).

## 7. So sánh các phương án thuật toán

### A. Quản lý hàng chờ (Queue Management)  
Một số chính sách điển hình (tất cả chịu phụ thuộc khả năng sẵn có cổng):  

- **FCFS (First-Come-First-Served)**: Xe nào đến trước, vào trước. *Ưu:* Đơn giản, dễ hiểu. *Nhược:* Có thể dẫn đến trôi deadline nếu xe đến trước chiếm chỗ lâu; không linh hoạt theo tình huống. *Cần dữ liệu:* Không cần (chỉ thứ tự thời gian).  

- **EDF (Earliest Deadline First)**: Ưu tiên xe có thời hạn rời sớm nhất. *Ưu:* Hướng đến phục vụ xe khẩn cấp. *Nhược:* Những xe đến sớm nhưng có deadline trễ có thể chờ lâu (không quá bad nếu vẫn trong thời gian chờ cho phép). *Dữ liệu:* Cần biết giờ rời.  

- **LLF (Least Laxity First)**: Ưu tiên xe có “laxity” nhỏ (deadline - thời gian cần để nạp). *Ưu:* Cân deadline và nhu cầu (LLF được chứng minh hiệu quả trong nhiều tài liệu). *Nhược:* Cần tính toán thường xuyên (công thức phức tạp hơn). *Dữ liệu:* Cần năng lượng cần, dự đoán thời gian nạp.  

- **Năng lượng thiếu nhiều**: Ưu tiên xe còn thiếu nhiều năng lượng hơn. *Ưu:* Giúp các xe lớn không bị quá nhiều thiệt hại. *Nhược:* Bỏ qua deadline (xe thiếu ít nhưng sắp rời có thể lỡ).  

- **Kết hợp (Score)**: Tính điểm ưu tiên như $score_i = \alpha \frac{1}{deadline_i} + \beta \frac{E_{needed,i}}{capacity_i} + \gamma \cdot \text{aging}_i$. *Ưu:* Có thể cân các yếu tố. *Nhược:* Phải điều chỉnh hệ số, phức tạp thử nghiệm.  

- **Tăng ưu tiên theo thời gian** (Aging): Tránh ngôi saove (starvation) cho FCFS/EDF; xe ở lâu tự tăng độ ưu tiên.  

**Đánh giá các tiêu chí:**  

| Phương pháp            | Phù hợp   | Độ khó  | Thời gian chạy | Giải thích  | Kiểm thử  | Dữ liệu phụ thuộc | Phù hợp 2–4 tuần |
|------------------------|-----------|---------|---------------|-------------|-----------|------------------|-----------------|
| FCFS                   | Thấp       | Rất dễ  | O(n) đơn giản  | Rõ ràng, dễ giải thích.  | Đơn giản (sắp xếp theo thời). | –                | Có (baseline)   |
| EDF                    | Trung bình | Dễ      | O(n log n)     | Ưu tiên deadline, ít cấu hình. | Kiểm thử giới hạn thời điểm. | Cần biết giờ rời. | Có (baseline)   |
| LLF/sLLF               | Cao        | Trung bình | O(n log n)   | Hiệu suất tốt, cải thiện feasibility. | Cần kiểm định độ khả thi. | Cần bwd time.   | Thử (phụ)       |
| Năng lượng-needed      | Thấp       | Dễ      | O(n)          | Ưu xe to, nhưng dễ bỏ xe gấp deadline. | So sánh tổng nạp.         | Cần SOC, yêu cầu. | Không cần ưu tiên |
| Score kết hợp         | Cao        | Khó      | O(n)         | Linh hoạt, nhưng cần định chuẩn alpha/beta. | Khó tune.       | Nhiều tham số.     | Phụ mở rộng   |

**Gợi ý cuối:** Hai baseline đơn giản là **FCFS** và **EDF** (kết hợp FCFS+EqualShare công suất). Thuật toán chính có thể là **LLF phiên bản đơn giản** (ví dụ sLLF với aging), vì nó cân bằng tốt độ khả thi. Thuật toán dự phòng (fallback) là **FCFS cùng heuristic ưu tiên deadline** nếu LP lỗi. Hai baseline và một fallback là đủ cho MVP.

> **Cảnh báo mâu thuẫn — DR-10 đến DR-13:** Phần này đề xuất LLF/sLLF làm thuật toán chính, trong khi phần tóm tắt và phần phân bổ công suất chọn LP. Tập baseline, thuật toán chính, fallback và hàm mục tiêu phải được thống nhất trước khi có thể chuyển các quyết định liên quan sang `APPROVED`.

### B. Phân bổ công suất (Power Allocation)  
Các phương án cơ bản:  

- **Max-first (Sequential full)**: Sắp xe theo ưu tiên, rồi cấp cho xe đầu tối đa 30 kW, sau đó xe tiếp theo, cho tới hết 120 kW. *Ưu:* Thích hợp nếu muốn hoàn thành càng nhiều xe như lần lượt. *Nhược:* Nhiều xe có thể nhận rất thấp (starvation). *Giải thích:* Rõ ràng, cho xe ưu tiên xong hẵn.  

- **Equal-Share**: Chia đều 120 kW cho tất cả xe đang sạc (hoặc tùy số lượng). *Ưu:* Công bằng, đơn giản. *Nhược:* Xe to có thể hoàn thành chậm. *Dễ làm:* Đơn giản nhân chia.  

- **Proportional**: Chia theo tỷ lệ nhu cầu (ví dụ cấp $x_i = 120 * E_{needed,i} / \sum E_{needed}$). *Ưu:* Tương ứng với yêu cầu hiện tại. *Nhược:* Cần cập nhật liên tục; xe nhỏ vẫn có thể bị thiếu.  

- **Heuristic độ khẩn cấp**: Ví dụ LLF: tính laxity hoặc điểm ưu tiên, xếp theo thứ tự, sau đó chia công suất theo thứ tự (số kW cố định hoặc tăng dần). *Ưu:* Cân deadline. *Nhược:* Tính toán thêm.  

- **Quy hoạch tuyến tính (LP)**: Xây LP tối đa hóa ∑x_i với ràng buộc. Kết quả tối ưu (ít nhất phí tổn nếu nghịch lý). *Ưu:* Lý thuyết tối ưu trong phạm vi quy hoạch. *Nhược:* Cần solver, khả thi nếu cỡ nhỏ. *Thời gian:* Nhanh (LP nhỏ).  

- **Quy hoạch toàn phương (QP)**: Ví dụ tối ưu công bằng, minimize variance v.v. *Ưu:* tăng công bằng. *Nhược:* triển khai phức tạp hơn LP.  

- **MILP**: Ví dụ đưa biến nhị phân – ngoài phạm vi MVP.  

- **MPC (Model Predictive)**: Xem trước nhiều bước, tối ưu theo dự báo. *Phức tạp, đủ hơn phạm vi.***  

- **Học tăng cường (RL)**: Đầu hàng thời gian, không phù hợp 2-4 tuần.  

**So sánh sơ bộ** (theo các tiêu chí):  

| Phương pháp           | Phù hợp         | Độ khó        | Thời gian chạy | Giải thích    | Kiểm thử           | Dữ liệu   | 2–4 tuần  |
|-----------------------|-----------------|---------------|---------------|---------------|--------------------|-----------|-----------|
| Max-first (FCFS)      | Thấp (gây bỏ sót)| Rất dễ        | O(n)          | Đơn giản nhất  | Đơn giản           | –         | Baseline |
| Equal-Share           | Trung bình      | Dễ            | O(n)          | Công bằng      | Đơn giản           | –         | Baseline |
| Heuristic (điểm ưu tiên) | Cao          | Trung bình    | O(n log n)    | Ưu deadline   | Kiểm thử heuristic | Cần SOC   | Dự phòng |
| LP (Linear Program)   | Cao             | Trung bình-khá | O(n^3?)       | Tối ưu (min unmet)| Kiểm tra giải pháp | –         | Chính   |
| QP                    | Cao             | Khó hơn LP    | Chậm          | Công bằng      | Khó kiểm         | –         | Bỏ     |
| MPC/MILP/RL           | Rất cao         | Rất khó       | Rất chậm      | Tối ưu cao     | Quá phức tạp      | Rất nhiều | Bỏ     |

**Kết luận:** Chọn **LP tuyến tính** làm thuật toán chính (cap nhat từng bước) do hiệu quả cao và dễ hiểu; hai baseline như trên (Max-first & Equal-Share); heuristic ưu tiên deadline làm **fallback** khi LP gặp vấn đề (có thể solver lỗi, hoặc để so sánh). Không dùng MPC hay RL trong MVP.  

## 8. Kiến trúc và công nghệ  

### Lựa chọn công nghệ  
- **Ngôn ngữ cho backend/simulator:** Python (nhiều thư viện LP/opt, cộng đồng AI, dễ dùng cho nhóm), hoặc Go (hiệu năng, nhưng ít thư viện EV). Chọn **Python** (CVXPY, FastAPI, v.v.).  
- **Web framework (API server):** FastAPI (mã Python, speed, tự sinh docs) hoặc Flask. FastAPI hỗ trợ Async, schema tốt. Chọn **FastAPI**.  
- **Giao diện (Dashboard):** React (JS/TS mạnh, linh hoạt) hoặc Streamlit (python-based nhanh). Streamlit viết nhanh nhưng UI hạn chế. Giả định nhóm có kỹ năng cơ bản web: sử dụng **React** cho UI chính (có thể tận dụng chart libs), và Streamlit / Plotly để hiển thị sơ bộ.  
- **Cơ sở dữ liệu:** SQLite (file, đủ nhỏ, dễ) vs PostgreSQL (server). 4 người, dữ liệu không lớn, chọn **SQLite** để đơn giản cài đặt.  
- **Cập nhật giao diện:** Polling định kỳ (dễ code) hoặc WebSocket (phức tạp). Polling đủ trong MVP (ví dụ mỗi 5s).  

> **Cảnh báo chưa phê duyệt — DR-15:** React, SQLite và polling đang được mô tả như lựa chọn triển khai nhưng chưa có bằng chứng nhu cầu hoặc phê duyệt. Không triển khai các lựa chọn này chỉ dựa trên phần nghiên cứu này.
- **Solver LP:** CVXPY (DSL nhanh cho LP, dependency nhẹ) hoặc OR-Tools (không chuyên LP) hoặc SciPy. CVXPY thuận tiện để viết LP. Chọn **CVXPY**.  
- **Framework Agent:** Không cần phần mềm đặc biệt – Agent đơn giản gọi API Tools và LLM. Có thể tự cài (ví dụ sử dụng OpenAI API). Không dùng framework agent như Langchain để tối giản.  
- **Docker:** Có thể containerize, nhưng không cần thiết giai đoạn 1.  

### Kiến trúc đề xuất  
- **Kiến trúc tổng quan:** Backend Python (FastAPI) gồm các module trên, kết nối SQLite. Frontend React/JS giao tiếp REST. Mỗi request API trả JSON. Agent Orchestrator chạy riêng, cũng gọi API.  
- **Luồng dữ liệu:** Simulator tạo `StationSnapshot` (lưu DB). Agent khi cần gọi API như `/status`, `/queue`, `/alert`, nhận dữ liệu JSON. Lựa chọn thuật toán HPC chạy trong `PowerAllocator` qua CVXPY.  
- **Luồng gọi:**   
  - Thời gian tiến, **Simulator** (hoặc ExperimentRunner) sẽ gọi QueueMgr → Assignment → PowerAlloc → Validator lần lượt.  
  - **Agent** nhận input từ người (via chat), gọi các **Tool** (FastAPI endpoints) tương ứng (ví dụ `/get_queue`, `/check_deadline`, `/set_priority`). Tools chỉ đọc DB.  
  - **Human Approval**: nếu Agent yêu cầu ưu tiên, tạo record ApprovalRequest; UI hiển thị, NV bấm approve, rồi thông tin đó dùng để sửa chiến lược (ví dụ boost priority).  
- **Component Diagram (Mermaid):**  

```mermaid
flowchart LR
    subgraph Người sử dụng
      U[Người vận hành]
    end
    U-- interacts -->Web[Dashboard (React)]
    Web-- REST/API -->API[FastAPI Server]
    API-- DB -->DB[(SQLite)]
    API-- calls -->Simulator
    Simulator-- calls -->QueueMgr
    Simulator-- calls -->Assign
    Simulator-- calls -->Allocator
    Simulator-- calls -->Validator
    Simulator-- calls -->Metrics
    API-- endpoints -->Agent[AI Agent (LLM)]
    Agent-- invokes -->ToolStatus[Tool: GetStatus]
    Agent-- invokes -->ToolAlert[Tool: CheckAlerts]
    Agent-- invokes -->ToolExplain[Tool: ExplainDecisions]
    Agent-- invokes -->ToolScenario[Tool: SimulateScenario]
    API-- provides data -->Agent
```

- **Flow** (thời gian):  
  - Scheduler (có thể script hoặc cron) gọi Simulator mỗi 5 phút.  
  - Simulator cập nhật snapshot DB.  
  - Dashboard (React) hỏi API `/snapshot` mỗi vài giây để cập nhật hiển thị.  
  - Agent chat khi được gọi, gọi API tool, nhận JSON, xử lý, trả JSON cho UI.  
- **Module và giao diện**: Mỗi module Python có lớp chính (ví dụ `Simulator.run_step()`, `QueueManager.select_vehicle()`, `PowerAllocator.solve()`, v.v.), và các REST endpoint (FastAPI route) để truy vấn hoặc kích hoạt (ví dụ `/assign`, `/allocate`, `/status`, `/metrics`). API design cần rõ: ví dụ  
  - `GET /api/status` → toàn bộ trạng thái trạm.  
  - `POST /api/allocate` → trigger power allocation cho bước.  
  - `GET /api/alerts` → các cảnh báo tồn tại.  
  - `POST /api/approve` → tiếp nhận phê duyệt.  

Cấu trúc thư mục gợi ý (Python):  
```
project/
│
├── simulator/            # Mô phỏng và logic tính toán
│   ├── scenario_generator.py
│   ├── simulator.py
│   ├── queue_manager.py
│   ├── assignment.py
│   ├── power_allocator.py
│   ├── validator.py
│   └── metrics.py
│
├── agent/                # Agent and tools
│   ├── orchestrator.py
│   ├── tools.py
│   └── llm_interface.py
│
├── api/                  # FastAPI routes
│   ├── main.py
│   └── routes/           # e.g., status.py, allocate.py, ...
│
├── experiments/          # Chạy thí nghiệm, so sánh
├── web/                  # Frontend code (React)
│
└── tests/                # Unit tests
    ├── test_simulator.py
    ├── test_queue.py
    └── ...
```  

## 9. Đặc tả module  

1. **Scenario Generator**  
   - *Trách nhiệm:* Tạo chuỗi sự kiện xe đến.  
   - *Đầu vào:* Định nghĩa kịch bản (thông số phân bố, seed).  
   - *Đầu ra:* JSON list các `ChargingRequest`.  
   - *Hàm chính:* `generate_arrivals(T_start, T_end)`.  
   - *Dữ liệu lưu:* Cảng cho các session thử nghiệm.  
   - *Test case:* Sinh đủ xe, SOC hợp lệ.  
   - *Done:* Có thể giả lập kịch bản đơn giản (ví dụ 10 xe đến phân phối đều trong 1h).  

2. **Simulator**  
   - *Trách nhiệm:* Chạy vòng lặp mô phỏng trạm mỗi step Δt.  
   - *Input/Output:* Đọc `ChargingRequest` mới, trạng thái cổng, hàng chờ; gọi QueueMgr và PowerAlloc; cập nhật `StationSnapshot`.  
   - *Lớp chính:* `Simulator.run_step(current_time)`.  
   - *Dữ liệu lưu:* Ghi vào `Snapshot` DB, cập nhật `ChargingSession`.  
   - *Test:* Thử luồng: có xe đến, chuyển vào queue, gán, cấp điện, rời.  
   - *Done:* Mô phỏng end-to-end cho ít nhất 5 bước.  

3. **Queue Manager**  
   - *Trách nhiệm:* Quản lý queue, chọn xe đưa vào sạc.  
   - *API:* `QueueManager.add_to_queue(chargingRequest)`, `QueueManager.pop_next()`.  
   - *Lớp:* `QueueManager` với danh sách nội bộ.  
   - *Dữ liệu:* Queue hàng đợi (hoặc priority).  
   - *Test:* Dữ liệu queue đúng sau khi xe đến; khi gọi pop, ra xe đúng strategy.  
   - *Done:* FCFS và một điều kiện ưu tiên ví dụ.  

4. **Assignment Engine**  
   - *Trách nhiệm:* Gắn xe từ queue vào cổng sạc trống.  
   - *Function:* `assign_vehicles()`: lặp qua cổng trống, pop từ QueueManager.  
   - *Không tránh:* không giải quyết bài toán phức tạp (giả sử hết xe thì dừng).  
   - *Test:* Khi có xe & cổng trống, mỗi xe được gán đúng, status cập nhật.  
   - *Done:* Chạy cùng thời điểm Simulator để gán tự động.  

5. **Power Allocator**  
   - *Trách nhiệm:* Phân bổ 120 kW giữa các xe.  
   - *Function:* `allocate_power(list_of_sessions, time_step)`: trả dict {session: power}.  
   - *Lớp:* Có thể `PowerAllocator` với phương thức `solve()`.  
   - *Dữ liệu:* Dùng CVXPY để giải LP; đầu vào đọc từ `ChargingSession`.  
   - *Test:* Test với ví dụ đơn giản (nhiều xe, soạn bài toán nhỏ, so sánh output/LP model).  
   - *Done:* Trả kết quả hợp lệ (Tổng ≤120).  

6. **Constraint Validator**  
   - *Trách nhiệm:* Kiểm tra kết quả LP/trị số hợp lệ.  
   - *Function:* `validate(schedule)`: trả True/False.  
   - *Kiểm tra:* Tổng công suất, `x_i <= max_i`, trạng thái cổng.  
   - *Test:* Feed schedule vượt tổng, phải False.  
   - *Done:* Bật cảnh báo lỗi nếu cần fallback.  

7. **Metrics Engine**  
   - *Trách nhiệm:* Tính KPI sau mỗi bước hoặc khi kết thúc.  
   - *Chức năng:* `compute_metrics(all_sessions)`, trả e.g. `{"total_unmet":..., "percent_completed":...}`.  
   - *Test:* Với dữ liệu giả, kiểm tra tính đúng.  
   - *Done:* In ra số xe hoàn thành, năng lượng thiếu hụt, thời gian chờ TT, 95%.  

8. **Experiment Runner**  
   - *Trách nhiệm:* Chạy mô phỏng với nhiều cấu hình (baseline, đề xuất).  
   - *Function:* `run_experiments(configs, seeds)`.  
   - *Test:* Đảm bảo kết quả được lưu (CSV hoặc DB) để so sánh.  

9. **Agent Tools**  
   - *Trách nhiệm:* Định nghĩa API gọi từ Agent để lấy thông tin.  
   - *Ví dụ tool:* `get_station_status()`, `get_queue_status()`, `get_session_status(vehicle_id)`, `alert_deadline_risk()`, `explain_last_decision()`, `simulate_scenario(changes)`.  
   - *Đầu ra:* JSON: ví dụ list xe chờ, list xe sạc, power hiện tại, cảnh báo.  
   - *Test:* Mỗi tool chạy độc lập phải trả đúng format.  

10. **Agent Orchestrator**  
    - *Trách nhiệm:* Nhận prompt từ giao diện, gọi LLM, phân tách intent, gọi tool API, xử lý kết quả, gửi trả.  
    - *Function:* `handle_query(prompt)`.  
    - *Dữ liệu:* Có thể giữ `api_key` cho LLM, log history.  
    - *Test:* Đặt câu hỏi mẫu, xem liệu trả lời đúng dựa trên tool.  

11. **Dashboard (UI)**  
    - *Trách nhiệm:* Hiển thị số liệu (cổng trống, xe, biểu đồ lịch sử). Cho phép nhập ưu tiên/phê duyệt.  
    - *Thiết kế:* React, polling hoặc WebSocket.  
    - *Test:* Hiển thị đúng data từ API.  

12. **Human Approval Module**  
    - *Trách nhiệm:* Nhận yêu cầu ưu tiên từ Agent, hiển thị cho NV, nhận phản hồi.  
    - *Function:* API `POST /approve` & `GET /approvals`.  
    - *Test:* Sau approval, ảnh hưởng tới QueueManager (ví dụ bật cờ ưu tiên).  

Mỗi module trên cần **Test case đơn vị** (unit test) và tiêu chí hoàn thành (Ví dụ: “Queue Manager phải xử lý đúng 100 requests mẫu” hay “Simulator phải cho ra snapshot hợp lệ”).  

## 10. Pseudocode các quy trình chính  

1. **Simulator loop (single time step):**  
```python
def simulator_step(current_time):
    # 1. Nhập xe mới đến
    new_requests = ScenarioGen.get_arrivals_at(current_time)
    for req in new_requests:
        QueueManager.add_to_queue(req)
    
    # 2. Gán xe từ hàng chờ vào cổng
    while there is a free charger and not QueueManager.empty():
        vehicle = QueueManager.pop_next()  # theo thuật toán ưu tiên
        AssignmentEngine.assign_vehicle_to_free_charger(vehicle, current_time)
    
    # 3. Tính công suất
    active_sessions = list of sessions in CHARGING
    allocations = PowerAllocator.allocate_power(active_sessions, current_time)
    
    # 4. Kiểm tra ràng buộc
    if not Validator.validate(allocations):
        # fallback: gọi heuristic
        allocations = PowerAllocator.heuristic_allocate(active_sessions)
    
    # 5. Áp dụng công suất: cập nhật SOC
    for session in active_sessions:
        p = allocations[session.id]
        session.energy_delivered += p * (delta_t/60)  # nếu delta_t phút
        if session.energy_delivered >= session.energy_needed:
            session.status = COMPLETED
    
    # 6. Xe rời/hóa đơn
    for session in active_sessions:
        if current_time >= session.departure_time:
            if session.status != COMPLETED:
                session.status = DEPARTED_EARLY
            else:
                session.status = DEPARTED
            free the charger (mark EVSE AVAILABLE)
    
    # 7. Tạo snapshot
    Snapshot.save(current_time, state_of_all_sessions, allocations)
    
    # 8. Cảnh báo deadline
    RiskDetector.check_alerts(current_time)
    
    # 9. Metrics thu thập
    MetricsEngine.compute(current_time, all_sessions)
```

2. **Xử lý xe đến:** (QueueManager)  
```python
def add_to_queue(request):
    queue.append(request)  # theo timestamp
```

3. **Chọn xe từ hàng chờ:**  
```python
def pop_next():
    if strategy == 'FCFS':
        return queue.pop_front()
    elif strategy == 'EDF':
        return queue.pop_min_by(lambda r: r.departure_time)
    elif strategy == 'LLF':
        # tính laxity = (deadline - current_time) - time_needed
        return queue.pop_min_by(lambda r: (r.departure_time - now) - r.remaining_time())
```

4. **Cập nhật SOC:** (đã làm trong step simulator).  

5. **Chạy solver (LP):**  
```python
def allocate_power(sessions, now):
    # Tạo biến x[i] cho mỗi session
    # Đặt ràng buộc sum x <= 120, 0 <= x <= 30
    # Mục tiêu: max sum(w_i * x[i])
    problem = cvxpy.Problem(
        cvxpy.Maximize(sum(w_i*x_i)),
        [sum(x_i) <= 120, x_i >= 0, x_i <= session.max_power]
    )
    solution = problem.solve()
    return {session: x_i.value}
```

6. **Validator check:**  
```python
def validate(alloc):
    if sum(alloc.values()) > 120+1e-6: return False
    for session,p in alloc.items():
        if p < -1e-6 or p > session.max_power + 1e-6: return False
    return True
```

7. **Sinh cảnh báo deadline:**  
```python
def check_alerts(now):
    for session in CHARGING:
        time_left = session.departure_time - now
        energy_left = session.energy_needed - session.energy_delivered
        if time_left < 0.001: continue
        if energy_left / session.vehicle.max_charging_rate > time_left + epsilon:
            alerts.create(session.id, 'DEADLINE_RISK')
```

8. **Luồng Agent giải thích:**  
```python
def agent_query_flow(prompt):
    instruction = parse_user_request(prompt)
    if instruction == 'why_not_full(A)':
        status = api.get_connector_status(A)
        return f"Xe A đang nhận {status.power} kW vì {status.reason}"
    elif instruction == 'who_highest_priority':
        queue = api.get_queue()
        top = pick_max(queue, key=lambda r: r.priority)
        return f"Xe {top.id} có độ ưu tiên cao nhất"
    # ... tương tự cho các tool
```

9. **Luồng phê duyệt ưu tiên:**  
```python
# Agent đề xuất ưu tiên xe A
agent → tool_create_priority_request(vehicle=A)
# Human nhận yêu cầu, phê duyệt
UI gọi API POST /approve {"vehicle_id": A, "approved": true}
# Hệ thống nhận phê duyệt:
QueueManager.set_priority(A, high_value)
# Thay đổi có hiệu lực cho các bước tiếp theo
```

## 11. Kế hoạch triển khai và phân công (4 tuần)  

**Tuần 1 – Xác định cơ bản (Phạm vi & Mô hình):**  
- *Mục tiêu:* Chốt cấu hình (6x30kW, 120kW limit, công nghệ); thiết kế mô hình dữ liệu và trạng thái.  
- *Công việc:*  
  - M1: Chốt phương án (cấu hình trạm, thuật toán) – bàn với nhóm (Trách nhiệm tất cả).  
  - M2: Thiết kế database schema, state machine – Member 1.  
  - M3: Thiết lập kho mã (git), cấu trúc thư mục – Member 3.  
  - M4: Viết **Simulator** cơ bản: xử lý step không queue (chỉ mô phỏng xe đến→cắm vào cổng nếu trống) – Member 1 & 2.  
  - M5: Xây **QueueManager** đơn giản (FCFS) – Member 2.  
  - M6: Tạo **API cơ bản** (FastAPI) và Docker container dev – Member 3.  
- *Sản phẩm:* Đặc tả ĐT (5–7 trang) có sơ đồ và DB schema; Simulator + QueueManager chạy đc end-to-end ở mức đơn giản (xe đến → sạc → rời, log text).  
- *Người phụ trách:*  
  - Chốt Đề tài (Toàn nhóm)  
  - Database/State (Member1)  
  - Queue logic (Member2)  
  - Mã nguồn + CI (Member3)  
  - Mocks/Test (Member4 hỗ trợ)  
- *Điều kiện chuyển tiếp:* Mô phỏng cơ bản hoạt động (ví dụ chạy 10 bước thu được log hợp lý).  
- *Rủi ro và dự phòng:* Nếu gặp trục trặc DB, dùng SQLite file ban đầu; nếu xong sớm, Member4 bắt đầu viết Dashboard/metrics đơn giản.

**Tuần 2 – Baseline & Metrics:**  
- *Mục tiêu:* Thiết lập 2 thuật toán baseline và đo KPI, hoàn thiện Simulator.  
- *Công việc:*  
  - M7: Triển khai **PowerAllocator baseline**: FCFS+MaxPower và FCFS+EqualShare – Member2.  
  - M8: Tích hợp với Simulator (Simulator gọi Allocator) – Member1.  
  - M9: **MetricsEngine**: tính tổng unmet, % hoàn thành, thời gian chờ – Member4.  
  - M10: **ExperimentRunner**: chạy so sánh baselines với ít scenario, xuất báo cáo – Member4.  
  - M11: Hoàn thiện **Validator** (kiểm tra limit) – Member2.  
  - M12: **Giao diện API**: cung cấp data snapshot, queue, metrics – Member3.  
- *Sản phẩm:* Thí nghiệm đầu tiên: Compare FCFS+Max vs FCFS+Equal trên 3 kịch bản, có biểu đồ KPI. Code và tests cho các module baseline.  
- *Phụ trách:*  
  - Allocators & Baseline (Member2)  
  - Metrics/Experiment (Member4)  
  - Simulator tích hợp (Member1)  
  - API endpoints (Member3)  
- *Chuyển tiếp:* Có thể chạy simulation end-to-end với 2 mode khác nhau, và lưu kết quả. Báo cáo nội bộ (bảng KPI).  
- *Rủi ro:* Solver LP lỗi – tạm thời bỏ sang tuần 3, dùng fallback. Thử nghiệm ít scenario nếu thiếu thời gian.

**Tuần 3 – Hoàn thiện Solver & Validator:**  
- *Mục tiêu:* Thêm thuật toán LP chính, hoàn thiện validator, chạy so sánh.  
- *Công việc:*  
  - M13: Triển khai **PowerAllocator (LP)** (CVXPY) – Member1.  
  - M14: Thử nghiệm, debug LP; nếu lỗi, fallback heuristic – Member1/2.  
  - M15: Test so sánh LP vs baseline (Metrics) – Member4.  
  - M16: **Queue Manager nâng cao**: thêm EDF hoặc LLF (thuật toán ưu tiên) – Member2.  
  - M17: Tối ưu code Simulator (đóng băng tính năng), thêm xử lý xe, snapshot.  
  - M18: **AI Agent Tools API**: triển khai endpoints (status, alerts) – Member3.  
- *Sản phẩm:* Mô phỏng hoàn chỉnh 1 kịch bản với thuật toán LP, so sánh với baseline; các module đã ổn định.  
- *Phụ trách:*  
  - LP Allocator (Member1)  
  - Queue nâng cao (Member2)  
  - API tools (Member3)  
  - Kiểm thử (Member4)  
- *Chuyển tiếp:* Mọi chức năng chính (Simulator, thuật toán, API) hoạt động ổn định. Document code cơ bản.  
- *Rủi ro:* LP quá chậm – chuyển sang QP hoặc heuristic; không kịp làm LLF, dùng EDF.

**Tuần 4 – Agent & Dashboard, Tích hợp:**  
- *Mục tiêu:* Xây dựng AI Agent (cơ bản), dashboard/UX, thí nghiệm hoàn chỉnh, báo cáo.  
- *Công việc:*  
  - M19: Xây dựng **Agent Orchestrator** (nhận query, gọi tools) – Member3.  
  - M20: Cài đặt LLM (OpenAI) và viết 5+ **Agent Tools** (ví dụ: `/get_queue`, `/get_session`, `/alert_deadlines`) – Member3.  
  - M21: **Giao diện Dashboard** (React): hiển thị trạng thái (hiện số cổng, queue) – Member4.  
  - M22: **Human Approval UI**: button approve yêu cầu ưu tiên – Member4.  
  - M23: Tích hợp toàn hệ: Agent nói chuyện UI (có thể Web UI chat), dashboard kết nối API. – Member4.  
  - M24: **Chạy thí nghiệm chính thức**: 5 kịch bản, 5 seed; thu thập KPIs; so sánh thuật toán + Agent; vẽ biểu đồ – Member2/4.  
  - M25: Soạn **báo cáo** (các phần trên) và chuẩn bị demo – tất cả.  
- *Sản phẩm:* Hệ thống chạy demo: Agent chat, UI dashboard, hoàn thành các kịch bản thử nghiệm; báo cáo viết xong.  
- *Phụ trách:*  
  - Agent & công cụ (Member3)  
  - Dashboard/Phê duyệt (Member4)  
  - Thí nghiệm (Member2 & 4)  
  - Tổng hợp báo cáo (đều)  
- *Chuyển tiếp:* Hệ thống “end-to-end”: Agent trả lời đúng, dashboard hiển thị, thí nghiệm đủ dữ liệu.  
- *Rủi ro:* Trễ Agent – tập trung hoàn thiện thuật toán; Thiếu UI – có thể thay bằng console logs; Báo cáo chậm – chia đều viết.

**Phân công RACI (Responsible, Accountable, Consulted, Informed)**:  

| Task                     | Member1 (Backend) | Member2 (Algo) | Member3 (API/Agent) | Member4 (UI/Exp) |
|--------------------------|-------------------|----------------|---------------------|------------------|
| Chốt thiết kế            | C                 | C              | C                   | C                |
| DB Schema / State       | R/A               | C              | C                   | I                |
| Simulator core           | R/A               | C              | I                   | I                |
| Queue Manager           | I                 | R/A            | I                   | I                |
| Assignment Engine       | I                 | R/A            | I                   | I                |
| Power Alloc LP         | R/A               | C              | I                   | I                |
| Power Alloc baseline   | I                 | R/A            | I                   | I                |
| Validator               | I                 | R/A            | I                   | I                |
| Metrics/Experiment       | I                 | C              | I                   | R/A              |
| API Endpoints            | I                 | I              | R/A                 | I                |
| Agent Tools/Orch        | I                 | I              | R/A                 | I                |
| Dashboard UI            | I                 | I              | I                   | R/A              |
| Human Approval UI      | I                 | I              | I                   | R/A              |
| Kịch bản thử nghiệm     | I                 | I              | I                   | R/A              |
| Viết báo cáo            | C (content)      | C              | C                   | R/A              |

Ước lượng (person-days):  
- Member1: 10p (Simulator) + 8p (LP) + 4p (API) + 4p (reports) = ~26.  
- Member2: 8p (Queue/Assign) + 10p (algos baseline + LLF) + 4p (Metrics) + 4p (thí nghiệm) = ~26.  
- Member3: 8p (API) + 8p (Agent) + 4p (tools) + 4p (reports) = ~24.  
- Member4: 6p (UI/Approval) + 6p (Metrics/Exp) + 4p (Dashboard integration) + 4p (docs) = ~20.  
Tổng ~96 person-day, tương đương 4 người × 24 ngày = 4 tuần.  

- **Phụ thuộc chính:** LP cần xong mới tích hợp solver, queue phải hoàn thành để test power allocator.  
- **Mốc tích hợp:** Mỗi cuối tuần tích hợp hết chức năng đã làm (tổng hợp code, chạy demo).  
- **Tiêu chí hoàn thành chung:** Mỗi module phải có test đơn vị và ví dụ chạy ổn định. Toàn bộ hệ chạy lưu trữ được trạng thái và Agent không hỏi dữ liệu cũ (dùng snapshot id).  

**Quy tắc làm việc chung:**  
- Mỗi commit code phải qua **pull request** review tối thiểu 1 bạn khác.  
- Nên viết unit test cho các hàm quan trọng (VD: queue, LP solver, update SOC).  
- Đóng băng tính năng: nếu gặp chậm trễ, bỏ bớt UI phức, dùng output console.  
- Gặp module chậm: nhanh chuyển sang phương án dự phòng (VD: LP lỗi thì heuristic).  

### Kế hoạch **phạm vi tối thiểu (2 tuần)**  
Với thời gian hạn chế, chỉ tập trung: Simulator cơ bản + Queue + 2 thuật toán baseline + kịch bản test mẫu. Cụ thể:  
- *Tuần 1 (2w scope)*: Quyết định (6x30,120kW), model dữ liệu, simulator với hàng chờ, baseline1 và baseline2, chạy 1 kịch bản. (Member1+2+3 chia).  
- *Tuần 2*: Metrics cơ bản, 2 baseline + 1 fallback, báo cáo ngắn demo (giới hạn dự án). (Member4 tham gia để test).  
Các phần khác (Agent, UI, LP, thí nghiệm mở rộng) là “nên có nếu được” nhưng không bắt buộc.  

## 12. Thí nghiệm và đánh giá  

**Kịch bản kiểm thử tối thiểu:**  
- **Ít xe, công suất dư:** Ví dụ 3 xe, tổng nhu cầu <120 kW. Kiểm tra mọi xe hoàn thành, không queue.  
- **Nhiều xe > số cổng:** Ví dụ 10 xe liên tục đến, chỉ 6 cổng. Kiểm tra queue và xả lượt.  
- **Tổng nhu cầu vượt nguồn:** nhiều xe cùng thời điểm, tổng yêu cầu >120 kW (kiểm thử chia phân bổ).  
- **Deadline khác nhau:** Xe có giờ rời sát (cần ưu tiên) và xa (có thể chậm), xem EDF vs FCFS.  
- **Công suất nhận khác nhau:** giả lập 2 xe DC30kW và 1 xe AC10kW (MVP có thể bỏ AC, nhưng test đa năng lực).  
- **Xe gần không thể hoàn thành:** Ví dụ xe phải 100kWh/1h (không thể) kiểm tra cảnh báo.  
- **Xe rời sớm:** Một số xe đột ngột rời (DEPARTED_EARLY).  
- **Sạc lỗi:** (nếu có) Cổng hỏng trong quá trình. (MVP có thể giả bộ).  
- **Thay đổi giới hạn:** Chạy scenario, sau đó giảm limit từ 120→90, xem hệ phản ứng (bình thường Agent trả lời what-if).  
- **Ưu tiên thủ công:** Người vận hành chọn ưu tiên xe, xem kết quả phân bổ thay đổi.  

**So sánh ít nhất:**  
- Thuật toán **Baseline 1** vs **Baseline 2**.  
- **Thuật toán đề xuất (LP)**.  
- **Fallback heuristic**.  

**Metrics đánh giá:**  
- Số lần vượt giới hạn (nếu có).  
- **Tổng năng lượng thiếu hụt** (sum unmet energy).  
- **Tỷ lệ xe đạt mục tiêu** đúng hạn (% completed).  
- **Thời gian chờ trung bình và phân vị 95%**.  
- **Số xe được phục vụ (ra khỏi trạm)**.  
- **Mức sử dụng công suất trung bình** (utilization).  
- **Chỉ số công bằng** (ví dụ min/share).  
- **Thời gian chạy thuật toán** (để biết quick enough).  
- **Độ chính xác cảnh báo** (cảnh báo deadline có chính xác).  
- **Độ chính xác phản hồi Agent**: % thông tin Agent đưa ra trùng snapshot.  

Số lượng kịch bản: khoảng 5–10, kết hợp 2–3 seed mỗi kịch bản. (Ví dụ 5 kịch bản × 3 seed =15 thử nghiệm). Thí nghiệm sử dụng script (ExperimentRunner) tự động chạy và lưu.  

## 13. Đầu ra cuối cùng  

1. **Executive Summary** (<=2 trang) – phần Tóm tắt ở trên.  

2. **Bài toán và ví dụ minh họa** – phần 1 trên (dài ~2 trang).  

3. **Phân rã bài toán** – phần 2 (nêu 13 modules).  

4. **Nghiên cứu thực tế & khoảng trống** – trích dẫn OCPP (vai EVSE), mô tả V-Green/VinFast (dẫn V-Green DC30kW), ACN (mô phỏng).  

5. **Bảng quyết định khóa** – phần 3 (bảng).  

6. **Phạm vi trong/ngoài MVP** – tóm tắt (“sẽ làm hay không”) như trên (ví dụ “ACN-Sim, RL không cần trong MVP”).  

7. **Mô hình dữ liệu** – phần 4 (thực thể + quan hệ).  

8. **Máy trạng thái** – phần 5 (trình bày mô hình trạng thái và giải thích).  

9. **Mô hình toán** – biến, ràng buộc, mục tiêu (phần 6).  

10. **So sánh thuật toán** – phần 7 (bảng/điểm).  

11. **Phương án cuối cùng** – tóm lược: 6x30, LP chính, baselines, fallback (chọn 5c).  

12. **Kiến trúc hệ thống** – phần 8 (sơ đồ thành phần, flow).  

13. **Đặc tả module và API** – phần 9 (các bảng tóm tắt module).  

14. **Luồng thực hiện** – nối từ Simulator->Agent như mã Pseudocode (phần 10).  

15. **Kế hoạch 4 tuần** – phần 11 (bảng tuần/khối công việc).  

16. **Bản tối thiểu 2 tuần** – nhấn mạnh phần chính của 2 tuần.  

17. **Kế hoạch kiểm thử và thí nghiệm** – phần 12 (kịch bản, metrics).  

18. **Tiêu chí nghiệm thu** – ví dụ: “MVP: mô phỏng chạy ít nhất 1 kịch bản end-to-end, Agent trả lời đúng câu hỏi cơ bản.”  

19. **Rủi ro & phương án cắt giảm** – nếu lỡ tiến độ, ưu tiên hoàn thiện LP baseline, bỏ Agent chat nâng cao, UI phức, etc.  

20. **Các quyết định cần xác nhận** – các câu hỏi còn mở từ bảng ở trên.  

21. **Nguồn tham khảo** – trích dẫn OCPP, ACN, V-Green, một số bài báo quan trọng (đã dẫn).  

**Bảng A — Quyết định đã chốt** (ví dụ):  

> **Cảnh báo trạng thái:** Tiêu đề và nội dung bảng dưới đây được giữ nguyên từ bản nghiên cứu, nhưng không mục nào trong bảng được xem là `APPROVED`. Hãy đối chiếu từng nội dung với Decision Register.

| Quyết định                  | Lý do/Chứng cứ                  | Ảnh hưởng   |
|-----------------------------|---------------------------------|-------------|
| Cấu hình trạm: 6x DC30kW, 120kW tổng | Phù hợp MVP, thông tin V-Green | Phạm vi công suất & thuật toán |
| Mô phỏng duy nhất 1 trạm    | Đơn giản hoá, tập trung MVP      | Ít mở rộng sang multi. |
| LP tuyến tính làm chính    | Tối ưu và gần tối ưu theo nghiên cứu| Giảm unmet, cần solver. |
| Baselines: FCFS Max và Equal | Dễ cài, có thể so sánh        | Thước đo so sánh. |
| Không sử dụng RL, MPC      | Quá phức tạp cho thời gian ngắn  | Giải pháp rút gọn. |

**Bảng B — Câu hỏi cần nhóm quyết định:**  

- Giờ rời của xe lấy ngẫu nhiên thế nào?  
- Xử lý xe ở trạng thái COMPLETED thế nào (nhường cổng ngay)?  
- Có mô phỏng sự cố cổng bị hư hỏng không?  
- Phạm vi dữ liệu thời gian sạc (`delta_t`), SOC phải là kWh hay %?  
- Các thông số ban đầu (phân bố SOC, deadline) lấy mẫu ra sao?  

**Bảng C — Việc làm gấp 3 ngày đầu:**  

| Nhiệm vụ                     | Người chịu trách nhiệm | Đầu ra                                           | Điều kiện hoàn thành           |
|------------------------------|------------------------|--------------------------------------------------|-------------------------------|
| Chốt cấu hình đề tài (bảng) | Cả nhóm               | Bản quyết định cấu hình (trạm, thuật toán)       | Tất cả đồng thuận và ghi lại.  |
| Thiết kế DB & state machine | Member1               | Sơ đồ ER sơ bộ, state diagram                   | Được review bởi nhóm.          |
| Xây repo và CI pipeline     | Member3               | GitHub repo, basic FastAPI skeleton              | Có commit đầu tiên, pipeline passing tests. |
| Viết Simulator core (no queue) | Member1/Member2     | Code có thể xử lý xe đến → sạc nếu trống (với log) | Chạy demo 3 xe thành công.    |
| Test đơn vị cơ bản          | Member4               | Test cases cho module đơn giản (pytest)          | Đạt 80% coverage cho phần trên.|

> **Chú ý:** Tất cả phần nêu trên phải được thực hiện nghiêm túc, cùng nguồn tham khảo đã cho. Báo cáo sẽ kết hợp các trích dẫn có liên quan, ví dụ thông tin cấu hình trạm từ trang V-Green, nguyên tắc OCPP, nghiên cứu ACN-Sim và sLLF, nhằm đảm bảo tính xác thực và công phu. Mọi giả định không có chứng cứ sẽ được đánh dấu “chưa xác minh” và đề xuất phương án kiểm chứng.  
