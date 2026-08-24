# SmartCharging

SmartCharging là MVP điều phối sạc xe điện cho mạng lưới nhiều trạm. Hệ thống kết hợp bản đồ Mapbox, Agent hội thoại LangGraph, thuật toán lập lịch theo deadline/SoC/giá điện theo khung giờ và trình giả lập phiên sạc realtime.

## Demo

https://github.com/user-attachments/assets/81b20119-243d-4cfd-b252-8be9dd5b65ee

## Chức năng chính

### Resident

- Đăng ký, đăng nhập và quản lý hồ sơ.
- Thêm xe từ catalog VinFast; thông số pin, công suất và chuẩn sạc được khóa theo mẫu xe. Người dùng chỉ nhập biển số, ghi chú và SoC mặc định.
- Xem trạm trên bản đồ, dùng vị trí trình duyệt, khoảng cách và thời gian đi thực tế từ Mapbox.
- Tìm trạm, hỏi trạng thái trạm, tạo/cập nhật/hủy yêu cầu và xem lịch qua Agent.
- Chọn và xác nhận proposal tại popup chi tiết trạm.
- Quản lý nhiều xe/phiên, giả lập cắm/rút sạc và theo dõi SoC, công suất, tổng tiền realtime.
- Nhận notification khi đạt SoC mục tiêu, đầy pin, lịch sắp bắt đầu hoặc có hành động cần phê duyệt.

### Operator và Admin

- Operator quản lý bản đồ trạm, tạo trạm bằng cách chọn tọa độ và khai báo số lượng ba loại trụ có sẵn; xem, sửa, xóa trạm và giám sát nhiều phiên sạc.
- Operator theo dõi telemetry, điều phối đội xe và xử lý sự cố vận hành.
- Admin quản lý tài khoản/role và xem audit log.

### Smart Charging Agent

- Hội thoại nhiều lượt, nhận diện xe bằng mẫu xe, biển số hoặc số thứ tự.
- Tìm trạm gần vị trí xe; ghi nhớ trạm người dùng chỉ định và chỉ fallback sang trạm khác khi trạm đó không thể đáp ứng.
- Lập lịch theo SoC, deadline, ETA, độ tương thích xe–cổng, công suất và lịch đã cam kết.
- Tối ưu chi phí đầu vào cho operator theo ba khung giá điện trong khi resident luôn trả 3.858 VNĐ/kWh.
- Human-in-the-loop cho hành động nhạy cảm; lỗi backend được chuyển thành câu trả lời tiếng Việt tự nhiên.

## Kiến trúc và công nghệ

| Lớp | Công nghệ |
|---|---|
| Web | Next.js 15, React 18, Mapbox GL JS |
| API | FastAPI, Pydantic, JWT, SSE |
| Agent | LangGraph, LangChain, OpenAI-compatible chat model |
| Nghiệp vụ | Service/Repository pattern, Smart Charging Optimizer |
| Dữ liệu | PostgreSQL 17, SQLAlchemy, Alembic, LangGraph Postgres checkpointer |
| Kiểm thử | pytest, pytest-asyncio, Vitest, ESLint |
| Triển khai | Docker Compose, multi-stage Docker build |

Sơ đồ component và data flow đầy đủ nằm tại [docs/architecture_diagram.md](docs/architecture_diagram.md). Mô tả sản phẩm ngắn gọn nằm tại [REPORT.md](REPORT.md).

## Yêu cầu môi trường

- Docker Engine và Docker Compose plugin.
- OpenAI API key hợp lệ.
- Public Mapbox access token có quyền dùng Maps và Directions/Matrix API.
- Các cổng mặc định còn trống: `3000`, `8000`, `5433`.

Chạy local không qua Docker cần thêm Python 3.11 và Node.js 20.

## Cấu hình

```bash
cp .env.example .env
```

| Biến | Bắt buộc | Mục đích | Giá trị local gợi ý |
|---|:---:|---|---|
| `OPENAI_API_KEY` | Có | LLM cho Agent | Không commit giá trị thật |
| `OPENAI_MODEL` | Có | Model chat | `gpt-4o-mini` |
| `OPENAI_TEMPERATURE` | Không | Độ ngẫu nhiên | `0` |
| `MAPBOX_API_KEY` | Có | Mapbox GL và routing | Public token `pk...` |
| `POSTGRES_DB` | Có với Compose | Tên database | `ev_charging` |
| `POSTGRES_USER` | Có với Compose | User PostgreSQL | `ev_user` |
| `POSTGRES_PASSWORD` | Có với Compose | Mật khẩu PostgreSQL | Dùng giá trị riêng |
| `POSTGRES_PORT` | Không | Port DB trên host | `5433` |
| `DATABASE_URL` | Có khi chạy local | SQLAlchemy URL | `postgresql+psycopg://...` |
| `JWT_SECRET_KEY` | Có ở production | Ký access token | Chuỗi ngẫu nhiên dài |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Không | TTL access token | `60` |
| `CORS_ORIGINS` | Không | Origin frontend, phân tách bằng dấu phẩy | `http://localhost:3000` |
| `APP_ENV`, `APP_DEBUG` | Không | Chế độ ứng dụng | `development`, `false` |
| `APP_PORT`, `FRONTEND_PORT` | Không | Port backend/frontend | `8000`, `3000` |
| `NEXT_PUBLIC_API_BASE_URL` | Không | API URL đóng vào frontend build | `http://localhost:8000/api/v1` |
| `LANGCHAIN_TRACING_V2` | Không | Bật LangSmith tracing | `false` |
| `OPTIMIZER_ENGINE` | Không | `heuristic` hoặc `milp` (thêm cửa kiểm nhận cấp trạm) | `heuristic` |
| `OPTIMIZER_MILP_STRICT` | Không | Từ chối yêu cầu khi MILP chứng minh mọi trạm thiếu công suất | `false` |
| `OPTIMIZER_MILP_TIME_LIMIT_SECONDS` | Không | Trần thời gian solver cho một lần giải | `5.0` |
| `OPTIMIZER_MILP_TOTAL_BUDGET_SECONDS` | Không | Trần tổng thời gian một lượt xếp lịch nhiều trạm | `10.0` |
| `OPTIMIZER_MILP_MAX_MODEL_CELLS` | Không | Trần kích thước mô hình một trạm (số trụ × số segment) | `32` |
| `OPTIMIZER_MILP_HORIZON_CAP_MINUTES` | Không | Trần chân trời MILP mô hình hoá | `120` |
| `LANGCHAIN_API_KEY` | Khi tracing | LangSmith credential | Không commit giá trị thật |

`docker-compose.yml` tự ghi đè `DATABASE_URL` để backend kết nối PostgreSQL qua hostname nội bộ `postgres`. Mapbox token được truyền vào frontend tại build time; sau khi đổi token cần build lại frontend.

## Chạy bằng Docker Compose

```bash
docker compose up -d --build
docker compose ps
```

- Web app: <http://localhost:3000>
- Swagger UI: <http://localhost:8000/docs>
- API health: <http://localhost:8000/health>
- API prefix: <http://localhost:8000/api/v1>

Migration được chạy tự động bằng `alembic upgrade head` trước khi backend mở port.

```bash
docker compose logs -f backend frontend
docker compose down
```

Xóa volume chỉ khi chủ động muốn tạo database mới hoàn toàn:

```bash
docker compose down --volumes
```

## Nạp dữ liệu phát triển

Database mới chỉ có đúng một trạm do migration tạo ra, nên bản đồ trống và
không bấm thử được gì. Nạp mạng lưới demo tại Hà Nội:

```bash
docker compose exec backend python -m src.db.seeds.development
```

Chạy local không qua Docker:

```bash
python -m src.db.seeds.development
```

Seed tạo 8 trạm ở Hà Nội (29 trụ, 53 cổng), hai xe VinFast và ba tài khoản:

| Email | Vai trò |
|---|---|
| `admin@example.com` | admin |
| `operator@example.com` | operator |
| `resident@example.com` | resident |

Mật khẩu chung: `Password123!`. Script idempotent, chạy lại không tạo trùng.

Toạ độ là các địa điểm có thật ở Hà Nội; số lượng và loại trụ là giả định hợp
lý cho môi trường phát triển, **không phải** cấu hình thật của VinFast. Trạm
`GLXA1` được đặt trần lưới 90 kW thấp hơn tổng công suất danh định của trụ
(2 × 60 kW) để thử cửa kiểm nhận MILP.

## Chạy local cho phát triển

Backend:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn src.api.main:app --reload --host 0.0.0.0 --port 8000
```

Trên Windows phải giữ cờ `--reload`: không có nó, uvicorn dùng
`ProactorEventLoop` và psycopg không chạy được async trên loop này.

Frontend, trong terminal khác:

```bash
cd frontend
cp .env.local.example .env.local
npm ci
npm run dev
```

`frontend/.env.local` cần `NEXT_PUBLIC_MAPBOX_ACCESS_TOKEN` là public token
`pk...` thật thì bản đồ mới hiển thị. Thiếu token thì các màn hình khác vẫn
chạy bình thường, riêng bản đồ không vẽ được.

Token được nhúng vào bundle **lúc build**, nên sau khi đổi token phải build
lại frontend:

```bash
docker compose up -d --build frontend
```

Backend đọc `MAPBOX_API_KEY` lúc chạy cho Directions Matrix. Thiếu hoặc sai
token thì `RoutingService` tự lùi về khoảng cách đường chim bay
(`straight_line_estimate`) thay vì báo lỗi.

## Tài khoản và phân quyền

`POST /api/v1/auth/register` chỉ tạo role `resident`. Trên database local mới, bootstrap admin một lần bằng cách đăng ký tài khoản rồi nâng role của đúng email:

```bash
docker compose exec postgres psql \
  -U <POSTGRES_USER> -d <POSTGRES_DB> \
  -c "UPDATE users SET role = 'admin' WHERE email = 'admin@example.com';"
```

Đăng nhập lại để nhận JWT có role mới. Sau đó admin có thể tạo operator/admin qua API:

```bash
curl -X POST http://localhost:8000/api/v1/users \
  -H "Authorization: Bearer <ADMIN_ACCESS_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{
    "email": "operator@example.com",
    "password": "change-this-password",
    "full_name": "Station Operator",
    "role": "operator"
  }'
```

## API mẫu

```bash
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"resident@example.com","password":"change-me-123","full_name":"Resident Demo"}'

curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/x-www-form-urlencoded" \
  --data-urlencode "username=resident@example.com" \
  --data-urlencode "password=change-me-123"
```

Gọi Agent đồng bộ:

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Authorization: Bearer <ACCESS_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Tìm trạm sạc quanh đây",
    "current_location": {
      "latitude": 21.01324,
      "longitude": 105.73362,
      "accuracy_m": 12,
      "observed_at": "2026-08-16T08:26:00Z"
    },
    "max_search_radius_km": 10
  }'
```

Frontend dùng `POST /api/v1/chat/stream` để nhận SSE. Với hội thoại nhiều lượt, gửi lại `conversation_id` nhận được ở lượt trước.

## Sample queries cho Agent

- `Cho tôi xem danh sách xe.`
- `Tìm trạm sạc quanh đây.`
- `Tìm trạm trong bán kính 5 km.`
- `Thông tin trạm Vinhomes Thăng Long.`
- `Sạc ngay xe 30E-MVP.01 tại Vinhomes Thăng Long, pin 20%, mục tiêu 80%.`
- `Sạc xe lên 90% trước 7 giờ sáng mai.`
- `Đổi mục tiêu lịch hiện tại lên 95%.`
- `Cho tôi xem lịch sạc hiện tại.`
- `Hủy đề xuất sạc hiện tại.`
- `Rút sạc xe 30E-MVP.01.`


## Quy tắc nghiệp vụ chính

- Resident sử dụng giá điện cố định `3.858 VNĐ/kWh`.
- Giá điện đầu vào operator được chia theo khung giờ: thấp điểm `00:00–06:00`; bình thường `06:00–17:30` và `22:30–24:00`; cao điểm `17:30–22:30`.
- Sau khi sạc xong: miễn phí giữ cổng 10 phút đầu; phút 11–60 là `1.000 VNĐ/phút`; phút 61–120 là `2.000 VNĐ/phút`; từ phút 121 là `4.000 VNĐ/phút`.
- Đạt target SoC tạo notification nhưng phiên tiếp tục sạc đến 100% hoặc đến khi người dùng rút đầu sạc.
- Cắm sạc kích hoạt phiên mà không cần operator duyệt. Hành động nhạy cảm trên phiên đang chạy mới đi qua HITL.

## Giới hạn MVP

- Trạm và phiên sạc đang được mô phỏng; chưa kết nối OCPP/MQTT với phần cứng.
- Realtime dùng worker định kỳ, polling và SSE, chưa dùng message broker riêng.
- Optimizer hiện là rolling heuristic, bảo đảm tính khả thi nhưng không tuyên bố tối ưu toàn cục.
- Routing phụ thuộc Mapbox và fallback về khoảng cách đường chim bay khi dịch vụ không khả dụng.

## Tài liệu liên quan

- [Architecture diagram](docs/architecture_diagram.md)
- [Evaluation evidence](eval/results/report.md)
- [Database ERD](docs/database_erd.md)
