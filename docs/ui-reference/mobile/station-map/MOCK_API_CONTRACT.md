# Station Map — Mock API Contract

Chỉ mock dữ liệu backend hiện tại chưa có.

```ts
type MobileStation = {
  id: string
  name: string
  latitude: number
  longitude: number
  distanceKm?: number
  travelMinutes?: number
  chargerType?: "DC" | "AC"
  maxPowerKw?: number
  availablePorts?: number
  totalPorts?: number
  status?: "AVAILABLE" | "BUSY" | "FULL" | "UNKNOWN"
  rating?: number
  amenities?: string[]
}
```

Rules:
- Có API thật → dùng API thật.
- Chưa có → mock service riêng, deterministic, ghi `TODO backend`.
- Không hard-code mock trong JSX/component.
- Có thể mock tạm `travelMinutes`, `rating`, `amenities`.
- Không mock station id/name/coordinates/power/ports/status nếu backend đã có.
