"""Reckon Sales AI Agent: lead discovery, research, qualification and follow-up on Frappe CRM.

A Reckon SaaS Platform module. Every tenant is a Company on the shared site;
crm_tenancy separates Frappe CRM by Company, and the Sales Agent's own
DocTypes use the platform's tenant hooks.
"""

import hashlib
from pathlib import Path

# Private aliases: Frappe reads every public name in hooks.py as a hook.
from reckon_sales_agent import constants as _c


def _asset_version(name):
    """A short fingerprint of a script. nginx caches /assets for a year, so the URL must change when the file does."""
    try:
        return hashlib.md5((Path(__file__).parent / "public" / "js" / name).read_bytes()).hexdigest()[:10]
    except OSError:
        return "0"


# Keep in step with crm_tenancy (a unit test checks that the lists match).
_CRM_SCOPED = (
    # Data: strictly per Company.
    "CRM Lead",
    "CRM Deal",
    "CRM Organization",
    "Contact",
    "Address",
    "CRM Task",
    "FCRM Note",
    "CRM Call Log",
    "CRM Notification",
    "CRM Product",
    "CRM Sales Hierarchy",
    "CRM Telephony Agent",
    "CRM Invitation",
    "Communication",
    "Comment",
    "ToDo",
    "File",
    "Lead Sync Source",
    "Facebook Page",
    "Facebook Lead Form",
    "Failed Lead Sync Log",
    # Master lists: per Company plus shared read-only defaults.
    "CRM Territory",
    "CRM Industry",
    "CRM Lead Source",
    "CRM Lost Reason",
    "CRM Holiday List",
    "CRM Service Level Agreement",
    "CRM Dashboard",
    "CRM View Settings",
    "Email Template",
)
_CRM_CONFIG = _c.CRM_CONFIG_DOCTYPES
_NAMED_BY_FIELD = (
    "CRM Organization",
    "CRM Product",
    "CRM Territory",
    "CRM Industry",
    "CRM Lead Source",
    "CRM Lost Reason",
    "CRM Holiday List",
    "CRM Service Level Agreement",
    "CRM Dashboard",
)

app_name = "reckon_sales_agent"
app_title = "Reckon Sales Agent"
app_publisher = "Reckon Technologies Ltd."
app_description = "AI-assisted B2B lead discovery, research and follow-up on Frappe CRM"
app_email = "hello@reckon.tech"
app_license = "MIT"
app_logo_url = "/assets/reckon_sales_agent/images/sales-agent-icon.svg"
app_icon_url = app_logo_url
app_icon_title = "Sales Agent"
app_icon_route = _c.HOME_ROUTE

required_apps = ["frappe", "erpnext", "crm", "reckon_saas_platform"]

add_to_apps_screen = [
    {
        "name": app_name,
        "logo": app_logo_url,
        "title": "Sales Agent",
        "route": app_icon_route,
        "desk_route": app_icon_route,
        "has_permission": "reckon_sales_agent.api.check_app_permission",
        "sequence_id": 30,
    }
]

after_install = "reckon_sales_agent.install.after_install"
after_migrate = "reckon_sales_agent.install.after_migrate"

reckon_saas_modules = ["reckon_sales_agent.saas_module.get_module_definition"]

before_request = ["reckon_sales_agent.desk_guard.restrict_sales_agent_desk_request"]
after_request = ["reckon_sales_agent.desk_guard.redirect_sales_agent_desk_response"]
get_website_user_home_page = "reckon_sales_agent.desk_guard.get_user_home_page"

override_doctype_class = {
    "CRM Lead": "reckon_sales_agent.overrides.crm.TenantCRMLead",
}

_TENANT = "reckon_saas_platform.tenant_security"
_CRM = "reckon_sales_agent.crm_tenancy"

# Conversations: the platform's Company filter plus per-conversation visibility ("Assigned only" inboxes, teams).
# conversations.permissions falls back to the plain tenant functions for every other DocType.
_CONV_QUERY = "reckon_sales_agent.conversations.permissions.permission_query_conditions"
_CONV_PERMISSION = "reckon_sales_agent.conversations.permissions.has_permission"
_CONV_LEGACY = ("Sales Conversation", "Sales Chat Message")  # older DocTypes that hold the conversations and messages

# Composed with CRM's and Frappe's own hooks: Frappe requires every hook to allow.
permission_query_conditions = {
    **{doctype: f"{_CRM}.get_query_conditions" for doctype in _CRM_SCOPED},
    **{doctype: f"{_TENANT}.get_tenant_owned_query" for doctype in _c.COMPANY_DOCTYPES},
    **{doctype: _CONV_QUERY for doctype in (*_c.CONV_DOCTYPES, *_CONV_LEGACY)},
}
has_permission = {
    **{doctype: f"{_CRM}.has_permission" for doctype in _CRM_SCOPED},
    **{doctype: f"{_CRM}.has_config_permission" for doctype in _CRM_CONFIG},
    **{doctype: f"{_TENANT}.has_tenant_owned_permission" for doctype in _c.COMPANY_DOCTYPES},
    **{doctype: _CONV_PERMISSION for doctype in (*_c.CONV_DOCTYPES, *_CONV_LEGACY)},
    _c.PLATFORM_SETTINGS: f"{_CRM}.has_config_permission",
    **{doctype: f"{_CRM}.has_config_permission" for doctype in _c.SHARED_REFERENCE_DOCTYPES},
}

doc_events = {
    **{
        doctype: {"before_insert": f"{_CRM}.bind_company", "validate": f"{_CRM}.validate_company"}
        for doctype in _CRM_SCOPED
    },
    **{doctype: {"validate": "reckon_sales_agent.tenant.validate_company_document"}
       for doctype in _c.COMPANY_DOCTYPES},
    "Tenant User Assignment": {"on_update": "reckon_sales_agent.access.sync_tenant_user_access"},
}
for _doctype in _NAMED_BY_FIELD:
    doc_events[_doctype]["autoname"] = f"{_CRM}.set_tenant_name"
doc_events["Communication"]["after_insert"] = "reckon_sales_agent.campaigns.engine.handle_communication"
doc_events["Communication"]["on_update"] = "reckon_sales_agent.agents.engagement_agent.handle_communication_status"
doc_events["CRM Deal"]["after_insert"] = "reckon_sales_agent.campaigns.engine.handle_deal"
# A deal that changes stage starts the automations that begin on a stage.
doc_events["CRM Deal"]["on_update"] = "reckon_sales_agent.automation.engine.on_deal_update"
# Leads synced from Meta lead forms (Frappe CRM Lead Syncing) start the speed-to-lead flow.
doc_events["CRM Lead"]["after_insert"] = "reckon_sales_agent.leads_bridge.on_crm_lead_insert"
# Inbound WhatsApp replies (only fires when the frappe_whatsapp app is installed).
# A Help article that is saved or published is re-indexed for the support assistant (body filled by CA4).
doc_events["Help Article"]["on_update"] = "reckon_sales_agent.conversations.events.on_help_article_update"
# A prospect that is approved or changed re-checks its campaign members' eligibility (reasons in plain words).
doc_events.setdefault("Sales Prospect", {})["on_update"] = "reckon_sales_agent.campaigns.eligibility_refresh.on_prospect_update"
doc_events["Email Queue"] = {"before_insert": "reckon_sales_agent.campaigns.mailheaders.add_to_queued_email"}
doc_events["WhatsApp Message"] = {"after_insert": "reckon_sales_agent.campaigns.engine.handle_whatsapp",
                                  # Delivered / read receipts for campaign messages we sent.
                                  "on_update": "reckon_sales_agent.campaigns.engine.handle_whatsapp_status"}

# The short link in a campaign message: /l/<code> records the click and redirects.
website_route_rules = [{"from_route": "/l/<code>", "to_route": "l"},
                       # A hosted signup form: /f/<key> sends the visitor to the form page.
                       {"from_route": "/f/<slug>", "to_route": "f"},
                       # Conversations: the website chat widget (frame and full page), the one-click rating page and
                       # the public Help Center. Every one answers "not found" until its sprint fills the page.
                       {"from_route": "/chat/<public_key>/frame", "to_route": "chat/frame"},
                       {"from_route": "/chat/<public_key>", "to_route": "chat"},
                       {"from_route": "/rate/<token>", "to_route": "rate"},
                       {"from_route": "/help/<portal>", "to_route": "help"},
                       {"from_route": "/help/<portal>/<path:rest>", "to_route": "help"}]

scheduler_events = {
    "hourly": [
        "reckon_sales_agent.campaigns.engine.run_campaign_tick",
        "reckon_sales_agent.jobs.recover_stuck_jobs",
        "reckon_sales_agent.jobs.run_scheduled_discovery",
        "reckon_sales_agent.agents.social_agent.publish_due_posts",
        "reckon_sales_agent.content_studio.insights_sync.run_all",  # Social Content: pull channel insights into Content Metric
        "reckon_sales_agent.agents.orchestrator.run_all",
        "reckon_sales_agent.agents.meetings.send_reminders",
        "reckon_sales_agent.leads_bridge.sync_linkedin_leads",  # LinkedIn Lead Gen form responses
        "reckon_sales_agent.storage.cleanup.run_cleanup",  # temporary media files and orphans
        "reckon_sales_agent.conversations.helpcenter.search.warm_cache",  # Conversations (stub until CA4)
        "reckon_sales_agent.campaigns.readiness_service.refresh_all",  # campaign counts and CRM suggestion per lead
    ],
    "daily": [
        "reckon_sales_agent.jobs.purge_expired_source_data",
        "reckon_sales_agent.campaigns.verify_service.daily",  # address checks for new and old addresses
        "reckon_sales_agent.agents.social_connect.refresh_accounts",  # LinkedIn tokens, account health
        "reckon_sales_agent.runtime.ports.purge_old_checkpoints",  # finished agent runs' checkpoints
        "reckon_sales_agent.conversations.retention.purge_expired_conversations",  # Conversations (stub until CA1)
        "reckon_sales_agent.conversations.widget.abuse.purge_old_sessions",  # Conversations (stub until CA3)
        "reckon_sales_agent.leadcapture.service.purge",  # Save to Reckon: old receipts, expired tokens
        "reckon_sales_agent.conversations.assistant.knowledge.refresh_web_sources",  # Support assistant: re-read web page sources
        "reckon_sales_agent.leadimport.service.purge_stale_payloads",  # Lead import: drop the saved file of imports stopped over 7 days ago
    ],
    "cron": {
        "* * * * *": ["reckon_sales_agent.conversations.assistant.usage.take_back_unanswered"],  # no person answered in time
        "*/5 * * * *": ["reckon_sales_agent.agents.chat.remind_waiting"],  # chats waiting too long
        "0-59/5 * * * *": [
            # Conversations (same five-minute beat): every one is a stub that returns 0 until its sprint fills it.
            "reckon_sales_agent.conversations.service.wake_snoozed",  # CA1
            "reckon_sales_agent.conversations.sla.check_sla",  # CA1
            "reckon_sales_agent.conversations.assignment.mark_stale_offline",  # CA1
            "reckon_sales_agent.conversations.assistant.usage.auto_resolve_due",  # CA4
        ],
        "5-59/5 * * * *": ["reckon_sales_agent.content_studio.items.sync_all"],  # Social Content: mirror publishing results
        "2-59/5 * * * *": ["reckon_sales_agent.runtime.execution.sweep"],  # agent runs whose worker died (offset by two minutes)
        "4-59/10 * * * *": ["reckon_sales_agent.media.service.sweep"],  # media jobs whose worker died
        "8-59/10 * * * *": ["reckon_sales_agent.media.canva.service.sweep"],  # Canva exports that stalled
        "9-59/10 * * * *": ["reckon_sales_agent.media.autopilot_frappe.run_all"],  # media autopilot: today's posts, one step on
        "3-59/5 * * * *": ["reckon_sales_agent.media.publishing.service.publish_due"],  # approved posts whose time has come
        "7-59/15 * * * *": ["reckon_sales_agent.observability.alerts.check"],  # cost, upload, connection and queue alerts
        "6-59/5 * * * *": ["reckon_sales_agent.media.video.service.sweep"],  # video jobs waiting for the render slot or whose worker died
        "1-59/5 * * * *": ["reckon_sales_agent.automation.engine.run_due"],  # automation runs whose wait is over (offset by a minute)
        "*/10 * * * *": ["reckon_sales_agent.campaigns.engine.run_paced_send"],  # approved messages, one at a time
        "0 8 * * *": ["reckon_sales_agent.agents.digest.send_all"],  # the morning digest (server time)
    },
    "weekly": [
        "reckon_sales_agent.qualification.service.recalibrate_all",
        "reckon_sales_agent.campaigns.analytics.analyze_active_campaigns",
    ],
}

fixtures = [{"dt": "Role", "filters": [["name", "in", list(_c.SAAS_ROLES)]]}]

# The Conversation dock: a chat that stays open while the Desk changes pages.
# The run log (what a media job used and cost, step by step) on the job and asset forms.
doctype_js = {"Media Generation Job": "public/js/rsa_run_log.js", "Video Generation Job": "public/js/rsa_run_log.js",
              "Media Asset": "public/js/rsa_run_log.js"}
app_include_js = [f"/assets/reckon_sales_agent/js/{name}?v={_asset_version(name)}" for name in ("sales_dock.js", "rsa_help.js", "rsa_lists.js", "rsa_tables.js", "rsa_limits.js")]  # the dock, and a Help guide on every page
