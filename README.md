# ندای مسجد — Backend API (`nedayemasjed-backend`)

بک‌اند رسمی پایگاه فرهنگی و اطلاع‌رسانی **ندای مسجد** مبتنی بر **Python FastAPI** و **MongoDB** (بدون نیاز به Redis) همراه با ذخیره‌سازی محلی فایل‌های رسانه روی سرور (`/media`).

---

## قابلیت‌های کلیدی
- **تنظیمات کاملاً پویا از پنل مدیریت (`site_settings`)**: کنترل رنگ‌بندی، بنر Hero، چیدمان بخش‌های صفحه اول، منوی ناوبری، دسته‌بندی‌های فارسی پویش‌ها، برگزیده‌های هدر، آدرس/تلفن/موبایل/لینک ایتا، تنظیمات قرآن و صلوات‌شمار و فیلدهای پویا برای فرم عضویت نوجوانان و بسیج (`youth_join_fields` و `basij_join_fields`).
- **احراز هویت و نقش‌های کاربری (RBAC)**:
  - **کاربران عمومی**: ثبت‌نام و ورود با رمز عبور یا کد تایید یک‌بارمصرف OTP (با ساختار آماده `sms_panel.py` و کد آزمایشی `1234` در محیط بدون پنل پیامک) + سابقه کامل فعالیت‌ها در `/api/auth/me/*` (ثبت‌نام رویدادها، پرداخت‌ها، اعلام آمادگی نوجوانان/بسیج، پیام‌ها و سوالات شرعی).
  - **۷ سطح دسترسی مدیران** در `app/core/permissions.py`: `superadmin`، `site_manager`، `editor`، `accountant`، `moderator`، `basij_manager` و `youth_manager` همراه با مجوزهای سفارشی (`custom_permissions`) و ثبت لاگ وقایع (`audit_logs`).
- **نذورات، پرداخت کارت به کارت و شفافیت مالی**:
  - پشتیبانی از درگاه آنلاین (`sandbox` / `zarinpal` / `zibal`) و واریز کارت به کارت با بارگذاری تصویر فیش.
  - بررسی سبک و منعطف فیش‌های بانکی (`receipt_analyzer.py`) سازگار با اسکرین‌شات بانک‌های ایرانی (مسدودسازی فایل نامعتبر یا تکرار دقیق `SHA-256`، بدون رد ناعادلانه تصاویر برش‌خورده یا دارای قالب مشابه بانکی).
  - اندپوینت عمومی کارنامه شفافیت مالی (`/api/public/transparency`) با محرمانگی شماره موبایل و احترام به تیک «ناشناس».
- **قرآن، ادعیه، حدیث روز، نوجوانان و پایگاه بسیج**:
  - متن ۱۱۴ سوره قرآن با ترجمه و صوت (`quran_service.py`)، متون معنوی (`صحیفه سجادیه`، `مفاتیح الجنان`، `نهج‌البلاغه`)، صلوات‌شمار جمعی زنده (`/api/public/zikr`)، انتخاب خودکار روزانه یا پین دستی حدیث روز (`/api/admin/hadiths/{id}/pin-today`)، برنامه‌های نوجوانان (`/youth`) و پایگاه مقاومت بسیج (`/basij`).
- **گزارش‌ها و خروجی اکسل (`.xlsx`)**:
  - تولید فایل‌های اکسل راست‌به‌چپ با `openpyxl` برای پرداخت‌ها، ثبت‌نام رویدادها و اعلام آمادگی برنامه‌ها (`/api/admin/reports/payments.xlsx`، `/api/admin/events/{id}/registrations.xlsx`، `/api/admin/programs/enrollments.xlsx`) + خروجی بکاپ کامل JSON.

---

## ساختار پوشه‌ها و ماژول‌ها
```text
nedayemasjed-backend/
├── app/
│   ├── main.py                      # نقطه ورود FastAPI، CORS، مسیر /media و Seed اولیه
│   ├── core/
│   │   ├── config.py                # تنظیمات محیطی (.env) با pydantic-settings
│   │   ├── database.py              # اتصال MongoDB و مدیریت اندیس‌ها
│   │   ├── permissions.py           # تعریف مجوزها و ۷ نقش مدیریتی (شامل بسیج و نوجوانان)
│   │   ├── security.py              # JWT، هش رمز عبور و وابستگی‌های احراز هویت
│   │   └── seeder.py                # داده‌های اولیه (ادمین، پست‌ها، رویدادها، احادیث، متون معنوی، بسیج/نوجوانان)
│   ├── schemas/
│   │   ├── auth.py                  # اسکیماهای ثبت‌نام، OTP، پروفایل، فرم‌های عضویت و نقش‌های ادمین
│   │   ├── common.py                # ابزارک‌های شناسه، slug و اعتبارسنجی موبایل
│   │   ├── community.py             # شخصیت‌های مسجد، نوجوانان، بسیج، احادیث و متون معنوی
│   │   ├── content.py               # اخبار و اطلاعیه‌ها
│   │   ├── events.py                # رویدادها و فیلدهای فرم‌ساز پویا (CustomFieldSchema)
│   │   ├── media.py                 # کتابخانه رسانه
│   │   ├── payments.py              # پویش‌ها، پرداخت‌ها و بررسی فیش
│   │   ├── qa.py                    # پرسش و پاسخ شرعی
│   │   ├── settings.py              # پیکربندی جامع سایت، هدر، منوها و فرم‌های عضویت
│   │   └── submissions.py           # پیام‌ها و درخواست‌های تماس
│   ├── services/
│   │   ├── audit_service.py         # ثبت وقایع ادمین‌ها
│   │   ├── auth_service.py          # منطق احراز هویت کاربران و ادمین‌ها + OTP
│   │   ├── event_service.py         # منطق ثبت‌نام رویداد و پاسخ‌های فرم پویا
│   │   ├── media_service.py         # ذخیره امن فایل‌های آپلودی روی سرور
│   │   ├── payment_service.py       # ایجاد/تایید پرداخت آنلاین و کارت به کارت
│   │   ├── quran_service.py         # سرویس دریافت و کش سوره‌ها و ترجمه‌ها
│   │   ├── receipt_analyzer.py      # اعتبارسنجی تصویری منعطف و تشخیص فیش تکراری با Pillow
│   │   ├── report_service.py        # آمار داشبورد + خروجی‌های اکسل (.xlsx) و CSV
│   │   ├── settings_service.py      # خواندن/ذخیره/ادغام تنظیمات پیش‌فرض سایت
│   │   └── sms_panel.py             # آداپتور ارسال پیامک OTP (سازگار با IPPanel و حالت تست)
│   └── routers/
│       ├── auth.py                  # /api/auth/* (ورود، OTP، پروفایل و سوابق /me/*)
│       ├── public.py                # /api/public/* (خانه، اخبار، رویداد، شفافیت، متون معنوی، قرآن، بسیج، نوجوانان)
│       ├── payments.py              # /api/payments/* (درگاه و انتقال کارت به کارت)
│       └── admin.py                 # /api/admin/* (مدیریت کامل، RBAC و خروجی‌های اکسل)
├── tests/
│   ├── conftest.py                  # فیکسچر TestClient با mongomock و پوشه‌های موقت
│   └── test_api.py                  # ۱۳ تست جامع API (RBAC، اکسل، فیش بانکی، حدیث، متون معنوی، شفافیت)
├── requirements.txt                 # FastAPI, PyMongo, Pillow, openpyxl, python-docx, pytest, ...
├── .env.example                     # نمونه متغیرهای محیطی
└── Dockerfile
```

---

## اجرای محلی در ویندوز (PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
مستندات تعاملی Swagger پس از اجرا روی `http://localhost:8000/docs` در دسترس است.

## اجرای تست‌ها
```powershell
.\.venv\Scripts\pytest.exe -v
```
تمامی ۱۳ تست به صورت ایزوله با `mongomock` بدون دست زدن به پایگاه داده اصلی اجرا می‌شوند.
