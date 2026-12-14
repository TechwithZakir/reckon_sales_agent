"""Per-Company data-protection policy (pure: no Frappe imports).

Everything here is configurable policy with plain-language labels, not a statement of law. Counsel confirms the
defaults (see docs/lead-agent/data-protection.md). Bangladesh is the primary country; others are added by giving
``COUNTRY_PRESETS`` another entry.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

BASES = ("legitimate_interest", "consent")
PROSPECT_STATUSES = ("Pending", "Approved", "Rejected", "Deferred", "Merged")

NOTICE_EN = ("We found your business contact details in public sources. We are writing about {offer}. "
             "To stop hearing from us, reply STOP or click {optout}; we will remove your details.")
NOTICE_BN = ("আমরা প্রকাশ্য সূত্রে আপনার ব্যবসার যোগাযোগের তথ্য পেয়েছি। আমরা {offer} সম্পর্কে লিখছি। "
             "আমাদের বার্তা বন্ধ করতে STOP লিখে উত্তর দিন বা {optout} চাপুন; আমরা আপনার তথ্য মুছে দেব।")

# country (lower-case name) -> defaults. Only Bangladesh is preset; add a row to support another country.
COUNTRY_PRESETS = {
    "bangladesh": {"basis": "legitimate_interest", "sole_trader": "review"},
}


@dataclass
class Policy:
    countries: list[str] = field(default_factory=lambda: ["Bangladesh"])
    default_basis: str = "legitimate_interest"
    basis_by_country: dict[str, str] = field(default_factory=dict)
    # What to do with a sole-trader or personal-looking contact: "allow", "review" (warn) or "block".
    sole_trader_route: str = "review"
    block_out_of_scope: bool = False
    require_notice: bool = True
    retention_days: dict[str, int] = field(default_factory=lambda: {
        "Pending": 180, "Deferred": 180, "Rejected": 30, "Approved": 730, "Merged": 30})
    notice_en: str = NOTICE_EN
    notice_bn: str = NOTICE_BN

    def to_dict(self) -> dict:
        return asdict(self)

    def basis_for(self, country: str | None) -> str:
        return self.basis_by_country.get((country or "").strip().lower(), self.default_basis)

    def in_scope(self, country: str | None) -> bool:
        return (country or "").strip().lower() in {c.strip().lower() for c in self.countries}

    def retention_for(self, status: str | None) -> int:
        return int(self.retention_days.get(status or "Pending", 180))


def policy_from_dict(data: dict | None) -> Policy:
    """Build a Policy from stored or submitted values; unknown or invalid values fall back to the defaults."""
    base = Policy()
    data = data or {}
    countries = [str(c).strip() for c in data.get("countries") or base.countries if str(c).strip()][:50]
    basis = data.get("default_basis") if data.get("default_basis") in BASES else base.default_basis
    route = data.get("sole_trader_route") if data.get("sole_trader_route") in ("allow", "review", "block") \
        else base.sole_trader_route
    by_country = {str(k).strip().lower(): v for k, v in (data.get("basis_by_country") or {}).items() if v in BASES}
    days = dict(base.retention_days)
    for status, value in (data.get("retention_days") or {}).items():
        try:
            if status in PROSPECT_STATUSES and 1 <= int(value) <= 3650:
                days[status] = int(value)
        except (TypeError, ValueError):
            continue
    return Policy(countries=countries or base.countries, default_basis=basis, basis_by_country=by_country,
                  sole_trader_route=route, block_out_of_scope=bool(data.get("block_out_of_scope")),
                  require_notice=data.get("require_notice", True) is not False, retention_days=days,
                  notice_en=str(data.get("notice_en") or NOTICE_EN)[:1000],
                  notice_bn=str(data.get("notice_bn") or NOTICE_BN)[:1000])


def render_notice(policy: Policy, language: str, offer: str, optout: str) -> str:
    text = policy.notice_bn if language == "bn" else policy.notice_en
    return text.replace("{offer}", offer).replace("{optout}", optout)
