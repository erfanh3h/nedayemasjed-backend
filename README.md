# ندای مسجد — Backend API (FastAPI + MongoDB)

بک‌اند رسمی وب‌سایت و پنل مدیریت **ندای مسجد (`@nedayemasjed`)** مبتنی بر **Python FastAPI** و **MongoDB** (بدون نیاز به Redis) همراه با ذخیره‌سازی رسانه روی همان سرور.

## ویژگی‌ها
- **پیکربندی کاملاً داینامیک از پنل مدیریت (`site_settings`)**: عنوان، شعار، رنگ‌بندی، منوها، بخش‌های صفحه اصلی، اوقات شرعی، درگاه پرداخت و تنظیمات ایتا بدون تغییر کد.
- **پشتیبانی از کاربران عضو و مهمان**:
  - احراز هویت با شماره موبایل + رمز عبور یا OTP (ذخیره‌شده در MongoDB با TTL Index).
  - رویدادهای دارای گزینه `requires_auth`: امکان الزام ورود کاربر برای رویدادهای خاص، یا اجازه ثبت‌نام مهمان با نام و موبایل.
- **پرداخت و نذورات آنلاین**: درگاه تست داخلی (`sandbox`) + آداپتورهای آماده `zarinpal` و `zibal`.
- **ذخیره‌سازی رسانه روی همان سرور (`/media`)**: آپلود تصویر، صوت، ویدئو و مستندات.
- **گزارش‌گیری و خروجی CSV/JSON Backup** + ثبت وقایع مدیران (`audit_logs`).

## اجرای محلی در ویندوز (Local Windows Setup)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

## اجرای تست‌ها
```powershell
pytest -v
```
