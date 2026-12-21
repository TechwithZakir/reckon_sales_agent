"""Research one prospect's public website and store an evidence-backed report."""

from __future__ import annotations

import json
from urllib.parse import urlsplit, urlunsplit

import frappe
from frappe.utils import add_days, now_datetime, nowdate

from reckon_sales_agent.constants import USAGE_AI, USAGE_RESEARCH
from reckon_sales_agent.discovery.normalize import calling_code, normalize_name, normalize_phone
from reckon_sales_agent.providers.factory import get_llm
from reckon_sales_agent.providers.llm import UNTRUSTED_RULES, LLMError, untrusted
from reckon_sales_agent.research.crawl import crawl_site
from reckon_sales_agent.research.evidence import (
    AI_SCHEMA,
    PROMPT_VERSION,
    rule_facts,
    verified_ai_facts,
)
from reckon_sales_agent.research.extract import rank_emails
from reckon_sales_agent.research.identity import name_on_site
from reckon_sales_agent.research.politeness import Politeness, ResponseCache
from reckon_sales_agent.research.url_safety import fetch, is_reserved_domain, polite_user_agent
from reckon_sales_agent.usage import (
    get_settings,
    log_activity,
    platform_settings,
    remaining,
    reserve,
)

REPORT_VALID_DAYS = 180
PAGE_CACHE_SECONDS = 3600  # "Research again" within the hour reuses the pages just read


class _FrappeCache:
    """The small get/set interface ResponseCache needs, on the site's Redis cache."""

    def get(self, key):
        return frappe.cache().get_value(key)

    def set(self, key, value, ttl):
        frappe.cache().set_value(key, value, expires_in_sec=ttl)


def research_prospect(prospect_name: str) -> str | None:
    prospect = frappe.get_doc("Sales Prospect", prospect_name)
    company = prospect.company
    platform = platform_settings()
    if not platform.research_enabled:
        name = _save_report(prospect, "Skipped", [], [], {}, "Website research is switched off by the platform vendor.")
        update_identity(prospect.name)
        _qualify(prospect.name)  # score from the listing data
        return name
    _verify(prospect, platform)
    prospect.reload()
    if not prospect.website or is_reserved_domain(prospect.website):
        # Keep a record even when nothing could be researched, so reviewers see why.
        reason = "No website found for this business." if not prospect.website else "Demo website (not real)."
        name = _save_report(prospect, "Skipped", [], [], {}, reason)
        update_identity(prospect.name)
        _qualify(prospect.name)
        return name

    user_agent = polite_user_agent(platform.user_agent, platform.get("crawler_contact_url") or _contact_url())
    limits = dict(user_agent=user_agent, timeout=platform.fetch_timeout or 10,
                  max_bytes=(platform.max_page_kb or 1024) * 1024)
    home = _normalise_url(prospect.website)
    frappe.db.commit()  # no transaction across network calls

    def may_fetch():
        return None if remaining(company, USAGE_RESEARCH) > 0 else "Monthly research limit reached."

    def on_fetched():
        reserve(company, USAGE_RESEARCH, 1, prospect)

    try:
        crawl = crawl_site(home, politeness=Politeness(user_agent, fetcher=fetch, timeout=limits["timeout"]),
                           max_pages=platform.max_pages_per_site or 4, cache=ResponseCache(_FrappeCache(), PAGE_CACHE_SECONDS),
                           default_country=_default_country(prospect), may_fetch=may_fetch, on_fetched=on_fetched,
                           **limits)
    finally:
        frappe.db.commit()
    pages, errors = crawl.pages, crawl.errors
    if crawl.home_state == "disallowed":
        name = _save_report(prospect, "Blocked", [], [], {}, "The website's robots.txt disallows our crawler.")
        update_identity(prospect.name)
        _qualify(prospect.name)  # still score from the listing data
        return name

    if not pages:
        name = _save_report(prospect, "Failed", [], [], {}, "; ".join(errors)[:500] or "No page could be fetched.")
        update_identity(prospect.name)
        _qualify(prospect.name)  # an unreachable site must not leave a real lead unscored
        return name

    profile = _profile_for(prospect)
    facts = rule_facts(pages, profile or {})
    ai_data, method, model = {}, "rules", None
    llm = get_llm(company, "research")
    if llm and remaining(company, USAGE_AI) > 0:
        try:
            reserve(company, USAGE_AI, 1, prospect)
            frappe.db.commit()
            ai_data = llm.complete_json(_system_prompt(company), _user_prompt(prospect, pages), AI_SCHEMA)
            ai_facts, dropped = verified_ai_facts(ai_data, pages)
            facts.extend(ai_facts)
            if dropped:
                errors.append(f"{len(dropped)} AI statements dropped: no matching evidence on the pages.")
            method, model = "rules+ai", llm.model
        except LLMError as exc:
            errors.append(str(exc))
    status = "Done" if not errors else "Partial"
    name = _save_report(prospect, status, pages, facts, ai_data, "; ".join(errors)[:500], method, model)
    _reestablish_from_website(prospect, pages)
    _enrich(prospect, pages)
    update_identity(prospect.name)
    _qualify(prospect.name)
    return name


def _verify(prospect, platform) -> None:
    """Search the web for the business: find its website, or confirm the one we have.

    Skipped when two or more independent sources already found the business
    (it is corroborated) and it has a website, to keep search costs down.
    """
    from reckon_sales_agent.connectors.base import ConnectorError
    from reckon_sales_agent.discovery.normalize import normalize_domain
    from reckon_sales_agent.providers.router import active, web_search
    from reckon_sales_agent.research.identity import origins
    from reckon_sales_agent.research.website_finder import pick_website

    corroborated = len(origins((prospect.get("sources_seen") or "").splitlines())) >= 2
    if prospect.website and corroborated:
        return
    if not active("web_search"):
        if not prospect.website:
            found = _find_website(prospect, platform)  # older Maps-provider website finder
            if found:
                prospect.db_set("website", found)
        return
    if remaining(prospect.company, USAGE_RESEARCH) <= 0:
        return
    reserve(prospect.company, USAGE_RESEARCH, 1, prospect)
    frappe.db.commit()  # no transaction across the network call
    try:
        rows, provider = web_search(" ".join(filter(None, (prospect.business_name, prospect.city))), count=8)
    except ConnectorError:
        return
    if not prospect.website:
        found = pick_website(rows, prospect.business_name)
        if found:
            prospect.db_set({"website": found, "domain": normalize_domain(found), "search_confirmed": 1})
            log_activity(prospect.company, "website_found", prospect, f"{found} via {provider}", "agent")
        return
    domain = normalize_domain(prospect.website)
    if domain and any(normalize_domain(row["url"]) == domain for row in rows):
        prospect.db_set("search_confirmed", 1)


def update_identity(prospect_name: str) -> None:
    """Recompute identity confidence from sources, the website and the web search."""
    from reckon_sales_agent.research.identity import identity_confidence

    prospect = frappe.get_doc("Sales Prospect", prospect_name)
    website_confirmed = phone_confirmed = False
    if prospect.latest_research:
        report = frappe.get_doc("Sales Research Report", prospect.latest_research)
        website_confirmed = report.status in ("Done", "Partial")
        country = _default_country(prospect)
        phone = normalize_phone(prospect.phone, country)
        phone_confirmed = bool(phone) and any(
            row.statement.startswith("Public phone:") and normalize_phone(row.statement.split(":", 1)[1], country) == phone
            for row in report.facts)
    sources = (prospect.get("sources_seen") or prospect.source_type or "").splitlines()
    confidence, reasons = identity_confidence(sources, website_confirmed=website_confirmed,
                                              phone_confirmed=phone_confirmed,
                                              search_confirmed=bool(prospect.get("search_confirmed")))
    prospect.db_set({"identity_confidence": confidence, "identity_notes": " ".join(reasons)[:1000]},
                    update_modified=False)


def _find_website(prospect, platform) -> str | None:
    """Look the business up on Google Search (ScrapingBee or Scrapingdog) when the listing had no website."""
    if not platform.get("maps_terms_ack"):
        return None
    provider, key = None, None
    for name in ("scrapingbee", "scrapingdog"):
        if platform.get(f"{name}_enabled"):
            key = platform.get_password(f"{name}_api_key", raise_exception=False)
            if key:
                provider = name
                break
    if not provider or remaining(prospect.company, USAGE_RESEARCH) <= 0:
        return None
    from reckon_sales_agent.discovery.normalize import normalize_domain
    from reckon_sales_agent.research.website_finder import find_website

    reserve(prospect.company, USAGE_RESEARCH, 1, prospect)
    frappe.db.commit()
    website = find_website(key, prospect.business_name, prospect.city, provider=provider)
    if website:
        prospect.db_set("domain", normalize_domain(website))
        log_activity(prospect.company, "website_found", prospect, website, "agent")
    return website


def _normalise_url(website: str) -> str:
    url = website.strip()
    if "://" not in url:
        url = "https://" + url
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", "", ""))


def _contact_url() -> str:
    """A public page a site owner can open to learn who crawls them (the platform's own site address)."""
    try:
        return frappe.utils.get_url()
    except Exception:
        return ""


def _default_country(prospect) -> str:
    """Calling code for numbers written without a country code: the prospect's country, else the campaign market."""
    country = prospect.get("country")
    if not country and prospect.get("discovery_campaign"):
        from reckon_sales_agent.discovery.targeting import market_country

        targeting = frappe.db.get_value("Sales Discovery Campaign", prospect.discovery_campaign, "targeting_profile")
        if targeting:
            profile = frappe.get_doc("Sales Targeting Profile", targeting).as_dict()
            country = market_country(profile)
    return calling_code(country)


def _profile_for(prospect) -> dict | None:
    """Qualification profile, with the segment's buying signals added to the need keywords."""
    from reckon_sales_agent.research.identity import signal_keywords

    name = targeting = None
    if prospect.discovery_campaign:
        name, targeting = frappe.db.get_value("Sales Discovery Campaign", prospect.discovery_campaign,
                                              ["qualification_profile", "targeting_profile"]) or (None, None)
    name = name or frappe.db.get_value("Sales Qualification Profile", {"company": prospect.company},
                                       "name", order_by="creation asc")
    profile = frappe.get_doc("Sales Qualification Profile", name).as_dict() if name else {}
    interests = frappe.db.get_value("Sales Targeting Profile", targeting, "interests") if targeting else None
    profile["need_keywords"] = "\n".join(filter(None, [profile.get("need_keywords"), *signal_keywords(interests)]))
    return profile


def _system_prompt(company: str) -> str:
    sells = get_settings(company).company_profile or "business software and services"
    return (
        "You research companies for a B2B sales team in Bangladesh. The seller offers: "
        f"{sells}\n\n{UNTRUSTED_RULES}\n\n"
        "Report only what the pages show. Every fact must quote a short excerpt copied "
        "exactly from the page text and give that page's URL. Put guesses in "
        "'inferences', never in 'facts'. List what you could not find in 'unknowns'. "
        "Never invent contact details. Pages may be in English or Bangla."
    )


def _user_prompt(prospect, pages) -> str:
    blocks = [untrusted(page.url, f"TITLE: {page.title}\nDESCRIPTION: {page.description}\nTEXT: {page.text[:8000]}")
              for page in pages]
    return (
        f"Company: {prospect.business_name}\nIndustry (from source): {prospect.industry or 'unknown'}\n"
        f"City: {prospect.city or 'unknown'}\n\nWebsite pages:\n" + "\n\n".join(blocks)
    )


def _save_report(prospect, status, pages, facts, ai_data, error, method="rules", model=None) -> str:
    report = frappe.get_doc({
        "doctype": "Sales Research Report",
        "company": prospect.company,
        "prospect": prospect.name,
        "status": status,
        "researched_at": now_datetime(),
        "expires_on": add_days(nowdate(), REPORT_VALID_DAYS),
        "method": method,
        "model": model,
        "prompt_version": PROMPT_VERSION if model else None,
        "summary": (ai_data.get("summary") or "")[:2000] or _rule_summary(pages),
        "recommended_offer": (ai_data.get("recommended_offer") or "")[:1000],
        "unknowns": "\n".join(str(u)[:200] for u in (ai_data.get("unknowns") or [])[:10]),
        "pages_reviewed": "\n".join(page.url for page in pages),
        "facts": [fact.as_row() for fact in facts][:60],
        "error": error or None,
    }).insert(ignore_permissions=True)
    prospect.db_set({
        "latest_research": report.name,
        "research_status": "Done" if status in ("Done", "Partial") else "Skipped" if status == "Skipped" else "Failed",
    })
    log_activity(prospect.company, f"research_{status.lower()}", prospect, f"{len(facts)} facts", "agent")
    frappe.db.commit()
    return report.name


def _rule_summary(pages) -> str:
    if not pages:
        return ""
    first = pages[0]
    return " ".join(filter(None, [first.title, first.description]))[:1000]


def _reestablish_from_website(prospect, pages) -> None:
    """Fields confirmed on the company's own site no longer depend on the discovery source."""
    prospect.reload()
    provenance = json.loads(prospect.provenance_json or "{}")
    site = {"source": "company_website", "retrieved_at": str(now_datetime()), "retention_days": None,
            "attribution": None}
    social = sorted({link for page in pages for link in getattr(page, "social_profiles", [])})
    updates_social = "\n".join(social[:10]) or None
    emails = rank_emails([e for page in pages for e in page.emails], prospect.website or "")
    phones = list(dict.fromkeys(p for page in pages for p in page.phones))
    country = _default_country(prospect)
    updates = {}
    if not prospect.email and emails:
        updates["email"] = emails[0]
        provenance["email"] = site
    if not prospect.phone and phones:
        updates["phone"] = phones[0]
        provenance["phone"] = site
    elif prospect.phone and normalize_phone(prospect.phone, country) in {normalize_phone(p, country) for p in phones}:
        provenance["phone"] = site  # the listing's number is printed on the business's own site
    provenance["website"] = site
    text = " ".join(f"{p.title} {p.text}" for p in pages).lower()
    if name_on_site(normalize_name(prospect.business_name), normalize_name(text)):
        provenance["business_name"] = site
    if updates_social:
        updates["social_profiles"] = updates_social
    updates["provenance_json"] = json.dumps(provenance, sort_keys=True)
    remaining_restricted = [f for f, info in provenance.items() if (info or {}).get("retention_days")]
    if not remaining_restricted:
        updates["retention_until"] = None
    prospect.db_set(updates)


def _enrich(prospect, pages) -> None:
    """Record where each contact value came from and how sure we are. Never stops research."""
    try:
        from reckon_sales_agent.enrichment.merge import merge_all
        from reckon_sales_agent.enrichment.service import apply_merge, observations_from_provenance
        from reckon_sales_agent.enrichment.wire import observations_from_pages

        prospect.reload()
        best = rank_emails([e for page in pages for e in page.emails], prospect.website or "")
        found = observations_from_pages(pages, best_email=best[0] if best else "")
        if not found:
            return
        earlier = observations_from_provenance(json.loads(prospect.provenance_json or "{}"))
        apply_merge(prospect.company, prospect.name, merge_all(earlier + found))
    except Exception:
        frappe.log_error(title="Enrichment skipped", message=frappe.get_traceback())


def _qualify(prospect_name: str) -> None:
    from reckon_sales_agent.qualification.service import qualify_prospect

    qualify_prospect(prospect_name)
