"""Frappe-bound seams for the content AI: the Company's context, the AI quota meter and the model.

Imports Frappe lazily so the pure modules can be tested without it. Everything here runs on the request's own thread.
"""

from __future__ import annotations

from reckon_sales_agent.content_studio.ai.types import Context, Fact


def _lines(text) -> tuple[str, ...]:
    return tuple(line.strip() for line in str(text or "").replace(";", "\n").splitlines() if line.strip())


def build_context(company: str, language: str = "English") -> Context:
    """Brand, business, approved facts, competitors and campaigns for ``company``, read on the server."""
    import frappe

    from reckon_sales_agent.agents.competitors import parse_competitors
    from reckon_sales_agent.agents.content_agent import approved_knowledge
    from reckon_sales_agent.media.brand import BrandRules, brand_summary

    brand = frappe.db.get_value("Brand Profile", {"company": company},
                                ["tone", "do_rules", "dont_rules", "banned_claims"], as_dict=True) or {}
    rules = BrandRules(tone=(brand.get("tone") or "")[:300], do=list(_lines(brand.get("do_rules")))[:20],
                       dont=list(_lines(brand.get("dont_rules")))[:20], banned_claims=list(_lines(brand.get("banned_claims")))[:50]) if brand else None
    profile = frappe.db.get_value("Sales Business Profile", {"company": company},
                                  ["business_name", "what_we_sell", "products", "problems_solved", "brand_voice",
                                   "banned_phrases", "competitors"], as_dict=True) or {}
    summary = "\n".join(f"{k}: {profile.get(k)}" for k in ("business_name", "what_we_sell", "products", "problems_solved") if profile.get(k))
    voice = profile.get("brand_voice")
    brand_text = brand_summary(rules) if rules else ""
    if voice:
        brand_text = (brand_text + "\nVoice: " + voice).strip()
    facts = tuple(Fact(r.title or "", " ".join((r.content or "").split())[:500])
                  for r in approved_knowledge(company, language if language != "English" else None))
    campaigns = tuple(frappe.get_all("Sales Campaign", filters={"company": company, "status": ["not in", ["Archived", "Cancelled"]]},
                                     pluck="campaign_name", limit=8, order_by="modified desc"))
    return Context(company=company, language=language, brand_summary=brand_text, business_summary=summary,
                   banned_claims=rules.banned_claims if rules else (), banned_phrases=_lines(profile.get("banned_phrases")),
                   competitor_names=tuple(n for n, _u in parse_competitors(profile.get("competitors"))), facts=facts,
                   campaigns=campaigns, hashtag_sets=_hashtag_sets(company))


def _hashtag_sets(company: str) -> tuple[str, ...]:
    """Tags from SC1's Content Hashtag Set DocType, when it exists."""
    import frappe

    try:
        rows = frappe.get_all("Content Hashtag Set", filters={"company": company}, fields=["tags"], limit=10)
    except Exception:  # noqa: BLE001 - the DocType may not be installed yet
        return ()
    out: list[str] = []
    for row in rows:
        raw = row.get("tags") or ""
        out += [t.strip("#\" []") for t in str(raw).replace("\n", ",").split(",") if t.strip("#\" []")]
    return tuple(dict.fromkeys(out))[:30]


class FrappeMeter:
    """Reserves one AI call in the Company's monthly plan before each model call (usage.reserve)."""

    def __init__(self, company: str):
        self.company = company

    def reserve(self) -> bool:
        import frappe

        from reckon_sales_agent.constants import USAGE_AI
        from reckon_sales_agent.usage import QuotaExceeded, remaining, reserve

        if remaining(self.company, USAGE_AI) <= 0:
            return False
        try:
            reserve(self.company, USAGE_AI, 1)
        except QuotaExceeded:
            return False
        frappe.db.commit()  # no open transaction while the model works
        return True

    def record(self, skill, model, ok, input_chars, output_chars, latency_ms, note="") -> None:
        return None


def build_ai(company: str):
    """A ``ContentAI`` for this Company: the real provider, or the offline fake only where the site allows it."""
    import frappe

    from reckon_sales_agent.content_studio.ai.fake_llm import ContentFakeLLM
    from reckon_sales_agent.content_studio.ai.service import ContentAI
    from reckon_sales_agent.providers.factory import get_llm

    llm = get_llm(company, "outreach")
    if llm is None and frappe.conf.get("rsa_content_allow_fake"):
        llm = ContentFakeLLM()
    return ContentAI(llm, FrappeMeter(company))
