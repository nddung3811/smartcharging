---
title: "P-036 UI Phase 1 Completion Report"
description: "Báo cáo triển khai Driver Core, API-to-UI mapping, test evidence và quality gate của UI Phase 1"
status: "Completed"
date: "2026-08-22"
---

# Báo cáo hoàn thành P-036 UI Phase 1

## A. Baseline

Phase 1 được triển khai trên state-correctness foundation đã PASS ở Phase 0. Trước khi thay đổi frontend, baseline được ghi nhận như sau:

```text
Product tests: 30 passed in 160.48s
Frontend lint: PASS sau khi khôi phục dependencies bằng npm ci
Frontend build: PASS sau khi khôi phục dependencies bằng npm ci
Frontend tests: NOT AVAILABLE — package.json chưa có test runner
```

Lần chạy đầu tiên của `npm run lint` và `npm run build` không khởi động được vì checkout chưa có `frontend/node_modules`. Không có source failure ở baseline; `npm ci` theo lockfile hiện hành đã khôi phục dependencies, sau đó lint và production build đều PASS.

Baseline `/driver` có structured form, danh sách offer và acceptance compatibility, nhưng chưa có free-text conversation history, loading feedback đầy đủ, evidence disclosure, economics comparison hoặc frontend test command.

## B. Existing API audit

### Driver request endpoint

```text
POST /api/product/driver/chat
body: { request_id, utterance }
```

Free-text request và structured request dùng chung endpoint này. Frontend không tạo pipeline business state riêng cho biểu mẫu.

### Why endpoint/path

Không có endpoint Why riêng. Why sử dụng lại:

```text
POST /api/product/driver/chat
body: { request_id: current_request_id, utterance: "Why Station B?" }
```

`ProductDemoService.chat()` nhận diện `why` hoặc `tại sao`, chọn offer từ `item.last_offers` của current request và trả explanation gắn với offer đang hiển thị. Frontend chuẩn hóa câu ngắn như `Tại sao B?` thành station mention mà backend parser nhận diện được; Why không tạo recommendation mới.

### Current request payload

Các field hiện có được audit trực tiếp:

```text
request_id
utterance
status
accepted_station_id
proposal
current_workflow
current_operational_state
current_verified_alternatives
driver_action
workflow_steps
authority_summary
```

### Offer fields thực tế

```text
offer_id
station_id
status
travel_minutes
arrival_minute
charger_id
connector
charger_power_kw
charging_start_minute
completion_minute
reason
optimization_status
verification_status
highest_proven_stage
preference
source_version
economic
recommendation_label
```

Các field offer có thể thiếu hoặc có giá trị `null` tùy kết quả backend. UI chỉ render field có giá trị; không tự tính arrival, charging time, completion hoặc power.

### Evidence fields thực tế

```text
optimization_status
verification_status
highest_proven_stage
source_version
reason
```

Payload demo thực tế trong happy path trả `optimization_status=FEASIBLE`, `verification_status=PASS`, `highest_proven_stage=CANONICAL_SOLUTION` và cùng exact `source_version` cho ba current offers. UI giữ nguyên canonical value, không đổi `FEASIBLE` thành `OPTIMAL` và không claim global optimality.

### Economics fields thực tế

Object `economic` hiện có:

```text
availability
estimated_procurement_cost
currency
provenance
proof_state
reason
ranking_applied
economic_rank
```

Happy-path demo hiện dùng evidence `PURE_SYNTHETIC`, currency `TEST_CURRENCY`, ranking applied và chi phí ước tính lần lượt `2.000`, `4.000`, `6.000`. UI hiển thị đúng currency backend; không đổi thành VND.

### Fields trong spec nhưng backend chưa expose

- không có recommendation intermediate-stage events; loading chỉ có thể dùng ngôn ngữ generic, không thể hiển thị tiến độ solver thật;
- không có explicit waiting-time field riêng;
- không có battery SoC, battery %, charging progress, reservation, booking, commit, driver price, revenue hoặc profit;
- economics không cung cấp tariff breakdown để UI tự diễn giải;
- Product chỉ expose verified offers trong current alternatives; proven-infeasible và unresolved station diagnostics không được expose dưới cùng option schema để render như Top-K selectable rows.

Các gap trên được giữ là missing state; frontend không fabricate dữ liệu thay thế.

## C. Files changed

### `frontend/app/driver/page.js`

- rewire `/driver` thành free-text-first conversation flow;
- giữ conversation history, composer state và disclosure state ở frontend chỉ cho presentation;
- lấy request, offers, proposal và accepted station từ Product/API;
- clear business artifacts ngay khi bắt đầu recommendation mới hoặc gặp API error;
- thêm request sequence guard để response cũ đến trễ không overwrite current request;
- reuse cùng chat path cho structured input và Why;
- giữ accept endpoint để tương thích behavior hiện hành nhưng không xây full Phase 2 rail;
- disable refresh và interaction trong lúc request đang chạy để tránh race.

### `frontend/components/driver/DriverCore.js`

- thêm `ConversationPanel`, `ChatMessage`, `ChatComposer` và truthful `RecommendationLoading`;
- thêm `StructuredRequestDisclosure` collapsed mặc định;
- thêm compact `CurrentDecision`;
- thêm primary `VerifiedOptionHero`, alternative rows, evidence disclosure và economics comparison;
- áp dụng selectable semantics chỉ cho `VERIFIED_FEASIBLE`;
- thêm semantic headings, native disclosure, labels, `aria-live`, alert và retry control.

### `frontend/components/driver/DriverCore.module.css`

- xây visual hierarchy calm, guided, neutral cho Driver;
- desktop hai cột Conversation/Current Decision và Top-K phía dưới;
- tablet/mobile một cột theo thứ tự Conversation → Top-K → Current Decision → Economics;
- thêm touch targets, keyboard focus compatibility, wrapping và responsive grids;
- mobile viewport 390px không có horizontal overflow;
- không dùng fake progress animation, decorative gradient hoặc glassmorphism.

### `frontend/lib/driver-view-model.mjs`

- tập trung API-to-UI mapping có thể test độc lập;
- tách chính xác `VERIFIED_FEASIBLE`, `PROVEN_INFEASIBLE`, `UNRESOLVED`;
- format station, minute, travel và economics mà không tạo giá trị thiếu;
- synthesize structured utterance;
- normalize Why utterance;
- phân loại clarification, safe failure và response;
- xử lý payload thực tế `verdict=PROVEN_INFEASIBLE/UNRESOLVED + offers=[]` thành business safe-failure presentation mà không collapse hai verdict.

### `frontend/components/Shell.js`

- hỗ trợ disable refresh trong khi current request đang chạy để tránh concurrent refresh làm thay current display.

### `frontend/app/details.css`

- bảo đảm refresh/role controls của Driver có hit target tối thiểu 44px;
- thêm disabled presentation cho refresh.

### `frontend/tests/driver-view-model.test.mjs`

- thêm frontend regression coverage bằng Node test runner có sẵn trong runtime;
- không cài React testing stack hoặc browser E2E stack mới trong Phase 1.

### `frontend/package.json`

- thêm `npm test` bằng built-in `node:test`;
- mở rộng lint coverage cho `.mjs` và frontend tests.

Không có Product/backend, solver, verifier, runtime, economics hoặc authority semantic nào bị thay đổi trong Phase 1.

## D. UI architecture implemented

### Conversation

Free-text composer là interaction chính. Conversation chỉ chứa Driver request, Agent response, clarification, safe failure và Why response; solver/verifier state không bị biến thành chat bubbles.

### Structured input

Biểu mẫu `Nhập nhanh bằng biểu mẫu` collapsed mặc định. Energy, deadline, connector, preference mode và station được synthesize thành natural-language utterance rồi gửi qua đúng `submitChat()` và `/driver/chat` path.

### Loading

Sau submit, UI hiện ngay generic staged language:

```text
Đã nhận yêu cầu
Đang xử lý các phương án khả thi
Đang xác minh kết quả
Đang chuẩn bị so sánh phương án
```

UI không hiển thị phần trăm, solver nodes, station-by-station progress hoặc claim economics đã hoàn tất. Loading biến mất trong cả success và error branches.

### Top-K

Current offers từ Product là decision artifact chính sau conversation. Rank đầu có hierarchy `ĐỀ XUẤT`; alternatives dùng layout quieter nhưng vẫn so sánh trực tiếp. Chỉ `VERIFIED_FEASIBLE` có action chọn.

### Evidence

Mỗi option có compact Solver/Verifier summary và native expandable technical detail. Canonical values được giữ nguyên; missing fields được omit.

### Economics

Cost, currency, rank, ranking-applied state, provenance và proof state chỉ xuất hiện khi `availability=EVALUATED` và backend có cost/currency. Missing economics không tạo `0`, `0 VND` hoặc weighted score.

### Why

Mỗi option có `Tại sao phương án này?`; free-text Why cũng được hỗ trợ. Cả hai reuse current request ID và current Product context.

### Error/state handling

Clarification, safe failure và backend connection error có presentation riêng. Backend error có retry và clear current business display; safe failure không lộ raw diagnostic enum như giant state.

## E. API → UI mapping

| API field | UI component | Human label | Fallback behavior |
|---|---|---|---|
| `station_id` | Option hero/row | `Trạm A/B/C` | `Trạm chưa xác định` nếu thiếu |
| `status=VERIFIED_FEASIBLE` | `StatusBadge` | `Khả thi — đã xác minh` | Select action enabled |
| `status=PROVEN_INFEASIBLE` | `StatusBadge` | `Đã chứng minh không khả thi` | Không selectable |
| `status=UNRESOLVED` | `StatusBadge` | `Chưa đủ bằng chứng` | Không selectable; giải thích không đồng nghĩa proven infeasible |
| `travel_minutes` | Option metrics | `Đi lại` | Omit nếu thiếu |
| `arrival_minute` | Option metrics | `Đến lúc` | Omit nếu thiếu; không tự tính |
| `charging_start_minute` | Option metrics | `Bắt đầu` | Omit nếu thiếu |
| `completion_minute` | Option metrics | `Hoàn tất` | Omit nếu thiếu |
| `charger_id` | Option metrics | `Bộ sạc` | Omit nếu thiếu |
| `connector` | Option metrics | `Đầu nối` | Omit nếu thiếu |
| `charger_power_kw` | Option metrics | `Công suất bộ sạc` | Omit nếu thiếu |
| `optimization_status` | `EvidenceDisclosure` | `Optimization status` / compact `Solver` | Omit nếu thiếu; giữ canonical enum |
| `verification_status` | `EvidenceDisclosure` | `Verifier` | Omit nếu thiếu; không dùng Agent làm authority |
| `highest_proven_stage` | `EvidenceDisclosure` | `Highest proven stage` | Omit nếu thiếu |
| `source_version` | `EvidenceDisclosure`, Current Decision | `Source version`, `Bằng chứng nguồn` | `Chưa có` nếu current offers rỗng |
| `economic.estimated_procurement_cost` | Option cost/Economics | `Chi phí điện ước tính` | Omit toàn bộ cost nếu missing/incompatible |
| `economic.currency` | Option cost/Economics | Backend currency | Không thay bằng VND |
| `economic.economic_rank` | Option cost/Economics | `Hạng kinh tế` | Omit nếu thiếu |
| `economic.ranking_applied` | Evidence metadata | `Ranking: Đã áp dụng` | Không claim ranking nếu false/missing |
| `economic.provenance` | Evidence/Economics | `Nguồn` | Omit nếu thiếu |
| `economic.proof_state` | Evidence detail | `Proof state` | Omit nếu thiếu |
| `recommendation_label` | Option title/Economics | Label do Product cung cấp | Dùng neutral `Phương án hợp lệ` nếu thiếu |

## F. State handling

### Empty

- composer visible;
- structured form collapsed;
- welcome question và ba suggestion utterances;
- không render SAFE_FAILURE, old offers, old proposal hoặc technical rail rỗng.

### Loading

- local presentation state `busy/operation` bật trước API call;
- controls và refresh bị disable;
- truthful generic loading hiện trong conversation;
- no fake percentage hoặc runtime progress.

### Success

- Agent response được append vào conversation;
- current offers được thay thế toàn bộ bằng response hiện hành;
- Top-K, evidence và economics render trực tiếp từ payload.

### Clarification

- hiển thị như Agent conversation;
- actual API smoke trả `CLARIFICATION_REQUIRED`, `offers=[]`, `proposal=null`, `accepted_station_id=null`;
- old Top-K và proposal không render.

### Safe failure

- `SAFE_FAILURE`, `PROVEN_INFEASIBLE + no offers` và `UNRESOLVED + no offers` được trình bày bằng human copy phù hợp;
- `PROVEN_INFEASIBLE` không bị gọi là unresolved;
- `UNRESOLVED` không bị gọi là proven infeasible;
- actual API smoke với impossible request trả 0 offers, proposal/accepted station đều null và UI mapping không lộ raw diagnostic reply.

### Backend error

- loading kết thúc;
- connection error hiển thị trong `role=alert` với retry;
- current request/offers/proposal display được clear, không dùng stale artifact làm fallback.

### New request

- non-Why request clear current business display trước khi gửi;
- result đến trễ bị bỏ qua bằng request sequence token;
- current offers luôn lấy từ `result.offers` hoặc `request.current_verified_alternatives` của chính response hiện hành.

Phase 0 invariant tiếp tục được giữ:

```text
current request
↕
current verified offers
↕
Workflow working state
↕
accepted station
↕
exact source/evidence version
↕
current ActionProposal
```

Frontend chỉ giữ local presentation state; không cache accepted station, proposal hoặc runtime state thành source of truth.

## G. Tests added

Frontend có 8 test cases:

1. structured form synthesize utterance và dùng cùng natural-language request path;
2. short Why input được normalize cho backend station parser;
3. current offers chỉ đến từ current Product response, không fallback sang old offers;
4. verified/infeasible/unresolved labels và selectability giữ riêng;
5. evidence canonical fields và minute formatting không bị thay semantics;
6. economics chỉ render evaluated non-missing evidence, missing không thành zero;
7. clarification và ba safe-failure shapes tạo conversational copy, không giữ offers hoặc lộ raw diagnostic;
8. Driver source bảo vệ primary chat, truthful loading, backend error, accessible disclosure và live region.

Ngoài frontend tests, actual API/browser smoke đã kiểm tra:

- natural-language happy path trả ba verified offers cùng source version;
- Why station B giữ current Top-K ba offers và trả grounded explanation;
- clarification clear offers/proposal/accepted station;
- proven-infeasible request trả no offers và không leak artifact;
- backend unavailable hiện error/retry riêng;
- desktop 1440px và emulated mobile 390px render đúng hierarchy.

## H. Validation results

```text
Product tests:
PASS — 30 passed in 160.11s

Frontend tests:
PASS — 8 passed, 0 failed

Frontend lint:
PASS

Frontend production build:
PASS — Next.js 15.5.23, /driver 10.5 kB, First Load JS 117 kB

Desktop smoke:
PASS — Chrome headless 1440px

Mobile smoke:
PASS — Chrome DevTools emulation 390px
       innerWidth=390, clientWidth=390, scrollWidth=390
```

Browser smoke observations:

- empty state không có stale offer hoặc giant enum;
- happy-path Top-K phân biệt hero và alternatives, hiển thị real payload values;
- mobile không tràn ngang và controls giữ usable width;
- backend-error state dừng loading, có retry và không giữ business artifact cũ.

Không chạy full benchmark. Không giảm solver budget. Không commit và không push.

## I. Screens implemented

### Route

```text
/driver
```

### Components hoàn thành trong phạm vi Phase 1

```text
ConversationPanel
ChatMessage
ChatComposer
StructuredRequestDisclosure
RecommendationLoading
CurrentDecision (compact)
VerifiedOptionHero/primary card
VerifiedOptionRow/alternative card
EvidenceDisclosure
StatusBadge
EconomicComparison
```

Không claim Operator screen, full Verified Decision Rail, fault/reroute UX hoặc ActionProposal redesign.

## J. Remaining gaps

### Phase 1 blocker

```text
None.
```

### Phase 2 work

- browser E2E infrastructure và full interaction automation;
- acceptance/revalidation lifecycle visualization;
- current/stale ActionProposal presentation;
- flagship fault → invalidation → reroute → fresh acceptance flow;
- full Verified Decision Rail.

### Phase 3 work

- Operator Needs Attention;
- Network Now;
- request/session timeline;
- Operator Copilot và policy comparison redesign.

### Future Product wiring

- intermediate recommendation stage events nếu Product muốn truthful granular progress;
- option-shaped proven-infeasible/unresolved diagnostics nếu Product muốn Driver so sánh non-selectable diagnostic rows;
- explicit waiting-time hoặc richer tariff breakdown nếu backend authority bổ sung;
- localized Agent/clarification response copy từ backend; Phase 1 giữ nguyên grounded backend reply khi endpoint đã cung cấp reply.

Các mục trên không phải Phase 1 failure và frontend không tạo dữ liệu giả để che gap.

## K. Phase 1 verdict

> **PHASE 1 PASS — READY FOR PHASE 2**

Phase 1 đạt quality gate: natural-language conversation là primary interaction, Top-K verified options là primary decision artifact, evidence/economics phản ánh backend truth, Why giữ current context, các trạng thái empty/loading/clarification/safe failure/backend error được tách rõ, responsive desktop/mobile usable, Phase 0 regressions tiếp tục PASS và không có authority semantic nào bị thay đổi.
