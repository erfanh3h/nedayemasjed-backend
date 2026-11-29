"""Analytics, financial summaries, and CSV report export service."""

import csv
import io
from collections import defaultdict
from typing import Any, Dict, List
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
