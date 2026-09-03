# SmartCharging Mobile Charging Page — Reporting Guideline

Đề xuất đặt bundle tại:

`docs/ui-reference/mobile/charging/`

Sau mỗi vòng sửa cập nhật:

- `SMARTCHARGING_CHARGING_CHANGELOG.md`
- `SMARTCHARGING_CHARGING_LATEST.md`

## CHANGELOG

```md
## vX.X — YYYY-MM-DD

### Changes
- ...

### Files Changed
- `...`

### API/Data Mapping
- Schedules: real / mock
- Active session: real / mock
- History: real / mock

### UX State Handling
- active + realtime:
- no_show:
- cost labels:
- vehicle selector:

### Validation
- Build: PASS / FAIL / NOT RUN
- Lint: PASS / FAIL / NOT RUN
- 320px: PASS / FAIL / NOT TESTED
- 360px: PASS / FAIL / NOT TESTED
- 375px: PASS / FAIL / NOT TESTED
- 390px: PASS / FAIL / NOT TESTED
- 430px: PASS / FAIL / NOT TESTED

### Known Issues
- ...
```

## LATEST

```md
# SmartCharging Mobile Charging — Current State

## Current Version
vX.X

## Information Architecture
- Hiện tại:
- Lịch sạc:
- Lịch sử:

## Data Sources
- ...

## Vehicle Selector
- ...

## Validation
- ...

## Known Issues
- ...
```

Rules:
- không ghi mock thành real data;
- không claim test đã PASS nếu chưa chạy;
- không copy implementation prompt vào report;
- chỉ liệt kê file thực sự thay đổi.
