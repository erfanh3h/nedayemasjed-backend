"""End-to-end API tests covering auth, guest actions, dynamic settings, payments, media, and reports."""


def _admin_headers(client):
    res = client.post(
        "/api/admin/auth/login",
        json={"username": "admin", "password": "admin123456"},
    )
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health_and_seeded_home(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    home = client.get("/api/public/home")
    assert home.status_code == 200
    data = home.json()
    assert data["settings"]["site_name"] == "ندای مسجد"
    assert len(data["posts"]) >= 1
    assert len(data["events"]) >= 2
    assert len(data["campaigns"]) >= 1


def test_admin_can_customize_site_settings_dynamically(client):
    headers = _admin_headers(client)
    res = client.put(
        "/api/admin/settings",
        headers=headers,
        json={
            "site_name": "ندای مسجد امام سجاد",
            "prayer_times": {
                "city": "مشهد",
                "fajr": "04:50",
                "sunrise": "06:20",
                "dhuhr": "11:45",
                "asr": "14:55",
                "maghrib": "17:20",
                "isha": "18:30",
                "note": "به‌روزرسانی از پنل",
            },
        },
    )
    assert res.status_code == 200
    pub = client.get("/api/public/settings").json()
    assert pub["site_name"] == "ندای مسجد امام سجاد"
    assert pub["prayer_times"]["city"] == "مشهد"


def test_public_user_register_otp_and_profile(client):
    # Password login and /register endpoints are disabled (OTP-only auth)
    reg = client.post(
        "/api/auth/register",
        json={"full_name": "محمد رضایی", "mobile": "09123456789", "password": "secret123"},
    )
    assert reg.status_code == 404

    old_login = client.post("/api/auth/login", json={"mobile": "09123456789", "password": "secret123"})
    assert old_login.status_code == 404

    # OTP flow (MongoDB-backed, constant 1234 until live SMS panel configured)
    otp_req = client.post("/api/auth/otp/request", json={"mobile": "۰۹۱۲۳۴۵۶۷۸۹"})
    assert otp_req.status_code == 200
    code = otp_req.json()["sandbox_code"]
    assert code == "1234"

    otp_verify = client.post(
        "/api/auth/otp/verify",
        json={"mobile": "۰۹۱۲۳۴۵۶۷۸۹", "code": code, "full_name": "زهرا کریمی"},
    )
    assert otp_verify.status_code == 200, otp_verify.text
    token = otp_verify.json()["access_token"]
    assert otp_verify.json()["user"]["mobile"] == "09123456789"
    assert otp_verify.json()["user"]["full_name"] == "زهرا کریمی"

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["user"]["full_name"] == "زهرا کریمی"


def test_guest_vs_logged_in_event_registration(client):
    # 1. Guest CANNOT register for requires_auth=True event
    auth_evt = client.post(
        "/api/public/events/khadem-volunteer-team/register",
        json={"guest_name": "علی مهمان", "guest_mobile": "09121112233", "answers": {"committee": "تیم رسانه و ایتا"}},
    )
    assert auth_evt.status_code == 401

    # 2. Logged-in user (via OTP) CAN register for requires_auth=True event
    client.post("/api/auth/otp/request", json={"mobile": "09121112233"})
    user_reg = client.post(
        "/api/auth/otp/verify",
        json={"mobile": "09121112233", "code": "1234", "full_name": "علی حسینی"},
    )
    assert user_reg.status_code == 200, user_reg.text
    user_headers = {"Authorization": f"Bearer {user_reg.json()['access_token']}"}
    ok_evt = client.post(
        "/api/public/events/khadem-volunteer-team/register",
        headers=user_headers,
        json={"answers": {"committee": "تیم رسانه و ایتا"}},
    )
    assert ok_evt.status_code == 200, ok_evt.text
    assert ok_evt.json()["registration"]["actor_type"] == "user"

    # 3. Guest WITHOUT name/mobile is rejected on guest-allowed event
    bad_guest = client.post(
        "/api/public/events/weekly-tavasol-ceremony/register",
        json={"note": "بدون مشخصات"},
    )
    assert bad_guest.status_code == 422

    # 4. Guest WITH name + mobile succeeds on guest-allowed event
    good_guest = client.post(
        "/api/public/events/weekly-tavasol-ceremony/register",
        json={"guest_name": "حسین احمدی", "guest_mobile": "09351234567", "answers": {"companions_count": 2}},
    )
    assert good_guest.status_code == 200, good_guest.text
    reg_data = good_guest.json()["registration"]
    assert reg_data["actor_type"] == "guest"
    assert reg_data["mobile"] == "09351234567"

    # Tracking lookup works for guests too
    track = client.get(f"/api/public/track/{reg_data['tracking_code']}")
    assert track.status_code == 200
    assert track.json()["status"] == "confirmed"


def test_guest_donation_payment_and_reports(client):
    campaigns = client.get("/api/public/campaigns").json()["items"]
    camp = campaigns[0]
    initial_collected = camp["collected_amount_toman"]

    init_res = client.post(
        "/api/payments/initiate",
        json={
            "purpose": "donation",
            "target_id": camp["id"],
            "amount_toman": 200000,
            "guest_name": "مریم سادات",
            "guest_mobile": "09198887766",
        },
    )
    assert init_res.status_code == 200, init_res.text
    authority = init_res.json()["authority"]

    verify_1 = client.post("/api/payments/verify", json={"authority": authority, "status": "OK"})
    assert verify_1.status_code == 200
    assert verify_1.json()["payment"]["status"] == "paid"

    # Idempotent verify should NOT double-credit
    verify_2 = client.post("/api/payments/verify", json={"authority": authority, "status": "OK"})
    assert verify_2.json()["already_verified"] is True

    updated_camp = [c for c in client.get("/api/public/campaigns").json()["items"] if c["id"] == camp["id"]][0]
    assert updated_camp["collected_amount_toman"] == initial_collected + 200000

    headers = _admin_headers(client)
    report = client.get("/api/admin/reports/overview", headers=headers)
    assert report.status_code == 200
    assert report.json()["kpis"]["total_donations_toman"] >= 200000
    assert report.json()["actor_breakdown"]["payments"]["guest"] >= 1

    csv_res = client.get("/api/admin/reports/payments.csv", headers=headers)
    assert csv_res.status_code == 200
    assert "NDY-PAY-" in csv_res.text


def test_local_media_upload_and_delete(client):
    headers = _admin_headers(client)
    upload = client.post(
        "/api/admin/media/upload",
        headers=headers,
        files={"file": ("banner.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
        data={"title": "بنر مراسم", "category": "banner", "is_public_gallery": "true"},
    )
    assert upload.status_code == 201, upload.text
    media = upload.json()
    assert media["url"].startswith("/media/image/")

    pub_media = client.get("/api/public/media").json()["items"]
    assert any(m["id"] == media["id"] for m in pub_media)

    del_res = client.delete(f"/api/admin/media/{media['id']}", headers=headers)
    assert del_res.status_code == 200


def test_admin_rbac_access_levels_and_custom_permissions(client):
    super_headers = _admin_headers(client)

    # Check roles catalog
    roles_res = client.get("/api/admin/roles", headers=super_headers)
    assert roles_res.status_code == 200
    role_keys = {r["key"] for r in roles_res.json()["roles"]}
    assert role_keys == {
        "superadmin",
        "site_manager",
        "editor",
        "accountant",
        "moderator",
        "basij_manager",
        "youth_manager",
    }

    # Create accountant admin
    acc_create = client.post(
        "/api/admin/admins",
        headers=super_headers,
        json={
            "username": "acc_user",
            "full_name": "حسابدار مسجد",
            "password": "accpassword1",
            "role": "accountant",
        },
    )
    assert acc_create.status_code == 201, acc_create.text
    acc_id = acc_create.json()["id"]

    acc_login = client.post(
        "/api/admin/auth/login",
        json={"username": "acc_user", "password": "accpassword1"},
    )
    assert acc_login.status_code == 200
    acc_headers = {"Authorization": f"Bearer {acc_login.json()['access_token']}"}

    # Accountant CAN view payments and export CSV, CANNOT edit site settings or manage admins
    assert client.get("/api/admin/payments", headers=acc_headers).status_code == 200
    assert client.get("/api/admin/reports/payments.csv", headers=acc_headers).status_code == 200
    assert client.put("/api/admin/settings", headers=acc_headers, json={"site_name": "هک"}).status_code == 403
    assert client.get("/api/admin/admins", headers=acc_headers).status_code == 403

    # Create moderator with custom permission override (adding posts.manage)
    mod_create = client.post(
        "/api/admin/admins",
        headers=super_headers,
        json={
            "username": "mod_custom",
            "full_name": "ناظر ویژه",
            "password": "modpassword1",
            "role": "moderator",
            "custom_permissions": ["dashboard.view", "submissions.manage", "posts.manage"],
        },
    )
    assert mod_create.status_code == 201
    mod_login = client.post(
        "/api/admin/auth/login",
        json={"username": "mod_custom", "password": "modpassword1"},
    )
    mod_headers = {"Authorization": f"Bearer {mod_login.json()['access_token']}"}
    assert client.get("/api/admin/posts", headers=mod_headers).status_code == 200
    assert client.get("/api/admin/payments", headers=mod_headers).status_code == 403

    # Superadmin updates accountant to site_manager
    upd = client.put(
        f"/api/admin/admins/{acc_id}",
        headers=super_headers,
        json={"role": "site_manager", "reset_to_role_defaults": True},
    )
    assert upd.status_code == 200
    assert "settings.manage" in upd.json()["permissions"]


def _make_receipt_png_bytes(text_like: bool = True) -> bytes:
    import io
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (480, 640), (248, 250, 252))
    if text_like:
        draw = ImageDraw.Draw(img)
        for y in range(40, 580, 28):
            draw.rectangle([36, y, 444, y + 8], fill=(20, 30, 45))
            draw.rectangle([60, y + 12, 310, y + 16], fill=(100, 115, 135))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_card_to_card_receipt_verification_and_duplicate_guard(client):
    campaigns = client.get("/api/public/campaigns").json()["items"]
    camp = campaigns[0]
    before = camp["collected_amount_toman"]

    good_receipt = _make_receipt_png_bytes(text_like=True)
    res = client.post(
        "/api/payments/card-transfer",
        files={"receipt_file": ("receipt.png", good_receipt, "image/png")},
        data={
            "purpose": "donation",
            "target_id": camp["id"],
            "amount_toman": "250000",
            "guest_name": "سعید کریمی",
            "guest_mobile": "09125554433",
        },
    )
    assert res.status_code == 200, res.text
    assert res.json()["auto_approved"] is True
    assert res.json()["payment"]["status"] == "paid"

    updated = [c for c in client.get("/api/public/campaigns").json()["items"] if c["id"] == camp["id"]][0]
    assert updated["collected_amount_toman"] == before + 250000

    # Duplicate receipt image must be rejected (409)
    dup = client.post(
        "/api/payments/card-transfer",
        files={"receipt_file": ("receipt2.png", good_receipt, "image/png")},
        data={
            "purpose": "donation",
            "target_id": camp["id"],
            "amount_toman": "250000",
            "guest_name": "فیک",
            "guest_mobile": "09125554499",
        },
    )
    assert dup.status_code == 409

    # Flat/blank suspicious image goes to pending_review and does NOT auto-credit until admin approves
    blank_receipt = _make_receipt_png_bytes(text_like=False)
    sus = client.post(
        "/api/payments/card-transfer",
        files={"receipt_file": ("blank.png", blank_receipt, "image/png")},
        data={
            "purpose": "donation",
            "target_id": camp["id"],
            "amount_toman": "100000",
            "guest_name": "کاربر مشکوک",
            "guest_mobile": "09129998877",
        },
    )
    assert sus.status_code == 200, sus.text
    assert sus.json()["auto_approved"] is False
    assert sus.json()["payment"]["status"] == "pending_review"
    pay_id = sus.json()["payment"]["id"]

    still = [c for c in client.get("/api/public/campaigns").json()["items"] if c["id"] == camp["id"]][0]
    assert still["collected_amount_toman"] == before + 250000

    headers = _admin_headers(client)
    approve = client.patch(
        f"/api/admin/payments/{pay_id}/review",
        headers=headers,
        json={"decision": "approve", "admin_note": "تایید دستی"},
    )
    assert approve.status_code == 200
    assert approve.json()["status"] == "paid"


def test_event_attachment_header_highlights_zikr_and_faqs(client):
    att = client.post(
        "/api/public/uploads/attachment",
        files={"file": ("doc.png", _make_receipt_png_bytes(True), "image/png")},
        data={"kind": "image"},
    )
    assert att.status_code == 200
    assert att.json()["url"].startswith("/media/attachments/")

    home = client.get("/api/public/home").json()
    assert len(home["header_highlights"]) >= 1
    assert len(home["settings"]["campaign_categories"]) >= 3

    z1 = client.post("/api/public/zikr/increment?amount=5").json()["count"]
    assert z1 >= 5

    ask = client.post(
        "/api/public/faqs/ask",
        json={
            "question": "زمان برگزاری کلاس قرآن چه روزی است؟",
            "guest_name": "زهرا",
            "guest_mobile": "09123334455",
        },
    )
    assert ask.status_code == 200


def test_figures_youth_quran_hadiths_and_contact_mobile(client):
    headers = _admin_headers(client)

    # Contact address, phone, mobile editable from admin
    upd = client.put(
        "/api/admin/settings",
        headers=headers,
        json={
            "contact": {
                "address": "قم، خیابان انقلاب، مسجد جامع",
                "phone": "025-37701234",
                "mobile": "09127778899",
                "email": "info@masjed.ir",
                "eitaa_id": "@nedayemasjed",
                "eitaa_channel_url": "https://eitaa.com/nedayemasjed",
                "footer_text": "مسجد جامع",
            }
        },
    )
    assert upd.status_code == 200
    pub_cfg = client.get("/api/public/settings").json()
    assert pub_cfg["contact"]["mobile"] == "09127778899"
    assert pub_cfg["contact"]["address"] == "قم، خیابان انقلاب، مسجد جامع"

    # Mosque Figures CRUD
    fig = client.post(
        "/api/admin/figures",
        headers=headers,
        json={
            "full_name": "حاج آقا رضوی",
            "role_title": "امام جماعت",
            "mobile": "09121112233",
            "office_hours": "بعد از نماز مغرب",
            "is_active": True,
            "show_on_home": True,
            "order": 1,
        },
    )
    assert fig.status_code == 201
    figs = client.get("/api/public/figures").json()["items"]
    assert any(f["full_name"] == "حاج آقا رضوی" for f in figs)

    # Youth hub CRUD
    yth = client.post(
        "/api/admin/youth",
        headers=headers,
        json={
            "title": "مسابقات تنیس روی میز نوجوانان",
            "category": "ورزشی و اردو",
            "schedule": "جمعه‌ها ساعت ۱۶",
            "is_active": True,
            "order": 1,
        },
    )
    assert yth.status_code == 201
    youth_pub = client.get("/api/public/youth").json()
    assert any(p["title"] == "مسابقات تنیس روی میز نوجوانان" for p in youth_pub["programs"])

    # Quran reader endpoint (cached or offline fallback)
    surahs = client.get("/api/public/quran/surahs").json()["items"]
    assert len(surahs) >= 10
    fatiha = client.get("/api/public/quran/surah/1").json()
    assert len(fatiha["ayahs"]) == 7

    # Hadith CRUD
    had = client.post(
        "/api/admin/hadiths",
        headers=headers,
        json={"text_fa": "مسجد خانه هر پرهیزگار است", "source": "پیامبر اکرم (ص)", "is_active": True},
    )
    assert had.status_code == 201


def test_basij_hub_program_enrollment_and_optional_user_relations(client):
    headers = _admin_headers(client)

    # Admin creates a Basij program
    bsj_res = client.post(
        "/api/admin/basij",
        headers=headers,
        json={
            "title": "اردوی راهیان نور محله",
            "category": "ورزشی و اردو",
            "schedule": "آذر ماه",
            "is_active": True,
            "order": 1,
        },
    )
    assert bsj_res.status_code == 201
    bsj_id = bsj_res.json()["id"]

    basij_pub = client.get("/api/public/basij").json()
    assert any(p["id"] == bsj_id for p in basij_pub["programs"])

    # Member logs in via constant 1234 OTP and enrolls in Basij program (opting into optional relation)
    client.post("/api/auth/otp/request", json={"mobile": "09128887766"})
    login = client.post(
        "/api/auth/otp/verify",
        json={"mobile": "09128887766", "code": "1234", "full_name": "رضا جهادی"},
    )
    assert login.status_code == 200
    user_token = login.json()["access_token"]
    user_id = login.json()["user"]["id"]
    assert login.json()["user"]["is_basij_member"] is False

    enroll = client.post(
        f"/api/public/programs/basij/{bsj_id}/enroll",
        headers={"Authorization": f"Bearer {user_token}"},
        json={"note": "آماده همکاری", "opt_in_membership": True},
    )
    assert enroll.status_code == 200, enroll.text
    assert enroll.json()["enrollment"]["actor_type"] == "user"

    # Optional affiliation flag is now linked on user profile
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {user_token}"}).json()["user"]
    assert me["is_basij_member"] is True
    assert me["is_youth_member"] is False

    # Guest can also enroll in Youth program with name+mobile without registering
    youth_programs = client.get("/api/public/youth").json()["programs"]
    guest_enroll = client.post(
        f"/api/public/programs/youth/{youth_programs[0]['id']}/enroll",
        json={"guest_name": "امیر نوجوان", "guest_mobile": "09351112233"},
    )
    assert guest_enroll.status_code == 200
    assert guest_enroll.json()["enrollment"]["actor_type"] == "guest"

    # Admin can filter users by Basij affiliation & update Youth flag
    basij_users = client.get("/api/admin/users?affiliation=basij", headers=headers).json()["items"]
    assert any(u["id"] == user_id for u in basij_users)
    client.patch(
        f"/api/admin/users/{user_id}/affiliation",
        headers=headers,
        json={"is_youth_member": True, "basij_unit": "حوزه شهید بهشتی"},
    )
    all_youth = client.get("/api/admin/users?affiliation=youth", headers=headers).json()["items"]
    assert any(u["id"] == user_id and u["basij_unit"] == "حوزه شهید بهشتی" for u in all_youth)


def test_excel_exports_basij_youth_rbac_and_gentle_receipts(client):
    import io
    from PIL import Image, ImageDraw
    from openpyxl import load_workbook

    super_headers = _admin_headers(client)

    # 1. Create dedicated basij_manager and youth_manager
    client.post(
        "/api/admin/admins",
        headers=super_headers,
        json={
            "username": "basij_boss",
            "full_name": "فرمانده پایگاه",
            "password": "basijpassword1",
            "role": "basij_manager",
        },
    )
    client.post(
        "/api/admin/admins",
        headers=super_headers,
        json={
            "username": "youth_boss",
            "full_name": "مسئول نوجوانان",
            "password": "youthpassword1",
            "role": "youth_manager",
        },
    )
    b_tok = client.post(
        "/api/admin/auth/login", json={"username": "basij_boss", "password": "basijpassword1"}
    ).json()["access_token"]
    y_tok = client.post(
        "/api/admin/auth/login", json={"username": "youth_boss", "password": "youthpassword1"}
    ).json()["access_token"]
    b_headers = {"Authorization": f"Bearer {b_tok}"}
    y_headers = {"Authorization": f"Bearer {y_tok}"}

    assert client.get("/api/admin/basij", headers=b_headers).status_code == 200
    assert client.get("/api/admin/youth", headers=b_headers).status_code == 403
    assert client.get("/api/admin/youth", headers=y_headers).status_code == 200
    assert client.get("/api/admin/basij", headers=y_headers).status_code == 403
    assert client.get("/api/admin/programs/enrollments?kind=basij", headers=b_headers).status_code == 200
    assert client.get("/api/admin/programs/enrollments?kind=youth", headers=b_headers).status_code == 403

    # 2. Gentle Persian-bank receipt verification: similar layout screenshots from different users both auto-approve
    camp_id = client.get("/api/public/campaigns").json()["items"][0]["id"]
    receipts = []
    for shift in (0, 2):
        img = Image.new("RGB", (480, 640), (248, 250, 252))
        draw = ImageDraw.Draw(img)
        for y in range(40 + shift, 580, 28):
            draw.rectangle([36, y, 444, y + 8], fill=(20, 30, 45))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        receipts.append(buf.getvalue())

    r1 = client.post(
        "/api/payments/card-transfer",
        files={"receipt_file": ("bank_a.png", receipts[0], "image/png")},
        data={
            "purpose": "donation",
            "target_id": camp_id,
            "amount_toman": "150000",
            "guest_name": "مهدی رضایی",
            "guest_mobile": "09121112201",
            "is_anonymous_public": "true",
        },
    )
    r2 = client.post(
        "/api/payments/card-transfer",
        files={"receipt_file": ("bank_b.png", receipts[1], "image/png")},
        data={
            "purpose": "donation",
            "target_id": camp_id,
            "amount_toman": "200000",
            "guest_name": "حسن محمدی",
            "guest_mobile": "09121112202",
        },
    )
    assert r1.status_code == 200 and r1.json()["auto_approved"] is True
    assert r2.status_code == 200 and r2.json()["auto_approved"] is True

    # 3. Excel (.xlsx) export returns valid openpyxl workbook
    xlsx_res = client.get("/api/admin/reports/payments.xlsx", headers=super_headers)
    assert xlsx_res.status_code == 200
    assert "spreadsheetml" in xlsx_res.headers["content-type"]
    wb = load_workbook(io.BytesIO(xlsx_res.content))
    ws = wb.active
    assert ws.max_row >= 3

    prog_xlsx = client.get("/api/admin/programs/enrollments.xlsx?kind=basij", headers=b_headers)
    assert prog_xlsx.status_code == 200
    assert load_workbook(io.BytesIO(prog_xlsx.content)).active.max_row >= 1


def test_daily_hadith_devotional_transparency_and_user_activity(client):
    headers = _admin_headers(client)

    # Default Eitaa top bar must be disabled
    home = client.get("/api/public/home").json()
    assert home["settings"]["theme"]["announcement_enabled"] is False
    assert home["daily_hadith"] is not None
    assert len(home["settings"]["youth_join_fields"]) >= 2
    assert len(home["settings"]["basij_join_fields"]) >= 2

    # Pin a specific hadith for today
    had = client.post(
        "/api/admin/hadiths",
        headers=headers,
        json={"text_ar": "", "text_fa": "حدیث ویژه امروز مسجد", "source": "آزمایش", "is_active": True},
    ).json()
    pin_res = client.post(f"/api/admin/hadiths/{had['id']}/pin-today", headers=headers)
    assert pin_res.status_code == 200 and pin_res.json()["is_pinned_today"] is True
    home2 = client.get("/api/public/home").json()
    assert home2["daily_hadith"]["id"] == had["id"]

    # Devotional texts CRUD & public filtering
    dev = client.post(
        "/api/admin/devotional",
        headers=headers,
        json={
            "collection": "sahifa",
            "category": "نیایش",
            "title": "فراز آزمایشی صحیفه",
            "text_ar": "اللهم صل علی محمد و آل محمد",
            "text_fa": "ترجمه نیایش آزمایشی",
            "source": "صحیفه سجادیه",
            "order": 1,
            "is_active": True,
        },
    )
    assert dev.status_code == 201
    pub_dev = client.get("/api/public/devotional?collection=sahifa").json()["items"]
    assert any(d["id"] == dev.json()["id"] for d in pub_dev)

    # Create one anonymous and one named paid donation, then check transparency ledger
    camp_id = client.get("/api/public/campaigns").json()["items"][0]["id"]
    p1 = client.post(
        "/api/payments/initiate",
        json={
            "purpose": "donation",
            "target_id": camp_id,
            "amount_toman": 50000,
            "guest_name": "ناشناس آزمایشی",
            "guest_mobile": "09123334455",
            "is_anonymous_public": True,
        },
    ).json()
    client.post("/api/payments/verify", json={"authority": p1["authority"], "status": "OK"})

    p2 = client.post(
        "/api/payments/initiate",
        json={
            "purpose": "donation",
            "target_id": camp_id,
            "amount_toman": 80000,
            "guest_name": "سارا حسینی",
            "guest_mobile": "09126667788",
            "is_anonymous_public": False,
        },
    ).json()
    client.post("/api/payments/verify", json={"authority": p2["authority"], "status": "OK"})

    # Public transparency endpoint returns aggregated metrics and intentionally omits personal payer details
    tr = client.get("/api/public/transparency").json()
    assert tr["summary"]["total_transactions_count"] >= 2
    assert "items" not in tr
    assert tr["summary"]["donations_total_toman"] >= 130000

    # Logged-in user fills Youth/Basij join form answers & views full personal logs
    client.post("/api/auth/otp/request", json={"mobile": "09127770011"})
    tok = client.post(
        "/api/auth/otp/verify",
        json={"mobile": "09127770011", "code": "1234", "full_name": "علی رضوی"},
    ).json()["access_token"]
    u_headers = {"Authorization": f"Bearer {tok}"}

    upd = client.put(
        "/api/auth/me",
        headers=u_headers,
        json={
            "is_youth_member": True,
            "youth_form_answers": {"y_age": "۱۵ سال", "y_interest": "ورزش و فوتسال"},
            "is_basij_member": True,
            "basij_form_answers": {"b_department": "حلقه صالحین"},
        },
    )
    assert upd.status_code == 200
    assert upd.json()["user"]["youth_form_answers"]["y_age"] == "۱۵ سال"

    sub = client.post(
        "/api/public/submissions",
        headers=u_headers,
        json={"type": "suggestion", "subject": "پیشنهاد کتابخانه", "message": "لطفا کتابخانه فعال شود."},
    )
    assert sub.status_code == 200
    faq = client.post(
        "/api/public/faqs/ask",
        headers=u_headers,
        json={"question": "ساعت برگزاری جلسه قرآن چیست؟", "category": "احکام و معارف"},
    )
    assert faq.status_code == 200

    assert len(client.get("/api/auth/me/submissions", headers=u_headers).json()["items"]) == 1
    assert len(client.get("/api/auth/me/faqs", headers=u_headers).json()["items"]) == 1


def test_admin_cash_payment_recording(client):
    headers = _admin_headers(client)
    camp = client.get("/api/public/campaigns").json()["items"][0]
    before = camp["collected_amount_toman"]

    cash_res = client.post(
        "/api/admin/payments/cash",
        headers=headers,
        json={
            "purpose": "donation",
            "target_id": camp["id"],
            "amount_toman": 500000,
            "donor_name": "حاج حسین رضایی",
            "donor_mobile": "09120001122",
            "receipt_number": "BOX-108",
            "description": "پرداخت نقدی در مسجد",
            "is_anonymous_public": False,
        },
    )
    assert cash_res.status_code == 201, cash_res.text
    pay = cash_res.json()
    assert pay["payment_method"] == "cash"
    assert pay["status"] == "paid"
    assert pay["ref_id"] == "BOX-108"

    after_camp = [c for c in client.get("/api/public/campaigns").json()["items"] if c["id"] == camp["id"]][0]
    assert after_camp["collected_amount_toman"] == before + 500000

    tr = client.get("/api/public/transparency").json()
    assert "items" not in tr
    cash_method = [m for m in tr["by_method"] if m["method"] == "cash"][0]
    assert cash_method["amount_toman"] >= 500000 and cash_method["count"] >= 1






