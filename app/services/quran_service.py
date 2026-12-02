"""Quran reader service with MongoDB caching and offline fallback for key Surahs."""

from typing import Any, Dict, List
import httpx
from pymongo.database import Database

from app.core.security import utc_now

OFFLINE_SURAHS_META: List[Dict[str, Any]] = [
    {"number": 1, "name": "الفاتحة", "persianName": "حمد (فاتحه)", "ayahCount": 7, "revelationType": "مکی"},
    {"number": 2, "name": "البقرة", "persianName": "بقره", "ayahCount": 286, "revelationType": "مدنی"},
    {"number": 18, "name": "الكهف", "persianName": "کهف", "ayahCount": 110, "revelationType": "مکی"},
    {"number": 36, "name": "يس", "persianName": "یس", "ayahCount": 83, "revelationType": "مکی"},
    {"number": 55, "name": "الرحمن", "persianName": "الرحمن", "ayahCount": 78, "revelationType": "مدنی"},
    {"number": 56, "name": "الواقعة", "persianName": "واقعه", "ayahCount": 96, "revelationType": "مکی"},
    {"number": 67, "name": "الملك", "persianName": "ملک", "ayahCount": 30, "revelationType": "مکی"},
    {"number": 78, "name": "النبأ", "persianName": "نبأ", "ayahCount": 40, "revelationType": "مکی"},
    {"number": 93, "name": "الضحى", "persianName": "ضحی", "ayahCount": 11, "revelationType": "مکی"},
    {"number": 94, "name": "الشرح", "persianName": "انشراح", "ayahCount": 8, "revelationType": "مکی"},
    {"number": 97, "name": "القدر", "persianName": "قدر", "ayahCount": 5, "revelationType": "مکی"},
    {"number": 103, "name": "العصر", "persianName": "عصر", "ayahCount": 3, "revelationType": "مکی"},
    {"number": 108, "name": "الكوثر", "persianName": "کوثر", "ayahCount": 3, "revelationType": "مکی"},
    {"number": 109, "name": "الكافرون", "persianName": "کافرون", "ayahCount": 6, "revelationType": "مکی"},
    {"number": 110, "name": "النصر", "persianName": "نصر", "ayahCount": 3, "revelationType": "مدنی"},
    {"number": 112, "name": "الإخلاص", "persianName": "توحید (اخلاص)", "ayahCount": 4, "revelationType": "مکی"},
    {"number": 113, "name": "الفلق", "persianName": "فلق", "ayahCount": 5, "revelationType": "مکی"},
    {"number": 114, "name": "الناس", "persianName": "ناس", "ayahCount": 6, "revelationType": "مکی"},
]

OFFLINE_SURAH_CONTENT: Dict[int, Dict[str, Any]] = {
    1: {
        "number": 1,
        "name": "سورة الفاتحة",
        "persianName": "حمد (فاتحه)",
        "ayahs": [
            {"numberInSurah": 1, "arabic": "بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ", "translation": "به نام خداوند بخشنده بخشایشگر", "audio": ""},
            {"numberInSurah": 2, "arabic": "الْحَمْدُ لِلَّهِ رَبِّ الْعَالَمِينَ", "translation": "ستایش مخصوص خداوندی است که پروردگار جهانیان است", "audio": ""},
            {"numberInSurah": 3, "arabic": "الرَّحْمَٰنِ الرَّحِيمِ", "translation": "(خداوندی که) بخشنده و بخشایشگر است", "audio": ""},
            {"numberInSurah": 4, "arabic": "مَالِكِ يَوْمِ الدِّينِ", "translation": "(و) مالک روز جزاست", "audio": ""},
            {"numberInSurah": 5, "arabic": "إِيَّاكَ نَعْبُدُ وَإِيَّاكَ نَسْتَعِينُ", "translation": "(پروردگارا!) تنها تو را می‌پرستیم و تنها از تو یاری می‌جوییم", "audio": ""},
            {"numberInSurah": 6, "arabic": "اهْدِنَا الصِّرَاطَ الْمُسْتَقِيمَ", "translation": "ما را به راه راست هدایت کن", "audio": ""},
            {"numberInSurah": 7, "arabic": "صِرَاطَ الَّذِينَ أَنْعَمْتَ عَلَيْهِمْ غَيْرِ الْمَغْضُوبِ عَلَيْهِمْ وَلَا الضَّالِّينَ", "translation": "راه کسانی که آنان را مشمول نعمت خود ساختی؛ نه کسانی که بر آنان غضب کرده‌ای و نه گمراهان", "audio": ""},
        ],
    },
    97: {
        "number": 97,
        "name": "سورة القدر",
        "persianName": "قدر",
        "ayahs": [
            {"numberInSurah": 1, "arabic": "بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ إِنَّا أَنزَلْنَاهُ فِي لَيْلَةِ الْقَدْرِ", "translation": "ما آن (قرآن) را در شب قدر نازل کردیم", "audio": ""},
            {"numberInSurah": 2, "arabic": "وَمَا أَدْرَاكَ مَا لَيْلَةُ الْقَدْرِ", "translation": "و تو چه می‌دانی شب قدر چیست؟!", "audio": ""},
            {"numberInSurah": 3, "arabic": "لَيْلَةُ الْقَدْرِ خَيْرٌ مِّنْ أَلْفِ شَهْرٍ", "translation": "شب قدر بهتر از هزار ماه است!", "audio": ""},
            {"numberInSurah": 4, "arabic": "تَنَزَّلُ الْمَلَائِكَةُ وَالرُّوحُ فِيهَا بِإِذْنِ رَبِّهِم مِّن كُلِّ أَمْرٍ", "translation": "فرشتگان و روح در آن شب به اذن پروردگارشان برای (تقدیر) هر کاری نازل می‌شوند", "audio": ""},
            {"numberInSurah": 5, "arabic": "سَلَامٌ هِيَ حَتَّىٰ مَطْلَعِ الْفَجْرِ", "translation": "شبی است سرشار از سلامت (و برکت و رحمت) تا طلوع سپیده!", "audio": ""},
        ],
    },
    112: {
        "number": 112,
        "name": "سورة الإخلاص",
        "persianName": "توحید (اخلاص)",
        "ayahs": [
            {"numberInSurah": 1, "arabic": "بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ قُلْ هُوَ اللَّهُ أَحَدٌ", "translation": "بگو: اوست خدای یکتا و یگانه", "audio": ""},
            {"numberInSurah": 2, "arabic": "اللَّهُ الصَّمَدُ", "translation": "خداوندی که همه نیازمندان قصد او می‌کنند (و بی‌نیاز مطلق است)", "audio": ""},
            {"numberInSurah": 3, "arabic": "لَمْ يَلِدْ وَلَمْ يُولَدْ", "translation": "(هرگز) نزاد، و زاده نشد", "audio": ""},
            {"numberInSurah": 4, "arabic": "وَلَمْ يَكُن لَّهُ كُفُوًا أَحَدٌ", "translation": "و برای او هیچ‌گاه شبیه و همتایی نبوده است", "audio": ""},
        ],
    },
}


def list_surahs_meta(db: Database) -> List[Dict[str, Any]]:
    cached = db.quran_cache.find_one({"key": "surahs_index"})
    if cached and cached.get("items"):
        return cached["items"]

    try:
        with httpx.Client(timeout=6.0) as client:
            resp = client.get("https://api.alquran.cloud/v1/surah")
            if resp.status_code == 200:
                raw_list = resp.json().get("data", [])
                if raw_list:
                    items = [
                        {
                            "number": int(s["number"]),
                            "name": s["name"],
                            "persianName": s["name"].replace("سُورَةُ ", ""),
                            "ayahCount": int(s["numberOfAyahs"]),
                            "revelationType": "مکی" if s.get("revelationType") == "Meccan" else "مدنی",
                        }
                        for s in raw_list
                    ]
                    db.quran_cache.update_one(
                        {"key": "surahs_index"},
                        {"$set": {"key": "surahs_index", "items": items, "updated_at": utc_now().isoformat()}},
                        upsert=True,
                    )
                    return items
    except Exception:
        pass

    return OFFLINE_SURAHS_META


ALLOWED_RECITERS = {
    "ar.alafasy",
    "ar.abdulbasitmurattal",
    "ar.minshawi",
    "ar.husary",
    "ar.parhizgar",
    "ar.mahermuaiqly",
}


def get_surah_with_translation(
    db: Database,
    surah_number: int,
    translation_edition: str = "fa.makarem",
    reciter: str = "ar.alafasy",
) -> Dict[str, Any]:
    selected_reciter = reciter if reciter in ALLOWED_RECITERS else "ar.alafasy"
    cache_key = f"surah_{surah_number}_{translation_edition}_{selected_reciter}"
    cached = db.quran_cache.find_one({"key": cache_key})
    if cached and cached.get("data"):
        return cached["data"]

    try:
        url = f"https://api.alquran.cloud/v1/surah/{surah_number}/editions/quran-uthmani,{translation_edition},{selected_reciter}"
        with httpx.Client(timeout=8.0) as client:
            resp = client.get(url)
            if resp.status_code == 200:
                editions = resp.json().get("data", [])
                if len(editions) >= 2:
                    ar_ed = editions[0]
                    fa_ed = editions[1]
                    aud_ed = editions[2] if len(editions) >= 3 else None
                    ayahs = []
                    for i, ay in enumerate(ar_ed.get("ayahs", [])):
                        fa_text = fa_ed["ayahs"][i]["text"] if i < len(fa_ed.get("ayahs", [])) else ""
                        aud_url = (
                            aud_ed["ayahs"][i].get("audio", "")
                            if aud_ed and i < len(aud_ed.get("ayahs", []))
                            else ""
                        )
                        ayahs.append(
                            {
                                "numberInSurah": int(ay["numberInSurah"]),
                                "arabic": ay["text"],
                                "translation": fa_text,
                                "audio": aud_url,
                            }
                        )
                    payload = {
                        "number": surah_number,
                        "name": ar_ed.get("name", f"سوره {surah_number}"),
                        "persianName": ar_ed.get("name", "").replace("سُورَةُ ", ""),
                        "translationEdition": translation_edition,
                        "ayahs": ayahs,
                    }
                    db.quran_cache.update_one(
                        {"key": cache_key},
                        {"$set": {"key": cache_key, "data": payload, "updated_at": utc_now().isoformat()}},
                        upsert=True,
                    )
                    return payload
    except Exception:
        pass

    fallback = OFFLINE_SURAH_CONTENT.get(surah_number) or OFFLINE_SURAH_CONTENT[1]
    return {**fallback, "translationEdition": translation_edition}
