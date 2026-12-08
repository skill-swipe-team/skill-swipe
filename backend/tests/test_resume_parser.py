from io import BytesIO

import pytest
from docx import Document
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from backend.services.resume_parser import MAX_FILE_BYTES, ResumeError, parse_resume


def docx_bytes(*paragraphs):
    document = Document()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def pdf_bytes(*pages):
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    for text in pages:
        page = writer.add_blank_page(400, 400)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        contents = DecodedStreamObject()
        contents.set_data(f"BT /F1 12 Tf 25 300 Td ({text}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(contents)
    stream = BytesIO()
    writer.write(stream)
    return stream.getvalue()


def test_pdf_page_order():
    assert parse_resume("resume.PDF", pdf_bytes("Python", "Docker")) == "Python\nDocker"


def test_docx_table_order():
    document = Document()
    document.add_paragraph("Python")
    document.add_table(rows=1, cols=1).cell(0, 0).text = "Docker"
    document.add_paragraph("SQL")
    stream = BytesIO()
    document.save(stream)
    assert parse_resume("resume.docx", stream.getvalue()) == "Python\nDocker\nSQL"


@pytest.mark.parametrize(
    "filename,data,status",
    [
        ("resume.pdf", b"", 422),
        ("resume.doc", b"data", 415),
        ("resume.pdf", b"%PDF-1.7 invalid", 422),
        ("resume.docx", b"PK broken", 422),
        ("resume.pdf", docx_bytes("Python"), 422),
        ("resume.pdf", pdf_bytes(""), 422),
        ("resume.pdf", pdf_bytes(*["Python"] * 31), 422),
        ("resume.docx", docx_bytes("a" * 50001), 422),
        ("resume.pdf", b"x" * (MAX_FILE_BYTES + 1), 413),
    ],
    ids=[
        "empty",
        "extension",
        "bad-pdf",
        "bad-docx",
        "mismatch",
        "no-text",
        "page-limit",
        "text-limit",
        "size-limit",
    ],
)
def test_invalid_document(filename, data, status):
    with pytest.raises(ResumeError) as err:
        parse_resume(filename, data)
    assert err.value.status == status
