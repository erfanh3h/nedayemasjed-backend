"""Gregorian <-> Jalali (Shamsi) date conversion and deadline parsing helpers."""

from datetime import datetime, timedelta, timezone
import re
from typing import Optional, Tuple

_IRAN_TZ = timezone(timedelta(hours=3, minutes=30))
_DIGIT_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def to_english_digits(text: str) -> str:
    return (text or "").translate(_DIGIT_MAP)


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


def jalali_to_gregorian(jy: int, jm: int, jd: int) -> Tuple[int, int, int]:
    """Convert Jalali (year, month, day) to Gregorian (year, month, day)."""
    jy += 1595
    days = -355668 + (365 * jy) + ((jy // 33) * 8) + (((jy % 33) + 3) // 4) + jd
    if jm < 7:
        days += (jm - 1) * 31
    else:
        days += ((jm - 7) * 30) + 186
    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    gd = days + 1
    sal_a = [
        0,
        31,
        29 if ((gy % 4 == 0 and gy % 100 != 0) or (gy % 400 == 0)) else 28,
        31,
        30,
        31,
        30,
        31,
        31,
        30,
        31,
        30,
        31,
    ]
    gm = 0
    while gm < 13 and gd > sal_a[gm]:
        gd -= sal_a[gm]
        gm += 1
    return gy, gm, gd


def parse_deadline_to_utc(value: object) -> Optional[datetime]:
    """
    Parse an event registration_deadline string (Jalali or Gregorian, with optional time)
    into a timezone-aware UTC datetime. When no time is specified, defaults to 23:59:59 Iran time.
    """
    if value is None:
        return None
    raw = to_english_digits(str(value)).strip()
    if not raw:
        return None

    hour, minute, second = 23, 59, 59
    time_match = re.search(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", raw)
    if time_match:
        h = int(time_match.group(1))
        mi = int(time_match.group(2))
        sc = int(time_match.group(3)) if time_match.group(3) else 59
        if 0 <= h <= 23 and 0 <= mi <= 59 and 0 <= sc <= 59:
            hour, minute, second = h, mi, sc

    # Try ISO / Gregorian first (year 1900..2200)
    iso_match = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", raw)
    if iso_match:
        gy, gm, gd = int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3))
        if 1900 <= gy <= 2200 and 1 <= gm <= 12 and 1 <= gd <= 31:
            try:
                if "Z" in raw or "+" in raw[10:]:
                    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                    return dt.astimezone(timezone.utc)
                return datetime(gy, gm, gd, hour, minute, second, tzinfo=_IRAN_TZ).astimezone(timezone.utc)
            except Exception:
                return None

    # Try Jalali (year 1300..1550)
    j_match = re.search(r"(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})", raw)
    if j_match:
        jy, jm, jd = int(j_match.group(1)), int(j_match.group(2)), int(j_match.group(3))
        if 1300 <= jy <= 1550 and 1 <= jm <= 12 and 1 <= jd <= 31:
            try:
                gy, gm, gd = jalali_to_gregorian(jy, jm, jd)
                return datetime(gy, gm, gd, hour, minute, second, tzinfo=_IRAN_TZ).astimezone(timezone.utc)
            except Exception:
                return None

    return None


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
