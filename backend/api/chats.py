from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.api.skills import CurrentUser
from backend.auth.dependencies import Connection
from backend.repositories import chats

router = APIRouter(
    prefix="/api/v1",
    tags=["Chats"],
    responses={
        401: {"description": "Valid JWT required"},
        403: {"description": "Consent required"},
        404: {"description": "Chat or message unavailable"},
    },
)
MatchId = Annotated[int, Path(gt=0, le=2**63 - 1)]
Cursor = Annotated[int | None, Query(gt=0, le=2**63 - 1)]
Limit = Annotated[int, Query(ge=1, le=100)]


class Preview(BaseModel):
    id: int
    body: str
    created_at: datetime
    is_mine: bool


class Message(Preview):
    match_id: int
    sender_id: int
    read_at: datetime | None


class Sent(Message):
    client_message_id: UUID


class Project(BaseModel):
    id: int
    title: str
    status: str


class Chat(BaseModel):
    match_id: int
    role: Literal["expert", "owner"]
    match_status: str
    project: Project
    last_message: Preview | None
    last_activity_at: datetime
    unread_count: int


class ChatPage(BaseModel):
    items: list[Chat]
    limit: int
    offset: int
    has_more: bool


class History(BaseModel):
    match_id: int
    items: list[Message]
    limit: int
    has_more: bool
    next_after_id: int | None
    next_before_id: int | None


class SendRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_message_id: UUID
    body: str = Field(min_length=1, max_length=2000)

    @field_validator("body")
    @classmethod
    def nonblank(cls, value):
        if "\x00" in value:
            raise ValueError("Null characters are not supported")
        if not value.strip():
            raise ValueError("Message must contain non-whitespace text")
        return value


class ReadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    up_to_message_id: int = Field(strict=True, gt=0, le=2**63 - 1)


class ReadResult(BaseModel):
    marked_read: int


@router.get("/chats", response_model=ChatPage)
async def list_chats(
    connection: Connection,
    user: CurrentUser,
    limit: Limit = 20,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
):
    """List your dialogs by latest activity, including empty dialogs."""
    return await chats.list_chats(connection, user["id"], limit, offset)


@router.get("/matches/{match_id}/messages", response_model=History)
async def history(
    match_id: MatchId,
    connection: Connection,
    user: CurrentUser,
    limit: Limit = 50,
    before_id: Cursor = None,
    after_id: Cursor = None,
):
    """Return messages in chronological order. Use either cursor for paging."""
    if before_id and after_id:
        raise HTTPException(422, "Use only one cursor")
    return await chats.history(
        connection, match_id, user["id"], limit, before_id, after_id
    )


@router.post(
    "/matches/{match_id}/messages",
    response_model=Sent,
    status_code=201,
    responses={
        200: {"model": Sent, "description": "Idempotent replay"},
        409: {"description": "Inactive chat or conflicting message UUID"},
    },
)
async def send(
    match_id: MatchId,
    body: SendRequest,
    connection: Connection,
    user: CurrentUser,
    response: Response,
):
    """Send text to an active match. Reuse the client UUID when retrying."""
    created, result = await chats.send(
        connection, match_id, user["id"], body.client_message_id, body.body
    )
    if not created:
        response.status_code = 200
    return result


@router.post("/matches/{match_id}/read", response_model=ReadResult)
async def mark_read(
    match_id: MatchId, body: ReadRequest, connection: Connection, user: CurrentUser
):
    """Mark incoming messages through the displayed message as read."""
    return await chats.mark_read(
        connection, match_id, user["id"], body.up_to_message_id
    )
