"""Analytics, financial summaries, CSV and Excel (.xlsx) report export service."""

import csv
import io
from collections import defaultdict
from typing import Any, Dict, List
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pymongo.database import Database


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


def export_payments_csv(db: Database) -> str:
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
    for p in db.payments.find({}).sort("created_at", -1):
        writer.writerow(
            [
                p.get("tracking_code", ""),
                p.get("full_name", ""),
                p.get("mobile", ""),
                "عضو" if p.get("actor_type") == "user" else "مهمان",
                p.get("target_title", ""),
                p.get("amount_toman", 0),
                p.get("gateway", ""),
                p.get("status", ""),
                p.get("ref_id") or "-",
                p.get("created_at", ""),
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


def export_payments_xlsx(db: Database) -> bytes:
    """Export all payments as formatted Persian Excel workbook."""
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
        "تاریخ ثبت",
    ]
    rows: List[List[Any]] = []
    for p in db.payments.find({}).sort("created_at", -1):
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
                str(p.get("created_at", ""))[:19].replace("T", " "),
            ]
        )
    return build_xlsx_bytes("تراکنش‌های مالی", headers, rows)


def export_event_registrations_xlsx(db: Database, event_id: str) -> bytes:
    """Export registrations for a specific event as Excel (.xlsx)."""
    ev = db.events.find_one({"id": event_id})
    title = ev.get("title", "ثبت‌نام‌ها") if ev else "ثبت‌نام‌ها"
    headers = [
        "کد پیگیری",
        "نام و نام خانوادگی",
        "موبایل",
        "نوع ثبت‌نام",
        "تعداد نفرات",
        "وضعیت",
        "وضعیت پرداخت",
        "توضیحات",
        "تاریخ ثبت",
    ]
    rows: List[List[Any]] = []
    for r in db.event_registrations.find({"event_id": event_id}).sort("created_at", -1):
        rows.append(
            [
                r.get("tracking_code", ""),
                r.get("full_name", ""),
                r.get("mobile", ""),
                "عضو" if r.get("actor_type") == "user" else "مهمان",
                int(r.get("seats", 1) or 1),
                r.get("status", ""),
                r.get("payment_status", ""),
                str(r.get("custom_answers", {})),
                str(r.get("created_at", ""))[:19].replace("T", " "),
            ]
        )
    return build_xlsx_bytes(f"ثبت‌نام_{title[:20]}", headers, rows)


def export_program_enrollments_xlsx(db: Database, kind: str = "") -> bytes:
    """Export Youth/Basij program enrollments as Excel (.xlsx)."""
    query: Dict[str, Any] = {}
    if kind in ("youth", "basij"):
        query["kind"] = kind
    headers = ["بخش", "عنوان برنامه", "نام متقاضی", "موبایل", "پیام / توضیحات", "وضعیت", "تاریخ ثبت"]
    rows: List[List[Any]] = []
    for e in db.program_enrollments.find(query).sort("created_at", -1):
        rows.append(
            [
                "نوجوانان" if e.get("kind") == "youth" else "بسیج",
                e.get("program_title", ""),
                e.get("full_name", ""),
                e.get("mobile", ""),
                e.get("note", ""),
                e.get("status", ""),
                str(e.get("created_at", ""))[:19].replace("T", " "),
            ]
        )
    return build_xlsx_bytes("اعلام_آمادگی_برنامه‌ها", headers, rows)
