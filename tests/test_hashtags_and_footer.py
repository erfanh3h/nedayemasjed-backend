"""Tests for updated site copyright footer text and cross-section hashtag support."""

import io
from PIL import Image

from app.core.database import mongo_manager


EXPECTED_FOOTER = "تمامی حقوق متعلق به پایگاه فرهنگی ندای مسجد/ گروه فرهنگی تبلیغی امام سجاد علیه السلام می‌باشد."


def _admin_headers(client, username="admin", password="admin123456"):
    res = client.post("/api/admin/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _tiny_png_bytes() -> bytes:
    img = Image.new("RGB", (60, 60), (15, 118, 110))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_default_footer_text_and_legacy_migration(client):
    res = client.get("/api/public/settings")
    assert res.status_code == 200
    assert res.json()["contact"]["footer_text"] == EXPECTED_FOOTER

    # Simulate an existing DB with the legacy default copyright string
    db = mongo_manager.db
    db.site_settings.update_one(
        {"key": "global_site_settings"},
        {"$set": {"contact.footer_text": "تمامی حقوق متعلق به پایگاه فرهنگی ندای مسجد می‌باشد."}},
    )
    res2 = client.get("/api/public/settings")
    assert res2.status_code == 200
    assert res2.json()["contact"]["footer_text"] == EXPECTED_FOOTER

    # Custom admin-configured footer text must NOT be overwritten
    headers = _admin_headers(client)
    put_res = client.put(
        "/api/admin/settings",
        headers=headers,
        json={"contact": {"footer_text": "متن اختصاصی مسجد"}},
    )
    assert put_res.status_code == 200
    assert put_res.json()["contact"]["footer_text"] == "متن اختصاصی مسجد"


def test_hashtags_across_all_sections_and_unified_hub(client):
    headers = _admin_headers(client)
    shared_tag = "محرم ویژه"

    # 1. Post (with # prefix and duplicates)
    p_res = client.post(
        "/api/admin/posts",
        headers=headers,
        json={
            "title": "خبر ویژه محرم",
            "summary": "اطلاعیه برنامه‌های دهه اول",
            "content": "متن کامل اطلاعیه",
            "category": "announcement",
            "tags": [f"#{shared_tag}", "اطلاعیه", shared_tag, "  #هیئت  "],
        },
    )
    assert p_res.status_code == 201, p_res.text
    assert p_res.json()["tags"] == [shared_tag, "اطلاعیه", "هیئت"]

    # 2. Event (registration) & Poll
    e_res = client.post(
        "/api/admin/events",
        headers=headers,
        json={
            "title": "مراسم شب عاشورا",
            "summary": "اقامه عزا",
            "description": "برنامه کامل",
            "category": "ceremony",
            "start_at": "۱۴۰۵/۰۴/۱۰ ساعت ۲۰:۰۰",
            "tags": [shared_tag, "#مراسم"],
        },
    )
    assert e_res.status_code == 201, e_res.text
    assert e_res.json()["tags"] == [shared_tag, "مراسم"]

    # 3. Campaign
    c_res = client.post(
        "/api/admin/campaigns",
        headers=headers,
        json={
            "title": "پویش اطعام محرم",
            "description": "تامین غذای نذری",
            "category": "نذورات و اطعام",
            "goal_amount_toman": 10000000,
            "tags": [shared_tag, "اطعام"],
        },
    )
    assert c_res.status_code == 201, c_res.text
    assert c_res.json()["tags"] == [shared_tag, "اطعام"]

    # 4. Media upload + update
    m_res = client.post(
        "/api/admin/media/upload",
        headers=headers,
        files={"file": ("banner.png", _tiny_png_bytes(), "image/png")},
        data={
            "title": "پوستر محرم",
            "category": "banner",
            "is_public_gallery": "true",
            "tags": f"#{shared_tag}، پوستر",
        },
    )
    assert m_res.status_code == 201, m_res.text
    media_id = m_res.json()["id"]
    assert m_res.json()["tags"] == [shared_tag, "پوستر"]

    m_upd = client.put(
        f"/api/admin/media/{media_id}",
        headers=headers,
        json={"tags": [shared_tag, "پوستر", "گرافیک"]},
    )
    assert m_upd.status_code == 200
    assert m_upd.json()["tags"] == [shared_tag, "پوستر", "گرافیک"]

    # 5. Youth program
    y_res = client.post(
        "/api/admin/youth",
        headers=headers,
        json={
            "title": "موکب نوجوانان",
            "category": "معرفتی و قرآنی",
            "description": "همراهی نوجوانان در ایام محرم",
            "tags": [shared_tag, "نوجوانان"],
        },
    )
    assert y_res.status_code == 201, y_res.text
    assert y_res.json()["tags"] == [shared_tag, "نوجوانان"]

    # 6. Basij program
    b_res = client.post(
        "/api/admin/basij",
        headers=headers,
        json={
            "title": "توزیع بسته‌های عزاداری",
            "category": "جهادی و محرومیت‌زدایی",
            "description": "تیم پشتیبانی",
            "tags": [shared_tag, "جهادی"],
        },
    )
    assert b_res.status_code == 201, b_res.text
    assert b_res.json()["tags"] == [shared_tag, "جهادی"]

    # 7. FAQ
    f_res = client.post(
        "/api/admin/faqs",
        headers=headers,
        json={
            "question": "احکام نذر ایام محرم چیست؟",
            "answer": "نذر با صیغه صحیح واجب الوفاست.",
            "category": "احکام و معارف",
            "tags": [shared_tag, "احکام"],
            "is_published": True,
        },
    )
    assert f_res.status_code == 201, f_res.text
    assert f_res.json()["tags"] == [shared_tag, "احکام"]

    # 8. Devotional text
    d_res = client.post(
        "/api/admin/devotional",
        headers=headers,
        json={
            "collection": "mafatih",
            "category": "زیارات",
            "title": "زیارت ناحیه مقدسه",
            "text_fa": "السلام علی الحسین...",
            "tags": [shared_tag, "زیارت"],
        },
    )
    assert d_res.status_code == 201, d_res.text
    assert d_res.json()["tags"] == [shared_tag, "زیارت"]

    # Verify individual section endpoints filter properly by ?tag=
    assert len(client.get("/api/public/posts", params={"tag": shared_tag}).json()["items"]) == 1
    assert len(client.get("/api/public/events", params={"tag": shared_tag}).json()["items"]) == 1
    assert len(client.get("/api/public/campaigns", params={"tag": shared_tag}).json()["items"]) == 1
    assert len(client.get("/api/public/media", params={"tag": shared_tag}).json()["items"]) == 1
    assert len(client.get("/api/public/youth", params={"tag": shared_tag}).json()["programs"]) == 1
    assert len(client.get("/api/public/basij", params={"tag": shared_tag}).json()["programs"]) == 1
    assert len(client.get("/api/public/faqs", params={"tag": shared_tag}).json()["items"]) == 1
    assert len(client.get("/api/public/devotional", params={"tag": shared_tag}).json()["items"]) == 1

    # Underscore variant also matches space-separated tag
    assert len(client.get("/api/public/posts", params={"tag": "محرم_ویژه"}).json()["items"]) == 1

    # Unified cross-section tag hub endpoint
    hub_res = client.get(f"/api/public/tags/{shared_tag}")
    assert hub_res.status_code == 200, hub_res.text
    hub = hub_res.json()
    assert hub["tag"] == shared_tag
    assert hub["total"] == 8
    assert hub["counts"] == {
        "posts": 1,
        "events": 1,
        "campaigns": 1,
        "media": 1,
        "youth": 1,
        "basij": 1,
        "faqs": 1,
        "devotional": 1,
    }
    related_names = {r["tag"] for r in hub["related_tags"]}
    assert {"اطلاعیه", "مراسم", "اطعام", "پوستر", "نوجوانان", "جهادی", "احکام", "زیارت"}.issubset(related_names)

    # Public tags directory & Home popular_tags & Admin suggestions
    pub_tags = client.get("/api/public/tags").json()["items"]
    shared_entry = next((t for t in pub_tags if t["tag"] == shared_tag), None)
    assert shared_entry is not None
    assert shared_entry["count"] == 8

    home = client.get("/api/public/home").json()
    assert any(t["tag"] == shared_tag for t in home["popular_tags"])

    adm_tags = client.get("/api/admin/tags", headers=headers).json()["items"]
    assert any(t["tag"] == shared_tag for t in adm_tags)
