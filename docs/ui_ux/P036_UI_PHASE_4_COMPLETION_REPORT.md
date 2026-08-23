---
title: "P-036 UI Phase 4 Completion Report"
description: "Báo cáo hoàn thiện accessibility, responsive, state resilience, visual regression và cross-browser hardening"
status: "Completed"
date: "2026-08-22"
---

# Báo cáo hoàn thành P-036 UI Phase 4

## A. Baseline

Baseline được ghi trước khi sửa code Phase 4.

```text
Product:
- Lượt đầu chạy song song với Application: 29/31 PASS, 2 fault-reroute tests không nhận được verified alternative dưới contention.
- Rerun tuần tự trên tài nguyên sạch: 31/31 PASS trong 169.94s.

Application:
- 27/27 PASS trong 109.22s.

Frontend unit:
- 22/22 PASS.

Lint:
- PASS.

Build:
- PASS.
- /driver: 14.3 kB, First Load JS 120 kB.
- /operator: 6.99 kB, First Load JS 118 kB.

E2E:
- 12 scenarios.
- 10 first-attempt PASS.
- 0 PASS after retry.
- 2 final failures: reset-after-fault và repeatability không nhận được Top-K sau toàn bộ clean retries.
```

Baseline cho thấy Product/Application pass khi chạy tuần tự, nhưng browser load có HiGHS jitter thực tế. Phase 4 không đổi solver budget, objective, verifier hoặc business semantics để che jitter này.

## B. Accessibility audit

```text
Tool:
- @axe-core/playwright 4.10.2

Routes/states tested:
- /driver empty
- /driver Top-K
- /driver ActionProposal
- /driver fault
- /operator clean
- /operator fault/request detail
- /operator Copilot answer

Violations before:
- Critical: 0
- Serious: color-contrast trên /driver empty, 7 nodes
- Serious: color-contrast trên /operator clean, 15 nodes
- Moderate: 0 trong baseline scan
- Minor: 0 trong baseline scan

Violations fixed:
- 22 contrast nodes thuộc cùng rule color-contrast.
- Global focus visibility, landmark/navigation semantics, aria-current, table caption/header semantics và live-region semantics được harden thủ công ngoài axe rule trên.

Remaining:
- Critical: 0
- Serious: 0
- Moderate: 0 trong các state được scan
- Minor: 0 trong các state được scan
```

Không suppress axe rule hàng loạt. Các scan cuối in danh sách violation rỗng cho mọi state nêu trên.

## C. Keyboard audit

| Flow | Result | Issue found | Fix |
|---|---|---|---|
| Driver composer: Tab → nhập request → Enter | PASS | Focus ring toàn cục chưa nhất quán | Thêm focus-visible ring 3px cho native control và phần tử có `tabindex` |
| Driver evidence: Tab → mở disclosure | PASS | `summary` chưa được bao phủ đầy đủ bởi focus style | Bổ sung `summary:focus-visible`, giữ disclosure native |
| Driver acceptance: Tab → chọn verified option → Enter | PASS | Touch/focus target có chỗ nhỏ hơn chuẩn mong muốn | Chuẩn hóa interactive target tối thiểu 44px |
| Operator attention: Tab → mở request | PASS | Navigation/current route chưa có semantics đầy đủ | Dùng `nav`, `aria-label`, `aria-current` và native link/button |
| Operator Copilot: Tab → nhập → submit | PASS | Dynamic answer/error cần announcement rõ | Dùng status/live-region có mức ưu tiên phù hợp |
| Skip navigation | PASS | Không có đường bỏ qua shell navigation | Thêm skip link tới `#main-content` |

Các test keyboard dùng phím thật; không thay thao tác được kiểm tra bằng `click()`.

## D. Responsive audit

| Viewport | Route | Result | Overflow | Notes |
|---|---|---|---|---|
| 1440 × 1000 | `/driver`, `/operator` | PASS | Không | Hai cột giữ hierarchy desktop |
| 1280 × 800 | `/driver`, `/operator` | PASS | Không | Surface và controls không bị ép |
| 1024 × 768 | `/driver`, `/operator` | PASS | Không | Grid chuyển layout phù hợp tablet ngang |
| 768 × 1024 | `/driver`, `/operator`, detail routes | PASS | Không | Reading order một cột rõ ràng |
| 430 × 932 | `/driver`, `/operator` | PASS | Không | Controls ≥ 44px, text dài wrap |
| 390 × 844 | `/driver`, `/operator`, detail routes | PASS | Không | Operator mobile/Copilot/timeline usable |
| 375 × 812 | `/driver`, `/operator` | PASS | Không | Không page-level horizontal overflow |

Các assertion mobile kiểm tra chính xác:

```text
document.documentElement.scrollWidth
==
document.documentElement.clientWidth
```

Policy table được giữ trong local scroll region có accessible label; page không overflow.

## E. Visual/system polish

- Typography: nâng các caption 7–9px lên dải 10–12px, chuẩn hóa body/section hierarchy và tabular numerals cho số liệu.
- Spacing: áp dụng khoảng cách theo grid 8px, giảm magic spacing và giữ panel density khác nhau cho Driver/Operator.
- Focus: focus ring tương phản cao 3px, không remove native accessibility semantics.
- Status: mọi verified, unresolved, fault, disrupted và stale state đều có text, không dựa riêng vào màu.
- Surface: giữ border/surface nhẹ, không thêm gradient, glassmorphism hoặc shadow trang trí lớn.
- Table: thêm caption, `scope="col"`, region label và mobile local overflow.
- Timeline: DOM order giữ đúng logical order; authority và event state có label bằng chữ.
- Rail: logical DOM order, text status đầy đủ và chuyển vertical flow trên mobile.
- Long text: thêm `min-width: 0`, `overflow-wrap` và wrapping cho request, response, ID, source version và evidence ref.
- Bundle sanity: `/driver` tăng khoảng 0.2 kB lên 14.5 kB; `/operator` tăng khoảng 0.16 kB lên 7.15 kB. Không có material bundle blocker.

## F. Empty/loading/error/stale hardening

### Driver

- Empty state vẫn giữ chat composer là primary interaction, không render stale offer/proposal.
- Recommendation, acceptance, revalidation, fault và reset có status announcement phù hợp.
- Business safe failure tiếp tục tách khỏi transport/backend error.
- Retry recommendation chỉ replay request đọc/đánh giá phù hợp; acceptance và demo runtime mutation không được tự động replay.
- Khi mutation response thất bại, UI clear current business artifact và chỉ cho safe GET refresh để đọc Product truth mới nhất.

### Operator

- Needs Attention empty state vẫn không fabricate incident.
- Snapshot surfaces có loading/error độc lập.
- Request, station và events detail phân biệt loading, not-found, transport error và stale retained data.
- Retry snapshot/comparison là GET/read retry, không tạo mutation.

### Copilot

- Loading, long answer, evidence refs và transport error giữ riêng khỏi snapshot business state.
- Context sequence guard tiếp tục chặn late response gắn nhầm request.
- Không có generic mutation retry hoặc mutation CTA.

### Policy comparison

- Missing/failed fetch không fabricate row hoặc score.
- Nếu giữ bảng từ lần đọc thành công gần nhất, bảng được label rõ là có thể đã cũ.
- Metric và provenance tiếp tục dùng payload thật, không tự tạo winner/rank.

## G. Stale snapshot behavior

Khi Operator đã có snapshot thành công nhưng refresh tiếp theo thất bại:

```text
last successful snapshot remains visible
+
"Dữ liệu có thể đã cũ"
+
"Không thể tải trạng thái mới nhất"
+
safe GET retry
```

Không invent canonical timestamp. Current snapshot không bị trình bày như fresh. Comparison và detail routes dùng cùng nguyên tắc: giữ continuity chỉ khi có dữ liệu trước đó, luôn có stale label; nếu chưa có dữ liệu thì hiện transport error thay vì empty-business state.

## H. Reduced motion

Các animation/transition bị ảnh hưởng:

- recommendation loading pulse;
- result entrance;
- rail/disclosure transition;
- transcript smooth scroll;
- button/surface transition.

Với `prefers-reduced-motion: reduce`, animation và transition được rút về gần như tức thời, loading pulse bị tắt và transcript dùng scroll behavior `auto`. Không có continuous decorative animation, fake solver progress hoặc fake charging motion.

## I. Cross-browser

```text
Chrome:
- Full 30-scenario scope.
- 25 first-attempt PASS trong full run.
- 4 PASS qua Playwright clean retry.
- 1 scenario hết hai retry trong full run, sau đó PASS ngay clean standalone retry.
- Final scenario failures: 0.

Firefox:
- Representative Driver fault + Operator mobile smoke PASS first attempt.

WebKit:
- Representative smoke gặp recommendation safe failure lần đầu.
- PASS sau 1 clean retry.
- Final failures: 0.
```

Firefox/WebKit dùng browser binaries riêng và không kế thừa Chrome channel. Cross-browser scope có chủ đích nhỏ hơn Chrome full suite.

## J. Visual regression

```text
Tool:
- Playwright screenshot assertions

Snapshot states:
- Driver empty
- Driver Top-K
- Driver ActionProposal
- Driver affected session/fault
- Operator clean desktop
- Operator clean mobile
- Operator fault station
- Operator affected work

Baseline location:
- frontend/e2e/visual-regression.spec.js-snapshots/

Result:
- 3/3 visual test scenarios PASS without baseline update.
- 8/8 intended Win32 snapshots compared successfully.
```

Scenario setup dùng Product backend thật và reset deterministic. Test không hide business content bằng CSS để ổn định ảnh.

## K. Tests added

- Accessibility: `frontend/e2e/accessibility.spec.js`.
- Keyboard: `frontend/e2e/keyboard.spec.js`.
- Responsive/overflow: `frontend/e2e/responsive.spec.js`.
- Network failure/stale snapshot: `frontend/e2e/network-resilience.spec.js`.
- Reduced motion: `frontend/e2e/reduced-motion.spec.js`.
- Visual regression: `frontend/e2e/visual-regression.spec.js` và 8 baselines.
- Cross-browser representative workflow: `frontend/e2e/cross-browser-smoke.spec.js`.
- Cross-browser runner: `frontend/playwright.cross-browser.config.mjs`.

Network tests chỉ intercept transport request để kiểm tra UX failure; không mock business truth.

## L. E2E stability

```text
Chrome logical scenarios total: 30
First-attempt PASS in full run: 25
PASS after built-in clean retry: 4
PASS after standalone clean scenario retry: 1
Final FAIL after clean retry policy: 0
```

Full orchestration lần đầu có exit code 1 vì scenario Why hết 2 retries trước khi có Top-K. Scenario này PASS ngay lần đầu khi rerun riêng với backend/frontend sạch. Báo cáo không gọi kết quả này là “30/30 clean pass”.

Jitter quan sát được đều xảy ra ở recommendation/reroute trước assertion UI. Không có old-offer fallback, fake offer, business retry trong conversation, giảm solver budget hoặc nới assertion. Infrastructure giữ một worker và giới hạn BLAS/OpenMP threads; mỗi Playwright retry reset Product state trước scenario.

## M. Validation

```text
Product:
PASS — 31/31 in 169.31s

Application:
PASS — 27/27 in 110.09s

Frontend unit:
PASS — 22/22

Accessibility:
PASS — no critical/serious violations in tested states

Keyboard:
PASS — 3/3, first attempt

Lint:
PASS

Build:
PASS

Chrome E2E:
PASS after bounded clean scenario retry
25 first-attempt + 5 retried + 0 final failures

Firefox smoke:
PASS — first attempt

WebKit smoke:
PASS — after 1 clean retry

Visual regression:
PASS — 3/3 scenarios, 8/8 snapshots

Desktop:
PASS

Tablet:
PASS

Mobile:
PASS
```

Production build sau Phase 4:

```text
/driver: 14.5 kB, First Load JS 121 kB
/operator: 7.15 kB, First Load JS 119 kB
```

## N. Authority audit

```text
Runtime authority unchanged
Verifier authority unchanged
Workflow authority unchanged
Agent authority unchanged
Copilot remains read-only
Offer != reservation
Acceptance != commit
ActionProposal != commit
UNRESOLVED != PROVEN_INFEASIBLE
No reservation fabricated
No commit fabricated
No movement fabricated
No charging progress fabricated
No solver semantics changed
```

Phase 4 không sửa solver, verifier, runtime transitions, economics hoặc policy algorithms.

## O. Remaining gaps

### Phase 4 blocker

Không còn blocker đã biết.

### Phase 5 acceptance work

- Chạy full acceptance sequence từ reset sạch theo script demo end-to-end chính thức.
- Tiếp tục báo cáo first-attempt/retry minh bạch vì HiGHS jitter vẫn có thể xuất hiện dưới browser load.
- Xác nhận final acceptance matrix trên môi trường CI/release mục tiêu.

### Future Product wiring

- Product chưa expose canonical last-updated timestamp cho stale snapshot; UI không tự invent timestamp.
- Không có SSE/polling mới; Operator vẫn refresh theo interaction hiện hành.
- Full canonical charging lifecycle vẫn ngoài phạm vi và không được fabricate.
- `npm audit --omit=dev` còn 3 high transitive advisories trong Next.js dependency chain; automated fix yêu cầu major upgrade Next 16.3.2 nên không được đưa vào Phase 4 để tránh framework/semantic regression. Cần một dependency-upgrade workstream riêng.

Performance sanity: không phát hiện excessive polling, huge duplicated list hoặc material layout-thrash blocker.

## P. Phase 4 verdict

```text
PHASE 4 PASS — READY FOR PHASE 5
```

Verdict dựa trên regression backend/frontend pass, accessibility không còn critical/serious violation ở các state được audit, keyboard/responsive/network/visual tests pass và toàn bộ Chrome logical scenarios cuối cùng pass theo bounded clean retry policy đã công khai.
