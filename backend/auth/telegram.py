from time import time

from aiogram.utils.web_app import safe_parse_webapp_init_data
from fastapi import HTTPException

from backend.database import environment


def verified_telegram_id(init_data: str) -> int:
    token = environment().get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise HTTPException(500, "Telegram authentication is not configured")
    try:
        data = safe_parse_webapp_init_data(token, init_data)
        age = time() - data.auth_date.timestamp()
        if not -300 <= age <= 86400:
            raise ValueError
        if data.user is None or not 0 < data.user.id <= 2**63 - 1:
            raise ValueError
    except (ValueError, TypeError, OverflowError):
        raise HTTPException(401, "INVALID_TELEGRAM_DATA") from None
    return data.user.id
