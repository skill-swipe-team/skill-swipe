from typing import Annotated, Literal

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, SecretStr

from backend.auth.dependencies import Connection, get_current_user
from backend.auth.jwt import issue_token
from backend.auth.telegram import verified_telegram_id
from backend.repositories.users import get_user

router = APIRouter(prefix="/api/v1")


class TelegramLogin(BaseModel):
    init_data: SecretStr


class UserSummary(BaseModel):
    id: int
    username: str | None
    active_mode: Literal["expert", "owner"] | None


class CurrentUser(UserSummary):
    telegram_id: int


class LoginResult(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserSummary


@router.post("/auth/telegram")
async def login(
    body: TelegramLogin, connection: Connection, response: Response
) -> LoginResult:
    telegram_id = verified_telegram_id(body.init_data.get_secret_value())
    user = await get_user(connection, telegram_id)
    if user is None:
        raise HTTPException(403, "REGISTRATION_REQUIRED")
    if user["consent_at"] is None:
        raise HTTPException(403, "CONSENT_REQUIRED")
    access_token, ttl = issue_token(user["id"])
    response.headers["Cache-Control"] = "no-store"
    return LoginResult(
        access_token=access_token, expires_in=ttl, user=UserSummary(**user)
    )


@router.get("/users/me")
async def me(
    user: Annotated[asyncpg.Record, Depends(get_current_user)], response: Response
) -> CurrentUser:
    response.headers["Cache-Control"] = "no-store"
    return CurrentUser(**user)
