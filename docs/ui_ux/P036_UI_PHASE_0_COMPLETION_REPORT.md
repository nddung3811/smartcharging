---
title: "P-036 UI Phase 0 Completion Report"
description: "Báo cáo baseline, state-correctness fix, regression coverage và quality gate của UI Phase 0"
status: "Completed"
date: "2026-08-22"
---

# Báo cáo hoàn thành P-036 UI Phase 0

## 1. Kết luận

> **PHASE 0 PASS — READY FOR PHASE 1**

Phase 0 đã khóa lỗi stale state tại Product/backend layer. Current request, verified offers, Workflow working state, accepted station và ActionProposal hiện được đồng bộ theo cùng request context và exact source/evidence version.

Phase này không redesign Driver UI, không triển khai Operator workspace và không thêm frontend-only state.

## 2. Phạm vi và nguồn tham chiếu

Việc triển khai tuân theo:

1. [P-036 UI Functional Specification V2](../product/reference/P036_UI_FUNCTIONAL_SPEC_V2.md), đặc biệt là yêu cầu UI-0 về state correctness.
2. [P-036 UI Implementation and Test Plan](P036_UI_IMPLEMENTATION_AND_TEST_PLAN.md), Phase 0 và quality gate tương ứng.
3. Product authority boundaries hiện hành:
   - Runtime là authority của physical/runtime state;
   - Verifier là authority của feasibility evidence;
   - Workflow là authority của acceptance, freshness, revalidation và ActionProposal lifecycle;
   - Agent chỉ giải thích và orchestration trong phạm vi được phép.

Các semantics sau được giữ nguyên:

```text
Offer != reservation
Acceptance != commit
ActionProposal != commit
UNRESOLVED != PROVEN_INFEASIBLE
```

## 3. Baseline trước khi sửa

Lệnh baseline:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_product -q
```

Kết quả:

```text
24 passed in 140.82s
```

Behavior tại baseline:

- successful recommendation trả verified offers;
- explicit acceptance chạy latest-state revalidation và có thể tạo non-binding ActionProposal;
- clarification và safe failure trả offers rỗng;
- reset dựng lại Product demo baseline;
- API happy path hoạt động.

Baseline chưa kiểm tra chuỗi `proposal hiện hành → recommendation turn mới`. Khi bổ sung regression tests trước fix, kết quả là:

```text
5 failed, 1 passed
```

Các failure đã chứng minh proposal và accepted station cũ bị leak qua API sau SAFE_FAILURE, clarification, successful recommendation mới và fault invalidation.

## 4. Root cause

State hiện hành của Product được lưu trong `ProductDemoService.requests`, với mỗi request được biểu diễn bởi `ProductRequest` trong [`src/product/demo.py`](../../src/product/demo.py).

Defect xuất phát từ ba điểm:

1. `recommend()` cập nhật `working_state`, `status`, `last_offers`, `last_reply` và `reroute_offers`, nhưng không invalidated `proposal` và `accepted_station_id` của recommendation context trước đó.
2. Normal acceptance tạo `ProductRequest.proposal` và `accepted_station_id`, nhưng không cập nhật `ProductRequest.working_state` bằng working state sau revalidation. Product mirror và Workflow state vì vậy có thể mô tả hai lifecycle khác nhau.
3. Fault/reroute chỉ xóa proposal trong nhánh có reroute offers; accepted station và nhánh reroute failure/no-offer chưa được invalidated đầy đủ.

Audit source-version còn phát hiện:

- telemetry recovery có thể tăng canonical source version nhưng vẫn giữ reroute offers từ version trước;
- một authoritative state change ở station khác có thể để offer cũ tiếp tục visible cho đến lúc acceptance chạy revalidation.

API serialize trực tiếp Product read-model, nên các artifact trên xuất hiện như current state thay vì history hoặc stale state.

## 5. State invariant đã triển khai

Invariant của Phase 0:

```text
current request
↕
current verified offers
↕
Workflow working state
↕
current acceptance / accepted station
↕
exact source/evidence version
↕
current ActionProposal
```

Implementation hiện bảo đảm:

- Product đồng bộ `proposal` và `accepted_station_id` từ `working_state.latest_action_proposal` do Workflow trả về;
- recommendation turn mới không có current proposal sẽ tự clear Product proposal mirror và accepted station;
- SAFE_FAILURE và clarification không giữ offers, acceptance hoặc proposal của context trước;
- successful recommendation mới yêu cầu fresh acceptance, kể cả khi dùng lại cùng `request_id`;
- fault/reroute invalidated artifact cũ trong cả success, no-alternative và failure paths;
- canonical source-version change xóa visible offers, pending offers, acceptance và proposal thuộc version trước;
- source-version invalidation không tự tạo offer, reroute, reservation, commit hoặc runtime mutation;
- reset xóa request store, reroute artifacts, request-specific notifications và fault/workflow artifacts về baseline.

Frontend không cần tự suy đoán proposal có còn current hay không. API schema không thay đổi; semantics của current fields được sửa cho đúng.

## 6. Files changed

### [`src/product/demo.py`](../../src/product/demo.py)

- Thêm một đường đồng bộ Product acceptance/proposal mirror từ Workflow working state.
- Invalidate current artifacts khi có recommendation context mới.
- Hoàn thiện fault/reroute invalidation cho success, no-offer và failure.
- Invalidate artifacts có exact source version khác canonical version hiện hành.
- Giữ nguyên Runtime, Verifier, solver, economics và Agent authority semantics.

### [`tests/test_product/test_product_mvp.py`](../../tests/test_product/test_product_mvp.py)

- Thêm regression tests cho success, acceptance, proposal, SAFE_FAILURE, clarification, reset, successful recommendation mới và fault invalidation.
- Thêm assertion liên kết request, selected offer, accepted station, proposal và source version.

### [`tests/test_application/test_telemetry_product_workflow.py`](../../tests/test_application/test_telemetry_product_workflow.py)

- Khóa behavior source-version invalidation trên telemetry recovery.
- Xác nhận offer cũ biến mất trước acceptance khi authoritative state đã đổi version.

Không có thay đổi frontend.

## 7. Regression coverage

### Scenario A — success → acceptance → proposal

Kiểm tra:

- verified offers tồn tại;
- accepted station thuộc current request;
- ActionProposal thuộc đúng request và selected offer;
- proposal source version khớp verified offer source version;
- Product proposal mirror khớp Workflow `latest_action_proposal`.

### Scenario B — success → proposal → new SAFE_FAILURE

Kiểm tra:

- current offers rỗng;
- old accepted station bị clear;
- old proposal bị clear;
- old offer IDs không còn xuất hiện như current.

### Scenario C — success → proposal → clarification required

Kiểm tra:

- clarification vẫn hoạt động;
- current verified alternatives rỗng;
- acceptance và proposal của context trước không leak qua API.

### Scenario D — reset

Test tạo proposal, fault, reroute offers và notifications trước khi reset.

Sau reset:

- current request là `None`;
- offers và notifications rỗng;
- Product request store rỗng;
- fault, disruption và verified-alternative events không còn trong reset baseline;
- station health và demo mode trở về baseline hiện hành.

### Scenario E — successful recommendation mới

Kiểm tra:

- chỉ offers của recommendation context mới còn current;
- accepted station và proposal cũ bị clear;
- Workflow không giữ `latest_action_proposal` cũ;
- serialized offer versions khớp pending-offer versions hiện hành.

### Source-version và fault coverage bổ sung

- fault invalidation xóa cả old proposal và old accepted station;
- telemetry recovery không tiếp tục expose reroute offers từ canonical version trước;
- authoritative change ở station khác invalidated visible offer cũ trước acceptance.

## 8. Validation evidence

### Product tests

```text
30 passed in 160.67s
```

### Final combined validation

Command:

```powershell
.\.venv\Scripts\python.exe -m pytest `
  tests/test_product `
  tests/test_application/test_telemetry_product_workflow.py `
  tests/test_data_pipeline/test_phase5_consumers.py `
  tests/test_data_pipeline/test_phase6_vinuni_telemetry.py `
  -q
```

Result:

```text
46 passed in 320.36s
```

### Static checks

```text
Ruff, changed Python files: PASS
git diff --check: PASS
Frontend lint: NOT RUN — frontend không thay đổi và frontend worktree sạch
Frontend build: NOT RUN — frontend không thay đổi
Full benchmark: NOT RUN — ngoài phạm vi Phase 0
```

Không giảm solver budget. Không commit hoặc push trong Phase 0.

## 9. Quality gate

| Điều kiện | Kết quả |
|---|---|
| Defect được tái hiện bằng regression test | PASS |
| Regression tests pass sau fix | PASS |
| Old proposal không còn current sau invalidation | PASS |
| Old accepted station không còn current | PASS |
| Old offers không mix với request/source state mới | PASS |
| Reset không để lại request-specific stale artifacts | PASS |
| Request, offers, Workflow, acceptance và proposal coherent | PASS |
| Source/evidence version coherence | PASS |
| API happy path | PASS |
| Clarification | PASS |
| Safe failure | PASS |
| Product tests | PASS |
| Authority boundaries được giữ nguyên | PASS |
| Không thêm fake UI/runtime state | PASS |

## 10. Remaining gaps

### Phase 0 blocker

Không có.

### Phase 1 work

Các hạng mục sau vẫn ngoài phạm vi và chỉ bắt đầu trong Phase 1:

- Driver free-text chat UI;
- Top-K visual và evidence presentation;
- loading, error và interaction states của frontend;
- component-level và browser interaction tests.

### Future test hardening

Actual-M3 test đã có một lần trả nghiệm solver tương đương với biểu diễn số thực `60.0` thay cho `59.999999`. Isolated rerun và các full validation sau đó đều pass. Phase 0 không thay solver objective, solver budget hoặc assertion hiện hữu để che dao động này.

## 11. Phase 0 verdict

```text
PHASE 0 PASS — READY FOR PHASE 1
```
