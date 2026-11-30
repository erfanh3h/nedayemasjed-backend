# راه‌اندازی سریع و یک‌دستوری ندای مسجد با Docker (بدون نیاز به Nginx)

این مجموعه بدون هیچ نیاز به نصب یا تنظیم Nginx، هر ۳ بخش (Backend + MongoDB، Frontend روی پورت **4001** و Admin Panel روی پورت **4002**) را با **یک دستور واحد** اجرا می‌کند.

## اجرا با یک دستور

1. فایل `docker-compose.yml` را روی سرور قرار دهید (یا مخزن `nedayemasjed-backend` را کلون کنید).
2. برای امنیت بیشتر، یک فایل `.env` در کنار `docker-compose.yml` بسازید:

```env
JWT_SECRET_KEY=replace-with-64-char-random-secret
DEFAULT_ADMIN_USERNAME=admin
DEFAULT_ADMIN_PASSWORD=ReplaceWithStrongPassword!
```

3. این یک دستور را اجرا کنید:

```bash
docker compose up -d --build
```

## آدرس‌های دسترسی پس از اجرا
- **سایت اصلی (Frontend):** `http://YOUR_SERVER_IP:4001`
- **پنل مدیریت (Admin Panel):** `http://YOUR_SERVER_IP:4002` (به‌صورت خودکار به `/admin/` هدایت می‌شود)
- درخواست‌های `/api/*` و `/media/*` به‌صورت داخلی توسط سرور Node.js هر کانتینر به Backend ارسال می‌شوند (بدون نیاز به Nginx یا باز کردن پورت اضافی برای Backend/MongoDB).

> نکته: اگر هر ۳ مخزن را به صورت پوشه‌های کنار هم کلون کرده‌اید، می‌توانید در `.env` مقادیر `FRONTEND_CONTEXT=../nedayemasjed-frontend` و `ADMIN_CONTEXT=../nedayemasjed-admin` را تنظیم کنید. در غیر این صورت Docker به‌صورت خودکار آخرین نسخه را مستقیم از GitHub بیلد می‌کند.
