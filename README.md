# P-036 — Điều phối sạc xe điện

P-036 là bản demo sản phẩm điều phối yêu cầu sạc theo thời gian thực. Tài xế tạo yêu cầu từ xe, mức pin, hạn hoàn tất và vị trí; hệ thống lưu yêu cầu, tìm các trạm thật có thể phục vụ, tối ưu phương án rồi đồng bộ kết quả sang giao diện điều phối.

## Luồng chính

- **Driver (`/driver`)**: tạo yêu cầu, nhập địa chỉ hoặc dùng vị trí trình duyệt, xem Top-K trên bản đồ, so sánh thời gian/chi phí, đọc giải thích có bằng chứng và chọn trạm.
- **Operator (`/operator/requests`)**: theo dõi hàng chờ bền vững, trạng thái tối ưu, KPI, tải trạm, so sánh chính sách và dòng sự kiện gần thời gian thực.
- **Trạm sạc (`/operator/stations`)**: xem registry trạm thật và trạng thái vận hành; các trạm mô phỏng A/B/C không còn nằm trong hành trình sản phẩm chính.
- **Trợ lý nhiều lượt**: diễn giải dữ liệu đã được solver/verifier xác nhận; LLM không quyết định tính khả thi và không tự thực thi thao tác vận hành.

Yêu cầu, lượt hội thoại, lần chạy tối ưu, phương án, lựa chọn và sự kiện được lưu trong database. SQLite chỉ dành cho local/test; production bắt buộc PostgreSQL.

## Đăng nhập

- Driver phải đăng ký hoặc đăng nhập tại `/driver/login`. Mỗi tài khoản sở hữu một lịch sử yêu cầu riêng; mật khẩu chỉ được lưu dưới dạng PBKDF2 hash. Phiên ẩn danh cũ trong cùng tab được chuyển vào tài khoản khi đăng ký để không mất lịch sử.
- Operator đăng nhập tại `/operator/login`. Development có tài khoản demo `operator@p036.local` / `P036-demo-operator!`; production bắt buộc thay bằng `P036_OPERATOR_USERNAME`, `P036_OPERATOR_PASSWORD` và signing key riêng.
- Cả hai phiên chỉ nằm trong `sessionStorage`; đóng tab hoặc đăng xuất sẽ xóa credential phía trình duyệt.

## Chạy local

Yêu cầu Python 3.11+, Node.js 20+ và npm. Không cần API key nếu dùng chế độ giải thích xác định mặc định.

```powershell
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m scripts.import_station_catalog
python -m uvicorn src.product.main:app --host 127.0.0.1 --port 8000
```

Mở terminal thứ hai để chạy worker:

```powershell
python -m scripts.run_optimization_worker
```

Mở terminal thứ ba:

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

Truy cập `http://localhost:3000/driver` hoặc `http://localhost:3000/operator/requests`.

> Không chạy `next build` trong lúc `next dev` đang dùng cùng thư mục `.next`. Hãy dừng dev server, build sạch, rồi khởi động lại.

## Cấu hình định tuyến

- Local có thể dùng OSRM public để smoke test nếu được cấu hình.
- Production phải cấu hình `P036_OSRM_BASE_URL` tới OSRM tự host và `P036_GEOCODER_BASE_URL` tới geocoder tương thích Nominatim.
- Nếu provider không sẵn sàng, UI hiển thị lỗi thật; hệ thống không tạo khoảng cách giả.
- Nút Google Maps truyền cả điểm xuất phát và tọa độ trạm đích.

Xem [.env.example](.env.example) để biết tên biến. Không commit `.env` hoặc secret.

## Kiểm thử

```powershell
python -m pytest -q
python -m ruff check src tests scripts

cd frontend
npm.cmd test
npm.cmd run lint
npm.cmd run build
# Khởi động lại dev server sau build rồi mới chạy E2E local
npm.cmd run test:e2e
```

## Production

Topology chuẩn gồm frontend, backend, worker, scheduler, PostgreSQL và OSRM tự host. Production bắt buộc đăng nhập Driver và Operator, tắt phiên Driver ẩn danh, kiểm tra cấu hình fail-fast, readiness probe, heartbeat, metrics và công cụ backup/restore.

- [Production topology](docs/deployment/PRODUCTION_TOPOLOGY.md)
- [Database và migration](docs/deployment/PRODUCT_DATABASE.md)
- [Backup, retention và recovery](docs/deployment/DATA_RETENTION_AND_RECOVERY.md)
- [Failure drills](docs/deployment/FAILURE_DRILLS.md)
- [API v2 contract](docs/spec/PRODUCT_API_V2_CONTRACT.md)
- [State ownership](docs/architecture/P036_PRODUCT_STATE_OWNERSHIP.md)
- [Master rebuild plan](docs/plans/P036_PRODUCT_REBUILD_MASTER_PLAN.md)
- [Kịch bản demo](docs/ui_ux/P036_UI_DEMO_ACCEPTANCE_SCRIPT.md)

## Giới hạn đã biết

Host phát triển hiện tại chưa có Docker daemon, PostgreSQL tools và bộ dữ liệu OSRM đã prepare, nên rehearsal production đa container, backup/restore PostgreSQL và load/failure test OSRM phải chạy ở staging. Các giới hạn này được giữ công khai trong master plan; không được coi kết quả SQLite local là bằng chứng production.
