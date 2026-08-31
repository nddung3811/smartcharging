# SmartCharging Mobile Landing Page — Current State

## Current Version
v0.5

## Current Design
- Header: logo sấm sét SmartCharging dùng component chung với Login và nút đăng nhập 44px; không có menu hoặc status bar giả.
- Hero: headline hai dòng với brand green, subtitle ngắn và nền hero wave nhẹ.
- CTA: “Đăng nhập” dẫn đến `/login`; CTA mobile full-width “Bắt đầu sử dụng” dẫn đến flow đăng ký cư dân `/register`, dùng action green đạt tương phản.
- Benefits: một card full-width gồm ba hàng với icon tile, title và description; không interaction, không chevron và không cuộn ngang.
- Nearby Station Visual: radar map compact với 12 trạm, 8 cổng sẵn sàng và 72% pin.
- Feature Cards: ba card icon mint, title/description rõ hierarchy và không có chevron giả.
- Desktop: giữ bố cục hai cột và CTA “Khám phá hệ thống” hiện có.
- Login continuity: dùng cùng asset và tỷ lệ logo/text với Landing trên mobile; form và auth flow không đổi.
- Color system: semantic tokens dùng chung cho brand, action, status, mint, text, surface và border; AppShell/Register dùng cùng logo sấm sét.

## Validation
- Build: PASS
- Lint: PASS
- Unit tests: PASS — 38/38
- Responsive: PASS — Playwright tại 320px, 360px, 375px, 390px và 430px
- Landing navigation regression: PASS — 7/7
- Login branding and desktop safety: PASS — 6/6
- Semantic color and shared logo: PASS — 2/2
- Mobile UI regression: PASS — 13/13

## Known Issues
- Không có lỗi đã biết trong phạm vi Landing Page.
