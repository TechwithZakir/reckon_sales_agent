"""The AI writer for the video studio: the Company's own LLM provider (``providers.factory.get_llm``) counted against the
Company's monthly AI quota, or the fake writer when fakes are allowed and no AI is set up. Frappe pieces are passed in as
callables so this file stays pure and testable."""

from __future__ import annotations

from collections.abc import Callable

from reckon_sales_agent.providers.llm import LLMError


class CompanyLLM:
    """One storyboard or voiceover call = one AI use. The quota is checked and counted before the call."""

    def __init__(self, company: str, real, remaining: Callable[[], int], reserve: Callable[[], None]):
        self.company, self.real, self._remaining, self._reserve = company, real, remaining, reserve

    def complete_json(self, system: str, user: str, schema: dict, max_tokens: int = 4000) -> dict:
        if self._remaining() <= 0:
            raise LLMError("The monthly AI limit is reached.")
        self._reserve()
        return self.real.complete_json(system, user, schema, max_tokens)


def llm_for_company(company: str, *, get_llm: Callable[[str], object | None], remaining: Callable[[str], int],
                    reserve: Callable[[str], None], fake=None):
    """The writer for this Company, or the fake (sandbox) when none is set up, or None (deterministic plan)."""
    real = get_llm(company)
    if real is None:
        return fake
    return CompanyLLM(company, real, lambda: remaining(company), lambda: reserve(company))
