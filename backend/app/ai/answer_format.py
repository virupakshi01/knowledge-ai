"""Read the parts of an "Ask the company" answer: citations like [2] and the follow-ups block.

The model is asked to end its answer with:

    <follow_ups>
    - How do I request leave?
    - ...
    </follow_ups>

The block must not appear on screen, but the answer streams in small pieces and the tag can
be split across them ("<follow" + "_ups>"). FollowUpSplitter holds back anything that could
be the start of the tag until it knows.
"""

import re

OPEN_TAG = "<follow_ups>"
CLOSE_TAG = "</follow_ups>"
MAX_FOLLOW_UPS = 3
CITATION = re.compile(r"\[(\d{1,2})\]")


class FollowUpSplitter:
    def __init__(self) -> None:
        self._pending = ""  # text held back: it might be the start of OPEN_TAG
        self._block: str | None = None  # text after OPEN_TAG, once it has appeared
        self.visible = ""  # everything released for display so far

    def feed(self, piece: str) -> str:
        """Add a streamed piece; return the part that is safe to show now."""
        if self._block is not None:
            self._block += piece
            return ""
        self._pending += piece
        if (start := self._pending.find(OPEN_TAG)) >= 0:
            shown = self._pending[:start]
            self._block = self._pending[start + len(OPEN_TAG) :]
            self._pending = ""
        else:
            keep = _partial_tag_length(self._pending)
            cut = len(self._pending) - keep
            shown, self._pending = self._pending[:cut], self._pending[cut:]
        self.visible += shown
        return shown

    def finish(self) -> str:
        """End of stream: release held-back text that turned out not to be the tag."""
        shown, self._pending = self._pending, ""
        self.visible += shown
        return shown

    @property
    def follow_ups(self) -> list[str]:
        if self._block is None:
            return []
        lines = self._block.split(CLOSE_TAG)[0].splitlines()
        questions = [line.strip().lstrip("-*•0123456789.) ").strip() for line in lines]
        return [q[:200] for q in questions if q][:MAX_FOLLOW_UPS]


def _partial_tag_length(text: str) -> int:
    """How many characters at the end of `text` could be the beginning of OPEN_TAG."""
    for length in range(min(len(OPEN_TAG) - 1, len(text)), 0, -1):
        if OPEN_TAG.startswith(text[-length:]):
            return length
    return 0


def cited_numbers(answer: str, source_count: int) -> set[int]:
    """The source numbers the answer actually cites, ignoring ones that don't exist."""
    return {n for n in map(int, CITATION.findall(answer)) if 1 <= n <= source_count}


def strip_citations(answer: str) -> str:
    """Remove [n] markers: old answers' numbers refer to sources the model no longer sees."""
    return re.sub(r" ?\[\d{1,2}\]", "", answer)
