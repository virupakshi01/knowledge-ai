"""Split a document's text into overlapping chunks for embedding and search.

Why chunks: a question is usually answered by one paragraph, not a whole 40-page policy.
Small pieces give precise search hits and keep the prompt short. Overlap means a sentence
cut at a chunk boundary still appears whole in one of the two neighbours.

Each chunk remembers its section, for citations ("Leave policy › Carry-over rules"):
- Markdown headings (# Title), which extract_text also produces for Word headings
- [Page N] markers, which extract_text adds for PDFs

Sizes are in estimated tokens (about 4 characters each). Close enough for chunking, and it
avoids loading a tokenizer.
"""

import re
from dataclasses import dataclass

CHARS_PER_TOKEN = 4
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
PAGE_MARKER = re.compile(r"^\[Page (\d+)\]$")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


@dataclass
class Chunk:
    index: int
    text: str
    section: str | None
    token_count: int


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // CHARS_PER_TOKEN)


def _split_long(paragraph: str, max_chars: int) -> list[str]:
    """Break a paragraph longer than one chunk at sentence ends (or hard, if no sentences)."""
    pieces: list[str] = []
    current = ""
    for sentence in SENTENCE_END.split(paragraph):
        while len(sentence) > max_chars:  # one enormous "sentence": cut at the last space
            cut = sentence.rfind(" ", 0, max_chars)
            cut = cut if cut > 0 else max_chars  # no space at all: hard cut
            pieces.append(sentence[:cut])
            sentence = sentence[cut:].lstrip()
        if current and len(current) + 1 + len(sentence) > max_chars:
            pieces.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        pieces.append(current)
    return pieces


def _blocks(text: str) -> list[tuple[str | None, str]]:
    """Paragraphs paired with the section they belong to."""
    headings: dict[int, str] = {}  # level → heading text
    page: str | None = None
    blocks: list[tuple[str | None, str]] = []
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        first_line = paragraph.splitlines()[0].strip()
        if page_match := PAGE_MARKER.match(first_line):
            page = f"Page {page_match.group(1)}"
            paragraph = paragraph[len(first_line) :].strip()
            if not paragraph:
                continue
            first_line = paragraph.splitlines()[0].strip()
        if heading_match := HEADING.match(first_line):
            level = len(heading_match.group(1))
            headings = {lvl: h for lvl, h in headings.items() if lvl < level}
            headings[level] = heading_match.group(2)
        section_parts = [headings[lvl] for lvl in sorted(headings)]
        section = " › ".join(section_parts) or None
        if page:
            section = f"{section} ({page})" if section else page
        blocks.append((section, paragraph))
    return blocks


def _overlap_tail(text: str, overlap_chars: int) -> str:
    """The last ~overlap_chars of text, starting at a word boundary."""
    if overlap_chars <= 0 or len(text) <= overlap_chars:
        return ""
    tail = text[-overlap_chars:]
    return tail[tail.find(" ") + 1 :] if " " in tail else tail


def chunk_text(text: str, chunk_tokens: int = 600, overlap_tokens: int = 100) -> list[Chunk]:
    max_chars = chunk_tokens * CHARS_PER_TOKEN
    overlap_chars = overlap_tokens * CHARS_PER_TOKEN
    chunks: list[Chunk] = []
    current = ""  # text of the chunk being built (may start with overlap from the last one)
    has_new_text = False  # False while `current` holds only carried-over overlap
    section: str | None = None  # a chunk is labelled with the section where it starts

    def finish_chunk() -> None:
        nonlocal current, has_new_text
        body = current.strip()
        chunks.append(Chunk(len(chunks), body, section, estimate_tokens(body)))
        current = _overlap_tail(body, overlap_chars)
        has_new_text = False

    for block_section, paragraph in _blocks(text):
        pieces = _split_long(paragraph, max_chars) if len(paragraph) > max_chars else [paragraph]
        for piece in pieces:
            if has_new_text and len(current) + 2 + len(piece) > max_chars:
                finish_chunk()
            if not has_new_text:
                section = block_section
            current = f"{current}\n\n{piece}" if current else piece
            has_new_text = True
    if has_new_text:
        finish_chunk()
    return chunks
