"""Analytics, financial summaries, CSV and Excel (.xlsx) report export service."""

import csv
import io
from collections import defaultdict
from typing import Any, Dict, List
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pymongo.database import Database
from app.utils.jalali import to_jalali_datetime_str


def build_overview_report(db: Database) -> Dict[str, Any]:
    """Compute dashboard KPIs, donation breakdowns, and user vs guest statistics."""
    paid_payments = list(db.payments.find({"status": "paid"}))
    total_donations_toman = sum(int(p.get("amount_toman", 0)) for p in paid_payments if p.get("purpose") == "donation")
    total_event_revenue_toman = sum(int(p.get("amount_toman", 0)) for p in paid_payments if p.get("purpose") == "event")
    total_revenue_toman = total_donations_toman + total_event_revenue_toman

    guest_payments_count = sum(1 for p in paid_payments if p.get("actor_type") == "guest")
    user_payments_count = sum(1 for p in paid_payments if p.get("actor_type") == "user")

    registrations = list(db.event_registrations.find({}))
    confirmed_regs = [r for r in registrations if r.get("status") in ("confirmed", "checked_in")]
    guest_regs_count = sum(1 for r in confirmed_regs if r.get("actor_type") == "guest")
    user_regs_count = sum(1 for r in confirmed_regs if r.get("actor_type") == "user")

    # Daily revenue series (last 30 entries sorted by YYYY-MM-DD)
    daily_map: Dict[str, Dict[str, int]] = defaultdict(lambda: {"amount_toman": 0, "count": 0})
    for p in paid_payments:
        day = str(p.get("created_at", ""))[:10]
        if day:
            daily_map[day]["amount_toman"] += int(p.get("amount_toman", 0))
            daily_map[day]["count"] += 1

    daily_series = [
        {"date": day, "amount_toman": vals["amount_toman"], "count": vals["count"]}
        for day, vals in sorted(daily_map.items())[-30:]
    ]

    # Campaign breakdown
    campaigns = list(db.campaigns.find({}))
    campaign_stats: List[Dict[str, Any]] = []
    for c in campaigns:
        goal = int(c.get("goal_amount_toman", 0) or 0)
        collected = int(c.get("collected_amount_toman", 0) or 0)
        pct = round((collected / goal) * 100, 1) if goal > 0 else 0.0
        campaign_stats.append(
            {
                "id": c["id"],
                "title": c["title"],
                "goal_amount_toman": goal,
                "collected_amount_toman": collected,
                "progress_percent": min(pct, 100.0),
                "is_active": c.get("is_active", True),
            }
        )

    # Top events
    events = list(db.events.find({}).sort("registered_count", -1).limit(8))
    event_stats = [
        {
            "id": e["id"],
            "title": e["title"],
            "registered_count": int(e.get("registered_count", 0)),
            "capacity": int(e.get("capacity", 0)),
            "requires_auth": bool(e.get("requires_auth", False)),
            "status": e.get("status", "published"),
        }
        for e in events
    ]

    return {
        "kpis": {
            "total_revenue_toman": total_revenue_toman,
            "total_donations_toman": total_donations_toman,
            "total_event_revenue_toman": total_event_revenue_toman,
            "paid_transactions_count": len(paid_payments),
            "pending_transactions_count": db.payments.count_documents({"status": "pending"}),
            "users_count": db.users.count_documents({}),
            "posts_count": db.posts.count_documents({}),
            "events_count": db.events.count_documents({}),
            "confirmed_registrations_count": len(confirmed_regs),
            "media_count": db.media_files.count_documents({}),
            "new_submissions_count": db.submissions.count_documents({"status": "new"}),
        },
        "actor_breakdown": {
            "payments": {"user": user_payments_count, "guest": guest_payments_count},
            "registrations": {"user": user_regs_count, "guest": guest_regs_count},
        },
        "daily_revenue": daily_series,
        "campaigns": campaign_stats,
        "events": event_stats,
    }


def normalize_date_range(from_date: str | None, to_date: str | None) -> tuple[str | None, str | None]:
    """Validate YYYY-MM-DD bounds and ensure from_date <= to_date."""
    clean_from = from_date.strip() if _is_iso_date(from_date) else None
    clean_to = to_date.strip() if _is_iso_date(to_date) else None
    if clean_from and clean_to and clean_from > clean_to:
        clean_from, clean_to = clean_to, clean_from
    return clean_from, clean_to


def build_created_at_range_filter(from_date: str | None, to_date: str | None) -> Dict[str, str]:
    """Return a MongoDB range condition dict for ISO-8601 string timestamps."""
    clean_from, clean_to = normalize_date_range(from_date, to_date)
    cond: Dict[str, str] = {}
    if clean_from:
        cond["$gte"] = f"{clean_from}T00:00:00"
    if clean_to:
        cond["$lte"] = f"{clean_to}T23:59:59.999999+99:99"
    return cond


def export_payments_csv(
    db: Database,
    from_date: str | None = None,
    to_date: str | None = None,
) -> str:
    """Return UTF-8 BOM CSV string of payments so Persian opens cleanly in Excel."""
    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output)
    writer.writerow(
        [
            "کد پیگیری",
            "نام پرداخت‌کننده",
            "موبایل",
            "نوع کاربر",
            "موضوع",
            "مبلغ (تومان)",
            "درگاه",
            "وضعیت",
            "کد ارجاع",
            "تاریخ ثبت",
        ]
    )
    query: Dict[str, Any] = {}
    date_cond = build_created_at_range_filter(from_date, to_date)
    if date_cond:
        query["created_at"] = date_cond
    status_fa = {
        "paid": "پرداخت شده",
        "pending": "در انتظار",
        "pending_review": "نیازمند بررسی",
        "failed": "ناموفق",
        "rejected": "رد شده",
    }
    gateway_fa = {
        "cash": "پرداخت نقدی در مسجد",
        "card_transfer": "کارت به کارت",
        "card_to_card": "کارت به کارت",
        "sandbox": "درگاه آزمایشی",
        "zarinpal": "زرین‌پال",
        "zibal": "زیبال",
    }
    for p in db.payments.find(query).sort("created_at", -1):
        gw = p.get("payment_method") or p.get("gateway", "")
        writer.writerow(
            [
                p.get("tracking_code", ""),
                p.get("full_name", ""),
                p.get("mobile", ""),
                "عضو" if p.get("actor_type") == "user" else "مهمان",
                p.get("target_title", ""),
                p.get("amount_toman", 0),
                gateway_fa.get(str(gw), str(gw)),
                status_fa.get(str(p.get("status", "")), str(p.get("status", ""))),
                p.get("ref_id") or "-",
                to_jalali_datetime_str(p.get("created_at")),
            ]
        )
    return output.getvalue()


def build_xlsx_bytes(sheet_title: str, headers: List[str], rows: List[List[Any]]) -> bytes:
    """Create a formatted RTL Excel (.xlsx) workbook in memory."""
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_title[:31]
    ws.views.sheetView[0].rightToLeft = True

    header_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
    header_font = Font(name="Tahoma", size=11, bold=True, color="FFFFFF")
    cell_font = Font(name="Tahoma", size=10)
    align_rtl = Alignment(horizontal="right", vertical="center")

    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 24

    for r_idx, row in enumerate(rows, start=2):
        ws.append(row)
        for col_idx in range(1, len(headers) + 1):
            c = ws.cell(row=r_idx, column=col_idx)
            c.font = cell_font
            c.alignment = align_rtl

    for col_idx in range(1, len(headers) + 1):
        col_letter = get_column_letter(col_idx)
        max_len = max(
            [len(str(ws.cell(row=r, column=col_idx).value or "")) for r in range(1, len(rows) + 2)],
            default=10,
        )
        ws.column_dimensions[col_letter].width = min(max(max_len + 5, 14), 48)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def export_payments_xlsx(
    db: Database,
    from_date: str | None = None,
    to_date: str | None = None,
) -> bytes:
    """Export all payments (optionally filtered by date range) as formatted Persian Excel workbook."""
    status_fa = {
        "paid": "پرداخت شده",
        "pending": "در انتظار",
        "pending_review": "نیازمند بررسی",
        "failed": "ناموفق",
        "rejected": "رد شده",
    }
    headers = [
        "کد پیگیری",
        "نام پرداخت‌کننده",
        "موبایل",
        "نوع کاربر",
        "نوع هدف",
        "موضوع",
        "مبلغ (تومان)",
        "روش پرداخت",
        "وضعیت",
        "کد ارجاع",
        "ناشناس عمومی",
        "تاریخ ثبت (شمسی)",
    ]
    rows: List[List[Any]] = []
    query: Dict[str, Any] = {}
    date_cond = build_created_at_range_filter(from_date, to_date)
    if date_cond:
        query["created_at"] = date_cond
    for p in db.payments.find(query).sort("created_at", -1):
        pm = p.get("payment_method") or p.get("method") or p.get("gateway", "")
        method_label = (
            "پرداخت نقدی در مسجد"
            if pm == "cash"
            else "کارت به کارت"
            if pm in ("card_transfer", "card_to_card")
            else "درگاه آنلاین"
        )
        rows.append(
            [
                p.get("tracking_code", ""),
                p.get("full_name", ""),
                p.get("mobile", ""),
                "عضو" if p.get("actor_type") == "user" else "مهمان",
                "رویداد" if p.get("purpose") == "event" else "نذورات و پویش",
                p.get("target_title", ""),
                int(p.get("amount_toman", 0) or 0),
                method_label,
                status_fa.get(p.get("status", ""), p.get("status", "")),
                p.get("ref_id") or "-",
                "بله" if p.get("is_anonymous_public") else "خیر",
                to_jalali_datetime_str(p.get("created_at")),
            ]
        )
    return build_xlsx_bytes("تراکنش‌های مالی", headers, rows)


def export_event_registrations_xlsx(db: Database, event_id: str) -> bytes:
    """Export registrations for a specific event as Excel (.xlsx) with Shamsi dates & Persian labels."""
    ev = db.events.find_one({"id": event_id})
    title = ev.get("title", "ثبت‌نام‌ها") if ev else "ثبت‌نام‌ها"
    field_label_map = {
        str(f.get("name")): str(f.get("label") or f.get("name"))
        for f in (ev.get("custom_fields", []) if ev else [])
        if f.get("name")
    }
    reg_status_fa = {
        "confirmed": "تاییدشده",
        "checked_in": "حضور ثبت‌شده",
        "pending_payment": "در انتظار پرداخت",
        "cancelled": "لغوشده",
        "pending": "در انتظار بررسی",
    }
    pay_status_fa = {
        "paid": "پرداخت‌شده",
        "pending": "در انتظار پرداخت",
        "pending_review": "در انتظار تایید فیش",
        "not_required": "رایگان",
        "failed": "ناموفق",
    }
    headers = [
        "کد پیگیری",
        "نام و نام خانوادگی",
        "موبایل",
        "نوع ثبت‌نام",
        "تعداد نفرات",
        "وضعیت ثبت‌نام",
        "وضعیت پرداخت",
        "پاسخ‌های فرم",
        "تاریخ ثبت (شمسی)",
    ]
    rows: List[List[Any]] = []
    for r in db.event_registrations.find({"event_id": event_id}).sort("created_at", -1):
        answers = r.get("custom_answers") or {}
        if isinstance(answers, dict) and answers:
            answers_text = " | ".join(
                f"{field_label_map.get(str(k), str(k))}: {v}" for k, v in answers.items() if v not in (None, "")
            ) or "-"
        else:
            answers_text = "-"
        rows.append(
            [
                r.get("tracking_code", ""),
                r.get("full_name", ""),
                r.get("mobile", ""),
                "عضو" if r.get("actor_type") == "user" else "مهمان",
                int(r.get("seats", 1) or 1),
                reg_status_fa.get(str(r.get("status", "")), str(r.get("status", ""))),
                pay_status_fa.get(str(r.get("payment_status", "")), str(r.get("payment_status", ""))),
                answers_text,
                to_jalali_datetime_str(r.get("created_at")),
            ]
        )
    return build_xlsx_bytes(f"ثبت‌نام_{title[:20]}", headers, rows)


def export_program_enrollments_xlsx(db: Database, kind: str = "") -> bytes:
    """Export Youth/Basij program enrollments as Excel (.xlsx) with Shamsi dates & Persian labels."""
    query: Dict[str, Any] = {}
    if kind in ("youth", "basij"):
        query["kind"] = kind
    enroll_status_fa = {
        "new": "جدید",
        "pending": "در انتظار بررسی",
        "reviewed": "بررسی‌شده",
        "accepted": "تاییدشده",
        "confirmed": "تاییدشده",
        "rejected": "ردشده",
    }
    headers = ["کد پیگیری", "بخش", "عنوان برنامه", "نام متقاضی", "موبایل", "نوع کاربر", "پیام / توضیحات", "وضعیت", "تاریخ ثبت (شمسی)"]
    rows: List[List[Any]] = []
    for e in db.program_enrollments.find(query).sort("created_at", -1):
        rows.append(
            [
                e.get("tracking_code", ""),
                "نوجوانان" if e.get("kind") == "youth" else "بسیج",
                e.get("program_title", ""),
                e.get("full_name", ""),
                e.get("mobile", ""),
                "عضو" if e.get("actor_type") == "user" else "مهمان",
                e.get("note") or "-",
                enroll_status_fa.get(str(e.get("status") or "registered"), "ثبت‌شده"),
                to_jalali_datetime_str(e.get("created_at")),
            ]
        )
    return build_xlsx_bytes("اعلام_آمادگی_برنامه‌ها", headers, rows)


def _is_iso_date(val: str | None) -> bool:
    if not val:
        return False
    import re as _re
    return bool(_re.match(r"^\d{4}-\d{2}-\d{2}$", val.strip()))


def build_public_transparency_report(
    db: Database,
    purpose: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
) -> Dict[str, Any]:
    """
    Build strictly aggregated financial transparency metrics and chart series.
    Individual payer names, phone numbers, and tracking codes are intentionally omitted.
    """
    from app.core.security import utc_now

    all_paid = list(db.payments.find({"status": "paid"}))

    # Optional safe ISO date range filtering (YYYY-MM-DD prefix comparison)
    clean_from, clean_to = normalize_date_range(from_date, to_date)
    clean_purpose = purpose if purpose in ("donation", "event") else None

    date_filtered: List[Dict[str, Any]] = []
    for p in all_paid:
        day = str(p.get("created_at", ""))[:10]
        if clean_from and day and day < clean_from:
            continue
        if clean_to and day and day > clean_to:
            continue
        date_filtered.append(p)

    # Purpose totals within the chosen date range (before purpose narrow filter so split cards stay informative)
    donations_rows = [p for p in date_filtered if p.get("purpose") == "donation"]
    events_rows = [p for p in date_filtered if p.get("purpose") == "event"]

    donations_total_toman = sum(int(p.get("amount_toman", 0) or 0) for p in donations_rows)
    events_total_toman = sum(int(p.get("amount_toman", 0) or 0) for p in events_rows)

    scoped = (
        donations_rows
        if clean_purpose == "donation"
        else events_rows
        if clean_purpose == "event"
        else date_filtered
    )

    total_paid_toman = sum(int(p.get("amount_toman", 0) or 0) for p in scoped)
    total_count = len(scoped)
    average_amount_toman = int(round(total_paid_toman / total_count)) if total_count > 0 else 0

    # Monthly trend (up to last 12 months sorted chronologically by YYYY-MM)
    monthly_map: Dict[str, Dict[str, int]] = defaultdict(
        lambda: {"donations_toman": 0, "events_toman": 0, "total_toman": 0, "count": 0}
    )
    for p in scoped:
        month_key = str(p.get("created_at", ""))[:7]
        if len(month_key) == 7 and month_key[4] == "-":
            amt = int(p.get("amount_toman", 0) or 0)
            if p.get("purpose") == "event":
                monthly_map[month_key]["events_toman"] += amt
            else:
                monthly_map[month_key]["donations_toman"] += amt
            monthly_map[month_key]["total_toman"] += amt
            monthly_map[month_key]["count"] += 1

    monthly_trend = []
    running_total = 0
    for m, vals in sorted(monthly_map.items())[-12:]:
        running_total += vals["total_toman"]
        monthly_trend.append(
            {
                "month": m,
                "donations_toman": vals["donations_toman"],
                "events_toman": vals["events_toman"],
                "total_toman": vals["total_toman"],
                "cumulative_toman": running_total,
                "count": vals["count"],
            }
        )

    # Payment method aggregation
    method_meta = {
        "gateway": "درگاه پرداخت آنلاین",
        "card_transfer": "کارت به کارت تاییدشده",
        "cash": "نذورات نقدی و حضوری",
    }
    method_totals: Dict[str, Dict[str, int]] = {
        k: {"amount_toman": 0, "count": 0} for k in method_meta
    }
    for p in scoped:
        raw_m = str(p.get("payment_method") or p.get("method") or "gateway")
        key = raw_m if raw_m in method_totals else "gateway"
        method_totals[key]["amount_toman"] += int(p.get("amount_toman", 0) or 0)
        method_totals[key]["count"] += 1

    by_method = []
    for k, label in method_meta.items():
        amt = method_totals[k]["amount_toman"]
        cnt = method_totals[k]["count"]
        share = round((amt / total_paid_toman) * 100, 1) if total_paid_toman > 0 else 0.0
        by_method.append(
            {
                "method": k,
                "label": label,
                "amount_toman": amt,
                "count": cnt,
                "share_percent": share,
            }
        )

    # Purpose split (within selected date range)
    combined_all = donations_total_toman + events_total_toman
    by_purpose = [
        {
            "purpose": "donation",
            "label": "نذورات و پویش‌های خیریه",
            "amount_toman": donations_total_toman,
            "count": len(donations_rows),
            "share_percent": round((donations_total_toman / combined_all) * 100, 1) if combined_all > 0 else 0.0,
        },
        {
            "purpose": "event",
            "label": "رویدادها و برنامه‌های فرهنگی",
            "amount_toman": events_total_toman,
            "count": len(events_rows),
            "share_percent": round((events_total_toman / combined_all) * 100, 1) if combined_all > 0 else 0.0,
        },
    ]

    # Anonymous contribution size brackets
    brackets = [
        {"key": "under_200k", "label": "کمتر از ۲۰۰ هزار تومان", "count": 0, "total_toman": 0},
        {"key": "200k_to_500k", "label": "۲۰۰ تا ۵۰۰ هزار تومان", "count": 0, "total_toman": 0},
        {"key": "500k_to_2m", "label": "۵۰۰ هزار تا ۲ میلیون تومان", "count": 0, "total_toman": 0},
        {"key": "over_2m", "label": "بیش از ۲ میلیون تومان", "count": 0, "total_toman": 0},
    ]
    for p in scoped:
        amt = int(p.get("amount_toman", 0) or 0)
        if amt < 200_000:
            idx = 0
        elif amt < 500_000:
            idx = 1
        elif amt < 2_000_000:
            idx = 2
        else:
            idx = 3
        brackets[idx]["count"] += 1
        brackets[idx]["total_toman"] += amt

    amount_distribution = [
        {
            **b,
            "share_percent": round((b["count"] / total_count) * 100, 1) if total_count > 0 else 0.0,
        }
        for b in brackets
    ]

    # Aggregated campaign progress (no individual donor names)
    contrib_count_by_target: Dict[str, int] = defaultdict(int)
    for p in donations_rows:
        tid = str(p.get("target_id", ""))
        if tid:
            contrib_count_by_target[tid] += 1

    campaigns_raw = list(db.campaigns.find({}).sort([("is_active", -1), ("collected_amount_toman", -1)]))
    campaigns: List[Dict[str, Any]] = []
    total_goal = 0
    total_collected = 0
    capped_collected = 0
    active_campaigns_count = 0
    for c in campaigns_raw:
        raw_goal = int(c.get("goal_amount_toman", 0) or 0)
        is_unlimited = bool(c.get("is_unlimited")) or raw_goal <= 0
        goal = 0 if is_unlimited else raw_goal
        collected = int(c.get("collected_amount_toman", 0) or 0)
        is_act = bool(c.get("is_active", True))
        if is_act:
            active_campaigns_count += 1
        total_goal += goal
        total_collected += collected
        if not is_unlimited and goal > 0:
            capped_collected += min(collected, goal)
        pct = round((collected / goal) * 100, 1) if (not is_unlimited and goal > 0) else 0.0
        campaigns.append(
            {
                "id": c.get("id", ""),
                "slug": c.get("slug", ""),
                "title": c.get("title", ""),
                "category": c.get("category", "امور عمومی"),
                "goal_amount_toman": goal,
                "is_unlimited": is_unlimited,
                "collected_amount_toman": collected,
                "progress_percent": min(pct, 100.0),
                "contributions_count": contrib_count_by_target.get(c.get("id", ""), 0),
                "is_active": is_act,
            }
        )

    overall_goal_percent = min(round((capped_collected / total_goal) * 100, 1), 100.0) if total_goal > 0 else 0.0

    cat_map: Dict[str, Dict[str, int]] = defaultdict(lambda: {"amount_toman": 0, "goal_toman": 0, "campaigns_count": 0})
    for c in campaigns:
        cat_name = c["category"] or "امور عمومی"
        cat_map[cat_name]["amount_toman"] += c["collected_amount_toman"]
        cat_map[cat_name]["goal_toman"] += c["goal_amount_toman"]
        cat_map[cat_name]["campaigns_count"] += 1

    by_category = [
        {
            "category": cat_name,
            "amount_toman": vals["amount_toman"],
            "goal_toman": vals["goal_toman"],
            "campaigns_count": vals["campaigns_count"],
            "share_percent": round((vals["amount_toman"] / total_collected) * 100, 1) if total_collected > 0 else 0.0,
        }
        for cat_name, vals in sorted(cat_map.items(), key=lambda kv: kv[1]["amount_toman"], reverse=True)
    ]

    return {
        "summary": {
            "total_paid_toman": total_paid_toman,
            "donations_total_toman": donations_total_toman,
            "events_total_toman": events_total_toman,
            "total_transactions_count": total_count,
            "donations_count": len(donations_rows),
            "events_count": len(events_rows),
            "average_amount_toman": average_amount_toman,
            "active_campaigns_count": active_campaigns_count,
            "total_campaigns_goal_toman": total_goal,
            "total_campaigns_collected_toman": total_collected,
            "overall_goal_percent": overall_goal_percent,
        },
        "monthly_trend": monthly_trend,
        "by_method": by_method,
        "by_purpose": by_purpose,
        "by_category": by_category,
        "amount_distribution": amount_distribution,
        "campaigns": campaigns,
        "privacy_policy": "جهت حفظ حریم خصوصی نیکوکاران و اعضای مسجد، جزئیات فردی پرداخت‌کنندگان منتشر نمی‌شود و تنها گزارش‌های کلان و نمودارهای تجمیعی نمایش داده می‌شود.",
        "filters": {
            "purpose": clean_purpose,
            "from_date": clean_from,
            "to_date": clean_to,
        },
        "updated_at": utc_now().isoformat(),
    }
