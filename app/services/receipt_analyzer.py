"""Lightweight, zero-AI heuristic receipt analyzer and duplicate detector using Pillow."""

import hashlib
import io
from typing import Any, Dict, List
from PIL import Image, ImageStat
from pymongo.database import Database

SUSPICIOUS_SOFTWARE_TOKENS = (
    "photoshop",
    "picsart",
    "snapseed",
    "gimp",
    "canva",
    "lightroom",
    "pixelmator",
    "corel",
    "paint.net",
)


def _get_pixels(img: Image.Image) -> List[int]:
    if hasattr(img, "get_flattened_data"):
        return list(img.get_flattened_data())
    return list(img.getdata())


def _compute_dhash(img: Image.Image, hash_size: int = 8) -> str:
    """Compute 64-bit difference hash (dHash) for near-duplicate receipt detection."""
    gray = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    pixels = _get_pixels(gray)
    bits: List[str] = []
    width = hash_size + 1
    for row in range(hash_size):
        offset = row * width
        for col in range(hash_size):
            bits.append("1" if pixels[offset + col] > pixels[offset + col + 1] else "0")
    return f"{int(''.join(bits), 2):016x}"


def _hamming_distance_hex(hex_a: str, hex_b: str) -> int:
    try:
        return (int(hex_a, 16) ^ int(hex_b, 16)).bit_count()
    except Exception:
        return 64


def _measure_text_edge_density(img: Image.Image) -> float:
    """
    Lightweight proxy for printed/screen text structure:
    measures fraction of sampled horizontal & vertical pixel steps with sharp contrast (>= 24).
    Real bank receipts & screenshots typically score > 0.035; flat/blank images score near 0.
    """
    sample = img.convert("L").resize((160, 160), Image.Resampling.BILINEAR)
    px = _get_pixels(sample)
    w, h = 160, 160
    edges = 0
    total = 0
    for y in range(h - 1):
        row = y * w
        for x in range(w - 1):
            cur = px[row + x]
            if abs(cur - px[row + x + 1]) >= 24 or abs(cur - px[row + w + x]) >= 24:
                edges += 1
            total += 1
    return round(edges / max(total, 1), 4)


def analyze_receipt_image(db: Database, raw_bytes: bytes) -> Dict[str, Any]:
    """
    Gentle Persian-bank-friendly receipt verification.
    Iranian banking apps and card-to-card receipts share common visual templates and users
    frequently crop screenshots, so perceptual dHash & aspect checks must NOT penalize users.
    We only block corrupted/non-image files or exact SHA-256 duplicates, and only flag
    truly blank/tiny stubs (< 120px or < 1KB or uniform solid fill) for review.
    """
    warnings: List[str] = []
    risk_score = 0

    if len(raw_bytes) < 1024:
        warnings.append("حجم فایل تصویر بسیار کوچک است و لطفاً برای بررسی مجدد عکس واضح‌تری ارسال کنید.")
        risk_score += 45

    try:
        with Image.open(io.BytesIO(raw_bytes)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(raw_bytes)) as img:
            width, height = img.size
            img_format = (img.format or "").upper()
            dhash = _compute_dhash(img)
            gray_stat = ImageStat.Stat(img.convert("L"))
            stddev = float(gray_stat.stddev[0]) if gray_stat.stddev else 0.0
            edge_density = _measure_text_edge_density(img)
    except Exception:
        return {
            "is_valid_image": False,
            "duplicate_type": None,
            "risk_score": 100,
            "auto_approved": False,
            "warnings": ["فایل ارسال‌شده یک تصویر معتبر نیست."],
            "sha256": hashlib.sha256(raw_bytes).hexdigest(),
            "dhash": "",
            "width": 0,
            "height": 0,
            "edge_density": 0.0,
        }

    sha256 = hashlib.sha256(raw_bytes).hexdigest()

    # 1. Exact duplicate receipt check (replay of identical file bytes)
    if db.payments.find_one({"receipt_sha256": sha256, "status": {"$in": ["paid", "pending_review"]}}):
        return {
            "is_valid_image": True,
            "duplicate_type": "exact",
            "risk_score": 100,
            "auto_approved": False,
            "warnings": ["این تصویر فیش دقیقاً عیناً قبلاً در سامانه ثبت شده است."],
            "sha256": sha256,
            "dhash": dhash,
            "width": width,
            "height": height,
            "edge_density": edge_density,
        }

    # 2. Gentle integrity sanity check (only flag tiny or near-blank/solid files)
    if width < 120 or height < 120:
        warnings.append("ابعاد تصویر فیش بسیار کوچک است و نیاز به بررسی مدیر دارد.")
        risk_score += 45

    if stddev < 5.0:
        warnings.append("تصویر تقریباً یکدست و بدون جزئیات فیش بانکی است.")
        risk_score += 45

    # Informational note only (does NOT block auto-approval for shared bank UI themes)
    recent_hashes = db.payments.find(
        {"receipt_dhash": {"$exists": True, "$ne": ""}, "status": {"$in": ["paid", "pending_review"]}},
        {"receipt_dhash": 1},
    ).limit(100)
    for row in recent_hashes:
        if _hamming_distance_hex(dhash, row.get("receipt_dhash", "")) <= 2:
            warnings.append("قالب ظاهری تصویر مشابه فیش‌های قبلی است (به صورت خودکار تایید شد).")
            break

    risk_score = min(risk_score, 100)
    return {
        "is_valid_image": True,
        "duplicate_type": None,
        "risk_score": risk_score,
        "auto_approved": risk_score < 40,
        "warnings": warnings,
        "sha256": sha256,
        "dhash": dhash,
        "width": width,
        "height": height,
        "format": img_format,
        "edge_density": edge_density,
    }
