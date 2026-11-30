"""Dynamic category management for News, Events, and Charity campaigns."""

from typing import Any, Dict, List, Literal, Optional
from fastapi import HTTPException, status
from pymongo.database import Database

from app.core.security import utc_now
from app.schemas.common import new_id, slugify_text

CategoryScope = Literal["news", "events", "charity"]

DEFAULT_CATEGORIES: Dict[str, List[Dict[str, Any]]] = {
    "news": [
        {"key": "news", "label": "اخبار مسجد"},
        {"key": "announcement", "label": "اطلاعیه مهم"},
        {"key": "speech", "label": "سخنرانی و معارف"},
        {"key": "cultural", "label": "فرهنگی و هنری"},
        {"key": "eitaa", "label": "گزارش کانال ایتا"},
        {"key": "quran", "label": "قرآنی"},
        {"key": "youth", "label": "نوجوانان"},
        {"key": "basij", "label": "بسیج"},
        {"key": "charity", "label": "خیریه و کمک مومنانه"},
        {"key": "report", "label": "گزارش تصویری"},
    ],
    "events": [
        {"key": "ceremony", "label": "مراسم مذهبی"},
        {"key": "class", "label": "دوره آموزشی"},
        {"key": "volunteer", "label": "جهادی و خادمی"},
        {"key": "conference", "label": "نشست و همایش"},
        {"key": "camp", "label": "اردو"},
        {"key": "youth", "label": "نوجوانان"},
        {"key": "basij", "label": "بسیج"},
        {"key": "quran", "label": "قرآنی و دعا"},
        {"key": "charity", "label": "خیریه و مواسات"},
        {"key": "sports", "label": "ورزشی و سلامت"},
    ],
    "charity": [
        {"key": "نذور و هدایای آزاد", "label": "نذور و هدایای آزاد"},
        {"key": "کمک مومنانه و خیریه", "label": "کمک مومنانه و خیریه"},
        {"key": "عمران و تجهیزات مسجد", "label": "عمران و تجهیزات مسجد"},
        {"key": "برنامه‌های فرهنگی و مذهبی", "label": "برنامه‌های فرهنگی و مذهبی"},
        {"key": "تغذیه و اطعام نذورات", "label": "تغذیه و اطعام نذورات"},
        {"key": "حمایت از نوجوانان و آموزش", "label": "حمایت از نوجوانان و آموزش"},
    ],
}


def list_scope_categories(db: Database, scope: str) -> List[Dict[str, Any]]:
    if scope not in DEFAULT_CATEGORIES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="حوزه دسته‌بندی نامعتبر است.")

    seen_keys = set()
    seen_labels = set()
    items: List[Dict[str, Any]] = []

    for idx, d in enumerate(DEFAULT_CATEGORIES[scope]):
        items.append(
            {
                "id": f"builtin_{scope}_{idx}",
                "scope": scope,
                "key": d["key"],
                "label": d["label"],
                "is_builtin": True,
                "order": idx,
            }
        )
        seen_keys.add(d["key"])
        seen_labels.add(d["label"].strip())

    # Merge charity categories from site_settings if present
    if scope == "charity":
        settings_doc = db.site_settings.find_one({"_id": "main"}) or {}
        for idx, c in enumerate(settings_doc.get("campaign_categories") or []):
            lbl = str(c.get("label") or "").strip()
            if not lbl or lbl in seen_labels:
                continue
            items.append(
                {
                    "id": str(c.get("id") or f"settings_charity_{idx}"),
                    "scope": "charity",
                    "key": lbl,
                    "label": lbl,
                    "is_builtin": False,
                    "order": 100 + idx,
                }
            )
            seen_keys.add(lbl)
            seen_labels.add(lbl)

    # Merge custom categories from db.categories
    custom_docs = list(db.categories.find({"scope": scope}).sort("created_at", 1))
    for idx, doc in enumerate(custom_docs):
        key = str(doc.get("key") or "").strip()
        lbl = str(doc.get("label") or "").strip()
        if not key or not lbl:
            continue
        if key in seen_keys or lbl in seen_labels:
            continue
        items.append(
            {
                "id": doc["id"],
                "scope": scope,
                "key": key,
                "label": lbl,
                "is_builtin": False,
                "order": 200 + idx,
            }
        )
        seen_keys.add(key)
        seen_labels.add(lbl)

    return items


def list_all_categories(db: Database, scope: Optional[str] = None) -> Dict[str, Any]:
    if scope:
        items = list_scope_categories(db, scope)
        return {"scope": scope, "items": items}
    return {
        "news": list_scope_categories(db, "news"),
        "events": list_scope_categories(db, "events"),
        "charity": list_scope_categories(db, "charity"),
    }


def create_category(db: Database, scope: str, label: str, key: Optional[str] = None) -> Dict[str, Any]:
    if scope not in DEFAULT_CATEGORIES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="حوزه دسته‌بندی نامعتبر است.")
    clean_label = (label or "").strip()
    if len(clean_label) < 2 or len(clean_label) > 60:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="نام دسته‌بندی باید بین ۲ تا ۶۰ کاراکتر باشد.")

    existing = list_scope_categories(db, scope)
    if any(item["label"].strip() == clean_label for item in existing):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="این دسته‌بندی قبلاً ثبت شده است.")

    if scope == "charity":
        resolved_key = clean_label
    else:
        raw_key = (key or "").strip()
        if raw_key:
            resolved_key = slugify_text(raw_key, "cat")[:50]
        else:
            resolved_key = slugify_text(clean_label, f"cat-{new_id('c')[-6:]}")[:50]
            if not resolved_key or resolved_key.startswith("cat-"):
                resolved_key = f"cat_{new_id('c').split('_')[-1]}"
        existing_keys = {item["key"] for item in existing}
        base_k = resolved_key
        c = 1
        while resolved_key in existing_keys:
            c += 1
            resolved_key = f"{base_k}_{c}"

    doc = {
        "id": new_id("cat"),
        "scope": scope,
        "key": resolved_key,
        "label": clean_label,
        "is_builtin": False,
        "created_at": utc_now().isoformat(),
    }
    db.categories.insert_one(doc)
    doc.pop("_id", None)

    # Keep site_settings.campaign_categories in sync for charity scope
    if scope == "charity":
        settings_doc = db.site_settings.find_one({"_id": "main"})
        if settings_doc:
            cats = list(settings_doc.get("campaign_categories") or [])
            if not any(str(c.get("label") or "").strip() == clean_label for c in cats):
                cats.append({"id": doc["id"], "label": clean_label, "order": len(cats) + 1})
                db.site_settings.update_one({"_id": "main"}, {"$set": {"campaign_categories": cats}})

    return doc


def delete_category(db: Database, category_id: str) -> Dict[str, Any]:
    doc = db.categories.find_one({"id": category_id})
    if not doc:
        # Also allow removing a settings-stored charity category by id
        settings_doc = db.site_settings.find_one({"_id": "main"})
        if settings_doc:
            cats = list(settings_doc.get("campaign_categories") or [])
            new_cats = [c for c in cats if str(c.get("id")) != category_id]
            if len(new_cats) != len(cats):
                db.site_settings.update_one({"_id": "main"}, {"$set": {"campaign_categories": new_cats}})
                return {"deleted": True, "id": category_id}
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="دسته‌بندی سفارشی یافت نشد یا قابل حذف نیست.")

    db.categories.delete_one({"id": category_id})
    if doc.get("scope") == "charity":
        settings_doc = db.site_settings.find_one({"_id": "main"})
        if settings_doc:
            cats = list(settings_doc.get("campaign_categories") or [])
            new_cats = [
                c for c in cats
                if str(c.get("id")) != category_id and str(c.get("label") or "").strip() != doc.get("label", "").strip()
            ]
            if len(new_cats) != len(cats):
                db.site_settings.update_one({"_id": "main"}, {"$set": {"campaign_categories": new_cats}})
    return {"deleted": True, "id": category_id}
