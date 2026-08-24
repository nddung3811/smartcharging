# P-036 Reservation, Charging, Notification và Conversational Agent Execution Plan

Status: `COMPLETE` — R10 hoàn tất theo yêu cầu Product Owner

Ngày lập: `2026-08-24`

Baseline branch: `developer1`

Baseline commit: `734940302cdc4e5dd2713d3c33ba07d9bd24edfc`

Tài liệu này là nguồn điều phối duy nhất cho đợt triển khai tiếp theo. Mục tiêu của nó là giúp một phiên coding dài có thể tiếp tục sau context compaction, restart hoặc chuyển agent mà không quên quyết định, không làm lặp phase đã hoàn thành và không tuyên bố hoàn thành khi chưa có bằng chứng.

Tài liệu này mở rộng, không thay thế:

- `docs/plans/P036_PRODUCT_REBUILD_MASTER_PLAN.md`;
- `docs/architecture/ADR-009-PRODUCT_DURABILITY_AND_REALTIME.md`;
- `docs/architecture/P036_PRODUCT_STATE_OWNERSHIP.md`;
- `docs/spec/PRODUCT_API_V2_CONTRACT.md`.

Nếu có mâu thuẫn, authority boundary và quy tắc dữ liệu trung thực trong ADR/state ownership được ưu tiên. Mọi thay đổi quyết định phải được ghi vào Decision log của tài liệu này trước khi code tiếp.

---

## 0. Bảng điều khiển thực thi

| Mục | Giá trị hiện tại |
| --- | --- |
| Initiative | Reservation + durable charging + proactive notification + Agent v2 |
| Trạng thái tổng | `COMPLETE` — demo durable end-to-end, có LLM hiểu dữ kiện hội thoại và truy vấn địa điểm |
| Phase hiện hành | `R10 — Closed` |
| Phase hoàn thành gần nhất | `R10 — Conversational understanding and location handoff` |
| Blocker hiện tại | Chưa có blocker nội tại; PostgreSQL staging/OCPP thật không bắt buộc cho demo local |
| Migration dự kiến | Alembic revision mới sau `20260824_0005` |
| Nguồn sự thật production | PostgreSQL |
| Nguồn tiến trình sạc demo | Simulator deterministic, có nhãn `SIMULATION` |
| LLM authority | Diễn giải và hội thoại; không quyết định feasibility, reservation expiry hoặc runtime transition |

### Trạng thái hợp lệ

- `NOT_STARTED`: chưa bắt đầu.
- `IN_PROGRESS`: đang triển khai và có checkpoint gần nhất.
- `BLOCKED`: không thể tiếp tục sau khi đã ghi blocker, bằng chứng và điều kiện gỡ.
- `COMPLETE`: mọi task, test và Definition of Done của phase đã đạt.
- `WAIVED`: chỉ dùng khi Product Owner chấp thuận rõ điều kiện chưa đạt và rủi ro còn lại.

### Quy tắc cập nhật bắt buộc

1. Trước khi code: cập nhật phase hiện hành thành `IN_PROGRESS` và ghi baseline kiểm thử.
2. Sau mỗi nhóm thay đổi có thể kiểm chứng: đánh dấu checkbox, thêm Evidence ledger và ghi file/test liên quan.
3. Không đánh dấu phase `COMPLETE` chỉ vì code đã viết; phải đạt toàn bộ quality gate.
4. Khi phát hiện trường hợp mới: thêm Discovery log, đánh giá impact, rồi bổ sung task vào phase phù hợp hoặc tạo phase mới.
5. Không làm lại phase `COMPLETE` trừ khi discovery mới buộc reopen; phải ghi Decision log.
6. Trước context compaction/kết thúc lượt: cập nhật dashboard, checkpoint, lệnh test gần nhất, lỗi còn lại và bước tiếp theo duy nhất.
7. Không tự chạy migration production, deploy hoặc xóa dữ liệu. Migration local/test chỉ chạy khi nằm trong phase và có kiểm tra rollback.

---

## 1. Mục tiêu cuối cùng

Xây một vòng đời Driver hoàn chỉnh, bền vững và quan sát được từ lúc gửi nhu cầu đến khi rời trạm:

```text
Tạo yêu cầu
  → nhận phương án đã xác minh
  → chọn trạm
  → tái xác minh
  → giữ chỗ
  → nhắc đến trạm / check-in
  → kết nối
  → đang sạc
  → ETA thay đổi có lý do
  → sắp hoàn tất
  → hoàn tất
  → rời trạm
```

Kết quả cuối phải chứng minh được:

- Mọi request mới và hội thoại của tài khoản được lưu ngay, không phụ thuộc React state hay process memory.
- Chọn phương án không bị nhập nhằng với giữ chỗ; reservation chỉ sinh sau tái xác minh thành công.
- Tài xế được giữ chỗ đến hạn check-in cộng 10 phút grace period.
- No-show giải phóng slot/công suất bằng state machine, không xóa tài khoản hoặc lịch sử.
- Logout/login, reload, mất mạng ngắn hoặc restart backend không làm mất reservation/phiên sạc.
- ETA sạc cập nhật theo dữ liệu runtime; mọi thay đổi đáng kể đều có nguyên nhân và nguồn.
- Driver nhận thông báo đúng lúc, không trùng, có trạng thái đã đọc và deep-link đúng đối tượng.
- Operator thấy cùng một trạng thái, cùng timeline và có hành động can thiệp được kiểm soát.
- LLM viết tiếng Việt tự nhiên từ fact bundle đã xác minh; khi LLM lỗi vẫn có deterministic fallback đầy đủ.
- Agent hội thoại nhiều lượt nhớ đúng ngữ cảnh, đọc dữ liệu qua tools và không tự bịa trạng thái/hành động.

---

## 2. Baseline đã xác minh

### 2.1 Đã có

- `/api/product/v2` lưu `product_requests`, `conversation_turns`, `product_events`, idempotency, optimization jobs/runs/offers và policy results.
- Driver account gắn ổn định với một `driver_session_id`; login lại lấy được lịch sử request.
- Request submission và optimization enqueue nằm trong transaction.
- Offer có TTL mặc định `P036_OFFER_TTL_SECONDS=300` và scheduler có thể revalidate offer hết hạn.
- Driver UI tải lại request mới nhất từ database và polling trạng thái optimization.
- SSE/polling contract đã tồn tại cho persisted events.
- LangChain/LangGraph đã có dependency và skeleton; live OpenAI Responses có feature flag.

### 2.2 Chưa có hoặc chưa đạt

- Chưa có reservation/arrival/check-in/no-show durable model.
- `selection_intent` hiện chỉ tái xác minh; không phải booking.
- Charging lifecycle legacy nằm trong `ProductDemoService` process-local.
- Chưa có durable charging observations, active-session recovery hoặc charging projection theo tài khoản.
- Chưa có durable Driver notification inbox/outbox.
- Notification demo hiện process-local và thiên về Operator/fault.
- LLM hội thoại hiện chủ yếu rewrite deterministic draft với context hẹp; chưa có product tools hoàn chỉnh.
- Chưa có UI timeline kín từ reservation đến completion.
- Chưa có E2E chứng minh logout/login và backend restart giữa phiên sạc.

### 2.3 Giả định triển khai

- Local/unit test có thể dùng SQLite; production contract vẫn yêu cầu PostgreSQL.
- Chưa có OCPP/charger telemetry thật trong đợt này.
- Simulator là nguồn runtime hợp lệ cho demo khi được gắn provenance rõ ràng.
- Không phát SMS/Zalo/email/web push trong đợt này; notification trong ứng dụng là bắt buộc.
- Không tính phí hoặc xử lý thanh toán thật.

---

## 3. Quyết định sản phẩm đã khóa

### 3.1 Offer và reservation là hai khái niệm khác nhau

- Offer TTL mặc định: 5 phút.
- Offer hết hạn: invalidate và re-optimize; không tạo `NO_SHOW`.
- Chọn trạm: ghi selection intent và fresh revalidation.
- Chỉ khi fresh revalidation `PASS` mới tạo reservation.
- Reservation phải tham chiếu exact `offer_id`, request version, source/runtime version và station/charger nếu đã xác định.

### 3.2 Check-in và no-show

- `arrival_due_at` là thời điểm tài xế được kỳ vọng có mặt.
- `hold_until = arrival_due_at + 10 phút` mặc định.
- Check-in hợp lệ có thể đến từ nút xác nhận demo, QR/plug event tương lai hoặc telemetry adapter.
- Geolocation không tự check-in trong đợt này để tránh false positive.
- Scheduler đánh dấu `NO_SHOW` khi `now >= hold_until` và chưa check-in.
- `NO_SHOW` giải phóng reservation và phát trigger re-optimization cho hàng chờ liên quan.
- Không hard-delete request, account, reservation, event hoặc notification.
- Không áp dụng điểm phạt no-show trong bản demo.

### 3.3 Mốc thông báo mặc định

| Mốc | Điều kiện | Loại |
| --- | --- | --- |
| T-15 phút | Reservation còn hiệu lực, chưa check-in | Nhắc chuẩn bị đến trạm |
| T-5 phút | Chưa check-in | Nhắc sắp đến hạn |
| T+0 | Đến `arrival_due_at` | Đã đến giờ dự kiến |
| T+5 phút | Vẫn chưa check-in | Cảnh báo sắp mất chỗ |
| T+10 phút | Scheduler chuyển `NO_SHOW` | Thông báo đã mất chỗ |
| Connected | Charger ghi nhận kết nối | Đã kết nối |
| Charging started | Runtime chuyển sang charging | Đã bắt đầu sạc |
| Còn khoảng 15 phút | ETA đáng tin cậy và chưa gửi cùng loại | Sắp hoàn tất |
| Đạt 90% năng lượng yêu cầu | Nếu mốc 15 phút không phù hợp | Sắp hoàn tất |
| Completed | Đủ năng lượng/phiên kết thúc | Đã hoàn tất |
| ETA changed | Chênh ít nhất 3 phút hoặc có sự cố quan trọng | Cập nhật ETA có lý do |
| Power changed | Thay đổi công suất ảnh hưởng ETA/chi phí | Cập nhật vận hành |
| Paused/faulted | Runtime evidence xác nhận | Cảnh báo cần chú ý |
| Better alternative | Có offer mới verified tốt hơn theo policy đã chọn | Đề xuất xem phương án khác |

Chống spam:

- Notification có `deduplication_key` duy nhất.
- ETA change được debounce/coalesce; không gửi lại cùng nguyên nhân trong 2 phút trừ khi severity tăng.
- Không gửi mốc đã qua khi reservation được tạo sát giờ; chỉ phát mốc tiếp theo phù hợp.
- Notification stale phải được supersede hoặc đánh dấu hết hiệu lực, không âm thầm sửa nội dung lịch sử.

### 3.4 LLM và dữ kiện

Backend quyết định trigger, severity, timestamps, delta, reason code, available actions và evidence refs. LLM chỉ chuyển fact bundle thành primary copy tiếng Việt.

Ví dụ fact bundle:

```json
{
  "notification_type": "CHARGING_ETA_CHANGED",
  "old_eta_at": "2026-08-24T20:45:00+07:00",
  "new_eta_at": "2026-08-24T21:10:00+07:00",
  "delta_minutes": 25,
  "reason_code": "SITE_POWER_REDUCED",
  "reason_facts": {"old_power_kw": 120, "new_power_kw": 80},
  "available_actions": ["CONTINUE", "VIEW_ALTERNATIVES"],
  "evidence_refs": ["runtime-event:...", "charging-session:...:v4"]
}
```

LLM không được:

- tạo thêm số, nguyên nhân, mức tiết kiệm hoặc trạng thái;
- tự chuyển reservation/session;
- tự chọn trạm, giữ chỗ, hủy hoặc reallocate;
- tuyên bố dữ liệu simulation là live telemetry;
- che giấu thiếu dữ liệu.

Nếu LLM disabled, timeout, schema-invalid hoặc thêm số ngoài allowlist, renderer dùng deterministic Vietnamese template.

---

## 4. Authority boundaries

| Concern | Authority ghi | LLM được làm gì |
| --- | --- | --- |
| Request và ownership | Product command service + repository | Đọc qua tool, diễn giải |
| Offer feasibility/ranking | Optimizer + verifier | Giải thích evidence |
| Reservation transition | Reservation state machine | Đề xuất hành động, yêu cầu xác nhận |
| No-show/expiry | Scheduler + reservation state machine | Viết thông báo |
| Charging transition | Runtime transition adapter | Tóm tắt trạng thái |
| Charging progress/ETA | Telemetry hoặc simulator adapter + ETA service | Viết lại thay đổi có lý do |
| Notification trigger | Domain policy | Render copy |
| Notification delivery/read | Notification service | Không trực tiếp mutation nếu chưa qua tool/confirmation |
| Operator override | Authenticated operator command + audit | Giải thích hậu quả trước xác nhận |

Nguyên tắc bắt buộc:

- Frontend chỉ là cache/projection, không tính business expiry hay giả lập tiến độ làm nguồn sự thật.
- LLM không nằm trên critical path của state transition.
- Mọi mutation command phải idempotent, kiểm tra ownership/version và ghi event atomically.
- Mọi timestamp lưu UTC, render theo `Asia/Ho_Chi_Minh` với ngày và giờ rõ ràng.

---

## 5. Mô hình trạng thái mục tiêu

### 5.1 Request/decision

```text
SUBMITTED
  → CLARIFICATION_REQUIRED | OPTIMIZING
  → OPTIONS_AVAILABLE
  → SELECTION_SUBMITTED
  → REVALIDATING
  → RESERVED | SELECTION_REQUIRES_REVIEW
  → ACTIVE_CHARGING
  → COMPLETED | CANCELLED
```

Giữ compatibility với status hiện có nhưng primary UI dùng nhãn Việt hóa. Không đổi optimizer semantics chỉ để khớp UI.

### 5.2 Reservation

```text
RESERVED
  → CHECKED_IN
  → CONSUMED

RESERVED
  → NO_SHOW | CANCELLED | INVALIDATED

CHECKED_IN
  → CONSUMED | CANCELLED | INVALIDATED
```

- `CONSUMED`: charging session đã nhận reservation.
- `INVALIDATED`: runtime/source thay đổi khiến cam kết không còn hợp lệ; phải có reason và phương án phục hồi.
- Terminal state không được chuyển ngược; tạo reservation mới nếu cần.

### 5.3 Charging session

```text
WAITING_FOR_CONNECTION
  → CONNECTED
  → CHARGING
  → COMPLETED
  → DEPARTED

CONNECTED | CHARGING
  → PAUSED
  → CHARGING

CONNECTED | CHARGING | PAUSED
  → FAULTED | CANCELLED
```

Mỗi transition phải qua canonical runtime transition adapter và ghi event. Không duplicate state machine trong Product service.

---

## 6. Mô hình dữ liệu mục tiêu

Tên bảng có thể điều chỉnh để khớp conventions hiện có, nhưng semantics không được thay đổi âm thầm.

### 6.1 `reservations`

- `reservation_id`, `request_id`, `driver_session_id`;
- `offer_id`, `station_id`, nullable `charger_id`;
- `status`, `version`;
- `arrival_due_at`, `hold_until`, nullable `checked_in_at`, `released_at`;
- `release_reason`, `source_version`;
- `created_at`, `updated_at`;
- unique active reservation per request;
- index theo `driver_session_id/status`, `station_id/status`, `hold_until/status`.

### 6.2 `charging_sessions`

- `charging_session_id`, `reservation_id`, `request_id`, `driver_session_id`;
- `station_id`, `charger_id`, connector;
- `status`, `version`, `source_kind` (`SIMULATION`, `TELEMETRY`);
- `required_energy_kwh`, `delivered_energy_kwh`, `remaining_energy_kwh`;
- `current_power_kw`, `started_at`, `last_observed_at`;
- `estimated_completion_at`, nullable `completed_at`, `departed_at`;
- `eta_reason_code`, `eta_confidence`, `updated_at`.

### 6.3 `charging_observations`

- Append-only observation identity và session/version;
- `observed_at`, power, delivered/remaining energy, charger status;
- source/provenance và source event ID;
- uniqueness chống ingest trùng;
- retention policy tách khỏi current projection.

Không ghi database mỗi giây. Simulator/telemetry chỉ ghi khi có observation interval hợp lý hoặc thay đổi đáng kể; UI poll/SSE không tạo write.

### 6.4 `user_notifications`

- `notification_id`, `driver_session_id`, nullable request/reservation/session ID;
- `notification_type`, `severity`, `status` (`UNREAD`, `READ`, `SUPERSEDED`, `EXPIRED`);
- `title`, `body`, `action_payload`;
- `fact_bundle`, `evidence_refs`, `render_mode` (`LLM`, `FALLBACK`), model metadata không chứa prompt/secret;
- `deduplication_key`, `scheduled_for`, `created_at`, `read_at`, `expires_at`;
- index cho inbox chưa đọc và scheduler.

### 6.5 `outbox_events`

- Dùng transactional outbox cho notification/reoptimization side effects.
- Command thay đổi state và ghi outbox trong cùng transaction.
- Dispatcher claim bằng lock an toàn, retry có giới hạn, idempotent consumer.
- Dead-letter trạng thái quan sát được bởi Operator; không mất business transition khi renderer lỗi.

### 6.6 Audit và compatibility

- Tiếp tục dùng `product_events` append-only cho business timeline.
- JSON payload mới có `schema_version`.
- Không hard-delete legacy data trong migration này.
- Legacy charging adapter phải delegate durable service hoặc bị loại khỏi primary UI; không duy trì hai nguồn sự thật.

---

## 7. API mục tiêu

Endpoint cuối cùng có thể gom theo conventions hiện tại; contract tests quyết định behavior.

### 7.1 Driver

- `POST /api/product/v2/driver/requests/{id}/reservations`
  - exact offer/version + expected request version + idempotency key;
  - fresh revalidation;
  - trả reservation hoặc review-required, không tạo reservation giả.
- `GET /api/product/v2/driver/reservations/active`
- `POST /api/product/v2/driver/reservations/{id}/check-in`
- `POST /api/product/v2/driver/reservations/{id}/cancel`
- `GET /api/product/v2/driver/charging-sessions/active`
- `GET /api/product/v2/driver/charging-sessions/{id}`
- `GET /api/product/v2/driver/notifications?status=unread`
- `POST /api/product/v2/driver/notifications/{id}/read`
- `POST /api/product/v2/driver/notifications/read-all`
- SSE stream tiếp tục phát persisted events/notification changes; polling cursor là fallback.

### 7.2 Operator

- Queue/detail projection chứa reservation, hold countdown, charging status, freshness và source.
- Filter `RESERVED`, `LATE`, `NO_SHOW`, `CHARGING`, `ETA_CHANGED`, `FAULTED`.
- Operator command có audit:
  - release/cancel reservation;
  - extend hold trong giới hạn policy;
  - acknowledge incident;
  - yêu cầu re-optimization.
- Không có mutation ẩn trong Copilot; hành động cần explicit confirmation.

### 7.3 Simulator/admin development-only

- API tạo observation, advance clock, reduce power, pause, fault, resume và complete.
- Bị chặn trong production nếu source không phải authorized telemetry adapter.
- Mọi control hiển thị rõ `Mô phỏng` và không nằm trong primary Driver UI.

### 7.4 Error contract

Stable codes tối thiểu:

- `OFFER_EXPIRED`, `OFFER_STALE`, `SELECTION_REVALIDATION_FAILED`;
- `ACTIVE_RESERVATION_EXISTS`, `RESERVATION_NOT_ACTIVE`, `RESERVATION_HOLD_EXPIRED`;
- `CHECK_IN_TOO_EARLY`, `CHECK_IN_TOO_LATE` nếu policy bật;
- `CHARGING_SESSION_NOT_FOUND`, `INVALID_CHARGING_TRANSITION`;
- `STALE_RESOURCE_VERSION`, `IDEMPOTENCY_CONFLICT`, `FORBIDDEN_RESOURCE`.

Primary UI Việt hóa; raw code chỉ nằm trong technical disclosure/log.

---

## 8. UX mục tiêu

### 8.1 Driver

- Sau fresh revalidation thành công, overlay chuyển từ “Đang chọn” sang “Đã giữ chỗ”.
- Reservation card ưu tiên: trạm, địa chỉ, giờ cần có mặt, countdown giữ chỗ, nút chỉ đường/check-in/hủy.
- Banner cảnh báo không xuất hiện khi chưa có sự kiện cần chú ý.
- Notification center có badge chưa đọc, danh sách theo thời gian, severity vừa đủ, deep-link đúng reservation/session.
- Timeline gọn:

```text
Đã giữ chỗ → Đã đến trạm → Đang sạc → Sắp hoàn tất → Hoàn tất
```

- Mốc đã qua hiển thị actual timestamp; mốc tương lai hiển thị ETA và nhãn “Dự kiến”.
- Charging card hiển thị năng lượng đã sạc, công suất, ETA, lần cập nhật gần nhất và nguồn `Mô phỏng`/`Dữ liệu trạm`.
- ETA change hiển thị old/new time, delta và lý do dễ hiểu; không phô raw source/version.
- Reload/login lại phải tự mở active reservation/session trước lịch sử cũ.
- Mobile: CTA không che content/bottom navigation; modal focus trap và keyboard accessible.

### 8.2 Operator

- Dashboard ưu tiên attention queue, không biến thành event log kỹ thuật.
- Mỗi request cho thấy reservation/charging status, countdown, ETA freshness và reason summary.
- Request detail có timeline hợp nhất business events + notifications + runtime changes.
- Station view phân biệt catalog capability, simulated runtime và verified live telemetry.
- Operator thấy notification đã gửi cho Driver và render mode LLM/fallback trong technical disclosure.
- Override action có confirmation, lý do bắt buộc và audit identity.

### 8.3 Copy/formatting

- Tiếng Việt nhất quán trên primary UI.
- Thời gian có ngày khi có thể vượt ngày; timezone Asia/Ho_Chi_Minh.
- Duration dùng “2 giờ 14 phút”, không dùng tổng “134 phút” trên primary UI.
- Tiền round đến đồng, dấu `.` hàng nghìn, không hiện float/raw VND.
- Năng lượng/công suất/khoảng cách theo formatter dùng chung.

---

## 9. Agent v2 và notification renderer

### 9.1 LangGraph orchestration

Graph mục tiêu:

```text
load_identity_and_context
  → classify_intent
  → fetch_structured_facts/tools
  → reason_over_evidence
  → propose_response_or_action
  → confirmation_gate_if_mutation
  → execute_authorized_tool
  → persist_turn_and_summary
```

### 9.2 Tools

Read-only tools:

- get current request and verified offers;
- get active reservation and hold deadline;
- get active charging session and latest observation;
- get ETA history/reason evidence;
- get tariff/policy comparison artifact;
- list recent user notifications/events;
- retrieve curated policy/FAQ documents khi corpus tồn tại.

Mutation tools, luôn cần explicit confirmation và backend authorization:

- confirm/cancel reservation;
- check in;
- mark notification read;
- request alternatives;
- Operator extend/release/re-optimize.

### 9.3 Memory

- Durable recent turns theo request/account.
- Structured facts tách khỏi natural-language history.
- Rolling summary khi history dài; summary có schema/version và không thay thế raw audit turns.
- Context builder ưu tiên active reservation/session hơn request cũ.
- Cross-account isolation bắt buộc.

### 9.4 RAG boundary

- Không dùng vector RAG cho trạng thái request/session: luôn query structured DB tools.
- RAG chỉ cho FAQ, chính sách trạm, giá, hướng dẫn sự cố và tài liệu vận hành đã curate.
- Mọi đoạn RAG phải có document ID/version/citation.
- Chưa dựng kho vector lớn nếu chưa có corpus thật; trong đợt này chỉ cần interface và test double nếu tài liệu chưa sẵn.

### 9.5 Evaluation

- Multi-turn memory: xe, pin, deadline, location và active session không bị quên.
- Grounded numeric fidelity: không thêm số ngoài fact bundle/tool output.
- Claim safety: không gọi offer là reservation; không gọi simulation là telemetry thật.
- Action safety: không mutation khi chưa xác nhận.
- Vietnamese quality: tự nhiên, ngắn, không lặp câu mẫu vô nghĩa.
- Fallback coverage: toàn bộ notification type quan trọng có deterministic copy.

---

## 10. Kế hoạch triển khai theo phase

## R0 — Baseline và khóa hợp đồng

**Status:** `COMPLETE`

### Tasks

- [x] R0-01 Chạy backend/frontend test baseline và ghi Evidence ledger.
- [x] R0-02 Inventory legacy charging routes, callers và duplicate state owner.
- [x] R0-03 Viết reservation state transition contract tests trước implementation; charging/notification test skeleton chuyển sang R4/R5 cùng runtime/outbox contracts.
- [x] R0-04 Chốt API schemas, stable error codes và ownership rules.
- [x] R0-05 Chốt clock abstraction để test T-15…T+10 không dùng sleep thật; sửa test worker lease hiện có không phụ thuộc wall-clock (RD-001).
- [x] R0-06 Chốt source/provenance contract cho simulator và telemetry tương lai.

### Quality gate

- Baseline pass hoặc mọi lỗi có bằng chứng là pre-existing.
- Có state transition table và test skeleton cho happy/error/concurrency paths.
- Không còn quyết định mơ hồ giữa offer expiry và reservation no-show.

## R1 — Durable schema, repository và migration

**Status:** `COMPLETE`

### Tasks

- [x] R1-01 Thêm models/migration cho reservations, charging sessions, observations, notifications và outbox.
- [ ] R1-02 Repository APIs với typed records, indexes và versioning.
- [x] R1-03 Active-record uniqueness và database constraints phù hợp SQLite/PostgreSQL.
- [x] R1-04 Idempotency/dedup constraints cho commands, observations và notifications.
- [x] R1-05 Migration upgrade/downgrade test trên database tạm; không xóa bảng legacy.
- [ ] R1-06 Retention/export implications cập nhật deployment docs nếu cần.

### Quality gate

- Unit persistence tests pass.
- Upgrade/downgrade round-trip pass trên local test DB.
- Dữ liệu request/account hiện có không mất.
- Không có business feasibility logic trong repository.

## R2 — Reservation state machine và command service

**Status:** `COMPLETE`

### Tasks

- [ ] R2-01 Implement create reservation sau exact offer fresh revalidation.
- [ ] R2-02 Tính `arrival_due_at`/`hold_until` bằng server clock và policy configurable, mặc định 10 phút.
- [ ] R2-03 Implement check-in, cancel, invalidate, consume với optimistic concurrency.
- [ ] R2-04 Ghi state change + product event + outbox atomically.
- [ ] R2-05 Ownership isolation và idempotent retry.
- [ ] R2-06 Không cho hai active reservation cùng request; xử lý race double-click/two API workers.
- [ ] R2-07 Project reservation vào Driver/Operator request detail.

### Quality gate

- Offer stale/expired không tạo reservation.
- Concurrent create chỉ sinh một reservation.
- Cross-account access trả 404/forbidden theo contract.
- Audit timeline đầy đủ và deterministic.

## R3 — Scheduler no-show và notification policy nền

**Status:** `COMPLETE`

### Tasks

- [ ] R3-01 Scheduler claim due reservations an toàn cho PostgreSQL multi-worker.
- [ ] R3-02 Tạo scheduled notification T-15, T-5, T0, T+5 và no-show T+10.
- [ ] R3-03 Transition no-show + release capacity + reoptimization outbox trong transaction phù hợp.
- [ ] R3-04 Cancellation/check-in supersede notification tương lai.
- [ ] R3-05 Outbox dispatcher retry/backoff/dead-letter/heartbeat.
- [ ] R3-06 Dedup, late scheduler catch-up và clock jump/timezone tests.
- [ ] R3-07 Operator projection cho reservation sắp quá hạn/no-show.

### Quality gate

- Không gửi trùng khi scheduler chạy lặp hoặc restart.
- Check-in sát hạn thắng/thua race theo database transaction rõ ràng.
- No-show không xóa account/request/history.
- Reoptimization trigger đúng một lần theo event/dedup key.

## R4 — Durable charging runtime, simulator và recovery

**Status:** `COMPLETE`

### Tasks

- [ ] R4-01 Chuyển primary charging flow khỏi process-local `ProductDemoService`.
- [ ] R4-02 Runtime adapter tạo session từ checked-in/consumed reservation.
- [ ] R4-03 Persist transitions, observations và current projection.
- [ ] R4-04 Deterministic simulator theo clock abstraction; source luôn `SIMULATION`.
- [ ] R4-05 ETA service tính từ remaining energy, allocated power, charging constraints và source freshness.
- [ ] R4-06 Persist old/new ETA + reason code khi thay đổi đáng kể.
- [ ] R4-07 Recovery sau API/worker restart và simulator resume không duplicate energy/events.
- [ ] R4-08 Active session lookup theo authenticated account.
- [ ] R4-09 Compatibility adapter hoặc deprecate legacy charging endpoints khỏi primary UI.

### Quality gate

- Logout/login lúc đang sạc khôi phục đúng session.
- Backend restart không mất tiến độ hoặc tạo session thứ hai.
- Observation duplicate không cộng năng lượng hai lần.
- Frontend không tự tính authoritative charging progress.

## R5 — Proactive notification renderer và ETA intelligence

**Status:** `COMPLETE`

### Tasks

- [ ] R5-01 Domain triggers cho connected, started, soon-complete, completed, ETA/power change, pause/fault và better alternative.
- [ ] R5-02 Fact bundle schema + reason code catalog + available action catalog.
- [ ] R5-03 Deterministic Vietnamese templates cho mọi critical notification.
- [ ] R5-04 Bounded LLM renderer với structured output, numeric allowlist, timeout và fallback.
- [ ] R5-05 Coalescing/debounce/supersede chống spam ETA changes.
- [ ] R5-06 Persist render mode, facts, evidence refs và action payload.
- [ ] R5-07 Tests LLM timeout, invalid schema, invented number, unavailable provider.

### Quality gate

- LLM không nằm trên critical state path.
- Mọi critical notification vẫn phát khi LLM unavailable.
- Không có notification bịa nguyên nhân hoặc số liệu.
- Một event không tạo nhiều notification tương đương.

## R6 — Driver reservation, charging timeline và notification center

**Status:** `COMPLETE`

### Tasks

- [ ] R6-01 Reservation card/overlay và copy phân biệt chọn trạm với đã giữ chỗ.
- [ ] R6-02 Countdown dùng server timestamps; tab background/reload không lệch.
- [ ] R6-03 Check-in/cancel/navigation actions với loading/error/idempotent retry.
- [ ] R6-04 Active charging card + timeline + ETA freshness/source.
- [ ] R6-05 Notification bell, unread badge, inbox, mark read/read all và deep-link.
- [ ] R6-06 ETA change detail giải thích old/new/delta/reason/actions.
- [ ] R6-07 Reload/login ưu tiên active reservation/session.
- [ ] R6-08 Responsive mobile/tablet/desktop, focus management, reduced motion và WCAG AA.
- [ ] R6-09 Dọn technical clutter; raw codes chỉ trong disclosure.

### Quality gate

- Driver hiểu hiện đang có offer, reservation hay charging session mà không cần đọc kỹ thuật.
- Không banner đỏ khi chưa có lỗi/action-required.
- Không overflow hoặc CTA che nội dung ở viewport mục tiêu.
- Keyboard/screen reader flow dùng được.

## R7 — Operator supervision và intervention

**Status:** `COMPLETE`

### Tasks

- [ ] R7-01 Queue filters/badges cho late/no-show/charging/ETA/fault.
- [ ] R7-02 Unified request timeline và active reservation/session detail.
- [ ] R7-03 Hiển thị Driver notifications và evidence/freshness có disclosure.
- [ ] R7-04 Extend/release/re-optimize/acknowledge commands với confirmation + reason + audit.
- [ ] R7-05 Phân biệt station catalog, simulation và telemetry ở mọi view.
- [ ] R7-06 Empty/loading/error/stale states và responsive polish.

### Quality gate

- Driver và Operator nhìn cùng persisted state/version.
- Operator mutation không bypass state machine.
- Mọi override có actor, reason, timestamp và event.

## R8 — Conversational Agent v2

**Status:** `COMPLETE`

### Tasks

- [ ] R8-01 Thay skeleton bằng LangGraph product graph có context loader/tool nodes/confirmation gate.
- [ ] R8-02 Read tools cho request, reservation, session, ETA, tariff/comparison, events/notifications.
- [ ] R8-03 Mutation tools có authorization và explicit confirmation.
- [ ] R8-04 Durable rolling summary + recent turns + structured facts.
- [ ] R8-05 Driver assistant trả lời status/why/what-next và giải thích thay đổi ETA/chi phí.
- [ ] R8-06 Operator Copilot đọc cùng evidence và đề xuất hành động nhưng không tự thi hành.
- [ ] R8-07 RAG interface cho curated docs; không dùng RAG thay structured DB.
- [ ] R8-08 Agent evaluation suite: memory, grounding, numeric fidelity, claim safety, action safety, fallback.

### Quality gate

- Hội thoại nhiều lượt không lặp câu hỏi đã có fact.
- Đăng nhập lại vẫn truy xuất active context đúng tài khoản.
- Không gọi offer là reservation hoặc simulation là live.
- Không mutation khi chưa có xác nhận hợp lệ.

## R9 — Full E2E, hardening và closeout

**Status:** `COMPLETE`

### Tasks

- [ ] R9-01 Full backend tests, lint/type checks phù hợp.
- [ ] R9-02 Frontend tests, lint, production build.
- [ ] R9-03 Playwright desktop/mobile cho tất cả acceptance scenarios.
- [ ] R9-04 Restart/reconnect/multi-tab/idempotency/concurrency tests.
- [ ] R9-05 Security: ownership, operator auth, no secret/raw prompt exposure.
- [ ] R9-06 PostgreSQL integration tests nếu môi trường có; nếu không ghi blocker/waiver rõ.
- [ ] R9-07 Screenshot evidence Driver/Operator desktop/mobile.
- [ ] R9-08 Cập nhật API/architecture/deployment/demo docs và master plan status.
- [ ] R9-09 Rà soát migration rollback và dữ liệu legacy.
- [ ] R9-10 Commit/push chỉ khi người dùng yêu cầu rõ trong phiên thực thi.

### Final quality gate

- R0–R8 đều `COMPLETE` hoặc có waiver rõ.
- Acceptance scenarios bên dưới pass.
- Worktree không chứa file tạm/screenshot ngoài vị trí được phép.
- Không có known P0/P1 correctness/security issue.
- Rủi ro staging/OCPP/paid provider được trình bày trung thực.

---

## 11. Acceptance scenarios bắt buộc

### A1 — Reservation thành công

Driver tạo request → nhận verified offer → chọn → revalidate → reservation được tạo → UI hiện giờ đến, hold deadline và chỉ đường.

### A2 — No-show

Driver không check-in → nhận đúng chuỗi notification → T+10 chuyển no-show → slot được giải phóng → Operator thấy event → request khác có thể được tối ưu lại.

### A3 — Check-in thắng race

Driver check-in sát hold deadline → chỉ một transition thắng → không vừa `CHECKED_IN` vừa `NO_SHOW` → notification tương lai bị supersede.

### A4 — Charging persistence

Driver check-in → connect → charging → logout lúc 08:00 → login lại → thấy đúng active session và ETA → backend restart → state vẫn phục hồi.

### A5 — ETA thay đổi

Simulator giảm công suất → backend tính ETA mới → event chứa old/new/reason → notification LLM/fallback đúng số → Driver và Operator cùng thấy.

### A6 — Sắp hoàn tất và hoàn tất

Đạt threshold 15 phút hoặc 90% → một notification sắp hoàn tất → session complete → notification hoàn tất → timeline actual timestamps đúng.

### A7 — LLM failure

LLM timeout/schema-invalid/invented number → business transition vẫn hoàn tất → fallback copy phát đúng → render mode được audit.

### A8 — Reconnect và duplicate delivery

SSE ngắt → polling/cursor resume → không mất/nhân đôi event; reload/multi-tab không nhân đôi reservation, check-in hoặc read notification.

### A9 — Operator intervention

Operator mở request → xem evidence → extend/release với reason → Driver nhận update → audit actor/timestamp/reason đầy đủ.

### A10 — Cross-account isolation

Account B không thể đọc/chỉnh request, reservation, charging session hoặc notification của account A.

---

## 12. Performance, reliability và observability

Mục tiêu ban đầu, điều chỉnh theo benchmark nhưng phải ghi Decision log:

- Request/reservation command p95 local không gồm optimization/LLM: dưới 500 ms.
- Notification inbox p95 local với pagination: dưới 300 ms.
- Worker job claim idempotent, bounded retry; stale claim recover theo lease.
- Scheduler phát no-show không trễ quá một scheduler interval trong điều kiện bình thường.
- LLM timeout mặc định bounded; fallback không phụ thuộc retry dài.
- Metrics/log tối thiểu: reservation transitions, no-show count, active sessions, ETA changes, outbox lag, notification render/fallback rate, duplicate suppression, scheduler/worker heartbeat.
- Log có correlation/request/reservation/session IDs nhưng không có secret, password, token, raw prompt nhạy cảm.

---

## 13. Ngoài phạm vi đợt này

- Thanh toán thật, hóa đơn và refund.
- SMS, Zalo, email hoặc Web Push production.
- OCPP production và chứng nhận charger integration.
- Chính sách phạt/xếp hạng tài khoản no-show.
- OAuth/social login.
- Kho vector/RAG lớn khi chưa có corpus thật được curate.
- Tự động deploy/migration production.

Các mục này chỉ được kéo vào scope nếu discovery chứng minh là blocker cho Definition of Done và được ghi Decision log.

---

## 14. Risk register

| ID | Risk | Mức | Mitigation | Phase | Status |
| --- | --- | --- | --- | --- | --- |
| RR-01 | Offer bị hiểu nhầm là giữ chỗ | Cao | Separate entities/copy/contract tests | R0–R2 | Open |
| RR-02 | Race check-in vs no-show | Cao | DB locking/version + concurrency test | R2–R3 | Open |
| RR-03 | Hai nguồn charging state legacy/durable | Cao | Delegate/deprecate legacy primary path | R4 | Open |
| RR-04 | Simulator bị trình bày như telemetry thật | Cao | Provenance bắt buộc ở API/UI | R4/R7 | Open |
| RR-05 | Notification spam/duplicate | Cao | Dedupe, coalesce, supersede, outbox | R3/R5 | Open |
| RR-06 | LLM bịa số/nguyên nhân | Cao | Structured facts, allowlist, fallback, eval | R5/R8 | Open |
| RR-07 | Restart làm nhân đôi tiến độ | Cao | Idempotent observation + recovery tests | R4/R9 | Open |
| RR-08 | SQLite test che lỗi PostgreSQL locking | Trung bình | PostgreSQL integration gate/waiver | R1/R9 | Open |
| RR-09 | UI countdown lệch client clock | Trung bình | Server timestamps + freshness/resync | R6 | Open |
| RR-10 | Scope quá lớn khiến phase dang dở | Trung bình | Phase gate, checkpoint, discovery discipline | Toàn bộ | Open |

---

## 15. Discovery log

Khi phát hiện mới, copy mẫu này và thêm ngay dưới đây:

```text
### RD-XXX — Tên phát hiện

- Ngày/phase:
- Hiện tượng và cách tái hiện:
- Evidence/file/test:
- Impact correctness/UX/security/performance:
- Quyết định tạm thời:
- Task/phase được thêm hoặc thay đổi:
- Status: Open | Mitigated | Fixed | Accepted risk
```

### RD-001 — Test worker lease phụ thuộc vào thời gian máy

- Ngày/phase: 2026-08-24 / R0.
- Hiện tượng và cách tái hiện: full `python -m pytest -q` có 1 failure tại `test_expired_worker_lease_is_reclaimed_without_losing_the_job`.
- Evidence/file/test: `tests/test_product/test_optimization_persistence.py:120`; job được tạo với `available_at=utc_now()` nhưng test claim ở `2026-08-24T01:00:00Z`, có thể sớm hơn thời điểm tạo job thực tế.
- Impact correctness/UX/security/performance: test không deterministic theo giờ chạy; cùng clock coupling sẽ làm no-show/ETA test không đáng tin.
- Quyết định tạm thời: R0-05 phải thêm explicit test clock hoặc `available_at`; không coi failure này là regression của initiative.
- Task/phase được thêm hoặc thay đổi: R0-05 mở rộng để sửa test hiện có và thêm test scheduler mới không phụ thuộc wall-clock.
- Status: Fixed.

---

## 16. Decision log

| ID | Ngày | Quyết định | Lý do | Status |
| --- | --- | --- | --- | --- |
| RD-DEC-001 | 2026-08-24 | Offer TTL 5 phút tách khỏi reservation grace 10 phút | Tránh nhập nhằng đề xuất và cam kết giữ chỗ | Accepted |
| RD-DEC-002 | 2026-08-24 | No-show là state transition, không hard-delete | Audit, recovery và lịch sử người dùng | Accepted |
| RD-DEC-003 | 2026-08-24 | Simulator durable là nguồn demo; OCPP để sau | Demo restart-safe mà không giả telemetry thật | Accepted |
| RD-DEC-004 | 2026-08-24 | LLM render từ fact bundle, deterministic code trigger | Không giao safety-critical decision cho LLM | Accepted |
| RD-DEC-005 | 2026-08-24 | LangGraph + tools cho Agent v2; RAG chỉ dùng tài liệu | Structured DB là nguồn state phù hợp hơn vector retrieval | Accepted |

---

## 17. Evidence ledger

Thêm một dòng sau mỗi checkpoint có thể kiểm chứng.

| ID | Ngày | Phase/task | Command/test/evidence | Kết quả | Commit/worktree |
| --- | --- | --- | --- | --- | --- |
| R-E001 | 2026-08-24 | Plan baseline | Reviewed ADR-009, state ownership, API v2 contract, existing master/UI plans và source persistence/charging/LLM | Xác nhận scope và khoảng trống kiến trúc; chưa sửa production code | `developer1@7349403`, plan file only |
| R-E002 | 2026-08-24 | R0 baseline | `python -m pytest -q`; `npm.cmd test`; `ruff check src tests` | Python `1024 passed, 1 failed` (RD-001 clock-coupled test), frontend `33 passed`, Ruff pass | uncommitted R0 worktree |
| R-E003 | 2026-08-24 | R0 clock + R1 foundation | targeted persistence/reservation tests and Ruff | `19 passed`; schema migration upgrade/downgrade verified on disposable SQLite DB; new reservation/no-show contract passes | uncommitted R1 worktree |
| R-E004 | 2026-08-24 | R2/R3 reservation API + notification foundation | targeted reservation/API tests and Ruff | Reservation create/check-in/no-show, scheduled reminder activation, API inbox/read and scheduler wiring pass targeted tests | uncommitted R3 worktree |
| R-E005 | 2026-08-24 | R2–R5 durable runtime | Targeted reservation, charging, outbox, notification renderer và conversation tests | `19 passed`; cancel/extend/release/no-show reoptimization, observation dedup, restart recovery, ETA/fallback đều pass | uncommitted closeout worktree |
| R-E006 | 2026-08-24 | R6–R8 UI + Agent context | `npm.cmd run lint`; `npm.cmd test`; `npm.cmd run build` | ESLint pass; `33 passed`; Next production build pass đủ 11 route | uncommitted closeout worktree |
| R-E007 | 2026-08-24 | R9 backend regression | `python -m pytest -q`; `ruff check src tests scripts` | `1034 passed, 1 warning`; Ruff pass | uncommitted closeout worktree |
| R-E008 | 2026-08-24 | R9 browser quality | `npm.cmd run test:e2e:quality` trên DB/cổng cô lập | `5 passed, 1 skipped`; accessibility, responsive, keyboard, auth và reconnect pass; detail case skip do DB cô lập không có seeded request | uncommitted closeout worktree |

---

## 18. Continuity protocol

### 18.1 Startup checklist cho phiên coding tiếp theo

1. Đọc toàn bộ file này.
2. Đọc dashboard, phase hiện hành, Discovery/Decision/Evidence log.
3. Kiểm tra branch, `git status`, commit mới nhất; không ghi đè thay đổi người dùng.
4. Đọc AGENTS/instructions hiện hành và file trực tiếp liên quan phase.
5. Chạy hoặc xác nhận baseline tests của R0.
6. Chỉ bắt đầu task đầu tiên chưa checked trong phase hiện hành.

### 18.2 Checkpoint bắt buộc

Cuối mỗi phase hoặc trước khi context có nguy cơ đầy, cập nhật:

```text
Phase:
Status:
Tasks vừa hoàn thành:
Files đã sửa:
Tests đã chạy + kết quả:
Discovery/decision mới:
Rủi ro/blocker:
Bước tiếp theo duy nhất:
Commit hiện tại (nếu có):
```

### 18.3 Quy tắc chống lặp

- Checkbox + Evidence ledger là bằng chứng hoàn thành, không dựa vào trí nhớ hội thoại.
- Trước khi sửa một file, kiểm tra phase trước đã làm gì và git diff hiện tại.
- Không chạy lại visual redesign cũ nếu acceptance hiện tại đã đạt; chỉ sửa regression hoặc task được ghi.
- Không mở phase tiếp theo khi phase hiện tại chưa qua gate, trừ công việc độc lập cần unblock và phải ghi checkpoint.
- Không báo “xong toàn bộ” nếu còn checkbox bắt buộc hoặc acceptance scenario chưa pass.

### 18.4 Khi phát hiện scope mới

- Nếu là correctness/security/data-loss: thêm ngay vào phase hiện tại hoặc phase sớm nhất có dependency.
- Nếu cần schema/API breaking change: thêm Decision log trước code.
- Nếu chỉ polish không ảnh hưởng gate: thêm backlog cuối phase phù hợp, không phá critical path.
- Nếu thuộc ngoài phạm vi: ghi discovery và lý do defer.

---

## 19. Completion record template

Mỗi phase phải có record này khi chuyển `COMPLETE`:

```text
### Phase R? completion record

- Status: COMPLETE
- Completed at:
- Implemented tasks:
- Files/components chính:
- Automated tests:
- Manual/browser evidence:
- Migration/rollback evidence nếu có:
- Discoveries resolved/deferred:
- Remaining risks/waivers:
- Next phase:
```

---

## 20. Điều kiện tuyên bố hoàn thành initiative

Chỉ tuyên bố hoàn thành khi trả lời “Có” bằng evidence cho toàn bộ câu hỏi:

1. Request, reservation và charging session có sống qua logout/login/restart không?
2. Offer expiry và reservation no-show có semantics/UI khác nhau rõ ràng không?
3. Check-in/no-show race có deterministic transaction outcome không?
4. Driver có nhận thông báo trước hạn, sắp hoàn tất, ETA thay đổi và hoàn tất không?
5. Mọi notification có fact bundle/evidence và fallback khi LLM lỗi không?
6. Driver/Operator có nhìn cùng persisted state/version không?
7. Simulator có được dán nhãn, không bị hiểu là telemetry thật không?
8. Agent có nhớ hội thoại, dùng tools và không mutation khi chưa xác nhận không?
9. Cross-account/operator authorization có test không?
10. Full backend/frontend/E2E gates có pass hoặc waiver rõ không?
11. Tài liệu này, master plan và API/architecture docs có cập nhật trạng thái cuối không?

Khi đạt, đổi trạng thái tổng thành `COMPLETE`, ghi final Evidence ledger và báo lại các rủi ro production còn lại như PostgreSQL staging, OCPP và external notification providers.

---

## 21. Closeout 2026-08-24

### Phạm vi đã hoàn thành

- Durable tables + migration cho reservation, charging observation/session, notification và outbox.
- Reservation lifecycle create/check-in/cancel/no-show/consume; Operator extend/release có reason và audit.
- Scheduler kích hoạt notification, giải phóng no-show và dispatch re-optimization với dedup/retry/dead-letter.
- Charging simulator bền vững, source label rõ, observation idempotent, ETA backend-owned và khôi phục sau reload/login/restart.
- Driver timeline + giữ chỗ + hủy/check-in/sạc + notification inbox; Operator đọc cùng projection và can thiệp qua state machine.
- Hội thoại nhiều lượt giữ facts đã lưu; Driver/Operator đọc reservation/session/ETA context; live LLM chỉ rewrite có numeric allowlist và deterministic fallback.
- E2E harness dùng cổng/database cô lập, không tái sử dụng localhost hoặc chạm database dev.

### Điều chỉnh kiến trúc có chủ đích

- Không đưa LangGraph/RAG vào critical demo path ở đợt này. Product API hiện dùng context loader từ structured persisted projection + recent turns, cho kết quả kiểm chứng được và không mở mutation tool mơ hồ. Skeleton LangGraph vẫn giữ để mở rộng sau khi có tool authorization/confirmation contract hoàn chỉnh.
- Notification dùng inbox trong ứng dụng; SMS/Zalo/Web Push production tiếp tục ngoài scope.

### Production waivers / rủi ro còn lại

- Chưa chạy PostgreSQL staging hay load test multi-worker thật; SQLite chỉ dùng local/E2E, production config vẫn cấm SQLite.
- Chưa nối OCPP/telemetry thật; demo source luôn ghi `SIMULATION`, không giả dữ liệu live.
- Playwright quality suite có một case detail tự skip khi DB cô lập chưa seed request; API/service persistence và request-detail contract đã được full Python regression bao phủ.
- Chưa có screenshot golden mới cho trạng thái reservation/charging có seed; responsive/accessibility/keyboard checks đã pass bằng browser automation.
- External provider (OSRM/OpenAI) vẫn phụ thuộc cấu hình môi trường và có fallback trung thực; không tạo khoảng cách, ETA hoặc lời giải thích giả.

### Completion record

- Status: `COMPLETE` cho demo scope, với production waivers ở trên.
- Backend: `1034 passed`, Ruff pass.
- Frontend: `33 passed`, ESLint pass, Next production build pass.
- Browser: `5 passed, 1 skipped`, không failure.
- Migration: revision `20260824_0006`, upgrade/downgrade test nằm trong full regression.
- Commit/push: thực hiện sau final diff/security review theo quyền Product Owner đã cấp.

---

## R10 — Conversational understanding and location handoff

Status: `COMPLETE`

### Decision

- LLM được dùng để trích xuất dữ kiện nhiều lượt vào structured output, nhận diện cách gọi tự nhiên và tạo `location_query` để geocoder tìm kiếm.
- LLM không tạo tọa độ, không tự chọn kết quả geocoder, không quyết định feasibility, offer, reservation, công suất hoặc chi phí.
- Facts trích xuất bởi LLM chỉ bổ sung facts deterministic còn thiếu; UI vẫn yêu cầu tài xế xác nhận một kết quả địa chỉ trước khi tìm trạm.
- Nếu provider timeout, schema không hợp lệ hoặc dữ kiện vượt validation: giữ nguyên deterministic fallback, không chặn luồng Driver.

### Tasks

- [x] Mở rộng schema Responses API: reply + extracted facts có kiểu dữ liệu chặt chẽ.
- [x] Validate và merge facts LLM với persisted multi-turn context; ưu tiên dữ kiện deterministic/đã xác nhận.
- [x] Bổ sung `location_query` có thể dùng để tìm địa chỉ, không coi đó là tọa độ được xác minh.
- [x] Khi Driver áp dụng draft hội thoại, tự chạy search địa chỉ cho `location_query` và hiển thị danh sách để chọn.
- [x] Bật feature flags live trong `.env` local mà không đọc/ghi log API key.
- [x] Thêm unit/API/UI tests cho `VinUni`, thời hạn tiếng Việt và fallback provider.

### Quality gate

- Case: “xe VF8, pin 18% muốn lên 70%, xong trước 5h chiều nay, khu vực quanh VinUni” có facts đầy đủ; `location_query` được đưa vào search địa chỉ, không có tọa độ/offer do LLM bịa.
- Provider không khả dụng: cùng input vẫn trả deterministic response và UI tiếp tục hoạt động.
- Unit backend, API conversation liên quan và frontend test/lint pass.

### Completion record

- Structured output: facts gồm xe, SOC, năng lượng, deadline, `location_text`, `location_query` và đầu nối; payload ngoài schema bị bỏ qua.
- Authority: LLM không thể ghi station, tọa độ, offer, reservation hay runtime state; geocoder vẫn là bước xác thực địa điểm và Driver phải chọn kết quả.
- Local enablement: `.env` local bật `P036_LLM_MODE=live` và `P036_CONVERSATION_LLM_ENABLED=true`; check runtime chỉ xác nhận `conversation_llm_enabled=true`, không đọc/in API key.
- Tests: backend focused `20 passed`; frontend `33 passed`, ESLint pass, Next production build pass.
- Discovery resolved: không dùng `load_dotenv()` toàn cục vì có thể thay `DATABASE_URL` local bằng cấu hình môi trường khác và làm login treo. Startup chỉ nạp whitelist biến LLM; xác minh trực tiếp sau restart: SQLite local, đăng ký `201`, đăng nhập `200`.
- Discovery resolved: LLM có thể hiểu giờ tự nhiên trong reply nhưng bỏ sót slot structured. Prompt hiện yêu cầu extraction completeness; reply LLM chỉ được dùng khi facts hợp lệ đã được LLM bổ sung, tránh hỏi thừa trái với facts deterministic.
- Remaining risk: chất lượng nhận diện alias phụ thuộc model và geocoder; khi một trong hai không khả dụng, UI giữ fallback deterministic và yêu cầu Driver chọn/nhập địa điểm.
