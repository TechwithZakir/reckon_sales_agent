"""Paid enrichment provider interface and a fake for tests only (no real provider is wired here).

A real adapter (one file per vendor) implements ``EnrichmentProvider`` and lives only in ``providers/``.
Business code receives ``FieldValue`` objects and never sees a vendor SDK or response shape.
"""

from __future__ import annotations

from typing import Protocol

from reckon_sales_agent.enrichment.contract import FieldValue


class ProviderError(Exception):
    pass


class EnrichmentProvider(Protocol):
    key: str
    cost_units: int  # what one lookup costs against the Company's enrichment budget
    fields: tuple[str, ...]  # fields this provider can fill

    def lookup(self, *, company: str, business_name: str, domain: str, fields: tuple[str, ...]) -> list[FieldValue]:
        ...


class FakeEnrichmentProvider:
    """Deterministic canned answers, keyed by domain. Records calls so tests can assert budget and tenant use."""

    key = "fake_enrichment"

    def __init__(self, answers: dict[str, dict[str, str]] | None = None, cost_units: int = 5,
                 fields: tuple[str, ...] = ("email", "phone", "decision_maker_name", "decision_maker_title"),
                 fail: bool = False):
        self.answers = answers or {}
        self.cost_units = cost_units
        self.fields = fields
        self.fail = fail
        self.calls: list[dict] = []

    def lookup(self, *, company, business_name, domain, fields):
        self.calls.append({"company": company, "domain": domain, "fields": tuple(fields)})
        if self.fail:
            raise ProviderError("fake provider failure")
        found = self.answers.get(domain, {})
        return [FieldValue(field=f, value=found[f], source_type="paid_provider", source_url="",
                           method=self.key) for f in fields if f in found and f in self.fields]
