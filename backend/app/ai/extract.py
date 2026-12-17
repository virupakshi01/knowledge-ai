"""Turn an uploaded file into plain text the model can read."""

import re
from io import BytesIO

import docx
from pypdf import PdfReader


class ExtractionError(Exception):
    pass


def extract_text(data: bytes, content_type: str) -> str:
    if content_type == "application/pdf":
        reader = PdfReader(BytesIO(data))
        text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
    elif content_type.endswith("wordprocessingml.document"):  # .docx
        document = docx.Document(BytesIO(data))
        text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    else:  # .txt, .md
        text = data.decode("utf-8", errors="replace")

    text = re.sub(r"\n{3,}", "\n\n", text).strip()  # squeeze runs of blank lines
    if not text:
        # Usually a scanned PDF (images of text). OCR would be needed.
        raise ExtractionError("No readable text found in this file")
    return text
