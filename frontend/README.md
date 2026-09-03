# SmartCharging Frontend

Next.js App Router frontend cho Smart City EV Charging Agent.

## Chạy local

```bash
cp .env.local.example .env.local
npm install
npm run dev
```

Mở `http://localhost:3000`. Backend mặc định ở
`/api/v1`; Next.js proxy nội bộ chuyển tiếp request tới backend.

## Kiểm tra

```bash
npm test
npm run lint
npm run build
```

## Docker Compose

Từ thư mục gốc repository:

```bash
docker compose up -d --build
```

- Frontend: `http://localhost:3000`
- Backend/OpenAPI: `http://localhost:8000/docs`

Frontend dùng `fetch()` + `ReadableStream` cho `POST /chat/stream`. Token truy
cập chỉ được lưu trong `sessionStorage`; mật khẩu không được lưu.
