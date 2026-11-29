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
