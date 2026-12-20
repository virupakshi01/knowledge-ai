"""Turn an uploaded file into plain text the model can read.

The text keeps a little structure, so search results can cite where they came from:
- PDF: each page starts with a "[Page N]" line
- Word: headings become Markdown headings ("## Carry-over"), paragraphs are separated by
  blank lines
- Markdown / text: as written
"""

import re
from io import BytesIO

import docx
from pypdf import PdfReader


class ExtractionError(Exception):
    pass


def _docx_text(data: bytes) -> str:
    parts = []
    for paragraph in docx.Document(BytesIO(data)).paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        style = paragraph.style.name if paragraph.style is not None else ""
        level = style.removeprefix("Heading ").strip()
        if style.startswith("Heading ") and level.isdigit():
            text = f"{'#' * min(int(level), 6)} {text}"
        elif style == "Title":
            text = f"# {text}"
        parts.append(text)
    return "\n\n".join(parts)


def _pdf_text(data: bytes) -> str:
    pages = []
    for number, page in enumerate(PdfReader(BytesIO(data)).pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:  # no marker for empty (e.g. scanned) pages
            pages.append(f"[Page {number}]\n{text}")
    return "\n\n".join(pages)


def extract_text(data: bytes, content_type: str) -> str:
    if content_type == "application/pdf":
        text = _pdf_text(data)
    elif content_type.endswith("wordprocessingml.document"):  # .docx
        text = _docx_text(data)
    else:  # .txt, .md
        text = data.decode("utf-8", errors="replace")

    text = re.sub(r"\n{3,}", "\n\n", text).strip()  # squeeze runs of blank lines
    if not text:
        # Usually a scanned PDF (images of text). OCR would be needed.
        raise ExtractionError("No readable text found in this file")
    return text
