"""Tests for image/voice compression, channel-style multi-file news posts, direct form uploads, and date-range support."""

import io
from unittest.mock import patch
from PIL import Image, ImageDraw


def _admin_headers(client, username="admin", password="admin123456"):
    res = client.post("/api/admin/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _make_large_photo_bytes(fmt="JPEG", size=(2800, 1800), quality=98) -> bytes:
    img = Image.new("RGB", size, (30, 80, 120))
    draw = ImageDraw.Draw(img)
    for i in range(0, size[0], 35):
        draw.rectangle([i, (i * 3) % size[1], i + 25, ((i * 3) % size[1]) + 180], fill=(220, 180, (i * 7) % 255))
    buf = io.BytesIO()
    if fmt == "PNG":
        img.save(buf, format="PNG")
    else:
        img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def test_backend_image_compression_preserves_quality_and_reduces_size(client):
    headers = _admin_headers(client)
    raw_jpg = _make_large_photo_bytes("JPEG", size=(2800, 1800), quality=99)

    res = client.post(
        "/api/admin/upload-cover",
        headers=headers,
        files={"file": ("huge-camera-photo.jpg", raw_jpg, "image/jpeg")},
        data={"category": "news", "title": "تصویر بزرگ"},
    )
    assert res.status_code == 201, res.text
    doc = res.json()
    assert doc["media_type"] == "image"
    assert doc["compressed"] is True
    assert doc["original_size_bytes"] == len(raw_jpg)
    assert doc["size_bytes"] < len(raw_jpg)

    # Verify stored image is still valid, crisp, and max dimension <= 2048
    from app.core.config import get_settings

    stored_file = get_settings().media_path / doc["relative_path"]
    assert stored_file.exists()
    with Image.open(io.BytesIO(stored_file.read_bytes())) as saved_img:
        assert max(saved_img.size) == 2048
        assert saved_img.size[0] > 1000 and saved_img.size[1] > 1000


def test_backend_voice_compression_with_and_without_ffmpeg(client):
    from app.services.media_service import compress_audio_bytes

    fake_wav = b"RIFF" + b"\x00" * 100_000

    # 1. Without ffmpeg: gracefully keeps original without failing
    with patch("app.services.media_service.shutil.which", return_value=None):
        out, ext, mime, compressed, note = compress_audio_bytes(fake_wav, ".wav", "audio/wav")
        assert out == fake_wav
        assert ext == ".wav"
        assert compressed is False
        assert note == "skipped_no_ffmpeg"

    # 2. With ffmpeg present: transcodes and uses compressed output if smaller
    def fake_run(cmd, **_kwargs):
        out_path = cmd[-1]
        with open(out_path, "wb") as f:
            f.write(b"ID3" + b"\x11" * 12_000)

        class _Proc:
            returncode = 0

        return _Proc()

    with patch("app.services.media_service.shutil.which", return_value="/usr/bin/ffmpeg"), patch(
        "app.services.media_service.subprocess.run", side_effect=fake_run
    ):
        out, ext, mime, compressed, note = compress_audio_bytes(fake_wav, ".wav", "audio/wav")
        assert compressed is True
        assert ext == ".mp3"
        assert mime == "audio/mpeg"
        assert len(out) < len(fake_wav)
        assert note == "compressed_mp3_96k"


def test_channel_style_news_with_multiple_any_type_attachments(client):
    headers = _admin_headers(client)

    # Upload multiple files of different types directly via /api/admin/upload-file
    img_bytes = _make_large_photo_bytes("JPEG", size=(800, 600), quality=95)
    up_img = client.post(
        "/api/admin/upload-file",
        headers=headers,
        files={"file": ("gallery1.jpg", img_bytes, "image/jpeg")},
        data={"category": "news"},
    )
    assert up_img.status_code == 201, up_img.text

    up_audio = client.post(
        "/api/admin/upload-file",
        headers=headers,
        files={"file": ("sokhanrani.mp3", b"ID3fakeaudiodata", "audio/mpeg")},
        data={"category": "news"},
    )
    assert up_audio.status_code == 201, up_audio.text

    up_doc = client.post(
        "/api/admin/upload-file",
        headers=headers,
        files={"file": ("jozveh.docx", b"PK\x03\x04fakedocx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"category": "news"},
    )
    assert up_doc.status_code == 201, up_doc.text

    up_zip = client.post(
        "/api/admin/upload-file",
        headers=headers,
        files={"file": ("archive.zip", b"PK\x03\x04fakezip", "application/zip")},
        data={"category": "news"},
    )
    assert up_zip.status_code == 201, up_zip.text
    assert up_zip.json()["media_type"] == "file"

    # Executable files must still be rejected
    bad_exe = client.post(
        "/api/admin/upload-file",
        headers=headers,
        files={"file": ("malware.exe", b"MZ", "application/octet-stream")},
        data={"category": "news"},
    )
    assert bad_exe.status_code == 400

    # Create channel-style news post with all 4 attachments
    attachments = [
        {
            "id": up_img.json()["id"],
            "url": up_img.json()["url"],
            "title": "گزارش تصویری اول",
            "original_filename": "gallery1.jpg",
            "file_type": "image",
            "mime_type": "image/jpeg",
            "size_bytes": up_img.json()["size_bytes"],
            "caption": "نمای شبستان",
        },
        {
            "id": up_audio.json()["id"],
            "url": up_audio.json()["url"],
            "title": "فایل صوتی سخنرانی",
            "original_filename": "sokhanrani.mp3",
            "file_type": "audio",
            "mime_type": "audio/mpeg",
            "size_bytes": up_audio.json()["size_bytes"],
            "caption": "سخنرانی کامل",
        },
        {
            "id": up_doc.json()["id"],
            "url": up_doc.json()["url"],
            "title": "جزوه جلسه",
            "original_filename": "jozveh.docx",
            "file_type": "document",
            "mime_type": up_doc.json()["mime_type"],
            "size_bytes": up_doc.json()["size_bytes"],
            "caption": "",
        },
        {
            "id": up_zip.json()["id"],
            "url": up_zip.json()["url"],
            "title": "بسته فایل‌ها",
            "original_filename": "archive.zip",
            "file_type": "file",
            "mime_type": "application/zip",
            "size_bytes": up_zip.json()["size_bytes"],
            "caption": "",
        },
    ]

    post_res = client.post(
        "/api/admin/posts",
        headers=headers,
        json={
            "title": "پست چندرسانه‌ای کانال ندای مسجد",
            "summary": "شامل تصویر، صوت، سند ورد و فایل فشرده",
            "content": "متن کامل پست مشابه کانال ایتا و تلگرام",
            "category": "eitaa",
            "cover_image_url": up_img.json()["url"],
            "attachments": attachments,
            "tags": ["کانال", "گزارش"],
            "is_published": True,
        },
    )
    assert post_res.status_code == 201, post_res.text
    created = post_res.json()
    assert len(created["attachments"]) == 4

    pub_post = client.get(f"/api/public/posts/{created['slug']}")
    assert pub_post.status_code == 200
    assert len(pub_post.json()["attachments"]) == 4
    assert pub_post.json()["attachments"][1]["file_type"] == "audio"


def test_date_range_filtering_and_date_range_custom_field(client):
    headers = _admin_headers(client)

    # Create event with date_range custom field
    evt_res = client.post(
        "/api/admin/events",
        headers=headers,
        json={
            "title": "اردوی جهادی تابستانه",
            "category": "camp",
            "location": "منطقه محروم",
            "start_at": "۱۴۰۵/۰۹/۱۰",
            "end_at": "۱۴۰۵/۰۹/۱۵",
            "custom_fields": [
                {
                    "name": "available_dates",
                    "label": "بازه حضور شما",
                    "field_type": "date_range",
                    "required": True,
                    "options": [],
                    "placeholder": "",
                }
            ],
            "status": "published",
        },
    )
    assert evt_res.status_code == 201, evt_res.text
    assert evt_res.json()["custom_fields"][0]["field_type"] == "date_range"

    # Date range filtering on public posts & events (with swapped bounds too)
    all_posts = client.get("/api/public/posts").json()["items"]
    assert len(all_posts) >= 1
    created_day = all_posts[0]["created_at"][:10]

    filtered_posts = client.get(f"/api/public/posts?from_date={created_day}&to_date={created_day}").json()["items"]
    assert len(filtered_posts) >= 1

    future_posts = client.get("/api/public/posts?from_date=2099-01-01&to_date=2099-01-10").json()["items"]
    assert len(future_posts) == 0

    # Transparency report auto-swaps reversed from_date / to_date
    tr_swapped = client.get("/api/public/transparency?from_date=2099-12-31&to_date=2020-01-01").json()
    assert tr_swapped["filters"]["from_date"] == "2020-01-01"
    assert tr_swapped["filters"]["to_date"] == "2099-12-31"

    # CSV and XLSX payment exports accept from_date & to_date
    csv_empty = client.get("/api/admin/reports/payments.csv?from_date=2099-01-01&to_date=2099-01-02", headers=headers)
    assert csv_empty.status_code == 200
    xlsx_empty = client.get("/api/admin/reports/payments.xlsx?from_date=2099-01-01&to_date=2099-01-02", headers=headers)
    assert xlsx_empty.status_code == 200


def test_role_permissions_for_direct_form_cover_upload(client):
    super_headers = _admin_headers(client)
    client.post(
        "/api/admin/admins",
        headers=super_headers,
        json={
            "username": "youth_uploader",
            "full_name": "مسئول نوجوانان",
            "password": "password123",
            "role": "youth_manager",
        },
    )
    y_headers = _admin_headers(client, "youth_uploader", "password123")
    raw_jpg = _make_large_photo_bytes("JPEG", size=(400, 300), quality=90)
    res = client.post(
        "/api/admin/upload-cover",
        headers=y_headers,
        files={"file": ("youth.jpg", raw_jpg, "image/jpeg")},
        data={"category": "youth"},
    )
    assert res.status_code == 201, res.text


def test_expanded_categories_and_real_isolated_youth_basij_hubs(client):
    headers = _admin_headers(client)

    # Create category-specific events for Youth, Basij, and a general Ceremony event
    y_evt = client.post(
        "/api/admin/events",
        headers=headers,
        json={
            "title": "دوره رباتیک نوجوانان",
            "category": "youth",
            "location": "کانون مسجد",
            "start_at": "۱۴۰۵/۱۰/۰۱",
            "status": "published",
        },
    )
    assert y_evt.status_code == 201, y_evt.text

    b_evt = client.post(
        "/api/admin/events",
        headers=headers,
        json={
            "title": "اردوی جهادی پایگاه بسیج",
            "category": "basij",
            "location": "حوزه بسیج",
            "start_at": "۱۴۰۵/۱۰/۰۵",
            "status": "published",
        },
    )
    assert b_evt.status_code == 201, b_evt.text

    g_evt = client.post(
        "/api/admin/events",
        headers=headers,
        json={
            "title": "مراسم عمومی دعا",
            "category": "ceremony",
            "location": "شبستان",
            "start_at": "۱۴۰۵/۱۰/۰۸",
            "status": "published",
        },
    )
    assert g_evt.status_code == 201, g_evt.text

    # Youth hub shows youth-category events and hides basij/global ceremony events
    youth_hub = client.get("/api/public/youth").json()
    youth_titles = {e["title"] for e in youth_hub["events"]}
    assert "دوره رباتیک نوجوانان" in youth_titles
    assert "اردوی جهادی پایگاه بسیج" not in youth_titles
    assert "مراسم عمومی دعا" not in youth_titles

    # Basij hub shows basij-category events, hides youth/ceremony, and does NOT leak global charity campaigns
    basij_hub = client.get("/api/public/basij").json()
    basij_titles = {e["title"] for e in basij_hub["events"]}
    assert "اردوی جهادی پایگاه بسیج" in basij_titles
    assert "دوره رباتیک نوجوانان" not in basij_titles
    assert "مراسم عمومی دعا" not in basij_titles
    assert basij_hub["campaigns"] == []

    # Expanded post & media categories work
    post_res = client.post(
        "/api/admin/posts",
        headers=headers,
        json={"title": "خبر قرآنی", "content": "متن خبر قرآنی", "category": "quran", "is_published": True},
    )
    assert post_res.status_code == 201, post_res.text

    raw_jpg = _make_large_photo_bytes("JPEG", size=(300, 200), quality=85)
    med_res = client.post(
        "/api/admin/media/upload",
        headers=headers,
        files={"file": ("report.jpg", raw_jpg, "image/jpeg")},
        data={"title": "گزارش تصویری جدید", "category": "video_report", "is_public_gallery": "true"},
    )
    assert med_res.status_code == 201, med_res.text


def test_real_post_view_counting_and_zero_initial_views(client):
    headers = _admin_headers(client)

    # Seeded posts must start at 0 views (no fake view counts)
    seeded = client.get("/api/public/posts").json()["items"]
    assert all(p["views_count"] == 0 for p in seeded)

    post = client.post(
        "/api/admin/posts",
        headers=headers,
        json={"title": "پست شمارش بازدید واقعی", "content": "متن تست", "category": "news", "is_published": True},
    ).json()
    assert post["views_count"] == 0

    slug = post["slug"]
    # First unique visitor increments views to 1
    r1 = client.get(f"/api/public/posts/{slug}", headers={"X-Visitor-Id": "visitor-one"})
    assert r1.status_code == 200
    assert r1.json()["views_count"] == 1

    # Same visitor refreshing same day does NOT inflate view count
    r2 = client.get(f"/api/public/posts/{slug}", headers={"X-Visitor-Id": "visitor-one"})
    assert r2.status_code == 200
    assert r2.json()["views_count"] == 1

    # Different visitor increments views to 2
    r3 = client.get(f"/api/public/posts/{slug}", headers={"X-Visitor-Id": "visitor-two"})
    assert r3.status_code == 200
    assert r3.json()["views_count"] == 2


def test_salavat_124000_goal_auto_reset_and_anonymous_global_khatm(client):
    # Salavat starts at 0 with default goal 124,000
    z0 = client.get("/api/public/zikr").json()
    assert z0["count"] == 0
    assert z0["goal"] == 124000
    assert z0["completed_cycles"] == 0

    # Bulk increments towards goal & overflow triggers auto-reset
    for _ in range(123):
        res = client.post("/api/public/zikr/increment?amount=1000")
        assert res.status_code == 200
    res_mid = client.post("/api/public/zikr/increment?amount=995").json()
    assert res_mid["count"] == 123995
    assert res_mid["just_completed"] is False

    res_wrap = client.post("/api/public/zikr/increment?amount=10").json()
    assert res_wrap["just_completed"] is True
    assert res_wrap["count"] == 5
    assert res_wrap["completed_cycles"] == 1
    assert res_wrap["total_all_time"] == 124005

    # Anonymous global Khatm-e-Quran pledge & automatic round completion
    k0 = client.get("/api/public/khatm").json()
    assert k0["round_number"] == 1
    assert k0["covered_count"] == 0

    k1 = client.post(
        "/api/public/khatm/pledge",
        json={"juz_numbers": [1, 2], "custom_reading": "سوره یاسین"},
    )
    assert k1.status_code == 200, k1.text
    k1_data = k1.json()
    assert k1_data["covered_count"] == 2
    assert k1_data["total_pledges_count"] == 1
    assert "سوره یاسین" in k1_data["recent_contributions"][0]["label"]
    assert "full_name" not in k1_data["recent_contributions"][0]

    # Finish remaining 28 Juz to trigger automatic completion & rollover to round 2
    k2 = client.post(
        "/api/public/khatm/pledge",
        json={"juz_numbers": list(range(3, 31)), "custom_reading": ""},
    ).json()
    assert k2["just_completed_round"] is True
    assert k2["completed_rounds"] == 1
    assert k2["round_number"] == 2
    assert k2["covered_count"] == 0


def test_backup_snapshot_create_list_download_restore_and_delete(client):
    headers = _admin_headers(client)

    snap = client.post("/api/admin/system/backups?include_media=true", headers=headers)
    assert snap.status_code == 201, snap.text
    filename = snap.json()["filename"]
    assert snap.json()["format"] == "zip"

    listing = client.get("/api/admin/system/backups", headers=headers).json()["items"]
    assert any(item["filename"] == filename for item in listing)

    dl = client.get(f"/api/admin/system/backups/{filename}/download", headers=headers)
    assert dl.status_code == 200

    # Create extra post after snapshot, then restore snapshot in replace mode
    temp_post = client.post(
        "/api/admin/posts",
        headers=headers,
        json={"title": "مطلب موقت بعد از بکاپ", "content": "باید حذف شود", "category": "news", "is_published": True},
    )
    assert temp_post.status_code == 201
    temp_slug = temp_post.json()["slug"]

    restored = client.post(f"/api/admin/system/backups/{filename}/restore?mode=replace", headers=headers)
    assert restored.status_code == 200, restored.text
    assert restored.json()["restored_collections"] >= 1

    # Post created after snapshot is gone after replace restore
    gone = client.get(f"/api/public/posts/{temp_slug}")
    assert gone.status_code == 404

    # Snapshot can be deleted cleanly
    deleted = client.delete(f"/api/admin/system/backups/{filename}", headers=headers)
    assert deleted.status_code == 200
    after_del = client.get("/api/admin/system/backups", headers=headers).json()["items"]
    assert all(item["filename"] != filename for item in after_del)


def test_form_file_archive_opt_in_with_name_and_category(client):
    headers = _admin_headers(client)
    raw_jpg = _make_large_photo_bytes("JPEG", size=(300, 200), quality=85)

    # 1. Cover upload WITHOUT archive check -> NOT shown in public media archive
    cov_private = client.post(
        "/api/admin/upload-cover",
        headers=headers,
        files={"file": ("private_cover.jpg", raw_jpg, "image/jpeg")},
        data={"category": "events", "title": "تصویر خصوصی رویداد", "is_public_gallery": "false"},
    )
    assert cov_private.status_code == 201, cov_private.text
    assert cov_private.json()["is_public_gallery"] is False

    # 2. Cover upload WITH archive check -> appears in public media archive under chosen name & category
    cov_public = client.post(
        "/api/admin/upload-cover",
        headers=headers,
        files={"file": ("public_cover.jpg", raw_jpg, "image/jpeg")},
        data={"category": "basij", "title": "پوستر برنامه بسیج", "is_public_gallery": "true"},
    )
    assert cov_public.status_code == 201, cov_public.text
    assert cov_public.json()["is_public_gallery"] is True

    # 3. Attachment file upload WITH archive check -> appears in public media archive under chosen name & category
    att_public = client.post(
        "/api/admin/upload-file",
        headers=headers,
        files={"file": ("quran_notes.pdf", b"%PDF-1.4\n%test\n", "application/pdf")},
        data={"category": "quran", "title": "جزوه جلسه قرآن", "is_public_gallery": "true"},
    )
    assert att_public.status_code == 201, att_public.text
    assert att_public.json()["is_public_gallery"] is True

    pub_all = client.get("/api/public/media").json()["items"]
    pub_ids = {m["id"] for m in pub_all}
    assert cov_private.json()["id"] not in pub_ids
    assert cov_public.json()["id"] in pub_ids
    assert att_public.json()["id"] in pub_ids

    pub_quran = client.get("/api/public/media?category=quran").json()["items"]
    assert any(m["id"] == att_public.json()["id"] and m["title"] == "جزوه جلسه قرآن" for m in pub_quran)

    pub_basij = client.get("/api/public/media?category=basij").json()["items"]
    assert any(m["id"] == cov_public.json()["id"] and m["title"] == "پوستر برنامه بسیج" for m in pub_basij)


def test_excel_shamsi_dates_persian_labels_and_admin_user_messaging(client):
    import io
    from openpyxl import load_workbook

    headers = _admin_headers(client)

    # Create OTP user and register for a youth event + donate
    client.post("/api/auth/otp/request", json={"mobile": "09129998877"})
    u_res = client.post(
        "/api/auth/otp/verify",
        json={"mobile": "09129998877", "code": "1234", "full_name": "مهدی محمدی"},
    ).json()
    u_headers = {"Authorization": f"Bearer {u_res['access_token']}"}
    user_id = u_res["user"]["id"]

    # Send direct message from admin to user
    msg_res = client.post(
        "/api/admin/users/message",
        headers=headers,
        json={"user_id": user_id, "subject": "دعوت به جلسه ویژه", "message": "سلام مهدی عزیز، جلسه فردا ساعت ۱۷ برگزار می‌شود."},
    )
    assert msg_res.status_code == 201, msg_res.text
    assert msg_res.json()["sent_count"] == 1

    # Verify message appears on user's پیام‌ها (/api/auth/me/submissions)
    my_subs = client.get("/api/auth/me/submissions", headers=u_headers).json()["items"]
    assert any(s["type"] == "admin_message" and s["subject"] == "دعوت به جلسه ویژه" for s in my_subs)

    # Create a payment so payments.xlsx has at least one row
    camp_id = client.get("/api/public/campaigns").json()["items"][0]["id"]
    pay = client.post(
        "/api/payments/initiate",
        headers=u_headers,
        json={"purpose": "donation", "target_id": camp_id, "amount_toman": 25000},
    ).json()
    client.post("/api/payments/verify", json={"authority": pay["authority"], "status": "OK"})

    # Verify payments.xlsx has Shamsi date (starts with 14xx/) and Persian headers
    xlsx_res = client.get("/api/admin/reports/payments.xlsx", headers=headers)
    assert xlsx_res.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx_res.content))
    ws = wb.active
    assert ws.cell(row=1, column=12).value == "تاریخ ثبت (شمسی)"
    date_cell = str(ws.cell(row=2, column=12).value or "")
    assert date_cell.startswith("14")
    assert ws.cell(row=2, column=9).value == "پرداخت شده"

    # Verify enrollments.xlsx has Shamsi date & Persian status
    prog_id = client.get("/api/public/youth").json()["programs"][0]["id"]
    enr = client.post(f"/api/public/programs/youth/{prog_id}/enroll", headers=u_headers, json={"note": "آماده‌ام"})
    assert enr.status_code == 200
    enr_xlsx = client.get("/api/admin/programs/enrollments.xlsx?kind=youth", headers=headers)
    assert enr_xlsx.status_code == 200
    wb2 = load_workbook(io.BytesIO(enr_xlsx.content))
    ws2 = wb2.active
    assert ws2.cell(row=1, column=9).value == "تاریخ ثبت (شمسی)"
    assert str(ws2.cell(row=2, column=9).value or "").startswith("14")
    assert ws2.cell(row=2, column=8).value in ("ثبت‌شده", "جدید", "در انتظار بررسی", "تاییدشده", "بررسی‌شده", "ردشده")
