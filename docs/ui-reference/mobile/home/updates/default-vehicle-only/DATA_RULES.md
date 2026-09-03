# Home Data Rules

## Vehicle

Home chỉ cần:

```ts
type HomeDefaultVehicle = {
  id: string
  name: string
  isDefault: boolean
  socPercent?: number
  estimatedRangeKm?: number
  imageUrl?: string
}
```

Luôn chọn xe có `isDefault === true`.

Nếu backend không trả `isDefault`, dùng logic hiện có của project để xác định xe hiện tại/mặc định.
Không tự chọn ngẫu nhiên.

## Charging state

```ts
type HomeChargingState = {
  activeSessions: ChargingSession[]
  nextSession?: ChargingSession
}
```

Rule:
- `activeSessions.length > 0` → render `ĐANG SẠC`.
- `activeSessions.length === 0` → render `LỊCH SẠC TIẾP THEO`.
- không có `nextSession` → render empty state.

## Mock

Nếu field/API chưa có:
- tạo mock service riêng;
- deterministic;
- ghi `TODO backend`;
- không hard-code trực tiếp trong JSX;
- không claim mock là dữ liệu thật.
