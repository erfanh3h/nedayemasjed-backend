"""Quran reader service with MongoDB caching and offline fallback for key Surahs."""

from typing import Any, Dict, List
import json
from pathlib import Path
import re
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


def _normalize_audio_url(url: str) -> str:
    if url and "/audio/128/" in url:
        return url.replace("/audio/128/", "/audio/64/")
    return url or ""


def _makarem_audio_url(surah_num: int, ayah_in_surah: int) -> str:
    return f"https://everyayah.com/data/translations/Makarem_Kabiri_16Kbps/{surah_num:03d}{ayah_in_surah:03d}.mp3"


def _bismillah_audio_url(reciter: str) -> str:
    if reciter == "ar.minshawi":
        return "https://cdn.islamic.network/quran/audio/128/ar.minshawi/1.mp3"
    if reciter == "ar.parhizgar":
        return "https://cdn.islamic.network/quran/audio/48/ar.parhizgar/1.mp3"
    return f"https://cdn.islamic.network/quran/audio/64/{reciter}/1.mp3"


def get_surah_with_translation(
    db: Database,
    surah_number: int,
    translation_edition: str = "fa.makarem",
    reciter: str = "ar.alafasy",
) -> Dict[str, Any]:
    translation_edition = "fa.makarem"
    selected_reciter = reciter if reciter in ALLOWED_RECITERS else "ar.alafasy"
    cache_key = f"surah_{surah_number}_{translation_edition}_{selected_reciter}_v2_64"
    cached = db.quran_cache.find_one({"key": cache_key})
    if cached and cached.get("data"):
        data = dict(cached["data"])
        if surah_number not in (1, 9):
            data.setdefault("bismillahAudio", _bismillah_audio_url(selected_reciter))
            data.setdefault("bismillahTranslationAudio", _makarem_audio_url(1, 1))
        return data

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
                        aud_url = _normalize_audio_url(
                            aud_ed["ayahs"][i].get("audio", "")
                            if aud_ed and i < len(aud_ed.get("ayahs", []))
                            else ""
                        )
                        ayah_num = int(ay["numberInSurah"])
                        ayahs.append(
                            {
                                "numberInSurah": ayah_num,
                                "arabic": ay["text"],
                                "translation": fa_text,
                                "audio": aud_url,
                                "translationAudio": _makarem_audio_url(surah_number, ayah_num),
                            }
                        )
                    payload = {
                        "number": surah_number,
                        "name": ar_ed.get("name", f"سوره {surah_number}"),
                        "persianName": ar_ed.get("name", "").replace("سُورَةُ ", ""),
                        "translationEdition": translation_edition,
                        "bismillahAudio": _bismillah_audio_url(selected_reciter) if surah_number not in (1, 9) else "",
                        "bismillahTranslationAudio": _makarem_audio_url(1, 1) if surah_number not in (1, 9) else "",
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
    fb_num = int(fallback.get("number", surah_number))
    return {
        **fallback,
        "translationEdition": translation_edition,
        "ayahs": [
            {**a, "translationAudio": _makarem_audio_url(fb_num, int(a["numberInSurah"]))}
            for a in fallback["ayahs"]
        ],
    }


def get_page_with_translation(
    db: Database,
    page_number: int,
    translation_edition: str = "fa.makarem",
    reciter: str = "ar.alafasy",
) -> Dict[str, Any]:
    translation_edition = "fa.makarem"
    selected_reciter = reciter if reciter in ALLOWED_RECITERS else "ar.alafasy"
    cache_key = f"page_{page_number}_{translation_edition}_{selected_reciter}_v2_64"
    cached = db.quran_cache.find_one({"key": cache_key})
    if cached and cached.get("data"):
        return cached["data"]

    try:
        base = f"https://api.alquran.cloud/v1/page/{page_number}"
        with httpx.Client(timeout=10.0) as client:
            r_ar = client.get(f"{base}/quran-uthmani")
            r_fa = client.get(f"{base}/{translation_edition}")
            r_aud = client.get(f"{base}/{selected_reciter}")
            if r_ar.status_code == 200:
                ar_ayahs = r_ar.json().get("data", {}).get("ayahs", [])
                fa_ayahs = r_fa.json().get("data", {}).get("ayahs", []) if r_fa.status_code == 200 else []
                aud_ayahs = r_aud.json().get("data", {}).get("ayahs", []) if r_aud.status_code == 200 else []
                ayahs = []
                surah_names = []
                seen_surahs = set()
                juz_num = 1
                for i, ay in enumerate(ar_ayahs):
                    surah_info = ay.get("surah") or {}
                    surah_num = int(surah_info.get("number", 1))
                    surah_name = surah_info.get("name", f"سوره {surah_num}")
                    if surah_num not in seen_surahs:
                        seen_surahs.add(surah_num)
                        surah_names.append(surah_name.replace("سُورَةُ ", ""))
                    if i == 0:
                        juz_num = int(ay.get("juz", 1))
                    fa_text = fa_ayahs[i].get("text", "") if i < len(fa_ayahs) else ""
                    aud_url = _normalize_audio_url(
                        aud_ayahs[i].get("audio", "") if i < len(aud_ayahs) else ""
                    )
                    ayah_num = int(ay["numberInSurah"])
                    ayahs.append(
                        {
                            "number": int(ay.get("number", i + 1)),
                            "numberInSurah": ayah_num,
                            "surahNumber": surah_num,
                            "surahName": surah_name,
                            "juz": int(ay.get("juz", juz_num)),
                            "arabic": ay["text"],
                            "translation": fa_text,
                            "audio": aud_url,
                            "translationAudio": _makarem_audio_url(surah_num, ayah_num),
                        }
                    )
                payload = {
                    "page": page_number,
                    "juz": juz_num,
                    "surahNames": surah_names,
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

    fallback = OFFLINE_SURAH_CONTENT[1]
    return {
        "page": page_number,
        "juz": 1,
        "surahNames": [fallback["persianName"]],
        "translationEdition": translation_edition,
        "ayahs": [
            {
                **a,
                "surahNumber": 1,
                "surahName": fallback["name"],
                "juz": 1,
                "translationAudio": _makarem_audio_url(1, int(a["numberInSurah"])),
            }
            for a in fallback["ayahs"]
        ],
    }


SAHIFA_SOURCE_URL = "https://www.duas.org/mobile/sahifa-sajjadia-index.html"

SAHIFA_DEFAULT_AUDIOS: Dict[str, str] = {
    "1": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-01praiseofgod.mp3",
    "2": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-02blessingsuponprophet.mp3",
    "3": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-03bearersofthrone.mp3",
    "4": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-04blessingsonfollowers.mp3",
    "5": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-05himselfguardianship.mp3",
    "6": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-06morneve.mp3",
    "7": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-07worrisometask.mp3",
    "8": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-08refugehatefulthings.mp3",
    "9": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-09forgiveness.mp3",
    "10": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-10asylum.mp3",
    "11": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-11goodoutcomes.mp3",
    "12": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-12confessionrepentance.mp3",
    "13": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-13seekingneeds.mp3",
    "14": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-14hostility.mp3",
    "15": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-15health.mp3",
    "16": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-16pardon.mp3",
    "17": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-17refugesatan.mp3",
    "18": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-18requestgranted.mp3",
    "19": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-19water.mp3",
    "20": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-20makaremakhlaq.mp3",
    "21": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-21sorrow.mp3",
    "22": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-22hardship.mp3",
    "23": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-23afiyatwellbeing.mp3",
    "24": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-24parents.mp3",
    "25": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-25children.mp3",
    "26": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-26neighbors.mp3",
    "27": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-27frontiers.mp3",
    "28": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-28protection.mp3",
    "29": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-29provision.mp3",
    "30": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-30debts.mp3",
    "31": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-31tawbarepentance.mp3",
    "32": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-32nightprayer.mp3",
    "33": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-33askingbest.mp3",
    "34": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-34afflictedsin.mp3",
    "35": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-35contentment.mp3",
    "36": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-36thunder.mp3",
    "37": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-37thanks.mp3",
    "38": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-38pardon.mp3",
    "39": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-39pardonmercy.mp3",
    "40": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-40death.mp3",
    "41": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-41protection.mp3",
    "42": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-42qurancomplete.mp3",
    "43": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-43moonsighting.mp3",
    "44": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-44ramadhanbegin.mp3",
    "45": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-45ramadhanfarewell.mp3",
    "46": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-46fitrfriday.mp3",
    "47": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-47arafa.mp3",
    "48": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-48zuhafriday.mp3",
    "49": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-49enemies.mp3",
    "50": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-50fear.mp3",
    "51": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-51pleading.mp3",
    "52": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-52imploring.mp3",
    "53": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-53abasing.mp3",
    "54": "https://mp3.duas.org/Sahifa%20Sajjadia/sahifasajjadia-54worries.mp3",
}


def get_sahifa_audios(db: Database) -> Dict[str, Any]:
    cached = db.quran_cache.find_one({"key": "sahifa_audios"})
    if cached and isinstance(cached.get("items"), dict) and cached["items"]:
        return {
            "items": cached["items"],
            "count": len(cached["items"]),
            "source": cached.get("source", SAHIFA_SOURCE_URL),
            "updated_at": cached.get("updated_at"),
        }
    return {
        "items": SAHIFA_DEFAULT_AUDIOS,
        "count": len(SAHIFA_DEFAULT_AUDIOS),
        "source": SAHIFA_SOURCE_URL,
        "updated_at": None,
    }


def sync_sahifa_audios(db: Database) -> Dict[str, Any]:
    merged: Dict[str, str] = dict(SAHIFA_DEFAULT_AUDIOS)
    synced_remote = False
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(SAHIFA_SOURCE_URL)
            if resp.status_code == 200:
                matches = re.findall(
                    r"https?://[^\"'\s>]*sahifasajjadia-(\d{2})[^\"'\s>]*\.mp3",
                    resp.text,
                    re.IGNORECASE,
                )
                # Also extract full URLs
                full_urls = re.findall(
                    r"(https?://[^\"'\s>]*sahifasajjadia-(\d{2})[^\"'\s>]*\.mp3)",
                    resp.text,
                    re.IGNORECASE,
                )
                if full_urls:
                    for url, num_str in full_urls:
                        merged[str(int(num_str))] = url
                    synced_remote = True
                elif matches:
                    synced_remote = True
    except Exception:
        pass

    now_iso = utc_now().isoformat()
    db.quran_cache.update_one(
        {"key": "sahifa_audios"},
        {
            "$set": {
                "key": "sahifa_audios",
                "items": merged,
                "source": SAHIFA_SOURCE_URL,
                "synced_remote": synced_remote,
                "updated_at": now_iso,
            }
        },
        upsert=True,
    )
    return {
        "items": merged,
        "count": len(merged),
        "synced_remote": synced_remote,
        "source": SAHIFA_SOURCE_URL,
        "updated_at": now_iso,
    }


SAHIFA_FULL_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "sahifa_full_data.json"


def _load_sahifa_full_json() -> List[Dict[str, Any]]:
    if not SAHIFA_FULL_DATA_PATH.exists():
        return []
    return json.loads(SAHIFA_FULL_DATA_PATH.read_text(encoding="utf-8"))


def _fetch_remote_sahifa_audios() -> Dict[str, str]:
    merged: Dict[str, str] = dict(SAHIFA_DEFAULT_AUDIOS)
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(SAHIFA_SOURCE_URL)
            if resp.status_code == 200:
                full_urls = re.findall(
                    r"(https?://[^\"'\s>]*sahifasajjadia-(\d{2})[^\"'\s>]*\.mp3)",
                    resp.text,
                    re.IGNORECASE,
                )
                for url, num_str in full_urls:
                    merged[str(int(num_str))] = url
    except Exception:
        pass
    return merged


def ensure_sahifa_duas_seeded(db: Database) -> None:
    if db.sahifa_duas.count_documents({}) > 0:
        return
    items = _load_sahifa_full_json()
    if not items:
        return
    now_iso = utc_now().isoformat()
    for entry in items:
        num = int(entry["number"])
        db.sahifa_duas.update_one(
            {"number": num},
            {
                "$set": {
                    "id": num,
                    "number": num,
                    "audio_url": SAHIFA_DEFAULT_AUDIOS.get(str(num), ""),
                    "verses": entry.get("verses", []),
                    "updated_at": now_iso,
                }
            },
            upsert=True,
        )


def sync_sahifa_duas(db: Database) -> Dict[str, Any]:
    items = _load_sahifa_full_json()
    audio_map = _fetch_remote_sahifa_audios()
    now_iso = utc_now().isoformat()

    for entry in items:
        num = int(entry["number"])
        db.sahifa_duas.update_one(
            {"number": num},
            {
                "$set": {
                    "id": num,
                    "number": num,
                    "audio_url": audio_map.get(str(num), ""),
                    "verses": entry.get("verses", []),
                    "updated_at": now_iso,
                }
            },
            upsert=True,
        )

    return {
        "count": len(items),
        "updated_at": now_iso,
    }


def get_sahifa_dua(db: Database, dua_number: int) -> Dict[str, Any]:
    doc = db.sahifa_duas.find_one({"number": dua_number}, {"_id": 0})
    if not doc:
        sync_sahifa_duas(db)
        doc = db.sahifa_duas.find_one({"number": dua_number}, {"_id": 0})
    if not doc:
        return {
            "id": dua_number,
            "number": dua_number,
            "audio_url": SAHIFA_DEFAULT_AUDIOS.get(str(dua_number), ""),
            "verses": [],
        }
    return doc
