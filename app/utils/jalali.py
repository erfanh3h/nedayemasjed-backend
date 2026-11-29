"""Gregorian to Jalali (Shamsi) date conversion helpers for backend exports."""

from datetime import datetime, timedelta, timezone
from typing import Tuple

_IRAN_TZ = timezone(timedelta(hours=3, minutes=30))


def gregorian_to_jalali(gy: int, gm: int, gd: int) -> Tuple[int, int, int]:
    """Convert Gregorian (year, month, day) to Jalali (year, month, day)."""
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        355666
        + (365 * gy)
        + ((gy2 + 3) // 4)
        - ((gy2 + 99) // 100)
        + ((gy2 + 399) // 400)
        + gd
        + g_d_m[gm - 1]
    )
    jy = -1595 + (33 * (days // 12053))
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + (days // 31)
        jd = 1 + (days % 31)
    else:
        jm = 7 + ((days - 186) // 30)
        jd = 1 + ((days - 186) % 30)
    return jy, jm, jd


def to_jalali_datetime_str(value: object, include_time: bool = True) -> str:
    """Format an ISO datetime/date string (or datetime) into Shamsi YYYY/MM/DD (HH:MM) in Iran timezone."""
    if value is None:
        return "-"
    raw = str(value).strip()
    if not raw:
        return "-"
    # If already looks like a Jalali string (e.g., 1405/...), return as-is
    if raw[:4].isdigit() and 1300 <= int(raw[:4]) <= 1500:
        return raw

    try:
        normalized = raw.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        iran_dt = dt.astimezone(_IRAN_TZ)
        jy, jm, jd = gregorian_to_jalali(iran_dt.year, iran_dt.month, iran_dt.day)
        date_part = f"{jy:04d}/{jm:02d}/{jd:02d}"
        if include_time and ("T" in raw or ":" in raw):
            return f"{date_part} - {iran_dt.hour:02d}:{iran_dt.minute:02d}"
        return date_part
    except Exception:
        return raw[:19].replace("T", " ")
