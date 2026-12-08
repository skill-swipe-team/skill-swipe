import logging
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_TEXT_LENGTH = 50_000
MAX_PAGES = 30

# Malformed PDFs can cause the library to log document fragments.
logging.getLogger("pypdf").setLevel(logging.CRITICAL + 1)


class ResumeError(ValueError):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


def _docx_text(container):
    for block in container.iter_inner_content():
        if isinstance(block, Paragraph):
            yield block.text
        elif isinstance(block, Table):
            # Visit physical cells once, including nested tables and merged cells.
            for row in block._tbl.tr_lst:
                for cell in row.tc_lst:
                    yield from _docx_text(_Cell(cell, block))


def _parts(extension: str, data: bytes):
    stream = BytesIO(data)
    if extension == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise ValueError
        reader = PdfReader(stream, strict=True)
        if reader.is_encrypted or len(reader.pages) > MAX_PAGES:
            raise ResumeError(422, "TEXT_EXTRACTION_FAILED")
        for page in reader.pages:
            yield page.extract_text()
    else:
        # Bound inflated OOXML parts before python-docx opens the package.
        with ZipFile(stream) as archive:
            entries = archive.infolist()
            if len(entries) > 2048 or sum(e.file_size for e in entries) > 32 * 1024**2:
                raise ValueError
        stream.seek(0)
        yield from _docx_text(Document(stream))


def parse_resume(filename: str, data: bytes) -> str:
    extension = Path(filename).suffix.lower()
    if extension not in {".pdf", ".docx"}:
        raise ResumeError(415, "UNSUPPORTED_FILE_TYPE")
    if len(data) > MAX_FILE_BYTES:
        raise ResumeError(413, "FILE_TOO_LARGE")
    lines = []
    length = 0
    try:
        for part in _parts(extension, data):
            if not part.strip():
                continue
            length += len(part) + bool(lines)
            if length > MAX_TEXT_LENGTH:
                raise ResumeError(422, "TEXT_TOO_LONG")
            lines.append(part)
    except ResumeError:
        raise
    except Exception:  # noqa: BLE001 - third-party parsers expose heterogeneous errors.
        # Parser exceptions can contain fragments of the uploaded document.
        raise ResumeError(422, "TEXT_EXTRACTION_FAILED") from None
    if not lines:
        raise ResumeError(422, "TEXT_EXTRACTION_FAILED")
    return "\n".join(lines)
