from datetime import datetime, timezone
from zoneinfo import ZoneInfo


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def to_timezone(dt: datetime, tz_name: str = "UTC") -> datetime:
    utc_dt = ensure_utc(dt)
    try:
        return utc_dt.astimezone(ZoneInfo(tz_name))
    except Exception:
        return utc_dt
