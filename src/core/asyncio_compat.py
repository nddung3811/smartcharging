"""Compatibility helpers for command-line asyncio entry points."""

from __future__ import annotations

import asyncio
import sys


def configure_windows_selector_event_loop() -> None:
    """Use the event loop required by psycopg's async implementation on Windows."""

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
