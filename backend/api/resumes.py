from fastapi import APIRouter, HTTPException, Request
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from backend.api.skills import CurrentUser, SkillList
from backend.auth.dependencies import Connection
from backend.services.resume_parser import MAX_FILE_BYTES, ResumeError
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
    openapi_extra={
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
    },
)
async def extract_resume(request: Request, connection: Connection, user: CurrentUser):
    """Extract skills locally from a PDF or DOCX (up to 5 MiB) and replace the user's skills."""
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
    try:
        return await process_resume(connection, user["id"], filename, data)
    except ResumeError as error:
        raise HTTPException(error.status, error.code) from None
