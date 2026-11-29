"""Initial database seeder for Nedayemasjed (ندای مسجد)."""

from pymongo.database import Database

from app.core.config import get_settings
from app.core.security import hash_password, utc_now
from app.schemas.common import new_id
from app.services.settings_service import get_site_settings


def seed_initial_data(db: Database) -> None:
    """Ensure default superadmin, site settings, and starter Persian content exist."""
    settings = get_settings()
    now = utc_now().isoformat()

    # 1. Default Superadmin
    if db.admins.count_documents({}) == 0:
        db.admins.insert_one(
            {
                "id": new_id("adm"),
                "username": settings.DEFAULT_ADMIN_USER,
                "full_name": "مدیر کل ندای مسجد",
                "role": "superadmin",
                "password_hash": hash_password(settings.DEFAULT_ADMIN_PASSWORD),
                "is_active": True,
                "created_at": now,
                "last_login_at": None,
            }
        )

    # 2. Global Site Settings
    get_site_settings(db, public_only=False)

    # 3. Starter Posts (only if empty)
    if db.posts.count_documents({}) == 0:
        starter_posts = [
            {
                "id": new_id("pst"),
                "title": "آغاز به کار پایگاه رسمی اطلاع‌رسانی ندای مسجد",
                "slug": "launch-nedayemasjed-portal",
                "summary": "همراه با کانال رسمی ایتا (@nedayemasjed)، وب‌سایت جامع ندای مسجد جهت اطلاع‌رسانی مراسمات، ثبت‌نام رویدادها و نذورات آنلاین راه‌اندازی شد.",
                "content": (
                    "به نام خدا\n\n"
                    "پایگاه اینترنتی **ندای مسجد** با هدف تسهیل ارتباط اهالی محترم، نمازگزاران و جوانان فعال فرهنگی با برنامه‌های مسجد راه‌اندازی شد.\n\n"
                    "از این پس می‌توانید آخرین اخبار، اطلاعیه‌های کانال ایتا (`@nedayemasjed`)، برنامه‌های هفتگی، ثبت‌نام اردو و کلاس‌های آموزشی و همچنین مشارکت در پویش‌های خیرخواهانه را به صورت آنلاین دنبال نمایید."
                ),
                "category": "announcement",
                "cover_image_url": "",
                "tags": ["ندای مسجد", "ایتا", "اطلاعیه"],
                "eitaa_message_url": "https://eitaa.com/nedayemasjed",
                "is_pinned": True,
                "is_published": True,
                "show_in_header": True,
                "views_count": 124,
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": new_id("pst"),
                "title": "گزارش پویش کمک مومنانه و توزیع بسته‌های معیشتی",
                "slug": "momenaneh-charity-report",
                "summary": "به همت خیرین و نمازگزاران گرامی، مرحله جدید بسته‌های معیشتی میان خانواده‌های نیازمند محله توزیع شد.",
                "content": (
                    "با مشارکت پرشور مردم و خیرین همراه کانال **ندای مسجد**، اقلام ضروری و بسته‌های معیشتی تهیه و با حفظ کرامت خانواده‌ها به دست نیازمندان محله رسید.\n\n"
                    "علاقه‌مندان می‌توانند از بخش نذورات و پویش‌ها در مراحل بعدی این حرکت خیر سهیم باشند."
                ),
                "category": "news",
                "cover_image_url": "",
                "tags": ["کمک مومنانه", "خیریه", "گزارش"],
                "eitaa_message_url": "https://eitaa.com/nedayemasjed",
                "is_pinned": False,
                "is_published": True,
                "views_count": 87,
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": new_id("pst"),
                "title": "سلسله مباحث اخلاقی و معرفتی پنج‌شنبه‌شب‌ها",
                "slug": "thursday-night-spiritual-talks",
                "summary": "دعوت از عموم علاقه‌مندان جهت حضور در مراسم دعای کمیل و سخنرانی هفتگی در صحن مسجد.",
                "content": (
                    "برنامه معنوی دعای پرفیض کمیل و سخنرانی اخلاقی هر هفته پنج‌شنبه‌ها پس از نماز مغرب و عشا برگزار می‌شود.\n\n"
                    "فایل صوتی سخنرانی‌ها بلافاصله در بخش آرشیو رسانه وب‌سایت و کانال ایتا منتشر خواهد شد."
                ),
                "category": "cultural",
                "cover_image_url": "",
                "tags": ["دعای کمیل", "سخنرانی", "برنامه هفتگی"],
                "eitaa_message_url": "https://eitaa.com/nedayemasjed",
                "is_pinned": False,
                "is_published": True,
                "views_count": 63,
                "created_at": now,
                "updated_at": now,
            },
        ]
        db.posts.insert_many(starter_posts)

    # 4. Starter Events (demonstrating BOTH guest-allowed and login-required events!)
    if db.events.count_documents({}) == 0:
        starter_events = [
            {
                "id": new_id("evt"),
                "title": "مراسم هفتگی دعای توسل و سخنرانی",
                "slug": "weekly-tavasol-ceremony",
                "summary": "حضور برای عموم آزاد است — امکان اعلام حضور برای مهمانان و اعضا",
                "description": "مراسم پرفیض دعای توسل همراه با پذیرایی ساده و قرائت زیارت عاشورا. در صورت تمایل به رزرو صندلی یا هماهنگی مهمان، فرم زیر را تکمیل نمایید.",
                "category": "ceremony",
                "location": "شبستان اصلی مسجد",
                "start_at": "سه‌شنبه ساعت ۱۹:۳۰",
                "end_at": "۲۱:۰۰",
                "capacity": 200,
                "registered_count": 14,
                "requires_auth": False,
                "is_paid": False,
                "price_toman": 0,
                "action_label": "ثبت حضور در مراسم",
                "cover_image_url": "",
                "custom_fields": [
                    {
                        "name": "companions_count",
                        "label": "تعداد همراهان",
                        "field_type": "number",
                        "required": False,
                        "options": [],
                        "placeholder": "مثلاً 1",
                    }
                ],
                "status": "published",
                "is_featured": True,
                "show_in_header": True,
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": new_id("evt"),
                "title": "اعلام آمادگی خادمی و کادر اجرایی (ویژه اعضا)",
                "slug": "khadem-volunteer-team",
                "summary": "این رویداد جهت حفظ نظم کادر اجرایی، نیازمند ورود به حساب کاربری است.",
                "description": "برای عضویت در تیم خادمین افتخاری مراسمات مذهبی، انتظامات و تیم رسانه‌ای ندای مسجد، ابتدا وارد حساب خود شوید و حوزه همکاری را انتخاب کنید.",
                "category": "volunteer",
                "location": "دفتر فرهنگی مسجد",
                "start_at": "ثبت‌نام مستمر فصلی",
                "end_at": "",
                "capacity": 50,
                "registered_count": 8,
                "requires_auth": True,
                "is_paid": False,
                "price_toman": 0,
                "action_label": "ثبت درخواست خادمی",
                "cover_image_url": "",
                "custom_fields": [
                    {
                        "name": "committee",
                        "label": "بخش مورد علاقه",
                        "field_type": "select",
                        "required": True,
                        "options": ["تیم رسانه و ایتا", "انتظامات و استقبال", "تدارکات و پذیرایی", "آموزشی و نوجوانان"],
                        "placeholder": "",
                    }
                ],
                "status": "published",
                "is_featured": True,
                "show_in_header": True,
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": new_id("evt"),
                "title": "دوره آموزش مفاهیم و تدبر در قرآن کریم",
                "slug": "quran-tadabbor-course",
                "summary": "ثبت‌نام دوره ۱۰ جلسه‌ای ویژه نوجوانان و بزرگسالان",
                "description": "کلاس حضوری آموزش مفاهیم کاربردی قرآن کریم با ارائه جزوه و گواهی پایان دوره.",
                "category": "class",
                "location": "کلاس شماره ۲ — طبقه فوقانی",
                "start_at": "جمعه‌ها ساعت ۱۰:۰۰ صبح",
                "end_at": "۱۱:۳۰",
                "capacity": 40,
                "registered_count": 5,
                "requires_auth": False,
                "is_paid": True,
                "price_toman": 150000,
                "action_label": "ثبت‌نام و پرداخت شهریه",
                "cover_image_url": "",
                "custom_fields": [
                    {
                        "name": "age_group",
                        "label": "رده سنی",
                        "field_type": "select",
                        "required": True,
                        "options": ["نوجوانان (۱۲ تا ۱۷ سال)", "جوانان و بزرگسالان"],
                        "placeholder": "",
                    }
                ],
                "status": "published",
                "is_featured": False,
                "created_at": now,
                "updated_at": now,
            },
        ]
        db.events.insert_many(starter_events)

    # 5. Starter Donation Campaigns
    if db.campaigns.count_documents({}) == 0:
        starter_campaigns = [
            {
                "id": new_id("cmp"),
                "title": "صندوق کمک مومنانه و حمایت از نیازمندان",
                "slug": "momenaneh-fund",
                "description": "تامین سبدهای معیشتی و کمک‌های فوری برای خانواده‌های کم‌برخوردار تحت پوشش مسجد.",
                "category": "کمک مومنانه و خیریه",
                "cover_image_url": "",
                "goal_amount_toman": 50000000,
                "collected_amount_toman": 18500000,
                "preset_amounts": [50000, 100000, 250000, 500000],
                "allow_guest": True,
                "is_active": True,
                "is_featured": True,
                "show_in_header": False,
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": new_id("cmp"),
                "title": "نوسازی سیستم صوتی و تجهیز فضای فرهنگی مسجد",
                "slug": "mosque-equipment-fund",
                "description": "مشارکت در بهبود تجهیزات صوتی شبستان و آماده‌سازی سالن جلسات نوجوانان.",
                "category": "عمران و تجهیز مسجد",
                "cover_image_url": "",
                "goal_amount_toman": 30000000,
                "collected_amount_toman": 9200000,
                "preset_amounts": [100000, 300000, 500000, 1000000],
                "allow_guest": True,
                "is_active": True,
                "is_featured": True,
                "show_in_header": False,
                "created_at": now,
                "updated_at": now,
            },
        ]
        db.campaigns.insert_many(starter_campaigns)

    # 6. Migrate legacy English starter campaign categories if present
    db.campaigns.update_many({"category": "charity"}, {"$set": {"category": "کمک مومنانه و خیریه"}})
    db.campaigns.update_many({"category": "construction"}, {"$set": {"category": "عمران و تجهیز مسجد"}})

    # 7. Starter Zikr Counter
    if not db.zikr_stats.find_one({"key": "global_salavat"}):
        db.zikr_stats.insert_one(
            {
                "key": "global_salavat",
                "count": 3420,
                "updated_at": now,
            }
        )

    # 7. Starter FAQs (پرسش و پاسخ)
    if db.faqs.count_documents({}) == 0:
        db.faqs.insert_many(
            [
                {
                    "id": new_id("faq"),
                    "question": "چگونه می‌توانم بدون ثبت‌نام در سایت، در مراسمات یا نذورات مشارکت کنم؟",
                    "answer": "در تمامی رویدادهای عمومی و پویش‌های نذورات، بخش ثبت‌نام مهمان فعال است و تنها با وارد کردن نام و شماره موبایل می‌توانید اقدام و کد پیگیری دریافت کنید.",
                    "category": "راهنمای سایت",
                    "actor_type": "admin",
                    "asked_by": "مدیریت",
                    "is_published": True,
                    "is_featured": True,
                    "created_at": now,
                },
                {
                    "id": new_id("faq"),
                    "question": "ارسال فیش کارت به کارت چگونه بررسی و تایید می‌شود؟",
                    "answer": "پس از واریز به شماره کارت اعلام‌شده و بارگذاری تصویر فیش، سامانه به صورت خودکار اصالت اولیه تصویر و عدم تکراری بودن آن را بررسی و مبلغ را در لحظه به پویش اضافه می‌کند؛ در صورت نیاز به تطبیق دستی، در صف تایید مدیر بررسی خواهد شد.",
                    "category": "نذورات و پرداخت",
                    "actor_type": "admin",
                    "asked_by": "مدیریت",
                    "is_published": True,
                    "is_featured": True,
                    "created_at": now,
                },
            ]
        )

    # 8. Starter Mosque Figures (چهره‌های شاخص و مسئولین مسجد)
    if db.mosque_figures.count_documents({}) == 0:
        db.mosque_figures.insert_many(
            [
                {
                    "id": new_id("fig"),
                    "full_name": "حجت‌الاسلام والمسلمین حاج آقا محمدی",
                    "role_title": "امام جماعت مسجد",
                    "bio": "پاسخگویی به مسائل شرعی، مشاوره خانواده و اقامه نمازهای یومیه",
                    "photo_url": "",
                    "phone": "021-00000001",
                    "mobile": "09120000001",
                    "eitaa_id": "",
                    "office_hours": "همه‌روزه پس از نماز مغرب و عشا",
                    "is_active": True,
                    "show_on_home": True,
                    "order": 1,
                    "created_at": now,
                },
                {
                    "id": new_id("fig"),
                    "full_name": "حاج علی اکبری",
                    "role_title": "مسئول هیئت امنا و امور خیر",
                    "bio": "هماهنگی برنامه‌های عمرانی، کمک مومنانه و امور اداری مسجد",
                    "photo_url": "",
                    "phone": "021-00000002",
                    "mobile": "09120000002",
                    "eitaa_id": "",
                    "office_hours": "شنبه تا چهارشنبه ساعت ۱۶ الی ۲۰",
                    "is_active": True,
                    "show_on_home": True,
                    "order": 2,
                    "created_at": now,
                },
                {
                    "id": new_id("fig"),
                    "full_name": "مهدی حسینی",
                    "role_title": "مسئول کانون فرهنگی و نوجوانان",
                    "bio": "برنامه‌ریزی حلقه‌های معرفت، اردوهای نوجوانان و تیم رسانه",
                    "photo_url": "",
                    "phone": "",
                    "mobile": "09120000003",
                    "eitaa_id": "",
                    "office_hours": "پنج‌شنبه‌ها و جمعه‌ها",
                    "is_active": True,
                    "show_on_home": True,
                    "order": 3,
                    "created_at": now,
                },
            ]
        )

    # 9. Starter Youth Programs (نوجوانان)
    if db.youth_programs.count_documents({}) == 0:
        db.youth_programs.insert_many(
            [
                {
                    "id": new_id("yth"),
                    "title": "حلقه معرفت و گپ‌وگفت نوجوانانه",
                    "category": "معرفتی و قرآنی",
                    "description": "نشست صمیمی هفتگی ویژه نوجوانان همراه با مباحث اعتقادی، شبهه‌شناسی و پذیرایی",
                    "schedule": "پنج‌شنبه‌ها ساعت ۱۷:۰۰",
                    "mentor_name": "حجت‌الاسلام کریمی",
                    "badge": "هفتگی",
                    "cover_image_url": "",
                    "action_label": "مشاهده رویدادها",
                    "action_url": "/events",
                    "is_active": True,
                    "order": 1,
                    "created_at": now,
                },
                {
                    "id": new_id("yth"),
                    "title": "لیگ ورزشی و اردوهای جهادی و تفریحی",
                    "category": "ورزشی و اردو",
                    "description": "مسابقات فوتسال، پینگ‌پنگ و اردوهای زیارتی-تفریحی ویژه اعضای کانون نوجوانان",
                    "schedule": "جمعه‌ها صبح",
                    "mentor_name": "برادر رضایی",
                    "badge": "ورزشی",
                    "cover_image_url": "",
                    "action_label": "ثبت‌نام اردو",
                    "action_url": "/events",
                    "is_active": True,
                    "order": 2,
                    "created_at": now,
                },
                {
                    "id": new_id("yth"),
                    "title": "تیم رسانه، تدوین و خبرنگاری نوجوانان",
                    "category": "مهارت‌آموزی",
                    "description": "آموزش رایگان عکاسی، تدوین موبایلی و تولید محتوا برای پوشش مراسمات مسجد",
                    "schedule": "شنبه‌ها ساعت ۱۸:۰۰",
                    "mentor_name": "تیم رسانه مسجد",
                    "badge": "مهارتی",
                    "cover_image_url": "",
                    "action_label": "اعلام آمادگی همکاری",
                    "action_url": "/contact",
                    "is_active": True,
                    "order": 3,
                    "created_at": now,
                },
            ]
        )

    # 10. Starter Daily Hadiths
    if db.hadiths.count_documents({}) == 0:
        db.hadiths.insert_many(
            [
                {
                    "id": new_id("had"),
                    "text_ar": "مَنْ أَصْلَحَ مَا بَيْنَهُ وَبَيْنَ اللَّهِ أَصْلَحَ اللَّهُ مَا بَيْنَهُ وَبَيْنَ النَّاسِ",
                    "text_fa": "هر کس رابطه خود را با خدا اصلاح کند، خداوند رابطه او را با مردم اصلاح می‌نماید.",
                    "source": "امیرالمؤمنین امام علی (ع) — نهج‌البلاغه، حکمت ۸۹",
                    "is_active": True,
                    "created_at": now,
                },
                {
                    "id": new_id("had"),
                    "text_ar": "اَلْمَسْجِدُ بَيْتُ كُلِّ تَقِيٍّ",
                    "text_fa": "مسجد خانه هر انسان پرهیزگار است.",
                    "source": "رسول اکرم (ص) — میزان‌الحکمه",
                    "is_active": True,
                    "created_at": now,
                },
            ]
        )

    # 11. Starter Basij Programs (پایگاه مقاومت بسیج مسجد)
    if db.basij_programs.count_documents({}) == 0:
        db.basij_programs.insert_many(
            [
                {
                    "id": new_id("bsj"),
                    "title": "حلقه‌های تربیتی و معرفتی صالحین",
                    "category": "حلقه صالحین",
                    "description": "نشست‌های هفتگی معرفتی، شبهه‌زدایی و تربیتی در رده‌های نوجوانان و جوانان",
                    "schedule": "پنج‌شنبه‌ها بعد از نماز مغرب",
                    "coordinator_name": "سرگروه صالحین پایگاه",
                    "badge": "تربیتی",
                    "cover_image_url": "",
                    "action_label": "اعلام آمادگی عضویت",
                    "action_url": "",
                    "linked_event_slug": "",
                    "is_active": True,
                    "order": 1,
                    "created_at": now,
                },
                {
                    "id": new_id("bsj"),
                    "title": "گروه جهادی، کمک مومنانه و خدمات محله",
                    "category": "جهادی و محرومیت‌زدایی",
                    "description": "تهیه و توزیع بسته‌های معیشتی، مرمت منازل نیازمندان و خدمات اجتماعی محله",
                    "schedule": "فعال در مناسبت‌ها و جمعه‌ها",
                    "coordinator_name": "مسئول جهادی پایگاه",
                    "badge": "جهادی",
                    "cover_image_url": "",
                    "action_label": "ثبت آمادگی جهادی",
                    "action_url": "",
                    "linked_event_slug": "",
                    "is_active": True,
                    "order": 2,
                    "created_at": now,
                },
                {
                    "id": new_id("bsj"),
                    "title": "باشگاه ورزشی، فوتسال و کوهپیمایی بسیج",
                    "category": "ورزشی و اردو",
                    "description": "مسابقات فوتسال محلات، کوهپیمایی صبحگاهی و اردوهای زیارتی-تفریحی (راهیان نور و مشهد)",
                    "schedule": "جمعه‌ها ساعت ۷:۰۰ صبح",
                    "coordinator_name": "مسئول تربیت بدنی پایگاه",
                    "badge": "ورزشی",
                    "cover_image_url": "",
                    "action_label": "پیوستن به تیم ورزشی",
                    "action_url": "",
                    "linked_event_slug": "",
                    "is_active": True,
                    "order": 3,
                    "created_at": now,
                },
                {
                    "id": new_id("bsj"),
                    "title": "پایگاه علمی، تقویتی و مهارت‌آموزی",
                    "category": "علمی و مهارتی",
                    "description": "کلاس‌های تقویتی دروس دانش‌آموزان، مشاوره کنکور و کارگاه‌های مهارت‌آموزی",
                    "schedule": "روزهای زوج عصر",
                    "coordinator_name": "معاونت علمی پایگاه",
                    "badge": "علمی",
                    "cover_image_url": "",
                    "action_label": "ثبت‌نام متقاضیان",
                    "action_url": "",
                    "linked_event_slug": "",
                    "is_active": True,
                    "order": 4,
                    "created_at": now,
                },
            ]
        )
