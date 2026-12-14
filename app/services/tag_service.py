"""Hashtag normalization, indexing helpers, and cross-section tag aggregation."""

import re
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional
from pymongo.database import Database

MAX_TAG_LENGTH = 50
MAX_TAGS_PER_ITEM = 20

_SPLIT_RE = re.compile(r"[،,\n#＃]+")
_MULTI_SPACE_RE = re.compile(r"\s+")


def normalize_tag(raw: str) -> str:
    """Normalize a single hashtag string: strip leading '#' symbols and collapse whitespace."""
    if not raw:
        return ""
    cleaned = str(raw).strip().lstrip("#＃").strip()
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned)
    if not cleaned:
        return ""
    return cleaned[:MAX_TAG_LENGTH].strip()


def normalize_tags(raw: Any) -> List[str]:
    """Normalize a string or sequence of strings into a deduplicated list of hashtags."""
    if raw is None:
        return []

    candidates: List[str] = []
    if isinstance(raw, str):
        text = raw.strip()
        if text.startswith("[") and text.endswith("]"):
            try:
                import json

                parsed = json.loads(text)
                if isinstance(parsed, list):
                    candidates = [str(item) for item in parsed]
                else:
                    candidates = _SPLIT_RE.split(text)
            except Exception:
                candidates = _SPLIT_RE.split(text)
        else:
            candidates = _SPLIT_RE.split(text)
    elif isinstance(raw, Iterable):
        for item in raw:
            if item is None:
                continue
            s = str(item)
            if "," in s or "،" in s or "#" in s or "＃" in s:
                candidates.extend(_SPLIT_RE.split(s))
            else:
                candidates.append(s)

    seen_lower: set[str] = set()
    result: List[str] = []
    for cand in candidates:
        tag = normalize_tag(cand)
        if not tag:
            continue
        key = tag.casefold()
        if key in seen_lower:
            continue
        seen_lower.add(key)
        result.append(tag)
        if len(result) >= MAX_TAGS_PER_ITEM:
            break
    return result


def build_tag_filter(tag: str) -> Optional[Dict[str, Any]]:
    """Build a MongoDB filter matching a tag (exact case-insensitive, space/underscore tolerant)."""
    clean = normalize_tag(tag)
    if not clean:
        return None
    variants = list({clean, clean.replace(" ", "_"), clean.replace("_", " ")})
    pattern = "|".join(re.escape(v) for v in variants)
    return {"tags": {"$regex": f"^({pattern})$", "$options": "i"}}


_SECTION_SOURCES = (
    ("posts", "posts", {"is_published": True}),
    ("events", "events", {"status": {"$in": ["published", "closed"]}}),
    ("campaigns", "campaigns", {"is_active": True}),
    ("media", "media_files", {"is_public_gallery": True}),
    ("youth", "youth_programs", {"is_active": True}),
    ("basij", "basij_programs", {"is_active": True}),
    ("faqs", "faqs", {"is_published": True}),
    ("devotional", "devotional_texts", {"is_active": True}),
)


def collect_all_tags(db: Database, include_unpublished: bool = False, limit: int = 100) -> List[Dict[str, Any]]:
    """Aggregate all hashtags across content sections with total and per-section counts."""
    counts_by_key: Dict[str, int] = defaultdict(int)
    display_by_key: Dict[str, str] = {}
    sections_by_key: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))

    sources: List[tuple[str, str, Dict[str, Any]]] = list(_SECTION_SOURCES)
    if include_unpublished:
        sources.append(("hadiths", "hadiths", {}))

    for section_key, collection_name, public_filter in sources:
        query = {} if include_unpublished else public_filter
        for doc in db[collection_name].find(query, {"tags": 1}):
            for raw_tag in doc.get("tags") or []:
                clean = normalize_tag(str(raw_tag))
                if not clean:
                    continue
                k = clean.casefold()
                if k not in display_by_key:
                    display_by_key[k] = clean
                counts_by_key[k] += 1
                sections_by_key[k][section_key] += 1

    items = [
        {
            "tag": display_by_key[k],
            "count": total,
            "sections": dict(sections_by_key[k]),
        }
        for k, total in counts_by_key.items()
    ]
    items.sort(key=lambda x: (-x["count"], x["tag"]))
    return items[:limit]


def find_items_by_tag(db: Database, tag: str) -> Dict[str, Any]:
    """Fetch all published/active items matching a hashtag across every site section."""
    from app.services import event_service, payment_service

    clean = normalize_tag(tag)
    tag_filter = build_tag_filter(clean)
    if not clean or not tag_filter:
        return {
            "tag": "",
            "total": 0,
            "counts": {
                "posts": 0,
                "events": 0,
                "campaigns": 0,
                "media": 0,
                "youth": 0,
                "basij": 0,
                "faqs": 0,
                "devotional": 0,
            },
            "posts": [],
            "events": [],
            "campaigns": [],
            "media": [],
            "youth": [],
            "basij": [],
            "faqs": [],
            "devotional": [],
            "related_tags": [],
        }

    def _clean_docs(docs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        for d in docs:
            d.pop("_id", None)
        return docs

    posts = _clean_docs(
        list(
            db.posts.find({"is_published": True, **tag_filter})
            .sort([("is_pinned", -1), ("created_at", -1)])
            .limit(40)
        )
    )
    events = [
        event_service.enrich_event_status(e, db=db)
        for e in db.events.find({"status": {"$in": ["published", "closed"]}, **tag_filter})
        .sort([("is_featured", -1), ("created_at", -1)])
        .limit(40)
    ]
    payment_service.release_expired_gateway_reservations(db)
    campaigns = [
        payment_service.enrich_campaign_capacity(c)
        for c in db.campaigns.find({"is_active": True, **tag_filter})
        .sort([("is_featured", -1), ("created_at", -1)])
        .limit(40)
    ]
    media = _clean_docs(
        list(
            db.media_files.find({"is_public_gallery": True, **tag_filter})
            .sort("created_at", -1)
            .limit(40)
        )
    )
    youth = _clean_docs(
        list(db.youth_programs.find({"is_active": True, **tag_filter}).sort("order", 1).limit(40))
    )
    basij = _clean_docs(
        list(db.basij_programs.find({"is_active": True, **tag_filter}).sort("order", 1).limit(40))
    )
    faqs = _clean_docs(
        list(
            db.faqs.find({"is_published": True, **tag_filter})
            .sort([("is_featured", -1), ("created_at", -1)])
            .limit(40)
        )
    )
    devotional = _clean_docs(
        list(
            db.devotional_texts.find({"is_active": True, **tag_filter})
            .sort([("order", 1), ("created_at", -1)])
            .limit(40)
        )
    )

    counts = {
        "posts": len(posts),
        "events": len(events),
        "campaigns": len(campaigns),
        "media": len(media),
        "youth": len(youth),
        "basij": len(basij),
        "faqs": len(faqs),
        "devotional": len(devotional),
    }
    total = sum(counts.values())

    # Co-occurring related tags
    related_counts: Dict[str, int] = defaultdict(int)
    related_display: Dict[str, str] = {}
    clean_key = clean.casefold()
    for bucket in (posts, events, campaigns, media, youth, basij, faqs, devotional):
        for item in bucket:
            for t in item.get("tags") or []:
                nt = normalize_tag(str(t))
                if not nt:
                    continue
                k = nt.casefold()
                if k == clean_key:
                    continue
                if k not in related_display:
                    related_display[k] = nt
                related_counts[k] += 1

    related_tags = [
        {"tag": related_display[k], "count": cnt}
        for k, cnt in sorted(related_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:16]
    ]

    return {
        "tag": clean,
        "total": total,
        "counts": counts,
        "posts": posts,
        "events": events,
        "campaigns": campaigns,
        "media": media,
        "youth": youth,
        "basij": basij,
        "faqs": faqs,
        "devotional": devotional,
        "related_tags": related_tags,
    }
