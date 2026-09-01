# SmartCharging Home — Mock API Contract

Chỉ dùng mock cho dữ liệu mà backend hiện tại chưa cung cấp.

## Nguyên tắc

- Trước tiên kiểm tra API/backend hiện có.
- Có API thật → dùng API thật.
- Chưa có API → dùng mock service riêng, không hard-code trực tiếp trong component.
- Mock phải deterministic, dễ thay bằng API thật.
- Đánh dấu rõ `MOCK` / `TODO backend`.
- Không giả vờ dữ liệu mock là dữ liệu production.

## Home data model đề xuất

```ts
type HomeDashboard = {
  currentVehicle?: {
    id: string
    name: string
    socPercent?: number
    batteryKwh?: number
    estimatedRangeKm?: number
    imageUrl?: string
  }

  nextChargingSession?: {
    id: string
    stationName: string
    startTime: string
    endTime?: string
    chargerPowerKw?: number
    availablePorts?: number
    totalPorts?: number
    status: string
  }

  assistantSuggestion?: {
    title: string
    description: string
    stationId?: string
  }

  nearbyStations?: Array<{
    id: string
    name: string
    distanceKm?: number
    chargerPowerKw?: number
    availablePorts?: number
    totalPorts?: number
  }>

  quickStats?: {
    totalEnergyKwh?: number
    totalChargingMinutes?: number
    totalSessions?: number
    savedCostVnd?: number
  }
}
```

## Mock rule cho Quick Stats

Nếu backend chưa có aggregate API:
- có thể mock `totalEnergyKwh`, `totalChargingMinutes`, `totalSessions`;
- `savedCostVnd` chỉ mock nếu UI cần để demo;
- ghi rõ trong code đây là mock vì chỉ số tiết kiệm cần baseline/tariff logic thật.

## Vị trí mock

Ưu tiên một lớp như:

`frontend/src/mocks/homeDashboard.ts`

hoặc theo convention hiện có của repo.

Không đặt dữ liệu mock trực tiếp trong JSX/component.
