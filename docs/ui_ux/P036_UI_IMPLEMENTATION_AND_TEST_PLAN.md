---
title: "P-036 UI Implementation and Test Plan"
description: "Kế hoạch triển khai giao diện theo phase, có quality gate và kiểm thử E2E cuối cùng"
status: "Proposed"
date: "2026-08-22"
---

> **Historical UI plan — superseded for the active rebuild.** Preserve its authority and regression checks, but use [`../plans/P036_PRODUCT_REBUILD_MASTER_PLAN.md`](../plans/P036_PRODUCT_REBUILD_MASTER_PLAN.md) for current information architecture, phase state and acceptance gates.

# Kế hoạch triển khai và kiểm thử P-036 UI

## 1. Mục tiêu

Triển khai P-036 UI theo từng phase nhỏ có quality gate, kiểm thử ngay sau mỗi phần, sau đó chạy một vòng End-to-End (E2E) hoàn chỉnh trên toàn bộ luồng Driver và Operator.

Không xây toàn bộ giao diện rồi mới kiểm thử ở cuối. Cách làm theo phase giúp phát hiện sớm lỗi state, API contract và tương tác giữa các màn hình trước khi chúng lan sang những phần tiếp theo.

## 2. Nguồn tham chiếu và thứ tự ưu tiên

Kế hoạch này dựa trên:

1. [P-036 UI Functional Specification V2](../product/reference/P036_UI_FUNCTIONAL_SPEC_V2.md), đặc biệt là:
   - lỗi state coherence và yêu cầu UI-0 tại dòng 104;
   - thứ tự triển khai UI-0 đến UI-8 tại dòng 1230;
   - Driver demo acceptance flow tại dòng 1293;
   - Frontend/Product acceptance criteria tại dòng 1362.
2. API Product hiện hành trong `src/product` và `src/api/routes/product.py`.
3. Các Product test hiện hành trong [`tests/test_product`](../../tests/test_product/).
4. Frontend hiện hành trong [`frontend`](../../frontend/).

Nếu tài liệu và implementation khác nhau, semantics có thẩm quyền của runtime, verifier, workflow và Product API hiện hành được ưu tiên. Chênh lệch phải được ghi nhận; không che giấu hoặc bù bằng state giả ở frontend.

## 3. Kết luận triển khai

> Chia việc xây dựng thành các phase có quality gate, kiểm thử tại từng phase, rồi chạy full E2E trên trạng thái reset sạch.

Lý do:

- Đây không chỉ là thay đổi visual. UI-0 yêu cầu sửa tính nhất quán trạng thái Product/backend trước khi polish giao diện.
- Driver, fault recovery và Operator dùng chung trạng thái. Một lỗi stale proposal có thể xuất hiện trên nhiều màn hình.
- Luồng Driver demo có 18 bước, đi qua recommendation, acceptance, revalidation, fault, reroute và Operator.
- [`frontend/package.json`](../../frontend/package.json) hiện có lệnh `lint` và `build`, nhưng chưa có browser E2E test runner.
- Tại thời điểm lập kế hoạch, luồng recommendation trong [`src/product/demo.py`](../../src/product/demo.py) cập nhật request state nhưng chưa bảo đảm xóa `proposal` và `accepted_station_id` cũ khi request mới thất bại hoặc cần clarification.

## 4. Nguyên tắc quality gate

Mỗi phase chỉ được xem là hoàn thành khi:

- acceptance criteria của phase đạt;
- regression test liên quan đã được bổ sung;
- các targeted test pass;
- frontend lint và build pass nếu phase có thay đổi frontend;
- không tạo dữ liệu hoặc authority semantics giả để làm UI trông hoàn chỉnh;
- thay đổi và giới hạn còn lại được ghi lại trước khi chuyển phase.

Nếu một gate thất bại, sửa và chạy lại phase đó trước khi tiếp tục. Không dồn lỗi sang vòng E2E cuối cùng.

## 5. Các phase triển khai

### Phase 0 — Baseline và state correctness

#### Mục tiêu

Khóa tính đúng đắn của Product state trước khi thay đổi cấu trúc giao diện.

#### Công việc

- Chạy bộ test hiện tại để ghi nhận baseline.
- Viết regression test cho chuỗi trạng thái:
  1. request thành công tạo verified offers;
  2. Driver chấp nhận một offer và nhận ActionProposal;
  3. cùng request ID gửi yêu cầu mới bị failure hoặc clarification;
  4. proposal và accepted station cũ không còn được hiển thị như state hiện hành.
- Kiểm tra reset xóa toàn bộ artifact gắn với request.
- Sửa Product state coherence:
  - stale proposal leakage;
  - accepted-station coherence;
  - reset coherence;
  - liên kết giữa request, offer, proposal và source version.
- Kiểm tra API contract sau khi sửa.

#### Kiểm thử

- Targeted regression tests cho stale state.
- Toàn bộ `tests/test_product`.
- API happy path, clarification, safe failure và reset.

#### Gate

Không chuyển sang Phase 1 nếu lỗi stale state chưa được tái hiện bằng test và khóa bằng regression test.

---

### Phase 1 — Driver core

Phase này gộp UI-1 và UI-2 trong functional spec.

#### Mục tiêu

Tạo trải nghiệm Driver cốt lõi, lấy hội thoại tự nhiên và Top-K verified options làm trọng tâm.

#### Công việc

- Dùng free-text chat làm primary input.
- Hiển thị lịch sử hội thoại Driver và Agent.
- Chuyển structured form thành phần hỗ trợ tùy chọn, collapsed mặc định.
- Thêm các trạng thái:
  - empty;
  - sending/loading;
  - clarification required;
  - safe failure;
  - backend unavailable.
- Đưa Top-K verified options lên thành decision artifact chính.
- Hiển thị đúng các trường hiện có trong payload:
  - travel, arrival, charging start và completion;
  - charger/connector;
  - optimization và verification status;
  - highest proven stage và source version;
  - economics cost, rank, currency và provenance khi có.
- Tách component dùng chung khi pattern thực sự lặp lại; tránh tạo component zoo.

#### Kiểm thử

- Component interaction cho chat, form disclosure và option selection state.
- API loading, error, clarification và safe-failure states.
- Frontend lint và production build.
- Desktop/mobile smoke test.

#### Gate

Driver phải gửi được natural-language request, xem được Top-K và evidence từ payload thật, đồng thời không hiển thị artifact của request trước.

---

### Phase 2 — Acceptance và fault recovery

Phase này gộp UI-3 và UI-4 trong functional spec.

#### Mục tiêu

Hoàn thiện chuỗi quyết định có kiểm chứng và fault recovery — luồng demo quan trọng nhất của Driver.

#### Công việc

- Chỉ cho phép chọn option có trạng thái `VERIFIED_FEASIBLE`.
- Hiển thị acceptance tách biệt với latest-state revalidation.
- Hiển thị Verified Decision Rail.
- Trình bày ActionProposal là đề xuất không ràng buộc.
- Hoàn thiện chuỗi:
  - fault;
  - disrupted;
  - alternatives evaluating;
  - fresh verified alternatives;
  - fresh acceptance;
  - revalidation;
  - ActionProposal mới.
- Proposal cũ phải biến mất hoặc được đánh dấu stale rõ ràng khi source state thay đổi.
- Không diễn đạt reroute như phương tiện đã tự động di chuyển.

#### Kiểm thử

- Browser E2E cho toàn bộ Driver flow.
- Kiểm tra snapshot/API state sau từng bước quan trọng.
- Regression test cho old proposal invalidation và fresh acceptance.
- Kiểm tra repeated fault và reset không tạo duplicate/stale events.

#### Gate

Driver phải hoàn tất được fault recovery bằng capability backend thật; proposal cũ không được xuất hiện như hiện hành sau fault hoặc state change.

---

### Phase 3 — Operator workspace

Phase này gộp UI-5, UI-6 và UI-7 trong functional spec.

#### Mục tiêu

Tạo workspace vận hành tập trung vào Needs Attention và hiển thị cùng một incident/state mà Driver vừa trải qua.

#### Công việc

- Giữ Needs Attention làm focal point.
- Hoàn thiện Network Now:
  - station health;
  - charger status;
  - site load/capacity;
  - current runtime minute;
  - affected work khi có.
- Hoàn thiện request/session detail.
- Tạo correlated authority timeline cho `RUNTIME`, `VERIFIER`, `WORKFLOW` và `AGENT`.
- Chuyển Operator Copilot từ fixed question thành conversation read-only:
  - input;
  - history;
  - suggested questions;
  - evidence references.
- Giữ và cải thiện four-policy comparison cùng fairness/provenance flags.

#### Kiểm thử

- Fault tạo từ Driver phải xuất hiện đúng trong Needs Attention và request detail của Operator.
- Operator phải thấy cùng request, incident, alternatives và workflow state.
- Copilot response phải có evidence refs phù hợp.
- Copilot không được tạo hoặc trình bày mutation action như reserve, commit, admit, move hoặc release.
- Frontend lint và build.

#### Gate

Driver và Operator phải đồng bộ trên cùng Product state; Operator Copilot vẫn hoàn toàn read-only.

---

### Phase 4 — Polish và hardening

Phase này tương ứng với UI-8 trong functional spec.

#### Mục tiêu

Hoàn thiện trải nghiệm, accessibility và khả năng chống lỗi sau khi các luồng chức năng đã ổn định.

#### Công việc

- Responsive cho desktop, tablet và mobile.
- Keyboard navigation và visible focus.
- Semantic headings, native controls và accessible disclosures.
- Live regions phù hợp cho loading/status.
- Touch target tối thiểu 44 px.
- Reduced-motion support.
- Hoàn thiện empty, loading, error và stale states.
- Chuẩn hóa typography, spacing, semantic color và restrained motion.
- Kiểm tra không có dữ liệu bịa:
  - battery percentage hoặc SoC không có nguồn;
  - fake charging progress;
  - reservation/commit giả;
  - vehicle movement giả;
  - tariff, revenue, profit hoặc balanced score không có trong payload.

#### Kiểm thử

- Frontend lint và production build.
- Accessibility checks.
- Keyboard-only smoke test.
- Responsive visual verification tại các viewport đại diện.
- Error/stale-state regression checks.

#### Gate

Các luồng chính phải dùng được trên desktop và mobile, không có accessibility blocker nghiêm trọng và không có nội dung vượt quá backend authority.

---

### Phase 5 — Full E2E acceptance

#### Mục tiêu

Xác nhận toàn bộ sản phẩm hoạt động từ đầu đến cuối trên browser thật và state backend thật.

#### Điều kiện bắt đầu

- Phase 0 đến Phase 4 đã qua gate.
- Backend và frontend build từ source hiện hành.
- Demo state được reset sạch.
- Không dùng dữ liệu hoặc state được sửa thủ công trong browser.

#### Luồng E2E bắt buộc

1. Mở `/driver` từ trạng thái sạch.
2. Gửi natural-language charging request.
3. Quan sát truthful loading.
4. Nhận Agent response và Top-K verified options.
5. Kiểm tra evidence và economics.
6. Gửi follow-up “Tại sao phương án này?”.
7. Chọn một verified option.
8. Quan sát latest-state revalidation.
9. Kiểm tra ActionProposal không ràng buộc.
10. Trigger supported fault demo.
11. Xác nhận lựa chọn/proposal cũ bị invalidated hoặc stale.
12. Quan sát disruption notification.
13. Nhận fresh verified reroute alternatives.
14. Thực hiện fresh acceptance.
15. Kiểm tra revalidation và ActionProposal mới.
16. Chuyển sang `/operator`.
17. Kiểm tra cùng incident trong Needs Attention, Network Now, request detail và authority timeline.
18. Hỏi Copilot và kiểm tra evidence refs.
19. Kiểm tra four-policy comparison và fairness/provenance.
20. Reset demo và chạy lại happy path để phát hiện state leakage hoặc duplicate events.

#### Gate cuối

- Full E2E pass trên browser thật.
- Targeted Product tests pass.
- Frontend component/integration tests pass.
- Frontend lint pass.
- Frontend production build pass.
- Không còn blocker trong acceptance criteria của functional spec.

## 6. Chiến lược kiểm thử

| Lớp kiểm thử | Mục đích | Thời điểm |
|---|---|---|
| Product unit/regression | Khóa state semantics, stale-state invariants và reset coherence | Phase 0 trở đi |
| API contract/integration | Xác nhận payload và transition frontend phụ thuộc | Mỗi phase thay đổi Product/API |
| Frontend component | Kiểm tra interaction, loading, error, stale và conditional rendering | Phase 1 trở đi |
| Browser E2E | Kiểm tra hành vi người dùng và đồng bộ Driver/Operator | Phase 2, Phase 3 và Phase 5 |
| Accessibility | Kiểm tra semantic controls, keyboard, focus và live regions | Phase 4 |
| Visual responsive | Kiểm tra hierarchy/layout trên desktop, tablet và mobile | Phase 1 smoke; Phase 4 đầy đủ |

## 7. Đề xuất công cụ E2E

Bổ sung Playwright làm browser E2E runner vì bộ test Python hiện tại chủ yếu bảo vệ Product semantics và API behavior. Chỉ lint/build không thể phát hiện đầy đủ các lỗi như:

- nút không hoạt động;
- loading bị treo;
- stale component vẫn hiển thị;
- Driver và Operator không đồng bộ;
- lỗi keyboard navigation;
- responsive layout bị vỡ;
- reset không cập nhật UI đúng.

Playwright test phải dùng reset API hoặc fixture có kiểm soát trước mỗi scenario để bảo đảm test độc lập và có thể lặp lại.

## 8. Ngoài phạm vi

Không bổ sung frontend-only controls hoặc animation để giả lập full normal charging lifecycle khi Product API chưa expose canonical runtime transitions tương ứng. Các hành vi sau chỉ được thêm sau khi có Product adapter/read-model wiring phù hợp:

- session admission từ ActionProposal;
- advance simulated charging time;
- charging completion;
- explicit vehicle departure;
- relocation/movement mutation.

Nếu phát sinh nhu cầu này, phải lập kế hoạch Product wiring riêng thay vì triển khai như UI polish.

## 9. Kết quả mong đợi

Sau khi hoàn tất kế hoạch:

- state correctness được khóa bằng regression tests;
- Driver có decision-focused experience với chat, Top-K, evidence, revalidation và recovery;
- Operator có operations-focused workspace đồng bộ với Driver state;
- Copilot vẫn read-only và có evidence refs;
- full E2E có thể chạy lặp lại từ reset sạch;
- không có frontend state hoặc nội dung vượt quá backend authority;
- lint, build, targeted tests và browser E2E đều có bằng chứng kết quả.
