---
title: "P-036 UI Demo Acceptance Script"
description: "Kịch bản ngắn để chạy và kiểm tra demo UI từ Driver đến Operator trên Product state thật"
status: "Active"
date: "2026-08-23"
---

# P-036 UI demo acceptance script

Kịch bản này dùng frontend, Product backend, solver, verifier, workflow và runtime thật. Không sửa state bằng DevTools hoặc frontend mock.

## Chuẩn bị

1. Xác nhận port `3000` và `8000` không bị test server cũ chiếm dụng.
2. Từ `frontend`, chạy `npm run test:acceptance` để tự khởi động backend/frontend và thực hiện reset canonical.
3. Nếu chạy demo thủ công, bắt đầu bằng `POST /api/product/demo/control` với body `{ "action": "reset" }`.

## Trình tự demo

1. Mở `/driver`; xác nhận empty state, composer và structured form đang collapsed.
2. Gửi request: `I need 20 kWh before 18:00, CCS2, prefer Station C.`
3. Quan sát truthful loading rồi kiểm tra Top-K verified options.
4. Mở evidence của Station C; đối chiếu optimization, verifier, highest proven stage và source version.
5. Kiểm tra economics chỉ dùng cost, currency, rank, provenance và proof state trong payload.
6. Hỏi `Tại sao phương án này?`; xác nhận Top-K và request hiện hành không đổi.
7. Chọn Station C; kiểm tra Driver choice, latest-state revalidation và non-binding ActionProposal.
8. Mở `Demo / Runtime controls`, trigger fault C-02; xác nhận proposal/acceptance cũ bị invalidated và disrupted session xuất hiện.
9. Kiểm tra fresh verified alternatives; Driver phải tự chọn lại Station B.
10. Xác nhận revalidation mới và ActionProposal mới dùng fresh source version.
11. Chuyển `/operator`; kiểm tra cùng request/incident trong Needs Attention, Network Now, request detail và timeline.
12. Hỏi Copilot `Tại sao request này bị gián đoạn?`; xác nhận evidence refs và nhãn READ-ONLY, không có mutation control.
13. Kiểm tra đủ bốn policy cùng metrics/fairness/provenance thực từ API.
14. Reset qua Product authority; xác nhận Driver và Operator sạch, rồi chạy lại request → Top-K → acceptance → proposal.

## Clean retry policy

Nếu solver trả safe failure hoặc không publish verified alternative dưới browser load, không retry từ giữa workflow và không gửi lại request trong cùng conversation. Reset toàn bộ Product state và chạy lại toàn scenario. Ghi riêng từng attempt và failure stage.

Một clean retry thành công chứng minh workflow có thể hoàn tất; nó không chứng minh solver luôn publish offer ở first attempt.
