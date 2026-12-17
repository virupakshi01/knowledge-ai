"""Shapes we ask the model to return. Structured outputs guarantee the JSON matches them."""

from pydantic import BaseModel, ConfigDict, Field


class DocumentInsights(BaseModel):
    # extra="forbid" adds "additionalProperties": false to the JSON schema,
    # which strict structured-output modes (e.g. Groq) require.
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(description="2 to 4 sentences on what the document covers")
    tags: list[str] = Field(description="3 to 6 short lowercase topic tags")
