# M15 demo runbook

Runbook này chạy frontend feature branch cục bộ với backend AWS staging hiện hành. Nó không deploy Amplify, không gọi routing provider live mặc định và không thay đổi database ngoài các mutation UI được nêu rõ.

## Điều kiện

- Checkout đúng commit M15 trên `feature/m0-m3-foundations` và worktree sạch.
- Backend `https://api.smartcharging.me` đạt `/health` và `/readiness`.
- Cấu hình frontend/map token chỉ được cấp qua process environment hoặc secret store cục bộ; không ghi token vào lệnh lưu trong tài liệu, repo hay log.
- AWS-live test tạo resident/vehicle staging. Chỉ chạy khi owner chấp nhận test data này.
- Operator live cần tài khoản staging chuyên E2E; không bootstrap role bằng SQL.

## Regression

```powershell
python -m pytest -q
python -m ruff check src tests
$env:PYTHONUTF8 = "1"
alembic heads
alembic upgrade head --sql | Out-Null

Set-Location frontend
npm.cmd test -- --run
npm.cmd run lint
npm.cmd run build
npm.cmd run test:e2e
```

Nếu Playwright trả session đang chạy sau 30 giây, tiếp tục poll đến exit code thật.

## AWS live Driver smoke

Khởi động frontend cục bộ với `BACKEND_INTERNAL_URL=https://api.smartcharging.me` và map token được inject an toàn. Sau đó:

```powershell
Set-Location frontend
$env:M15_AWS_LIVE = "1"
npm.cmd run test:e2e -- --project=desktop-chromium e2e/m15-live-aws.spec.js
```

Spec xác minh registration/login/vehicle/viewport/deadline memory/re-login. Nó cố ý không gửi location live để không kích hoạt geocoder/routing provider.

## Provider-isolated demo và screenshot

```powershell
Set-Location frontend
npm.cmd run test:e2e -- --project=desktop-chromium e2e/m15-demo-evidence.spec.js
```

Output nằm trong `docs/benchmarks/m15-screenshots/`. Mapbox và API được intercept bằng fixture đúng contract; ảnh không phải live AWS evidence.

## Demo thủ công sau khi được cấp đủ quyền

1. Driver đăng ký/đăng nhập, tạo xe và tạo request qua interaction đã được owner chốt.
2. Xác minh viewport bounded, detail lazy-load và Candidate không thể được chọn nếu chưa là fresh `VerifiedOffer`.
3. Accept offer, kiểm tra `arrival_due_at`/`hold_until`; chỉ check-in signal thật mới bắt đầu session.
4. Đăng xuất/đăng nhập lại, kiểm tra request/schedule/session/notification còn đúng.
5. Đăng nhập Operator staging, xác minh cùng request, OptimizationRun, KPI và event transition.
6. Dùng fixture/test API được phê duyệt để mô phỏng unavailable; không mutation thiết bị dùng chung và không tạo distance/ETA giả.

## Stop/rollback

- Dừng frontend local; không có Amplify rollback vì phase này không deploy frontend.
- Nếu live UI mutation không như kỳ vọng, dừng scenario và lưu request/run ID; không sửa trực tiếp bằng SQL.
- Không cleanup rollback RDS, snapshot hay image cũ trong M15.
