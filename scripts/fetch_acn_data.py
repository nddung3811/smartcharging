#!/usr/bin/env python3
"""Nạp dữ liệu phiên sạc thật từ ACN-Data (Caltech) về máy.

Vì sao cần: dự án không có dữ liệu phiên sạc thật nào. Registry V-Green cho
biết trạm nằm ở đâu và công suất bao nhiêu, nhưng không cho biết xe đến lúc
nào, cắm bao lâu, nạp bao nhiêu kWh. Thiếu phần đó thì không huấn luyện được
mô hình dự báo cổng trống.

ACN-Data là bộ dữ liệu sạc công sở công khai của Caltech, khoảng 66.700 phiên
thật trong 2018–2021 tại ba địa điểm. Mỗi phiên có đủ::

    connectionTime   -> giờ cắm
    doneChargingTime -> giờ sạc xong
    disconnectTime   -> giờ rút
    kWhDelivered     -> năng lượng nạp
    stationID        -> trụ nào

Khoảng ``disconnectTime - doneChargingTime`` chính là thời gian xe nằm lì trên
trụ sau khi đã đầy — đúng hành vi mà VinFast thu 1.000 đ/phút để hạn chế, và là
nguyên nhân chính khiến trụ bị chiếm chỗ.

GIỚI HẠN PHẢI NÊU RÕ: đây là dữ liệu sạc công sở tại Mỹ. Giờ cao điểm, thời
lượng đỗ và cơ cấu xe khác Việt Nam. Dùng để học *dạng hành vi* rồi hiệu chỉnh
sang bối cảnh Việt Nam, KHÔNG được trình bày như số liệu VinFast.

Chạy::

    python scripts/fetch_acn_data.py               # nạp cả ba site
    python scripts/fetch_acn_data.py --site jpl    # chỉ một site

Ghi ra ``data/acn/<site>_sessions.jsonl``. Thư mục ``data/`` nằm trong
.gitignore nên dữ liệu không lọt vào repo.
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API_ROOT = "https://ev.caltech.edu/api/v1/sessions"

# Token demo do chính Caltech công bố cho mục đích thử nghiệm — không phải bí
# mật. Thay bằng token riêng qua --token nếu cần hạn mức cao hơn.
DEMO_TOKEN = "DEMO_TOKEN"

SITES = ("caltech", "jpl", "office001")

# Máy chủ chặn trần ở 100 bản ghi mỗi trang dù xin nhiều hơn.
PAGE_SIZE = 100

# Máy chủ trả 502 khi phân trang sâu: trang 1 luôn được, nhưng từ khoảng trang
# 100 trở đi thì hỏng, nhiều khả năng do backend timeout khi phải bỏ qua hàng
# chục nghìn bản ghi. Nạp theo từng tháng giữ số trang mỗi lần gọi ở mức một
# chữ số, nên không bao giờ chạm ngưỡng đó.
CHUNK_DAYS = 31

# ACN-Data bắt đầu từ 2018; lấy dư về phía sau cho an toàn.
RANGE_START = datetime(2018, 1, 1, tzinfo=timezone.utc)

OUT_DIR = Path("data/acn")

_HTTP_FORMAT = "%a, %d %b %Y %H:%M:%S GMT"


def _request(url: str, token: str, retries: int = 6) -> dict:
    credentials = base64.b64encode(f"{token}:".encode()).decode()
    for attempt in range(retries):
        request = urllib.request.Request(
            url, headers={"Authorization": f"Basic {credentials}"}
        )
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return json.loads(response.read().decode())
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            if attempt == retries - 1:
                raise
            wait = min(2**attempt, 20)
            detail = getattr(exc, "code", exc.__class__.__name__)
            print(f"      lỗi {detail}, thử lại sau {wait}s", flush=True)
            time.sleep(wait)
    raise RuntimeError("không tải được sau nhiều lần thử")


def _page_url(site: str, start: datetime, end: datetime, page: int) -> str:
    where = json.dumps(
        {
            "connectionTime": {
                "$gte": start.strftime(_HTTP_FORMAT),
                "$lt": end.strftime(_HTTP_FORMAT),
            }
        }
    )
    query = urllib.parse.urlencode(
        {"where": where, "max_results": PAGE_SIZE, "page": page}
    )
    return f"{API_ROOT}/{site}?{query}"


def fetch_site(site: str, token: str, delay: float) -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"{site}_sessions.jsonl"

    # Nạp lại từ đầu mỗi lần: các lượt chạy trước có thể đã ghi dở do lỗi 502,
    # và khử trùng lặp bằng sessionID rẻ hơn nhiều so với dò xem đã tới đâu.
    seen: set[str] = set()
    written = 0
    end_limit = datetime.now(timezone.utc) + timedelta(days=1)

    with out_path.open("w", encoding="utf-8") as handle:
        window_start = RANGE_START
        while window_start < end_limit:
            window_end = window_start + timedelta(days=CHUNK_DAYS)
            page = 1
            in_window = 0
            while True:
                payload = _request(
                    _page_url(site, window_start, window_end, page), token
                )
                items = payload.get("_items", [])
                if not items:
                    break
                for item in items:
                    key = item.get("sessionID") or item.get("_id")
                    if key in seen:
                        continue
                    seen.add(key)
                    handle.write(json.dumps(item, ensure_ascii=False) + "\n")
                    written += 1
                in_window += len(items)
                if len(items) < PAGE_SIZE:
                    break
                page += 1
                time.sleep(delay)
            if in_window:
                print(
                    f"    {window_start:%Y-%m} — {in_window} phiên (tổng {written})",
                    flush=True,
                )
            handle.flush()
            window_start = window_end
            time.sleep(delay)

    print(f"  {site}: {written} phiên -> {out_path}")
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", choices=SITES, help="chỉ nạp một site")
    parser.add_argument("--token", default=DEMO_TOKEN, help="token ACN-Data riêng")
    parser.add_argument(
        "--delay",
        type=float,
        default=0.2,
        help="giãn cách giữa các lượt gọi, giây (mặc định 0.2)",
    )
    args = parser.parse_args()

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")

    sites = (args.site,) if args.site else SITES
    print(f"Nạp ACN-Data cho: {', '.join(sites)}")

    grand_total = 0
    for site in sites:
        grand_total += fetch_site(site, args.token, args.delay)

    print(f"\nXong. Tổng {grand_total} phiên sạc thật trong {OUT_DIR}/")
    print("Lưu ý: dữ liệu sạc công sở tại Mỹ — dùng để hiệu chỉnh, không phải số liệu VinFast.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
