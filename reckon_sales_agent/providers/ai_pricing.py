"""What an AI call costs, worked out from tokens and ONE price table. Pure: no Frappe, no network.

Prices are US dollars per one million tokens. The table below is the only built-in copy; a site can replace or add
rows in site config (``rsa_ai_prices``: ``{"model-name": {"input": 3, "output": 15, "cache_read": 0.3, "cache_write": 3.75}}``)
so a price change never needs a code change. A model with no price is NOT priced at zero: ``cost_usd`` returns ``None`` and
the screens say "price not set", so a missing price can never hide spend.

The numbers are the published list prices for each model family at the time of writing. They are an estimate of
the bill, not the bill: the provider's own invoice is the truth. Keep the table in step with the provider's price page.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

PER = 1_000_000

# model -> USD per million tokens. ``cache_read`` / ``cache_write`` default to 10% / 125% of ``input`` when missing.
DEFAULT_PRICES: dict[str, dict[str, float]] = {
    # Anthropic price page, checked 22 Dec 2026. Haiku 5.5 prompts over 100,000 tokens cost more ($0.50 / $2.50); the app's
    # prompts are far below that, so the one lower rate is used.
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50},
    "claude-sonnet-5-5": {"input": 2.0, "output": 10.0, "cache_read": 0.10, "cache_write": 2.5},
    "claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_read": 0.20, "cache_write": 5.0},
    "claude-fable-5-2": {"input": 8.0, "output": 40.0, "cache_read": 0.20, "cache_write": 10.0},
}


@dataclass(frozen=True)
class Tokens:
    input: int = 0
    output: int = 0
    cache_read: int = 0          # input tokens read from the prompt cache (billed at a lower rate)
    cache_write: int = 0         # input tokens written to the prompt cache (billed at a higher rate)

    @property
    def total(self) -> int:
        return self.input + self.output + self.cache_read + self.cache_write


def _count(value) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 0
    return max(number, 0)


def tokens_from_usage(usage) -> Tokens:
    """Token counts from a provider's ``usage`` object or dict (Anthropic: input_tokens, output_tokens,
    cache_read_input_tokens, cache_creation_input_tokens; OpenAI: prompt_tokens, completion_tokens). Missing: zeros."""
    if usage is None:
        return Tokens()

    def pick(*names):
        for name in names:
            value = usage.get(name) if isinstance(usage, dict) else getattr(usage, name, None)
            if value is not None:
                return _count(value)
        return 0

    return Tokens(pick("input_tokens", "prompt_tokens"), pick("output_tokens", "completion_tokens"),
                  pick("cache_read_input_tokens"), pick("cache_creation_input_tokens"))


def price_table(overrides: dict | None = None) -> dict[str, dict[str, float]]:
    """The built-in table with the site's rows laid over it. Bad rows (not numbers, negative) are ignored."""
    table = {model: dict(row) for model, row in DEFAULT_PRICES.items()}
    for model, row in (overrides or {}).items():
        if not isinstance(row, dict):
            continue
        clean = {k: float(v) for k, v in row.items() if k in ("input", "output", "cache_read", "cache_write")
                 and isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0}
        if "input" in clean and "output" in clean:
            table[str(model)] = clean
    return table


def price_for(model: str, table: dict[str, dict[str, float]] | None = None) -> dict[str, float] | None:
    table = table or DEFAULT_PRICES
    row = table.get(str(model or ""))
    if row is None:
        return None
    return {"input": row["input"], "output": row["output"], "cache_read": row.get("cache_read", row["input"] * 0.1),
            "cache_write": row.get("cache_write", row["input"] * 1.25)}


def cost_usd(model: str, tokens: Tokens, table: dict[str, dict[str, float]] | None = None) -> float | None:
    """Dollars for these tokens, rounded to six places, or None when the model has no price in the table."""
    price = price_for(model, table)
    if price is None:
        return None
    total = (tokens.input * price["input"] + tokens.output * price["output"] + tokens.cache_read * price["cache_read"]
             + tokens.cache_write * price["cache_write"]) / PER
    return round(total, 6)


def load_table() -> dict[str, dict[str, float]]:
    """The price table for this site (Frappe config laid over the built-in one). Outside a site: the built-in table."""
    try:
        import frappe

        return price_table(frappe.conf.get("rsa_ai_prices"))
    except Exception:  # noqa: BLE001 - outside a site (tests): built-in prices
        return price_table(None)
