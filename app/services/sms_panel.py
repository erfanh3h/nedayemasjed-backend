"""SMS / OTP service modeled after kafehfekrserver SMSPanel with constant 1234 fallback."""

import random
from datetime import timedelta
from typing import Any, Dict
import httpx
from fastapi import HTTPException, status
from pymongo.database import Database

from app.core.security import utc_now

PERSIAN_TO_EN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
DEFAULT_SANDBOX_OTP = "1234"
OTP_TTL_MINUTES = 5


def clean_otp_code(code: str) -> str:
    return (code or "").translate(PERSIAN_TO_EN_DIGITS).strip()


class SMSPanel:
    """OTP manager backed by MongoDB TTL collection (no Redis, works across workers)."""

    @staticmethod
    def send_code_to_user(db: Database, mobile: str, features: Dict[str, Any]) -> Dict[str, Any]:
        now = utc_now()
        provider = features.get("sms_provider", "sandbox")
        api_key = (features.get("sms_api_key") or "").strip()
        pattern_code = (features.get("sms_pattern_code") or "").strip()
        originator = (features.get("sms_originator") or "+983000505").strip()

        # Until SMS panel is configured, always use constant "1234" (per user specification)
        is_configured_live = provider == "ippanel" and bool(api_key) and bool(pattern_code)
        code = f"{random.randint(1000, 9999)}" if is_configured_live else DEFAULT_SANDBOX_OTP

        db.otp_codes.delete_many({"mobile": mobile})
        db.otp_codes.insert_one(
            {
                "mobile": mobile,
                "code": code,
                "created_at": now,
                "expires_at": now + timedelta(minutes=OTP_TTL_MINUTES),
                "attempts": 0,
            }
        )

        if is_configured_live:
            try:
                with httpx.Client(timeout=8.0) as client:
                    client.post(
                        "https://api2.ippanel.com/api/v1/sms/pattern/normal/send",
                        headers={"apikey": api_key, "Content-Type": "application/json"},
                        json={
                            "code": pattern_code,
                            "sender": originator,
                            "recipient": mobile,
                            "variable": {"c": code},
                        },
                    )
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="خطا در ارتباط با پنل پیامک.",
                ) from exc

        resp: Dict[str, Any] = {
            "sent": True,
            "mobile": mobile,
            "expires_in_seconds": OTP_TTL_MINUTES * 60,
            "provider": provider if is_configured_live else "sandbox",
        }
        if not is_configured_live:
            resp["sandbox_code"] = DEFAULT_SANDBOX_OTP
        return resp

    @staticmethod
    def check_code(db: Database, mobile: str, code: str) -> None:
        code_clean = clean_otp_code(code)
        if not code_clean:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="کد تایید الزامی است.",
            )

        now = utc_now()
        otp_doc = db.otp_codes.find_one({"mobile": mobile})
        if not otp_doc or otp_doc["expires_at"] < now:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="کد تأیید وارد شده اشتباه یا منقضی شده است.",
            )
        if otp_doc.get("attempts", 0) >= 5:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="تعداد تلاش‌های ناموفق بیش از حد مجاز است.",
            )
        if otp_doc["code"] != code_clean:
            db.otp_codes.update_one({"_id": otp_doc["_id"]}, {"$inc": {"attempts": 1}})
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="کد تأیید وارد شده اشتباه یا منقضی شده است.",
            )

        db.otp_codes.delete_many({"mobile": mobile})
