# SmartCharging

SmartCharging là nền tảng AI Agent điều phối sạc xe điện cho mạng lưới nhiều trạm. Hệ thống cung cấp ứng dụng web theo vai trò cho resident, operator và admin; hỗ trợ tìm trạm, lập lịch, quản lý phiên sạc và giám sát vận hành. Mỗi đề xuất sạc đi qua Mapbox road matrix → snapshot bất biến → solver HiGHS → verifier → offer có evidence → tái kiểm tra trước khi người dùng chấp nhận và tạo lịch.

Repo portfolio này lưu bản ứng dụng nhóm P-036 cùng lịch sử phát triển đã nhập. Xem [cấu trúc nhánh](docs/PORTFOLIO_HISTORY.md).

## Chạy thử trong một phút

Từ thư mục gốc, dùng Python 3.10 trở lên để chạy [demo độc lập](portfolio-demo/README.md) với dữ liệu mô phỏng. Demo chỉ dùng thư viện chuẩn Python.

```bash
python portfolio-demo/scenario.py
python -m unittest discover -s portfolio-demo -v
```

Kết quả cho thấy các trạm tương thích được xếp theo chi phí, xác nhận thành công khi trạm còn sẵn sàng và bị từ chối khi trạm ngừng phục vụ hoặc lượt giữ hết hạn. [Chạy ứng dụng đầy đủ](#chạy-bằng-docker-compose) cần PostgreSQL, Mapbox và một LLM provider.

Kiểm thử backend có hai mức. `pytest -q` chạy kiểm thử thông thường; các ca PostgreSQL cần database kiểm thử riêng đã được migrate và `P036_TEST_MIGRATED_DATABASE=1`. Dùng `APP_ENV=testing`, trỏ `DATABASE_URL` đến database cô lập, đặt các biến provider bằng giá trị giả cho test và chạy `alembic upgrade head` trước `pytest -q`. Các fixture có thể ghi dữ liệu nên cần một database dành riêng cho lần kiểm tra. Xem thêm hành vi worker trong [kiến trúc](docs/architecture_diagram.md).

## Chức năng chính

### Resident

- Đăng ký, đăng nhập và quản lý hồ sơ.
- Thêm xe từ catalog VinFast; thông số pin, công suất và chuẩn sạc được khóa theo mẫu xe. Người dùng chỉ nhập biển số, ghi chú và SoC mặc định.
- Xem trạm trên bản đồ, dùng vị trí trình duyệt, khoảng cách và thời gian đi thực tế từ Mapbox.
- Tìm trạm, hỏi trạng thái trạm, tạo/cập nhật/hủy yêu cầu và xem lịch qua Agent.
- Nhận các offer đã được solver xác minh; hệ thống tái đọc trạng thái và giải lại trước khi tạo lịch.
- Khi mục tiêu đầy đủ không khả thi, hệ thống có thể đề xuất phương án sạc một phần đã được xác minh.
- Xem lý do Agent đề xuất một trạm, lý do phương án khác xếp sau, evidence, verdict và giới hạn quyết định bằng ngôn ngữ tự nhiên.
- Quản lý nhiều xe/phiên, giả lập cắm/rút sạc và theo dõi SoC, công suất, tổng tiền realtime.
- Nhận notification khi đạt SoC mục tiêu, đầy pin, lịch sắp bắt đầu hoặc có hành động cần phê duyệt.

### Operator và Admin

- Operator quản lý bản đồ trạm, tạo trạm bằng cách chọn tọa độ và khai báo số lượng ba loại trụ có sẵn; xem, sửa, xóa trạm và giám sát nhiều phiên sạc.
- Operator theo dõi telemetry, điều phối đội xe và xử lý sự cố vận hành.
- Operator so sánh xếp hạng chuẩn, quãng đường ngắn nhất, hoàn thành sớm nhất và chi phí thấp nhất trên cùng tập offer verified.
- Khi telemetry báo lỗi trụ, hệ thống ghi nhận phiên bị gián đoạn và thử tạo offer chuyển trạm mới có fresh evidence; không công bố reroute chưa xác minh.
- Admin quản lý tài khoản/role và xem audit log.

### Smart Charging Agent

- Hội thoại nhiều lượt, nhận diện xe bằng mẫu xe, biển số hoặc số thứ tự.
- Tìm trạm gần vị trí xe; ghi nhớ trạm người dùng chỉ định và chỉ fallback sang trạm khác khi trạm đó không thể đáp ứng.
- LangGraph điều phối hội thoại; M4 chỉ ground intent và gọi tool trong policy cho phép, M3/HiGHS mới quyết định tính khả thi.
- Lập lịch theo SoC, deadline, ETA Mapbox, độ tương thích xe–cổng, giới hạn công suất trạm và các lịch đã cam kết.
- Đánh giá các trạm phù hợp theo trạng thái mạng, tuyến đường, deadline và cấu hình vận hành hiện tại.
- Tối ưu chi phí đầu vào cho operator theo ba khung giá điện.
- Human-in-the-loop cho hành động nhạy cảm; lỗi backend được chuyển thành câu trả lời tiếng Việt tự nhiên.

## Kiến trúc và công nghệ

| Lớp | Công nghệ |
|---|---|
| Web | Next.js 15, React 18, Mapbox GL JS |
| API | FastAPI, Pydantic, JWT, SSE |
| Agent | LangGraph, LangChain, OpenAI-compatible chat model |
| Nghiệp vụ | Service/Repository pattern, M3 verified optimizer (CVXPY + HiGHS) và M4 decision agent |
| Dữ liệu | PostgreSQL 17, SQLAlchemy, Alembic, LangGraph Postgres checkpointer |
| Kiểm thử | pytest, pytest-asyncio, Vitest, Playwright, ESLint, Ruff |
| Triển khai | Docker Compose, multi-stage Docker build, GitHub Actions CI và deployment mirror |

## Yêu cầu môi trường

- Docker Engine và Docker Compose plugin.
- DeepSeek API key hợp lệ (hoặc OpenAI API key khi chọn provider `openai`).
- Public Mapbox access token có quyền dùng Maps và Directions/Matrix API.
- Các cổng mặc định còn trống: `3000`, `8000`, `5433` hoặc `5432`.

Chạy local không qua Docker cần thêm Python 3.11+ và Node.js 20+.

## Cấu hình

```bash
cp .env.example .env
```

| Biến | Bắt buộc | Mục đích | Giá trị local gợi ý |
|---|:---:|---|---|
| `LLM_PROVIDER` | Không | Provider LLM cho Agent | `deepseek` |
| `DEEPSEEK_API_KEY` | Khi dùng DeepSeek | Credential DeepSeek | Không commit giá trị thật |
| `DEEPSEEK_MODEL` | Không | Model DeepSeek | `deepseek-v4-flash` |
| `DEEPSEEK_BASE_URL` | Không | OpenAI-compatible API base | `https://api.deepseek.com/` |
| `OPENAI_API_KEY` | Khi `LLM_PROVIDER=openai` | Credential OpenAI | Không commit giá trị thật |
| `OPENAI_MODEL` | Không | Model OpenAI | `gpt-4o-mini` |
| `OPENAI_TEMPERATURE` | Không | Độ ngẫu nhiên | `0` |
| `MAPBOX_API_KEY` | Có | Mapbox GL và routing | Public token `pk...` |
| `POSTGRES_DB` | Có với Compose | Tên database | `ev_charging` |
| `POSTGRES_USER` | Có với Compose | User PostgreSQL | `ev_user` |
| `POSTGRES_PASSWORD` | Có với Compose | Mật khẩu PostgreSQL | Dùng giá trị riêng |
| `POSTGRES_PORT` | Không | Port DB trên host | `5433`/`5432` |
| `DATABASE_URL` | Có khi chạy local | SQLAlchemy URL | `postgresql+psycopg://...` |
| `JWT_SECRET_KEY` | Có ở production | Ký access token | Chuỗi ngẫu nhiên dài |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Không | TTL access token | `60` |
| `CORS_ORIGINS` | Không | Origin frontend, phân tách bằng dấu phẩy | `http://localhost:3000` |
| `APP_ENV`, `APP_DEBUG` | Không | Chế độ ứng dụng | `development`, `false` |
| `APP_PORT`, `FRONTEND_PORT` | Không | Port backend/frontend | `8000`, `3000` |
| `NEXT_PUBLIC_API_BASE_URL` | Không | API URL cùng origin qua Next.js proxy | `/api/v1` |
| `NEXT_PUBLIC_ENABLE_CHARGING_REQUEST_FORM` | Không | Bật form Driver tạo yêu cầu sạc tại build time; chỉ giá trị chính xác `true` mới bật | `false` |
| `BACKEND_INTERNAL_URL` | Không | Backend đích trong mạng Docker | `http://backend:8000` |
| `LANGCHAIN_TRACING_V2` | Không | Bật LangSmith tracing | `false` |
| `LANGCHAIN_API_KEY` | Khi tracing | LangSmith credential | Không commit giá trị thật |
| `VERIFIED_TOP_K` | Không | Số offer verified tối đa | Xem `.env.example` |
| `VERIFIED_SOLVE_LIMIT_SECONDS` | Không | Ngân sách solver cho mỗi trạm | Xem `.env.example` |
| `VERIFIED_CANDIDATE_STATION_LIMIT` | Không | Số trạm gần nhất tối đa đưa vào solver trước khi chọn Top-K | Xem `.env.example` |

`docker-compose.yml` tự ghi đè `DATABASE_URL` để backend kết nối PostgreSQL qua hostname nội bộ `postgres`. Mapbox token và `NEXT_PUBLIC_ENABLE_CHARGING_REQUEST_FORM` được truyền vào frontend tại build time; sau khi đổi giá trị cần build lại frontend. Form tạo yêu cầu sạc mặc định không được render; đặt flag thành `true` để phát hành interaction này.

## Chạy bằng Docker Compose

```bash
docker compose up -d --build
docker compose ps
```

- Web app: <http://localhost:3000>
- Swagger UI: <http://localhost:8000/docs>
- API health: <http://localhost:8000/health>
- Business readiness: <http://localhost:8000/readiness>
- API prefix: <http://localhost:8000/api/v1>

Migration được chạy tự động bằng `alembic upgrade head` trước khi backend mở port.

Migration production không tự tạo trạm/cổng sạc demo. Khi cần dữ liệu mô phỏng ở `development` hoặc `testing`, chạy lệnh opt-in riêng sau migration:

```bash
python scripts/seed_demo_network.py
```

Lệnh dùng đúng charger template `VF_DC_60_2` version 1, chạy lặp lại không tạo trùng và bị chặn trong `production`. `/health` chỉ là process liveness cho Docker/ECS; `/readiness` trả reason code nghiệp vụ khi database chưa dùng được, chưa có trạm vận hành, chưa có connector hoặc chưa có connector được verified engine hỗ trợ.

Registry discovery là read model riêng, không thay thế `ChargingStation → Charger → ChargerConnector`. Migration và backend startup không tự import registry. Kiểm tra raw CSV không ghi database bằng lệnh:

```bash
python -m scripts.import_station_discovery <clean_supply.csv> \
  --dataset-version <version> \
  --expected-checksum <sha256> \
  --dry-run
```

Sau khi chủ động import trên database demo/test, materialize operational projection theo batch bằng lệnh opt-in riêng:

```bash
python -m scripts.provision_demo_discovery_network \
  --dataset-version <version> \
  --batch-size 100
```

Bulk provisioning dùng capability profile versioned, giữ raw fields và provenance nội bộ, chạy lại không tạo trùng, và luôn bị chặn khi runtime là `production`.

Map/network client phải dùng discovery API theo vùng; không tải registry đầy đủ:

```text
GET /api/v1/station-discovery?bbox=min_lon,min_lat,max_lon,max_lat&limit=100&cursor=...
GET /api/v1/station-discovery?latitude=...&longitude=...&radius_km=...&connector_type=ccs2
GET /api/v1/station-discovery/{station_id}
GET /api/v1/station-discovery/summary
```

List API có hard limit 250, cursor gắn với snapshot và filter, chỉ trả projection nhẹ. Detail được tải riêng; summary được aggregate trong database. Nearby/routing chỉ gửi tối đa 24 spatial candidates sang provider. Khi provider không có route hoặc không khả dụng, API trả `source=unavailable` và reason code, không tự dựng road distance/ETA.

```bash
docker compose logs -f backend frontend
docker compose down
```

### Chế độ live reload

Chạy backend và frontend trực tiếp từ source local đang phát triển:

```bash
docker compose up --build
```

- Python trong `src/` tự reload qua Uvicorn.
- Next.js tự cập nhật khi sửa `frontend/`.
- PostgreSQL vẫn dùng volume `postgres_data`; migration vẫn tự chạy lúc backend khởi động.
- Sau khi đổi `requirements.txt` hoặc `package-lock.json`, chạy lại lệnh với `--build`.

Xóa volume chỉ khi chủ động muốn tạo database mới hoàn toàn:

```bash
docker compose down --volumes
```

## Chạy local cho phát triển

Backend:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn src.api.main:app --reload --host 0.0.0.0 --port 8000
```

Frontend, trong terminal khác:

```bash
cd frontend
cp .env.local.example .env.local
npm ci
npm run dev
```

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

API quyết định verified (đều yêu cầu Bearer token):

```text
POST /api/v1/verified-decisions/requests/{request_id}/recommend
GET  /api/v1/verified-decisions/requests/{request_id}/offers
GET  /api/v1/verified-decisions/requests/{request_id}/strategy-comparison
GET  /api/v1/verified-decisions/offers/{offer_id}/explanation
POST /api/v1/verified-decisions/offers/{offer_id}/accept
```

Endpoint `accept` không tin lại offer cũ: nó khóa network state, lấy snapshot PostgreSQL mới, gọi Mapbox, chạy lại M3/M4 và chỉ commit lịch khi allocation mới vẫn verified.

## Sample queries cho Agent

- `Cho tôi xem danh sách xe.`
- `Tìm trạm sạc quanh đây.`
- `Tìm trạm trong bán kính 5 km.`
- `Thông tin trạm Vinhomes Thăng Long.`
- `Sạc ngay xe 30E-MVP.01 tại Vinhomes Thăng Long, pin 20%, mục tiêu 80%.`
- `Sạc xe lên 90% trước 7 giờ sáng mai.`
- `Nếu không đạt 100% trước 21 giờ thì có thể đạt mức pin nào?`
- `Tại sao Agent đề xuất trạm này?`
- `Vì sao các trạm khác không được chọn?`
- `Đổi mục tiêu lịch hiện tại lên 95%.`
- `Cho tôi xem lịch sạc hiện tại.`
- `Hủy đề xuất sạc hiện tại.`
- `Rút sạc xe 30E-MVP.01.`

## Quy tắc nghiệp vụ chính

- Resident sử dụng giá điện cố định `3.858 VNĐ/kWh`.
- Giá điện đầu vào operator được chia theo khung giờ: thấp điểm `00:00–06:00`; bình thường `06:00–17:30` và `22:30–24:00`; cao điểm `17:30–22:30`.
- Sau khi sạc xong: miễn phí giữ cổng 10 phút đầu; phút 11–60 là `1.000 VNĐ/phút`; phút 61–120 là `2.000 VNĐ/phút`; từ phút 121 là `4.000 VNĐ/phút`.
- Đạt target SoC tạo notification nhưng phiên tiếp tục sạc đến 100% hoặc đến khi người dùng rút đầu sạc.
- Hành động nhạy cảm trên phiên đang chạy cần đi qua HITL.

## Giới hạn MVP

- Trạm và phiên sạc đang được mô phỏng; chưa kết nối OCPP/MQTT với phần cứng.
- Realtime dùng worker định kỳ, polling và SSE, chưa dùng message broker riêng.
- Solver chỉ công bố kết luận có đủ bằng chứng trong horizon và ngân sách đã cấu hình; trường hợp chưa đủ kết luận cần được thử lại hoặc xử lý vận hành.

## Tài liệu liên quan

- [Architecture diagram](docs/architecture_diagram.md)
- [System analysis](docs/SYSTEM_ANALYSIS.md)
- [Database ERD](docs/database_erd.md)

## Phạm vi bản public

Bản này giữ mã ứng dụng và các nhánh phát triển đã được rà soát. Lịch sử được
làm sạch giá trị cấu hình giống credential và thông tin liên hệ; tên tác giả,
nhánh và mốc thời gian được giữ, còn hash commit thay đổi. Bản gốc nằm trong
archive private. Xem [kiểm tra công khai](docs/PUBLICATION_REVIEW.md).

CI tự động chỉ chạy `portfolio-demo/` bằng thư viện chuẩn Python trên runner
Ubuntu chuẩn khi repo public. Workflow ứng dụng đầy đủ là thao tác thủ công,
không được chạy trong đợt này. Demo không kiểm chứng LLM, Mapbox hay database
của ứng dụng thật; các thành phần đó cần cấu hình riêng.
