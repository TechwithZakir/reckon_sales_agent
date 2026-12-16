"""Chat and channels: the settings API behind the "Chat and channels" page (design 7, 8.3). Staff only; writes are (M).

* The Company always comes from the signed-in user (``tenant.current_company``), never from an argument.
* Secrets (API keys, webhook secrets) are write-only: shown once when made, never returned again, never logged.
* Every answer is plain language; a refusal says what to do next.
"""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from reckon_sales_agent.conversations.channels import api as api_channel
from reckon_sales_agent.conversations.channels.base import get_adapter, load_inbox_ref
from reckon_sales_agent.conversations.errors import ChannelError
from reckon_sales_agent.conversations.types import OutboundMessage
from reckon_sales_agent.conversations.widget import config as widget_config
from reckon_sales_agent.conversations.widget import session as sessions
from reckon_sales_agent.tenant import current_company, get_tenant_doc

CHANNEL_TYPES = ("Website", "Email", "WhatsApp", "Messenger", "Instagram", "Telegram", "API")
# What a channel is called on the page, and whether it can be created today.
CHANNEL_CATALOG = (
    {"type": "Website", "label": "Website chat", "ready": True,
     "help": "A chat bubble on your own website. Visitors write to you; you answer in Conversations."},
    {"type": "Email", "label": "Email", "ready": True,
     "help": "Mail sent to one of your email accounts opens a conversation. Your replies go out from the same address."},
    {"type": "WhatsApp", "label": "WhatsApp", "ready": True,
     "help": "Your WhatsApp number. You can reply freely for 24 hours after the customer writes; after that, a template."},
    {"type": "Messenger", "label": "Facebook Messenger", "ready": True,
     "help": "Messages to your Facebook Page. Connect the Page first in Integrations."},
    {"type": "Instagram", "label": "Instagram", "ready": True,
     "help": "Direct messages to your Instagram business account. Connect it first in Integrations."},
    {"type": "API", "label": "Your own app (API)", "ready": True,
     "help": "Your developers send messages in with a key and receive replies on a web address you choose."},
    {"type": "Telegram", "label": "Telegram", "ready": True,
     "help": "A Telegram bot. Customers write to your bot; you answer in Conversations. Make the bot with BotFather first."},
)
INBOX_FIELDS = ("title", "enabled", "away_message", "allow_attachments", "language_default", "auto_assignment",
                "max_open_per_agent", "reopen_window_hours", "business_hours", "sla_policy", "csat_enabled",
                "csat_message", "visibility_mode", "default_team")
SELECTS = {"auto_assignment": ("Off", "Round robin", "Least busy"),
           "visibility_mode": ("All members", "Assigned and team", "Assigned only")}
LINKS = {"business_hours": "Conv Business Hours", "sla_policy": "Conv SLA Policy", "default_team": "Conv Team"}


def _manager() -> None:
    from reckon_sales_agent.api_studio import _can_manage

    if not _can_manage():
        frappe.throw(_("Ask a Sales Agent admin or manager to do this."), frappe.PermissionError)


def _plain(exc: ChannelError):
    frappe.throw(_(exc.message_for_user), frappe.ValidationError)


def _inbox(name: str, ptype: str = "read"):
    """A Conv Inbox of this Company, or the same plain refusal for a missing one and another Company's."""
    company = current_company()
    if not name or not frappe.db.exists("Conv Inbox", {"name": name, "company": company}):
        frappe.throw(_("This inbox was not found."), frappe.DoesNotExistError)
    return get_tenant_doc("Conv Inbox", name, ptype)


def _health(doc) -> dict:
    try:
        ref = load_inbox_ref(doc.company, doc.name)
        health = get_adapter(doc.channel_type).health(ref)
        return {"ok": health.ok, "detail": _(health.detail)}
    except ChannelError as exc:
        return {"ok": False, "detail": _(exc.message_for_user)}


def _row(doc) -> dict:
    row = {"name": doc.name, "title": doc.title, "channel_type": doc.channel_type, "enabled": bool(doc.enabled),
           "health": _health(doc), "modified": str(doc.modified)}
    if doc.channel_type == "Website":
        from reckon_sales_agent.conversations.widget.store import FrappeStore

        row["held"] = FrappeStore().count_held(doc.company, doc.name)  # messages waiting in the spam review list
    return row


# --------------------------------------------------------------------------- reading


@frappe.whitelist(methods=["GET"])
def channel_options() -> dict:
    """What the "Add a channel" wizard offers: channel types and the accounts this Company has connected."""
    _manager()
    company = current_company()
    social = frappe.get_all("Sales Social Account", filters={"company": company, "enabled": 1},
                            fields=["name", "platform", "account_name"], limit=50)
    from reckon_sales_agent.usage import get_settings

    settings = get_settings(company)
    email_account = settings.get("email_account")
    email = [{"name": email_account, "email": frappe.db.get_value("Email Account", email_account, "email_id")}] \
        if email_account and frappe.db.exists("Email Account", email_account) else []
    from reckon_sales_agent.api_channels import _wa_accounts

    whatsapp = [{"name": a.name, "label": a.account_name or a.name} for a in _wa_accounts(company)]
    if settings.get("whatsapp_account") and not any(a["name"] == settings.get("whatsapp_account") for a in whatsapp):
        whatsapp.append({"name": settings.get("whatsapp_account"), "label": settings.get("whatsapp_account")})
    return {"channels": [{**c, "label": _(c["label"]), "help": _(c["help"])} for c in CHANNEL_CATALOG],
            "facebook_pages": [{"name": s.name, "label": s.account_name} for s in social if s.platform == "Facebook Page"],
            "instagram_accounts": [{"name": s.name, "label": s.account_name} for s in social if s.platform == "Instagram"],
            "email_accounts": email, "whatsapp_accounts": whatsapp,
            "teams": frappe.get_all("Conv Team", filters={"company": company}, fields=["name", "title"], limit=100),
            "hours": frappe.get_all("Conv Business Hours", filters={"company": company}, fields=["name", "title"], limit=100)}


@frappe.whitelist(methods=["GET"])
def list_inboxes() -> list[dict]:
    company = current_company()
    names = frappe.get_all("Conv Inbox", filters={"company": company}, pluck="name", order_by="creation asc", limit=200)
    out = []
    for n in names:
        doc = get_tenant_doc("Conv Inbox", n)
        row = _row(doc)
        # The Customer rating settings screen reads these two from the list (it showed "Does not ask" for every inbox).
        row.update({"csat_enabled": 1 if doc.get("csat_enabled") else 0, "csat_message": doc.get("csat_message") or ""})
        out.append(row)
    return out


@frappe.whitelist(methods=["GET"])
def get_inbox(inbox: str) -> dict:
    doc = _inbox(inbox)
    data = _row(doc)
    data.update({k: doc.get(k) for k in INBOX_FIELDS if k != "enabled" and k != "title"})
    data.update({"social_account": doc.get("social_account"), "email_account": doc.get("email_account"),
                 "whatsapp_account": doc.get("whatsapp_account"),
                 "members": [m.user for m in doc.get("members") or []]})
    if doc.channel_type == "Website":
        data["widget"] = _widget_view(doc.name)
    if doc.channel_type == "API":
        data["api"] = _api_view(doc)
    if doc.channel_type == "Telegram":
        data["telegram"] = _telegram_view(doc)
    return data


def _telegram_view(doc) -> dict:
    from frappe.utils.password import get_decrypted_password

    # Only whether the bot is connected and its public name: the token and the webhook secret are never sent back.
    connected = bool(get_decrypted_password("Conv Inbox", doc.name, "telegram_secret", raise_exception=False))
    return {"connected": connected, "bot": doc.get("external_ref") or ""}


def _widget_view(inbox: str) -> dict | None:
    company = current_company()
    row = frappe.db.get_value("Conv Widget Config", {"company": company, "inbox": inbox}, "*", as_dict=True)
    if not row:
        return None
    keys = ("public_key", "allowed_origins", "title", "welcome_text", "tagline", "colour", "position", "launcher_label",
            "locale_default", "prechat_enabled", "prechat_intro", "collect_email_mode", "consent_text", "consent_link",
            "offhours_mode", "max_new_sessions_per_hour", "max_messages_per_session_per_hour", "captcha_mode",
            "turnstile_site_key", "allow_visitor_attachments")
    data = {k: row.get(k) for k in keys}
    data["origins_set"] = bool(sessions.allowed_list(row.get("allowed_origins")))
    from frappe.utils.password import get_decrypted_password

    # Only whether a secret is saved: the secret itself is never sent back to the browser.
    data["captcha_secret_set"] = bool(get_decrypted_password("Conv Widget Config", row.name, "turnstile_secret",
                                                              raise_exception=False))
    return data


def _api_view(doc) -> dict:
    from frappe.utils.password import get_decrypted_password

    hint = get_decrypted_password("Conv Inbox", doc.name, "api_key_hint", raise_exception=False) or ""
    hook = frappe.db.get_value("Sales Webhook Subscription", doc.external_ref, ["url", "active"], as_dict=True) \
        if doc.get("external_ref") else None
    return {"key_set": bool(hint), "key_hint": hint, "webhook_url": hook.url if hook else "",
            "webhook_active": bool(hook and hook.active)}


@frappe.whitelist(methods=["GET"])
def get_widget_config(inbox: str) -> dict:
    doc = _inbox(inbox)
    if doc.channel_type != "Website":
        frappe.throw(_("This inbox is not a website chat."), frappe.ValidationError)
    return _widget_view(doc.name) or {}


@frappe.whitelist(methods=["GET"])
def embed_snippet(inbox: str) -> dict:
    """The one-line code to paste into the website, built for this site's own address."""
    doc = _inbox(inbox)
    if doc.channel_type != "Website":
        frappe.throw(_("Only a website chat has an embed code."), frappe.ValidationError)
    try:
        code = widget_config.embed_snippet(doc.company, doc.name, frappe.utils.get_url())
    except ChannelError as exc:
        _plain(exc)
    origins = sessions.allowed_list(frappe.db.get_value("Conv Widget Config", {"company": doc.company, "inbox": doc.name},
                                                       "allowed_origins"))
    return {"snippet": code, "ready": bool(origins),
            "note": _("Add your website under Allowed websites first, or the chat stays hidden.") if not origins else ""}


@frappe.whitelist(methods=["GET"])
def list_held_messages(inbox: str | None = None) -> list[dict]:
    """Messages the spam check held back on this Company's website chats, newest first (M to act, managers only to see)."""
    _manager()
    company = current_company()
    if inbox:
        _inbox(inbox)  # the same plain refusal for a missing inbox and another Company's
    from reckon_sales_agent.conversations.widget import review
    from reckon_sales_agent.conversations.widget.store import FrappeStore

    return [{**row, "reason": _(row["reason"])} for row in review.held_views(FrappeStore(), company, inbox or None)]


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=60)
def review_held_message(session: str, item: str, action: str) -> dict:
    """Approve (it becomes a normal conversation message) or dismiss (it is deleted) one held message (M)."""
    _manager()
    company = current_company()
    if action not in ("approve", "dismiss"):
        frappe.throw(_("Choose approve or dismiss."), frappe.ValidationError)
    from reckon_sales_agent.conversations.widget import review
    from reckon_sales_agent.conversations.widget.store import FrappeStore, _utcnow

    store = FrappeStore()
    try:
        if action == "dismiss":
            review.dismiss(store, company, str(session)[:64], str(item)[:32])
            _audit(company, "spam_dismissed", _held_inbox(company, session))
            return {"done": "dismissed"}
        user = frappe.session.user
        try:
            frappe.set_user("Administrator")  # the system records a message the reviewer accepted for the Company
            from reckon_sales_agent.conversations import intake

            result = review.approve(store, lambda c, m: intake.receive_message(c, m), company, str(session)[:64],
                                    str(item)[:32], _utcnow())
        finally:
            frappe.set_user(user)
        _audit(company, "spam_approved", _held_inbox(company, session))
        return {"done": "approved", "conversation": result.conversation}
    except ChannelError as exc:
        _plain(exc)


def _held_inbox(company: str, session: str) -> str:
    return frappe.db.get_value("Conv Visitor Session", {"company": company, "session_id": str(session)[:64]}, "inbox") or ""


@frappe.whitelist(methods=["GET"])
def channel_health(inbox: str) -> dict:
    return _health(_inbox(inbox))


# --------------------------------------------------------------------------- writing (M)


def _clean_inbox_values(raw: dict, company: str) -> dict:
    values: dict = {}
    if "title" in raw:
        title = " ".join(str(raw["title"] or "").split())[:80]
        if not title:
            frappe.throw(_("Give this inbox a name."), frappe.ValidationError)
        values["title"] = title
    for key in ("enabled", "allow_attachments", "csat_enabled"):
        if key in raw:
            values[key] = 1 if str(raw[key]).lower() in ("1", "true", "yes", "on") else 0
    for key in ("away_message", "csat_message"):
        if key in raw:
            values[key] = widget_config._clean_text(raw[key], 500)
    if "language_default" in raw:
        values["language_default"] = raw["language_default"] if raw["language_default"] in ("en", "bn") else "en"
    for key, allowed in SELECTS.items():
        if key in raw:
            if raw[key] not in allowed:
                frappe.throw(_("Choose one of: {0}.").format(", ".join(allowed)), frappe.ValidationError)
            values[key] = raw[key]
    for key, doctype in LINKS.items():
        if key in raw:
            value = raw[key] or None
            if value and not frappe.db.exists(doctype, {"name": value, "company": company}):
                frappe.throw(_("That choice was not found in your company."), frappe.ValidationError)
            values[key] = value
    for key, low, high in (("max_open_per_agent", 0, 500), ("reopen_window_hours", 0, 24 * 90)):
        if key in raw:
            try:
                values[key] = max(low, min(high, int(raw[key] or 0)))
            except (TypeError, ValueError):
                frappe.throw(_("Enter a whole number."), frappe.ValidationError)
    return values


def _channel_links(channel: str, raw: dict, company: str) -> dict:
    """The account an inbox reads from, checked to belong to this Company and to fit the channel."""
    out: dict = {}
    if channel in ("Messenger", "Instagram") and "social_account" in raw:
        platform = "Facebook Page" if channel == "Messenger" else "Instagram"
        row = frappe.db.get_value("Sales Social Account", raw["social_account"],
                                  ["company", "platform", "enabled", "account_id"], as_dict=True) if raw["social_account"] else None
        if not row or row.company != company or row.platform != platform or not row.enabled:
            frappe.throw(_("Connect your {0} account in Integrations first, then choose it here.").format(
                "Facebook Page" if channel == "Messenger" else "Instagram"), frappe.ValidationError)
        out["social_account"], out["external_ref"] = raw["social_account"], row.account_id
    if channel == "Email" and "email_account" in raw:
        from reckon_sales_agent.usage import get_settings

        chosen = raw["email_account"]
        if not chosen or chosen != get_settings(company).get("email_account"):
            frappe.throw(_("Choose your company's email account. Set it up first under Email settings."),
                         frappe.ValidationError)
        out["email_account"] = chosen
    if channel == "WhatsApp" and "whatsapp_account" in raw:
        from reckon_sales_agent.api_channels import _wa_accounts
        from reckon_sales_agent.usage import get_settings

        allowed = {a.name for a in _wa_accounts(company)} | {get_settings(company).get("whatsapp_account")}
        if raw["whatsapp_account"] not in allowed:
            frappe.throw(_("Choose one of your WhatsApp numbers."), frappe.ValidationError)
        out["whatsapp_account"] = raw["whatsapp_account"]
    return out


def _set_members(doc, users, company: str) -> None:
    if users is None:
        return
    if not isinstance(users, list):
        frappe.throw(_("Choose people from the list."), frappe.ValidationError)
    team = set(frappe.get_all("Tenant User Assignment", filters={"company": company, "active": 1}, pluck="user"))
    wanted = []
    for user in users[:200]:
        if user not in team:
            frappe.throw(_("{0} is not part of your team.").format(frappe.utils.escape_html(str(user))[:80]),
                         frappe.ValidationError)
        if user not in wanted:
            wanted.append(user)
    doc.set("members", [])
    for user in wanted:
        doc.append("members", {"user": user})


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=60)
def save_inbox(data: str | dict) -> dict:
    """Create or change an inbox (M). ``data`` holds ``name`` (to change), ``channel_type`` (to create) and the settings."""
    _manager()
    raw = json.loads(data) if isinstance(data, str) else dict(data or {})
    company = current_company()
    if raw.get("name"):
        doc = _inbox(raw["name"], "write")
        channel = doc.channel_type
    else:
        channel = raw.get("channel_type")
        if channel not in CHANNEL_TYPES:
            frappe.throw(_("Choose what kind of channel to add."), frappe.ValidationError)
        if not str(raw.get("title") or "").strip():
            frappe.throw(_("Give this inbox a name."), frappe.ValidationError)
        doc = frappe.new_doc("Conv Inbox")
        doc.company, doc.channel_type, doc.enabled = company, channel, 1
    values = _clean_inbox_values(raw, company)
    values.update(_channel_links(channel, raw, company))
    for key, value in values.items():
        doc.set(key, value)
    if "members" in raw:
        _set_members(doc, raw["members"], company)
    doc.save() if not doc.is_new() else doc.insert()
    if channel == "Website" and not frappe.db.exists("Conv Widget Config", {"company": company, "inbox": doc.name}):
        _new_widget_config(doc)
    _audit(company, "inbox_saved", doc.name)
    return get_inbox(doc.name)


def _new_widget_config(inbox_doc) -> None:
    key = widget_config.new_public_key()
    while frappe.db.exists("Conv Widget Config", {"public_key": key}):  # site-wide unique, enforced here (no DB index yet)
        key = widget_config.new_public_key()
    frappe.get_doc({"doctype": "Conv Widget Config", "company": inbox_doc.company, "inbox": inbox_doc.name, "public_key": key,
                    "allowed_origins": "", "title": inbox_doc.title, "colour": "blue", "position": "Right",
                    "locale_default": inbox_doc.get("language_default") or "en", "max_new_sessions_per_hour": 60,
                    "max_messages_per_session_per_hour": 60}).insert()


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60)
def delete_inbox(inbox: str) -> dict:
    """Delete an inbox that has no conversations (M). One with history is switched off instead."""
    _manager()
    doc = _inbox(inbox, "delete")
    if frappe.db.exists("Sales Conversation", {"company": doc.company, "inbox": doc.name}):
        frappe.throw(_("This inbox has conversations, so it cannot be deleted. Switch it off instead."), frappe.ValidationError)
    for name in frappe.get_all("Conv Widget Config", filters={"company": doc.company, "inbox": doc.name}, pluck="name"):
        widget_config.forget_cached(frappe.db.get_value("Conv Widget Config", name, "public_key"))
        frappe.delete_doc("Conv Widget Config", name)
    frappe.delete_doc("Conv Inbox", doc.name)
    _audit(doc.company, "inbox_deleted", doc.name)
    return {"deleted": True}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=60)
def save_widget_config(inbox: str, data: str | dict) -> dict:
    """Change the chat's look, texts, pre-chat form, allowed websites and limits (M). Bad input is refused with a plain reason."""
    _manager()
    doc = _inbox(inbox, "write")
    if doc.channel_type != "Website":
        frappe.throw(_("This inbox is not a website chat."), frappe.ValidationError)
    raw = json.loads(data) if isinstance(data, str) else dict(data or {})
    try:
        values = widget_config.clean_widget_values(raw)
        secret = widget_config.clean_secret(raw)
    except ChannelError as exc:
        _plain(exc)
    name = frappe.db.get_value("Conv Widget Config", {"company": doc.company, "inbox": doc.name}, "name")
    if not name:
        _new_widget_config(doc)
        name = frappe.db.get_value("Conv Widget Config", {"company": doc.company, "inbox": doc.name}, "name")
    cfg = frappe.get_doc("Conv Widget Config", name)
    for key, value in values.items():
        cfg.set(key, value)
    if secret:
        cfg.set("turnstile_secret", secret)
    cfg.save()
    widget_config.forget_cached(cfg.public_key)
    _audit(doc.company, "widget_saved", doc.name)
    return _widget_view(doc.name)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=300)
def rotate_widget_key(inbox: str) -> dict:
    """A new public key (M). The old embed code stops working at once; paste the new code on the website."""
    _manager()
    doc = _inbox(inbox, "write")
    if doc.channel_type != "Website":
        frappe.throw(_("This inbox is not a website chat."), frappe.ValidationError)
    name = frappe.db.get_value("Conv Widget Config", {"company": doc.company, "inbox": doc.name}, "name")
    if not name:
        _new_widget_config(doc)
        return embed_snippet(inbox)
    cfg = frappe.get_doc("Conv Widget Config", name)
    old = cfg.public_key
    key = widget_config.new_public_key()
    while frappe.db.exists("Conv Widget Config", {"public_key": key}):
        key = widget_config.new_public_key()
    frappe.db.set_value("Conv Widget Config", name, "public_key", key)  # the field is read-only in the form on purpose
    widget_config.forget_cached(old)
    widget_config.forget_cached(key)
    _audit(doc.company, "widget_key_rotated", doc.name)
    return embed_snippet(inbox)


def _make_key(doc) -> str:
    from frappe.utils.password import set_encrypted_password

    key, digest = api_channel.new_api_key(doc.name)
    set_encrypted_password("Conv Inbox", doc.name, digest, "api_key_hash")
    set_encrypted_password("Conv Inbox", doc.name, "…" + key[-4:], "api_key_hint")
    _audit(doc.company, "api_key_made", doc.name)
    return key


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=300)
def create_api_key(inbox: str) -> dict:
    """Make the API key (M). It is shown once: copy it now. Only a fingerprint is kept."""
    _manager()
    doc = _inbox(inbox, "write")
    if doc.channel_type != "API":
        frappe.throw(_("Only an API inbox has an API key."), frappe.ValidationError)
    if _api_view(doc)["key_set"]:
        frappe.throw(_("This inbox already has a key. Use “Make a new key” to replace it."), frappe.ValidationError)
    return {"key": _make_key(doc), "note": _("Copy this key now. For your safety it is not shown again.")}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=300)
def rotate_api_key(inbox: str) -> dict:
    """Replace the API key (M). The old key stops working at once."""
    _manager()
    doc = _inbox(inbox, "write")
    if doc.channel_type != "API":
        frappe.throw(_("Only an API inbox has an API key."), frappe.ValidationError)
    return {"key": _make_key(doc), "note": _("The old key no longer works. Copy this one now; it is not shown again.")}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=300)
def save_api_webhook(inbox: str, url: str, rotate_secret: int = 0) -> dict:
    """Where replies are sent (M). The address must be a public https address. A signing secret is made the first time
    (or on request) and shown once; check the ``Reckon-Webhook-Signature`` header with it."""
    _manager()
    doc = _inbox(inbox, "write")
    if doc.channel_type != "API":
        frappe.throw(_("Only an API inbox has a webhook."), frappe.ValidationError)
    from reckon_sales_agent.campaigns.webhook_events import safe_url
    from reckon_sales_agent.research.url_safety import UnsafeURL, validate_url

    address = safe_url(url)
    if not address:
        frappe.throw(_("The address must start with https:// and have no spaces."), frappe.ValidationError)
    try:
        validate_url(address)
    except UnsafeURL:
        frappe.throw(_("This address is not a public website address we can send to."), frappe.ValidationError)
    secret = None
    sub = get_tenant_doc("Sales Webhook Subscription", doc.external_ref, "write") if doc.get("external_ref") and \
        frappe.db.exists("Sales Webhook Subscription", {"name": doc.external_ref, "company": doc.company}) else None
    if sub is None:
        sub = frappe.new_doc("Sales Webhook Subscription")
        sub.company = doc.company
        sub.description = f"Replies from {doc.title}"[:140]
        secret = frappe.generate_hash(length=40)
    elif int(rotate_secret or 0):
        secret = frappe.generate_hash(length=40)
    sub.url, sub.active = address, 1
    sub.events = "conversation.reply"
    if secret:
        sub.secret = secret
    sub.save() if not sub.is_new() else sub.insert()
    if doc.external_ref != sub.name:
        frappe.db.set_value("Conv Inbox", doc.name, "external_ref", sub.name)
    _audit(doc.company, "api_webhook_saved", doc.name)
    return {"url": address, "secret": secret,
            "note": _("Copy the secret now; it is not shown again.") if secret else _("Address saved.")}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=300)
def ensure_whatsapp_inbox() -> dict:
    """Make the WhatsApp inbox for the account this Company connected (Integrations), so it shows in this list at once.
    Safe to call again: it only creates the inbox when there is a chosen account and no WhatsApp inbox yet."""
    _manager()
    company = current_company()
    from reckon_sales_agent.conversations import intake
    from reckon_sales_agent.conversations.channels.whatsapp import inbox_needed
    from reckon_sales_agent.usage import get_settings

    account = get_settings(company).get("whatsapp_account")
    existing = frappe.get_all("Conv Inbox", filters={"company": company, "channel_type": "WhatsApp"}, pluck="name", limit=1)
    if not inbox_needed(account, existing):
        return {"created": False, "inbox": existing[0] if existing else None}
    name = intake.default_inbox(company, "WhatsApp", account)
    frappe.db.commit()
    return {"created": True, "inbox": name}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=300)
def connect_telegram(inbox: str, token: str) -> dict:
    """Connect the bot (M): checks the token with Telegram, keeps it encrypted, and points Telegram's webhook at this site
    with a new random secret. The token is never shown again."""
    _manager()
    doc = _inbox(inbox, "write")
    if doc.channel_type != "Telegram":
        frappe.throw(_("Only a Telegram inbox has a bot."), frappe.ValidationError)
    from frappe.utils.password import set_encrypted_password

    from reckon_sales_agent.providers import telegram as api

    token = str(token or "").strip()
    url = frappe.utils.get_url()
    if not url.startswith("https://"):
        frappe.throw(_("Telegram only talks to a secure (https) site address."), frappe.ValidationError)
    secret = frappe.generate_hash(length=32)
    hook = f"{url}/api/method/reckon_sales_agent.api_v1_conversations_public.telegram_webhook?inbox={doc.name}"
    try:
        me = api.call(token, "getMe", {})
        api.call(token, "setWebhook", {"url": hook, "secret_token": secret, "allowed_updates": ["message"]})
    except api.TelegramUnavailable as exc:
        frappe.throw(_(str(exc)), frappe.ValidationError)
    set_encrypted_password("Conv Inbox", doc.name, token, "telegram_token")
    set_encrypted_password("Conv Inbox", doc.name, secret, "telegram_secret")
    frappe.db.set_value("Conv Inbox", doc.name, "external_ref", ("@" + str(me.get("username") or ""))[:80])
    _audit(doc.company, "telegram_connected", doc.name)
    return _telegram_view(get_tenant_doc("Conv Inbox", doc.name))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=300)
def test_channel(inbox: str) -> dict:
    """The "send a test" button (M). Website: checks the chat can open. API: posts a signed test to your webhook.
    Email: sends a test mail to your own address. WhatsApp, Messenger, Instagram: checks the connection (we never message
    a customer as a test)."""
    _manager()
    doc = _inbox(inbox)
    health = _health(doc)
    if not health["ok"]:
        return {"ok": False, "detail": health["detail"]}
    adapter = get_adapter(doc.channel_type)
    ref = load_inbox_ref(doc.company, doc.name)
    if doc.channel_type == "API":
        result = adapter.send(ref, OutboundMessage(message="test", conversation="test", text="This is a test from Reckon.",
                                                   attachments=(), reply_to_external_id=None))
        return {"ok": result.ok, "detail": _("Your server answered. The test worked.") if result.ok else _(result.error or "")}
    if doc.channel_type == "Email":
        from reckon_sales_agent.conversations.channels.email import _frappe_make, build_send_args

        me = frappe.db.get_value("User", frappe.session.user, "email")
        try:
            _frappe_make({**build_send_args(ref.settings["mailbox"], me or "", "This is a test message from Conversations.",
                                            "Test from Conversations", None, doc.title), "conversation": ""})
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "detail": _(getattr(exc, "message_for_user", "The test email could not be sent."))}
        return {"ok": True, "detail": _("A test email was sent to {0}.").format(me)}
    if doc.channel_type == "Website":
        return {"ok": True, "detail": _("The chat is ready. Open your website to see the bubble.")}
    return {"ok": True, "detail": _("The connection looks fine. Send a message to this account from your phone and it will appear in Conversations.")}


def _audit(company: str, action: str, inbox: str) -> None:
    from types import SimpleNamespace

    from reckon_sales_agent.usage import log_activity

    try:
        log_activity(company, action, SimpleNamespace(doctype="Conv Inbox", name=inbox), f"{action.replace('_', ' ')}", actor_type="user", agent="Conversations")
    except Exception:  # noqa: BLE001 - the audit line must never block a settings change
        frappe.log_error(title="Conversations audit line failed")

