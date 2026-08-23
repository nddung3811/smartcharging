# P-036 Local Setup

Hướng dẫn pull repository, cấu hình môi trường và chạy frontend/backend với
Product data thật.

## 1. Yêu cầu

- Git
- Docker Desktop với Docker Compose v2
- Ít nhất 8 GB dung lượng trống nếu chạy self-hosted OSRM
- Node.js/npm nếu chạy frontend ngoài Docker
- Python 3.11+ nếu chạy backend ngoài Docker

P-036 không yêu cầu database hoặc API key để chạy demo deterministic.

## 2. Pull repository

```bash
git clone <repository-url>
cd P-036
git switch develop2
```

## 3. Cấu hình `.env`

Không commit file `.env`. Tạo file local từ template:

```bash
cp .env.example .env
```

PowerShell:

```powershell
Copy-Item .env.example .env
```

Cấu hình tối thiểu cho demo:

```env
P036_LLM_MODE=deterministic
P036_LLM_MODEL=gpt-4o-mini
P036_RUNTIME_MODE=simulation
```

Không cần `OPENAI_API_KEY` khi dùng deterministic mode. Chỉ khi cố ý dùng LLM
live mới cấu hình:

```env
P036_LLM_MODE=live
OPENAI_API_KEY=<your-key>
```

Khi chạy frontend ngoài Docker, có thể tạo `frontend/.env.local`:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
```

## 4. Product data đã có sẵn

Không cần tải station registry cho demo mặc định. Registry đã được commit tại:

```text
data/runtime/vgreen_station_registry.jsonl
```

Registry chứa identity/geography của station. Runtime charger state,
acceptance, ActionProposal và fault vẫn do Product/Runtime/Workflow backend
tạo ra; không thay bằng JSON frontend.

## 5. Dữ liệu bản đồ OSRM

`osrm-data/` không được commit vì dữ liệu lớn. Docker Compose cần:

```text
osrm-data/region.osrm
```

### 5.1 Tải OSM extract

Tải extract Việt Nam từ Geofabrik:

<https://download.geofabrik.de/asia/vietnam.html>

Linux/macOS/Git Bash:

```bash
mkdir -p osrm-data
curl -L https://download.geofabrik.de/asia/vietnam-latest.osm.pbf \
  -o osrm-data/region.osm.pbf
```

PowerShell:

```powershell
New-Item -ItemType Directory -Force osrm-data | Out-Null
Invoke-WebRequest `
  -Uri "https://download.geofabrik.de/asia/vietnam-latest.osm.pbf" `
  -OutFile "osrm-data/region.osm.pbf"
```

Đây là dữ liệu bản đồ đường giao thông, không phải request/vehicle/charger
data của P-036.

### 5.2 Preprocess bằng OSRM

Chạy từ thư mục root repository:

```bash
docker run --rm -t \
  -v "$(pwd)/osrm-data:/data" \
  osrm/osrm-backend:latest \
  osrm-extract -p /opt/car.lua /data/region.osm.pbf

docker run --rm -t \
  -v "$(pwd)/osrm-data:/data" \
  osrm/osrm-backend:latest \
  osrm-partition /data/region.osrm

docker run --rm -t \
  -v "$(pwd)/osrm-data:/data" \
  osrm/osrm-backend:latest \
  osrm-customize /data/region.osrm
```

PowerShell:

```powershell
docker run --rm -t -v "${PWD}/osrm-data:/data" osrm/osrm-backend:latest osrm-extract -p /opt/car.lua /data/region.osm.pbf
docker run --rm -t -v "${PWD}/osrm-data:/data" osrm/osrm-backend:latest osrm-partition /data/region.osrm
docker run --rm -t -v "${PWD}/osrm-data:/data" osrm/osrm-backend:latest osrm-customize /data/region.osrm
```

Sau bước này phải có các file như:

```text
osrm-data/region.osrm
osrm-data/region.osrm.cells
osrm-data/region.osrm.edges
osrm-data/region.osrm.geometry
```

Không commit `.osm.pbf` hoặc `.osrm*`. Tuân thủ attribution/license của
OpenStreetMap và nhà cung cấp extract.

## 6. Chạy bằng Docker Compose

```bash
docker compose up --build
```

Mở:

- Frontend: <http://localhost:3000>
- Backend API: <http://localhost:8000/docs>
- Health: <http://localhost:8000/health>

Compose dùng private endpoint `backend -> http://osrm:5000`.

Kiểm tra container:

```bash
docker compose ps
docker compose logs backend
docker compose logs osrm
```

Nếu `osrm` restart liên tục, kiểm tra `osrm-data/region.osrm` đã preprocess và
mount đúng chưa.

## 7. Chạy local không dùng Docker

### Backend

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn src.main:app --reload --port 8000
```

PowerShell kích hoạt virtualenv bằng:

```powershell
.venv\Scripts\Activate.ps1
```

Khi chạy backend ngoài Docker, đặt endpoint OSRM local:

```powershell
$env:P036_OSRM_BASE_URL="http://localhost:5000"
uvicorn src.main:app --reload --port 8000
```

Để smoke test development khi chưa có OSRM local, có thể dùng public OSRM:

```powershell
$env:P036_OSRM_BASE_URL="https://router.project-osrm.org"
```

Không dùng public OSRM làm production dependency.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Mở <http://localhost:3000>.

## 8. Kiểm tra nhanh

```bash
curl http://localhost:8000/health
```

Sau đó kiểm tra browser:

1. `/driver` hiển thị empty state.
2. Gửi request tự nhiên và nhận verified options.
3. Mở evidence/economics và thử Why.
4. Mở `/operator` để kiểm tra cùng Product state.

Reset demo trước mỗi scenario:

```bash
curl -X POST http://localhost:8000/api/product/demo/control \
  -H "Content-Type: application/json" \
  -d '{"action":"reset"}'
```

## 9. Lỗi thường gặp

### OSRM restart hoặc backend không có routing

Thiếu `osrm-data/region.osrm`. Chạy lại extract → partition → customize.

### Frontend không kết nối Product

Kiểm tra backend ở port 8000 và `NEXT_PUBLIC_API_URL` trỏ đúng.

### Không có verified offer

Kiểm tra deterministic mode, registry và OSRM healthy. Không dùng offer cũ
hoặc frontend fallback.

### Không có OpenAI key

Không phải lỗi nếu dùng `P036_LLM_MODE=deterministic`.

## 10. Tóm tắt

```text
git pull
→ copy .env.example to .env
→ download regional OSM PBF
→ preprocess OSRM into osrm-data/
→ docker compose up --build
→ open localhost:3000
```

Không commit:

```text
.env
osrm-data/*.osm.pbf
osrm-data/*.osrm*
```
