"""Deciding what happens to each cleaned row: import it, or leave it out and say why (pure).

The database facts come in as a ``Known`` object (sets of what already exists), so this module needs no Frappe and the
same rules serve the preview and the background worker.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from reckon_sales_agent.discovery.entity import PHONE_NAME_THRESHOLD, name_similarity
from reckon_sales_agent.leadimport.clean import Lead

IMPORT = "import"
REJECTED = "rejected"
REPEAT = "repeat"
PROSPECT = "duplicate_prospect"
CRM = "duplicate_crm"
SUPPRESSED = "suppressed"

REASONS = {
    REPEAT: "Repeated in this file",
    PROSPECT: "Already in your prospects",
    CRM: "Already in your CRM",
    SUPPRESSED: "On your do-not-contact list",
}


@dataclass
class Known:
    """What already exists for this Company. Email and phone are normalised; domains are website domains."""

    prospect_keys: set[tuple[str, str]] = field(default_factory=set)   # ("e"|"p"|"d", value)
    prospect_name_city: set[tuple[str, str]] = field(default_factory=set)  # (normalized name, lower-case city)
    prospect_phone_names: dict[str, set[str]] = field(default_factory=dict)  # phone -> business names holding it
    crm_keys: set[tuple[str, str]] = field(default_factory=set)
    suppressed_keys: set[tuple[str, str]] = field(default_factory=set)  # ("e", email), ("p", phone), ("d", domain)


def suppression_keys(lead: Lead) -> list[tuple[str, str]]:
    """What a do-not-contact entry can match: the email, the email's own domain, the phone and the website domain."""
    out = [k for k in lead.keys()]
    if lead.email:
        out.append(("d", lead.email.rsplit("@", 1)[-1]))
    return out


def phone_is_same_business(lead: Lead, known: Known) -> bool:
    """A phone already held by a prospect counts as a duplicate only if the business name also matches.

    One number can serve different businesses (a switchboard, a shared mobile), so the phone alone is not enough.
    A row with no business name cannot be told apart, so it counts as the same."""
    names = known.prospect_phone_names.get(lead.phone) if lead.phone else None
    if not names:
        return False
    if not lead.business_name:
        return True
    return any(name_similarity(lead.business_name, n) >= PHONE_NAME_THRESHOLD for n in names)


def repeat_keys(lead: Lead) -> list[tuple[str, str]]:
    """Keys for spotting the same business twice in one file: email and domain alone, phone only together with the name."""
    out = [k for k in lead.keys() if k[0] != "p"]
    if lead.phone:
        out.append(("p", f"{lead.phone}|{lead.name_key}"))
    return out


def classify(lead: Lead, known: Known, seen: set[tuple[str, str]] | None = None) -> str:
    """The outcome for one lead. ``seen`` collects keys of leads already accepted from this file (updated here)."""
    if lead.error:
        return REJECTED
    keys = lead.keys()
    repeats = repeat_keys(lead)
    if any(k in known.suppressed_keys for k in suppression_keys(lead)):
        return SUPPRESSED
    if seen is not None and any(k in seen for k in repeats):
        return REPEAT
    if any(k in known.prospect_keys for k in keys if k[0] != "p") or phone_is_same_business(lead, known) or (
            lead.name_key and lead.city and (lead.name_key, lead.city.lower()) in known.prospect_name_city):
        return PROSPECT
    if any(k in known.crm_keys for k in keys):
        return CRM
    if seen is not None:
        seen.update(repeats)
    return IMPORT


def reason(lead: Lead, outcome: str) -> str:
    return lead.error if outcome == REJECTED else REASONS.get(outcome, "")


@dataclass
class Summary:
    total: int = 0
    importable: int = 0
    counts: dict[str, int] = field(default_factory=lambda: {REJECTED: 0, REPEAT: 0, PROSPECT: 0, CRM: 0, SUPPRESSED: 0})
    invalid_email: int = 0
    invalid_phone: int = 0
    invalid_website: int = 0
    examples: dict[str, list[dict]] = field(default_factory=dict)

    def add(self, lead: Lead, outcome: str, sample: int = 5) -> None:
        self.total += 1
        if outcome == IMPORT:
            self.importable += 1
        else:
            self.counts[outcome] += 1
            bucket = self.examples.setdefault(outcome, [])
            if len(bucket) < sample:
                bucket.append({"row": lead.row, "name": lead.business_name, "reason": reason(lead, outcome)})
        for warning, attr in (("Invalid email address", "invalid_email"), ("Invalid phone number", "invalid_phone"),
                              ("Invalid website", "invalid_website")):
            if warning in lead.warnings:
                setattr(self, attr, getattr(self, attr) + 1)

    def as_dict(self) -> dict:
        return {"total": self.total, "importable": self.importable, "rejected": self.counts[REJECTED],
                "repeats": self.counts[REPEAT], "duplicate_prospects": self.counts[PROSPECT],
                "duplicate_crm": self.counts[CRM], "suppressed": self.counts[SUPPRESSED],
                "invalid_email": self.invalid_email, "invalid_phone": self.invalid_phone,
                "invalid_website": self.invalid_website, "examples": self.examples}
