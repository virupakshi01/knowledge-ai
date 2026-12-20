"""Estimated cost per call, for the ai_usage table.

Prices in USD per 1 million tokens, standard (non-batch) tier, checked December 2026.
Prices change often. Re-check and update this table:
- Anthropic: https://platform.claude.com/docs/en/about-claude/pricing
- Groq:      https://console.groq.com/docs/models   (price column)
- Gemini:    https://ai.google.dev/gemini-api/docs/pricing
A model missing from the table is still logged, with cost_usd left empty.
"""

from decimal import Decimal

# model: (input, output, cache read). Output includes thinking/reasoning tokens.
PRICES_PER_MILLION: dict[str, tuple[Decimal, Decimal, Decimal]] = {
    # Anthropic
    "claude-opus-5-5": (Decimal("4.00"), Decimal("20.00"), Decimal("0.20")),
    "claude-opus-5": (Decimal("5.00"), Decimal("25.00"), Decimal("0.50")),
    "claude-opus-4-8": (Decimal("5.00"), Decimal("25.00"), Decimal("0.50")),
    "claude-sonnet-5-5": (Decimal("2.00"), Decimal("10.00"), Decimal("0.10")),
    "claude-sonnet-5": (Decimal("2.00"), Decimal("10.00"), Decimal("0.20")),
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50"), Decimal("0.01")),
    # Groq (no cached-input price published, so cache read = input)
    "openai/gpt-oss-20b": (Decimal("0.17"), Decimal("0.36"), Decimal("0.17")),
    "openai/gpt-oss-120b": (Decimal("0.33"), Decimal("0.71"), Decimal("0.33")),
    # Google Gemini (paid tier)
    "gemini-3.1-flash-lite": (Decimal("0.25"), Decimal("1.50"), Decimal("0.025")),
    "gemini-3.5-flash-lite": (Decimal("0.30"), Decimal("2.50"), Decimal("0.03")),
    "gemini-4-hydrogen": (Decimal("1.50"), Decimal("7.50"), Decimal("0.075")),
    # Gemini embeddings (input only)
    "gemini-embedding-001": (Decimal("0.15"), Decimal("0"), Decimal("0")),
    "gemini-embedding-2": (Decimal("0.20"), Decimal("0"), Decimal("0")),
}
# Anthropic only: writing to the prompt cache costs 1.25x input. Other providers report 0.
CACHE_WRITE_MULTIPLIER = Decimal("1.25")
MILLION = Decimal(1_000_000)


def estimate_cost(
    model: str,
    input_tokens: int,
    output_tokens: int,
    cache_read_tokens: int = 0,
    cache_write_tokens: int = 0,
) -> Decimal | None:
    """Cost in USD, or None for a model missing from the table."""
    prices = PRICES_PER_MILLION.get(model)
    if prices is None:
        return None
    input_price, output_price, cache_read_price = prices
    total = (
        input_tokens * input_price
        + output_tokens * output_price
        + cache_read_tokens * cache_read_price
        + cache_write_tokens * input_price * CACHE_WRITE_MULTIPLIER
    )
    return (total / MILLION).quantize(Decimal("0.000001"))
