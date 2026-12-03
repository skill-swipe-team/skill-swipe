from time import time

import jwt
from fastapi import HTTPException

from backend.database import environment


def secret_key() -> str:
    settings = environment()
    key = settings.get("JWT_SECRET_KEY")
    if not key or len(key.encode()) < 32 or key == settings.get("TELEGRAM_BOT_TOKEN"):
        raise HTTPException(
            500, "Configure an independent JWT_SECRET_KEY of at least 32 bytes"
        )
    return key


def issue_token(user_id: int) -> tuple[str, int]:
    try:
        ttl = int(environment().get("JWT_ACCESS_TOKEN_EXPIRE_MINUTES") or "60") * 60
        if ttl <= 0:
            raise ValueError
    except ValueError:
        raise HTTPException(500, "Invalid JWT_ACCESS_TOKEN_EXPIRE_MINUTES") from None
    now = int(time())
    return jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + ttl},
        secret_key(),
        algorithm="HS256",
    ), ttl


def unauthorized() -> HTTPException:
    return HTTPException(
        401, "INVALID_ACCESS_TOKEN", headers={"WWW-Authenticate": "Bearer"}
    )


def verify_token(token: str) -> int:
    try:
        claims = jwt.decode(
            token,
            secret_key(),
            algorithms=["HS256"],
            options={"require": ["sub", "iat", "exp"]},
        )
        subject = int(claims["sub"])
        if not 0 < subject <= 2**63 - 1:
            raise ValueError
    except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError):
        raise unauthorized() from None
    return subject
