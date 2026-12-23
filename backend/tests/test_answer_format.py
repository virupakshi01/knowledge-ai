from app.ai.answer_format import FollowUpSplitter, cited_numbers, strip_citations


def stream(pieces: list[str]) -> tuple[str, FollowUpSplitter]:
    splitter = FollowUpSplitter()
    shown = "".join(splitter.feed(p) for p in pieces) + splitter.finish()
    return shown, splitter


def test_follow_ups_are_hidden_and_parsed() -> None:
    shown, splitter = stream(
        ["You get 25 days [1].\n\n<follow_ups>\n- Can I carry", " days over?\n- Who approves?\n"]
    )
    assert shown == "You get 25 days [1].\n\n"
    assert splitter.follow_ups == ["Can I carry days over?", "Who approves?"]


def test_tag_split_across_pieces_never_shows() -> None:
    shown, splitter = stream(["Answer [1]. <fol", "low_", "ups>- Next?</follow_ups>"])
    assert shown == "Answer [1]. "
    assert splitter.follow_ups == ["Next?"]


def test_text_that_only_looks_like_the_tag_is_released() -> None:
    shown, splitter = stream(["Use <f", "orm> tags"])
    assert shown == "Use <form> tags"
    assert splitter.follow_ups == []


def test_at_most_three_follow_ups() -> None:
    _, splitter = stream(["x<follow_ups>\n1. a\n2. b\n3. c\n4. d\n</follow_ups>"])
    assert splitter.follow_ups == ["a", "b", "c"]


def test_cited_numbers_ignores_unknown_sources() -> None:
    assert cited_numbers("A [1], B [2][3], C [9].", source_count=3) == {1, 2, 3}


def test_strip_citations() -> None:
    assert strip_citations("You get 25 days [1][2].") == "You get 25 days."
