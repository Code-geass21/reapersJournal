from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
import pytz

TZ_LONDON = pytz.timezone("Europe/London")
TZ_NEW_YORK = pytz.timezone("America/New_York")
TZ_TOKYO = pytz.timezone("Asia/Tokyo")
TZ_SYDNEY = pytz.timezone("Australia/Sydney")

SESSION_HOURS = {
    "London": (TZ_LONDON, 8, 17),
    "New_York": (TZ_NEW_YORK, 8, 17),
    "Tokyo": (TZ_TOKYO, 9, 18),
    "Sydney": (TZ_SYDNEY, 8, 17),
}


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_open(dt_utc: datetime, tz, open_hour: int, close_hour: int) -> bool:
    local_dt = dt_utc.astimezone(tz)
    return open_hour <= local_dt.hour < close_hour


def get_forex_session(dt: Optional[datetime]) -> str:
    """
    Returns the canonical DST-aware Forex session for a timestamp:
    London_NY_Overlap | London | New_York | Tokyo | Sydney
    """
    dt_utc = _ensure_utc(dt)
    if dt_utc is None:
        return ""

    london_open = _is_open(dt_utc, *SESSION_HOURS["London"])
    ny_open = _is_open(dt_utc, *SESSION_HOURS["New_York"])
    tokyo_open = _is_open(dt_utc, *SESSION_HOURS["Tokyo"])
    sydney_open = _is_open(dt_utc, *SESSION_HOURS["Sydney"])

    if london_open and ny_open:
        return "London_NY_Overlap"
    if london_open:
        return "London"
    if ny_open:
        return "New_York"
    if tokyo_open:
        return "Tokyo"
    if sydney_open:
        return "Sydney"
    # Brief 1-hour rollover window (21:00–22:00 UTC in southern winter)
    return "Sydney"


def get_session_dst_info(dt: Optional[datetime]) -> Dict[str, Any]:
    """Returns canonical session + active DST flags for London, New York, and Sydney."""
    dt_utc = _ensure_utc(dt)
    if dt_utc is None:
        return {"session": "", "dst_active": {}}

    def _dst(tz) -> bool:
        offset = dt_utc.astimezone(tz).dst()
        return bool(offset and offset != timedelta(0))

    return {
        "session": get_forex_session(dt_utc),
        "dst_active": {
            "London": _dst(TZ_LONDON),
            "New_York": _dst(TZ_NEW_YORK),
            "Sydney": _dst(TZ_SYDNEY),
        },
    }
