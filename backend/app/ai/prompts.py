"""Prompts as versioned templates, not strings scattered through the code.

When you change a prompt, add a new version (V2) instead of editing V1 in place. ai_usage
records which name + version produced each result, so you can compare quality and cost.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class PromptTemplate:
    name: str
    version: int
    system: str
    user: str  # uses {placeholders}

    def render(self, **values: str) -> str:
        return self.user.format(**values)


DOCUMENT_INSIGHTS_V1 = PromptTemplate(
    name="document_insights",
    version=1,
    system=(
        "You help employees find information in their company's internal documents. "
        "Be accurate and plain-spoken. Describe only what the document says."
    ),
    user=(
        "Read the document below and return:\n"
        "- summary: 2 to 4 sentences on what the document covers and who it is for. "
        "Plain language, no preamble such as 'This document'.\n"
        '- tags: 3 to 6 short lowercase topic tags, such as "leave", "payroll" or '
        '"onboarding".\n\n'
        "Title: {title}\n\n"
        "<document>\n{text}\n</document>"
    ),
)
