from datetime import datetime
from zoneinfo import ZoneInfo


APP_TIMEZONE_NAME = "Asia/Ho_Chi_Minh"
APP_TIMEZONE = ZoneInfo(APP_TIMEZONE_NAME)


def local_now() -> datetime:
    """Return the current application time in Vietnam (GMT+7)."""

    return datetime.now(APP_TIMEZONE)


def ensure_app_timezone(value: datetime) -> datetime:
    """Interpret naive user times as GMT+7 and convert aware values to GMT+7."""

    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=APP_TIMEZONE)
    return value.astimezone(APP_TIMEZONE)
