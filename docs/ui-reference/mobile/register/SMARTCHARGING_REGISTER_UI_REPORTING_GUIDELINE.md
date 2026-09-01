# SmartCharging Mobile Register — Reporting Guideline

Áp dụng cho:

`docs/ui-reference/mobile/register/`

Sau mỗi lần sửa Register Page, cập nhật:

- `SMARTCHARGING_REGISTER_CHANGELOG.md`
- `SMARTCHARGING_REGISTER_LATEST.md`

## CHANGELOG

`docs/ui-reference/mobile/register/SMARTCHARGING_REGISTER_CHANGELOG.md`

Quy tắc:
- Không xóa version cũ.
- Mỗi vòng sửa thêm version mới: `v0.1`, `v0.2`, `v0.3`...
- Chỉ ghi những gì thực sự đã sửa hoặc test.

Format:

```md
## vX.X — YYYY-MM-DD

### Changes
- ...

### Files Changed
- `path/to/file`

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

Không ghi `PASS` nếu chưa thực sự kiểm tra.

## LATEST

`docs/ui-reference/mobile/register/SMARTCHARGING_REGISTER_LATEST.md`

Format:

```md
# SmartCharging Mobile Register — Current State

## Current Version
vX.X

## Current Design
- Header: ...
- Background: ...
- Register Card: ...
- Form: ...
- Navigation: ...

## Validation
- Build: PASS / FAIL / NOT RUN
- Responsive: PASS / FAIL / NOT TESTED

## Known Issues
- ...
```

## Quy tắc bắt buộc

- Không copy implementation prompt vào report.
- Không mô tả suy luận.
- Không tự claim test PASS.
- Không liệt kê file không thay đổi.
- Không ghi thay đổi màn hình khác vào report Register.
- Đối chiếu visual với:
  `docs/ui-reference/mobile/register/reference-design.png`

Sau khi sửa xong:

**Code → Test → Update CHANGELOG → Update LATEST → Báo kết quả**
