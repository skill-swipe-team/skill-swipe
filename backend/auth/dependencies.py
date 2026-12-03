from typing import Annotated

import asyncpg
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.auth.jwt import unauthorized, verify_token
from backend.database import get_connection
from backend.repositories.users import get_user_by_id

Connection = Annotated[asyncpg.Connection, Depends(get_connection)]


async def get_current_user(
    connection: Connection,
    bearer: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> asyncpg.Record:
    if not bearer:
        raise unauthorized()
    user = await get_user_by_id(connection, verify_token(bearer.credentials))
    if user is None:
        raise unauthorized()
    if user["consent_at"] is None:
        raise HTTPException(403, "CONSENT_REQUIRED")
    return user
