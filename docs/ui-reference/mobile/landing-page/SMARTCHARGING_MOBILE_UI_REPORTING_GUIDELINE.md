SmartCharging Mobile Landing Page — Reporting Guideline

Áp dụng cho:

docs/ui-reference/mobile/landing-page/

Sau mỗi lần sửa Mobile Landing Page, cập nhật 2 file:

SMARTCHARGING_LANDING_PAGE_CHANGELOG.md

SMARTCHARGING_LANDING_PAGE_LATEST.md

1. CHANGELOG

Đường dẫn:

docs/ui-reference/mobile/landing-page/SMARTCHARGING_LANDING_PAGE_CHANGELOG.md

Quy tắc:

Không xóa version cũ.

Mỗi vòng sửa thêm một version mới: v0.1, v0.2, v0.3...

Chỉ ghi những gì thực sự đã sửa hoặc đã test.

Format:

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

Không ghi PASS nếu chưa thực sự kiểm tra.

2. LATEST

Đường dẫn:

docs/ui-reference/mobile/landing-page/SMARTCHARGING_LANDING_PAGE_LATEST.md

File này chỉ phản ánh trạng thái hiện tại.

Format:

# SmartCharging Mobile Landing Page — Current State

## Current Version
vX.X

## Current Design
- Header: ...
- Hero: ...
- CTA: ...
- Benefits: ...
- Nearby Station Visual: ...
- Feature Cards: ...

## Validation
- Build: PASS / FAIL / NOT RUN
- Responsive: PASS / FAIL / NOT TESTED

## Known Issues
- ...

3. Quy tắc bắt buộc

Không copy lại prompt implementation.

Không mô tả suy luận.

Không tự claim test đã PASS.

Không liệt kê file không thay đổi.

Không ghi thay đổi của màn hình khác vào report Landing Page.

Đối chiếu visual với:
docs/ui-reference/mobile/landing-page/reference-design.png

Sau khi sửa xong:

Code → Test → Update CHANGELOG → Update LATEST → Báo kết quả