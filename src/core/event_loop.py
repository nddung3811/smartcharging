"""Chính sách event loop cho psycopg async trên Windows.

psycopg không chạy được async trên ``ProactorEventLoop`` — mặc định của
Windows từ Python 3.8. Không đặt lại chính sách thì ``alembic upgrade`` và mọi
test chạm database đều chết ngay ở bước kết nối, dù cùng mã đó chạy tốt trên
Linux/CI. Cả đội đang phát triển trên Windows nên chỗ này phải xử lý một lần
tại điểm vào, không rải rác từng chỗ gọi.
"""

from __future__ import annotations

import asyncio
import sys

__all__ = ["ensure_psycopg_event_loop_policy"]


def ensure_psycopg_event_loop_policy() -> None:
    """Chuyển sang selector event loop khi chạy trên Windows. No-op ở nơi khác."""

    if sys.platform != "win32":
        return
    policy = asyncio.get_event_loop_policy()
    if isinstance(policy, asyncio.WindowsSelectorEventLoopPolicy):
        return
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
