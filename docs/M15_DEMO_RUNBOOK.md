# M15 demo runbook

Runbook này chạy frontend feature branch cục bộ với backend AWS staging hiện hành. Nó không deploy Amplify, không thay đổi migration/import/provision và không cleanup rollback assets.

## Điều kiện

- Checkout commit M15 đã review trên `feature/m0-m3-foundations`.
- Backend `https://api.smartcharging.me` đạt `/health` và `/readiness`; Alembic `f03600000011`.
- Frontend/map/routing/LLM credential chỉ được cấp qua process environment hoặc secret store; không ghi giá trị vào lệnh, repo hoặc log.
- Một live routing smoke cần owner phê duyệt chi phí và giữ fan-out tối đa 24. Không chạy lại nếu chỉ cần tiếp tục reservation đã có.
- Dataset 19.181 record là demo/provenance nội bộ cho tới khi W-009 được giải quyết.
- Form Driver được bảo vệ bằng build-time flag `NEXT_PUBLIC_ENABLE_CHARGING_REQUEST_FORM`; mặc định `false`/không khai báo sẽ không render nút hoặc form.

## Regression

```powershell
pytest -q
ruff check src tests
$env:PYTHONUTF8 = "1"
alembic heads
alembic upgrade head --sql | Out-Null

Set-Location frontend
npm.cmd test
npm.cmd run lint
npm.cmd run build
npm.cmd run test:e2e
```

Nếu Playwright trả session sau 30 giây, tiếp tục poll tới exit code thật. Live specs bị opt-in skip trong default suite.

## Driver form

Trước khi build/chạy frontend cho demo M15, bật form rõ ràng trong process build:

```powershell
$env:NEXT_PUBLIC_ENABLE_CHARGING_REQUEST_FORM = "true"
```

Nếu flag là `false` hoặc không được khai báo, dashboard dùng layout trước M15 và chat/recommendation hiện hữu không thay đổi.

1. Đăng ký/đăng nhập Driver và tạo hoặc chọn xe.
2. Trên bản đồ chọn **Lập kế hoạch sạc**.
3. Nhập SoC hiện tại/mục tiêu, deadline và browser location hoặc địa chỉ.
4. Với địa chỉ, người dùng phải xác nhận geocoder result trước submit; provider lỗi không được tạo tọa độ giả.
5. Submit tạo canonical `ChargingRequest`, sau đó mở recommendation overlay hiện hữu.
6. Chỉ chọn fresh `VerifiedOffer`; accept sẽ reverify và tạo schedule/hold.
7. Logout/login lại để xác minh durable request/schedule/session.

## Operator bootstrap và live flow

Harness hỗ trợ đăng ký account demo và nâng role qua `UserService.admin_update`, không dùng SQL và không in credential:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass `
  -File .\scripts\run_m15_live_cross_role.ps1
```

Lệnh trên tạo một Driver request và thực hiện đúng một live recommendation. Chỉ chạy khi owner đã duyệt provider smoke. Harness mở transaction owner rõ ràng, commit role và đọc lại bằng session mới trước E2E.

Nếu live recommendation/reservation đã tạo nhưng harness bị gián đoạn ở downstream UI, dùng `-ResumeAfterReservation` cùng ephemeral Driver credential trong process hiện tại. Resume spec không gọi `/recommend`:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass `
  -File .\scripts\run_m15_live_cross_role.ps1 `
  -ResumeAfterReservation
```

Không hard-code hoặc lưu Driver/Operator password/token vào file. Nếu process credential đã mất, dừng thay vì chạy recommendation mới ngoài quota được duyệt.

## Manual browser checklist

- Desktop và mobile: login, chọn xe, mở form, kiểm tra label/focus/keyboard và modal overflow.
- Xác minh latest request dùng nhãn tiếng Việt và còn sau reload.
- Kiểm tra map không full-load registry; truncated viewport không trình bày cluster count như tổng đầy đủ.
- Sau accept, kiểm tra hold window; chỉ **Cắm sạc** mới bắt đầu session.
- Operator thấy cùng request ID, OptimizationRun/KPI, schedule và active session.
- Failure/no-show dùng focused test hoặc fixture an toàn khi staging không có rollback nghiệp vụ; không sửa dữ liệu bằng SQL và không tạo ETA giả.

## Evidence

- Live screenshots: `docs/benchmarks/m15-live-screenshots/`.
- Release-flag layout screenshots (`true`/`false`, cùng viewport): `docs/benchmarks/m15-feature-flag-screenshots/`.
- Full report: `docs/benchmarks/M15_END_TO_END_VALIDATION.md`.
- AWS benchmark/cutover evidence: `docs/benchmarks/M13B_AWS_STAGING.md`.

## Stop/rollback

- Dừng frontend local; không có Amplify rollback vì M15 không deploy frontend.
- Nếu live mutation lỗi, dừng và lưu request/run ID; không sửa/xóa trực tiếp bằng SQL.
- Không cleanup rollback RDS, snapshot, old image hoặc demo accounts khi chưa có owner approval.
- Không gọi lại routing provider chỉ để lấy screenshot hoặc benchmark lặp.
