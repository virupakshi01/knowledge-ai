"""Splitting text into chunks, with sections for citations."""

from io import BytesIO

import docx

from app.ai.chunking import chunk_text
from app.ai.extract import extract_text

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def test_short_text_is_one_chunk() -> None:
    chunks = chunk_text("Employees get 25 days of leave.")

    assert len(chunks) == 1
    assert chunks[0].text == "Employees get 25 days of leave."
    assert chunks[0].section is None
    assert chunks[0].index == 0


def test_markdown_headings_become_sections() -> None:
    text = (
        "# Leave policy\n\nIntro.\n\n"
        "## Annual leave\n\nEmployees get 25 days.\n\n"
        "## Sick leave\n\nTell your manager on the first day."
    )

    chunks = chunk_text(text, chunk_tokens=10, overlap_tokens=0)  # tiny chunks: one per block

    sections = [c.section for c in chunks]
    assert "Leave policy" in sections
    assert "Leave policy › Annual leave" in sections
    assert "Leave policy › Sick leave" in sections
    sick = next(c for c in chunks if "first day" in c.text)
    assert sick.section == "Leave policy › Sick leave"


def test_page_markers_become_sections() -> None:
    text = "[Page 1]\nIntro text here.\n\n[Page 2]\nDetails on page two."

    chunks = chunk_text(text, chunk_tokens=5, overlap_tokens=0)

    assert [c.section for c in chunks] == ["Page 1", "Page 2"]
    assert "[Page" not in chunks[1].text  # the marker itself isn't part of the content


def test_long_text_splits_with_overlap() -> None:
    sentences = [f"Sentence number {i} talks about topic {i}." for i in range(200)]
    text = " ".join(sentences)

    chunks = chunk_text(text, chunk_tokens=100, overlap_tokens=20)

    assert len(chunks) > 5
    assert all(len(c.text) <= 100 * 4 + 20 * 4 + 10 for c in chunks)
    # Consecutive chunks share text (the overlap), so nothing is lost at a boundary.
    for previous, current in zip(chunks, chunks[1:], strict=False):
        assert previous.text[-30:].split()[-1] in current.text
    # Every sentence appears in at least one chunk.
    joined = " ".join(c.text for c in chunks)
    assert all(s in joined for s in sentences)


def test_over_long_sentence_breaks_between_words() -> None:
    sentence = "word " * 60  # one 300-character "sentence" with no full stop

    chunks = chunk_text(sentence, chunk_tokens=20, overlap_tokens=0)

    assert len(chunks) > 1
    assert all(set(c.text.split()) == {"word"} for c in chunks)  # no "wo" + "rd" pieces


def test_no_duplicate_final_chunk() -> None:
    text = "\n\n".join(f"Paragraph {i}: " + "word " * 50 for i in range(10))

    chunks = chunk_text(text, chunk_tokens=100, overlap_tokens=20)

    texts = [c.text for c in chunks]
    assert len(texts) == len(set(texts))
    assert not any(chunks[-1].text in c.text for c in chunks[:-1])


def test_word_headings_are_kept_as_markdown() -> None:
    document = docx.Document()
    document.add_heading("Travel policy", level=1)
    document.add_paragraph("Book flights 14 days ahead.")
    document.add_heading("Hotels", level=2)
    document.add_paragraph("Up to 150 EUR per night.")
    buffer = BytesIO()
    document.save(buffer)

    text = extract_text(buffer.getvalue(), DOCX)
    chunks = chunk_text(text, chunk_tokens=6, overlap_tokens=0)

    assert text.startswith("# Travel policy\n\nBook flights 14 days ahead.\n\n## Hotels")
    hotel = next(c for c in chunks if "150 EUR" in c.text)
    assert hotel.section == "Travel policy › Hotels"
