from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from backend.api.skills import CurrentUser, SkillList
from backend.auth.dependencies import Connection
from backend.ml import api as ml_api
from backend.ml.config import LLMConfig
from backend.ml.extraction import run_extraction
from backend.ml.llm import LLMClient
from backend.ml.schemas import ExtractSkillsResponse
from backend.ml.service import DailyLimitExceeded, LLMCallStore
from backend.services.resume_parser import MAX_FILE_BYTES, ResumeError, parse_resume
from backend.services.resume_processing import process_resume

router = APIRouter(prefix="/api/v1/resumes", tags=["Resumes"])
MAX_BODY_BYTES = MAX_FILE_BYTES + 64 * 1024  # Allow multipart headers and boundary.


class ResumeResult(SkillList):
    model_version: str


async def limited_body(request: Request):
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            raise HTTPException(413, "FILE_TOO_LARGE")
        yield chunk


FILE_REQUEST = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {"file": {"type": "string", "format": "binary"}},
                }
            }
        },
    }
}


async def read_resume_upload(request: Request) -> tuple[str, bytes]:
    if (
        request.headers.get("content-type", "").split(";")[0].strip().lower()
        != "multipart/form-data"
    ):
        raise HTTPException(422, "FILE_REQUIRED")
    parser = MultiPartParser(
        request.headers, limited_body(request), max_files=1, max_fields=0
    )
    parser.spool_max_size = MAX_BODY_BYTES
    try:
        form = await parser.parse()
    except MultiPartException:
        raise HTTPException(422, "INVALID_MULTIPART") from None
    try:
        upload = form.get("file")
        if not isinstance(upload, UploadFile):
            raise HTTPException(422, "FILE_REQUIRED")
        filename = upload.filename or ""
        data = await upload.read(MAX_FILE_BYTES + 1)
    finally:
        await form.close()
    return filename, data


@router.post(
    "/me/extract",
    response_model=ResumeResult,
    responses={
        401: {"description": "A valid user JWT is required"},
        403: {"description": "Core consent is required"},
        409: {
            "description": "The skill dictionary changed during extraction. Retry the upload."
        },
        413: {"description": "File exceeds 5 MiB"},
        415: {"description": "Only .pdf and .docx are supported"},
        422: {
            "description": "Invalid upload, unreadable document, text limit or no matching skills"
        },
    },
    openapi_extra=FILE_REQUEST,
)
async def extract_resume(request: Request, connection: Connection, user: CurrentUser):
    """Extract skills locally from a PDF or DOCX (up to 5 MiB) and replace the user's skills."""
    filename, data = await read_resume_upload(request)
    try:
        return await process_resume(connection, user["id"], filename, data)
    except ResumeError as error:
        raise HTTPException(error.status, error.code) from None


@router.post(
    "/test/extract", response_model=ExtractSkillsResponse, openapi_extra=FILE_REQUEST
)
async def test_resume_extraction(
    request: Request,
    user: CurrentUser,
    config: Annotated[LLMConfig, Depends(ml_api.llm_config)],
    client: Annotated[LLMClient, Depends(ml_api.llm_client)],
    prompt: Annotated[str, Depends(ml_api.extraction_prompt)],
    store: Annotated[LLMCallStore | None, Depends(ml_api.llm_store)],
    llm_processing: Annotated[
        bool,
        Query(
            description="Я разрешаю передать маскированный текст моего резюме в OpenRouter для этого запроса."
        ),
    ] = False,
):
    """Test ML-1 with your own PDF or DOCX. Returns skills without updating the profile."""
    if not llm_processing:
        raise HTTPException(403, "LLM_PROCESSING_CONSENT_REQUIRED")
    filename, data = await read_resume_upload(request)
    try:
        text = await run_in_threadpool(parse_resume, filename, data)
    except ResumeError as error:
        raise HTTPException(error.status, error.code) from None

    try:
        return await run_extraction(
            text,
            prompt=prompt,
            config=config,
            client=client,
            store=store,
            user_id=user["id"],
        )
    except DailyLimitExceeded:
        raise HTTPException(429, "DAILY_LLM_LIMIT_EXCEEDED") from None
