"""Saved templates and hashtag sets. Pure: ports only."""

from __future__ import annotations

import re

from reckon_sales_agent.content_studio import channel_rules as cr
from reckon_sales_agent.content_studio import workflow as wf
from reckon_sales_agent.content_studio.items import parse_json
from reckon_sales_agent.content_studio.ports import Deps
from reckon_sales_agent.content_studio.workflow import ContentError, not_found

_ID = re.compile(r"^(?!.*\.\.)[\w\-. :]{1,140}$")
_PLACEHOLDER = re.compile(r"\{([a-z_][a-z0-9_]{0,30})\}")


def render(body: str, values: dict) -> str:
    """Fill ``{placeholders}`` from ``values``; unknown ones are left as they are (never evaluated)."""
    return _PLACEHOLDER.sub(lambda m: str(values.get(m.group(1), m.group(0))), body or "")


def _channels(raw) -> list[str]:
    items = parse_json(raw, [])
    if not isinstance(items, list):
        raise ContentError("Choose channels from the list.", "content_invalid_channel")
    return [cr.rule(str(c)).channel for c in dict.fromkeys(items)]


def _tag_list(raw) -> list[str]:
    """Free tags of a template: a JSON list, a list, or text split at commas and new lines."""
    if isinstance(raw, str) and not raw.strip().startswith("["):
        items = re.split(r"[,\n]+", raw)
    else:
        items = parse_json(raw, [])
    if not isinstance(items, list):
        return []
    return [str(t).strip()[:40] for t in items if str(t).strip()][:20]


def _tags(raw, limit: int) -> list[str]:
    items = parse_json(raw, []) if not isinstance(raw, str) or raw.strip().startswith("[") else raw
    return cr.clean_hashtags(items)[:limit]


def _language(value) -> str:
    value = value or "English"
    if value not in wf.LANGUAGES:
        raise ContentError("Choose English or Bangla.", "content_template_invalid", "language")
    return value


def template_entry(row: dict) -> dict:
    return {"kind": "caption" if row["kind"] == "caption" else "template", "id": row["name"], "title": row["template_name"],
            "media": None, "text": row["body"], "channels": list(row.get("channels") or []),
            "language": row.get("language") or "English", "tags": list(row.get("tags") or []),
            "usage_count": int(row.get("usage_count") or 0), "template_kind": row["kind"]}


def hashtag_entry(row: dict) -> dict:
    return {"kind": "hashtag_set", "id": row["name"], "title": row["set_name"], "media": None,
            "text": " ".join(row.get("tags") or []), "channels": [row["channel"]] if row.get("channel") else [],
            "language": row.get("language") or "English", "tags": list(row.get("tags") or []),
            "usage_count": int(row.get("usage_count") or 0)}


def save_template(deps: Deps, company: str, user: str, name: str, kind: str, body: str, channels=None, language: str = "English",
                  tags=None, template: str = "") -> dict:
    wf.guard(deps.checks, company, user, "create")
    name, body = str(name or "").strip()[:140], str(body or "").strip()
    if not name or not body:
        raise ContentError("Give the template a name and some text.", "content_template_invalid", "name or body empty")
    if len(body) > 10000:
        raise ContentError("The template text can be up to 10,000 characters.", "content_template_invalid", "body long")
    if kind not in wf.TEMPLATE_KINDS:
        raise ContentError("Choose caption, post or week.", "content_template_invalid", "kind")
    fields = {"template_name": name, "kind": kind, "body": body, "channels": _channels(channels),
              "language": _language(language), "tags": _tag_list(tags)}
    if template:
        row = deps.repo.get("template", template) if _ID.match(str(template)) else None
        if not row or row["company"] != company:
            raise not_found("That template cannot be found.", f"template {template} not in {company}")
        deps.repo.update("template", template, **fields)
        deps.audit.record(company, user, "template_saved", template, name[:100])
        deps.repo.commit()
        return template_entry(deps.repo.get("template", template))
    created = deps.repo.create("template", {"company": company, "usage_count": 0, **fields})
    deps.audit.record(company, user, "template_saved", created, name[:100])
    deps.repo.commit()
    return template_entry(deps.repo.get("template", created))


def save_hashtag_set(deps: Deps, company: str, user: str, name: str, tags, channel: str = "", language: str = "English",
                     hashtag_set: str = "") -> dict:
    wf.guard(deps.checks, company, user, "create")
    name = str(name or "").strip()[:140]
    clean = _tags(tags, 30)
    if not name or not clean:
        raise ContentError("Give the set a name and at least one hashtag.", "content_template_invalid", "name or tags")
    fields = {"set_name": name, "tags": clean, "channel": cr.rule(channel).channel if channel else "",
              "language": _language(language)}
    if hashtag_set:
        row = deps.repo.get("hashtags", hashtag_set) if _ID.match(str(hashtag_set)) else None
        if not row or row["company"] != company:
            raise not_found("That hashtag set cannot be found.", f"hashtags {hashtag_set} not in {company}")
        deps.repo.update("hashtags", hashtag_set, **fields)
        deps.repo.commit()
        return hashtag_entry(deps.repo.get("hashtags", hashtag_set))
    created = deps.repo.create("hashtags", {"company": company, "usage_count": 0, **fields})
    deps.repo.commit()
    return hashtag_entry(deps.repo.get("hashtags", created))


def copy_entry(deps: Deps, company: str, user: str, kind: str, entry: str) -> dict:
    """A writer can copy a template or hashtag set to change it without touching the shared one."""
    wf.guard(deps.checks, company, user, "create")
    repo_kind = {"template": "template", "hashtag_set": "hashtags"}.get(kind)
    if not repo_kind:
        raise ContentError("Only templates and hashtag sets can be copied here.", "content_template_invalid", "kind")
    row = deps.repo.get(repo_kind, entry) if _ID.match(str(entry or "")) else None
    if not row or row["company"] != company:
        raise not_found("That entry cannot be found.", f"{kind} {entry} not in {company}")
    if repo_kind == "template":
        fields = {"template_name": f"Copy of {row['template_name']}"[:140], "kind": row["kind"], "body": row["body"],
                  "channels": list(row.get("channels") or []), "language": row.get("language") or "English",
                  "tags": list(row.get("tags") or [])}
    else:
        fields = {"set_name": f"Copy of {row['set_name']}"[:140], "tags": list(row.get("tags") or []),
                  "channel": row.get("channel") or "", "language": row.get("language") or "English"}
    created = deps.repo.create(repo_kind, {"company": company, "usage_count": 0, **fields})
    deps.audit.record(company, user, "library_copied", created, kind)
    deps.repo.commit()
    return template_entry(deps.repo.get("template", created)) if repo_kind == "template" \
        else hashtag_entry(deps.repo.get("hashtags", created))


def delete_entry(deps: Deps, company: str, user: str, kind: str, entry: str) -> dict:
    wf.guard(deps.checks, company, user, "approve")        # shared by the whole team: a manager removes it
    repo_kind = {"template": "template", "hashtag_set": "hashtags"}.get(kind)
    if not repo_kind:
        raise ContentError("Only templates and hashtag sets can be deleted here.", "content_template_invalid", "kind")
    row = deps.repo.get(repo_kind, entry) if _ID.match(str(entry or "")) else None
    if not row or row["company"] != company:
        raise not_found("That entry cannot be found.", f"{kind} {entry} not in {company}")
    deps.repo.delete(repo_kind, entry)
    deps.audit.record(company, user, "library_deleted", entry, kind)
    deps.repo.commit()
    return {"ok": True}
