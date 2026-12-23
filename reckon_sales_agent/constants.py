"""Single source of truth for the Sales Agent SaaS module: roles, reach and limits.

Kept free of Frappe imports so pure services and tests can use it.
"""

from __future__ import annotations

MODULE_KEY = "sales_agent"
MODULE_NAME = "Reckon Sales Agent"
HOME_PAGE = "sales-agent"
REVIEW_PAGE = "sales-review"
ANALYTICS_PAGE = "sales-analytics"
STUDIO_PAGE = "lead-finder"
SETUP_PAGE = "sales-setup"
INBOX_PAGE = "sales-inbox"
MEETINGS_PAGE = "sales-meetings"
TEMPLATES_PAGE = "sales-templates"
CHANNELS_PAGE = "sales-channels"
CAMPAIGN_STUDIO_PAGE = "campaign-studio"
CAPTURE_STUDIO_PAGE = "capture-studio"
AUTOMATION_STUDIO_PAGE = "automation-studio"
# Conversations (support desk, help center, support assistant). The Conversations page itself stays INBOX_PAGE.
CONVERSATION_SETTINGS_PAGE = "conversation-settings"
CONVERSATION_REPORTS_PAGE = "conversation-reports"
CONVERSATION_INBOXES_PAGE = "conversation-inboxes"
HELP_CENTER_PAGE = "help-center"
HELP_ARTICLE_PAGE = "help-article"
SUPPORT_ASSISTANT_PAGE = "support-assistant"
CONVERSATION_PAGES = (CONVERSATION_SETTINGS_PAGE, CONVERSATION_REPORTS_PAGE, CONVERSATION_INBOXES_PAGE,
                      HELP_CENTER_PAGE, HELP_ARTICLE_PAGE, SUPPORT_ASSISTANT_PAGE)
# Realtime hint (ids only) for the Conversations page; the older rsa_inbox event keeps being published until CA2 ships.
CONV_REALTIME_EVENT = "rsa_conv"
# Sales Analytics is where people land; the first path segment picks the Sales Agent sidebar.
HOME_ROUTE = f"/desk/{HOME_PAGE}/{ANALYTICS_PAGE}"
WORKSPACE_SIDEBAR = "Sales Agent"

ADMIN_ROLE = "Reckon Sales Agent Admin"
MANAGER_ROLE = "Reckon Sales Agent Manager"
USER_ROLE = "Reckon Sales Agent User"
VIEWER_ROLE = "Reckon Sales Agent Viewer"  # read-only on conversations and reports (design 13, owner decision D2)
SAAS_ROLES = (ADMIN_ROLE, MANAGER_ROLE, USER_ROLE, VIEWER_ROLE)
VENDOR_ROLES = ("System Manager", "Reckon Vendor Superuser")

# Frappe CRM's own roles carry the CRM document permissions; tenant isolation
# comes from crm_tenancy, not from roles.
# Keys are Tenant User Assignment role profiles; any other profile on a Sales
# Agent Company gets the "Sales User" roles.
PROFILE_ROLES: dict[str, tuple[str, ...]] = {
    "Company Admin": (ADMIN_ROLE, "Sales Manager", "Sales User"),
    "Company Manager": (MANAGER_ROLE, "Sales Manager", "Sales User"),
    "Sales User": (USER_ROLE, "Sales User"),
    # Read-only: no CRM write role. Only the platform's team page can give this profile.
    "Viewer": (VIEWER_ROLE,),
}
MANAGED_ROLES = frozenset(role for roles in PROFILE_ROLES.values() for role in roles)
APPROVER_ROLES = frozenset({ADMIN_ROLE, MANAGER_ROLE, *VENDOR_ROLES})

# Conversations DocTypes (docs/conversation-agent/design.md 4.2). Every one has a required, non-unique ``company``.
CONV_DOCTYPES = (
    "Conv Inbox", "Conv Contact Profile", "Conv Contact Note", "Conv Label", "Conv Conversation Label", "Conv Team",
    "Conv Agent Status", "Conv Canned Response", "Conv Macro", "Conv Rule", "Conv Business Hours", "Conv SLA Policy",
    "Conv CSAT", "Conv Attribute Definition", "Conv Saved View", "Conv Read State", "Conv Notification Pref",
    "Conv Audit Event", "Conv Visitor Session", "Conv Widget Config", "Help Portal", "Help Category", "Help Article",
    "Help Article Feedback", "Conv Knowledge Source", "Conv Knowledge Chunk", "Conv Assistant Settings",
    "Conv AI Answer", "Conv Data Skill",
)
CONV_CHILD_DOCTYPES = ("Conv Inbox Member", "Conv Team Member", "Conv Action", "Conv Condition", "Conv Hours Day",
                       "Help Portal Locale", "Conv Data Skill Field")

# Company-owned Sales Agent DocTypes (all have a ``company`` field).
COMPANY_DOCTYPES = (
    "Agent Execution",
    "Sales WhatsApp Connection",
    "Media Storage Connection",
    "Media Drive Folder",
    "Media Processing Job",
    "Media Asset",
    "Media Asset Revision",
    "Media Generation Job",
    "Media Generation Usage",
    "Media Run Log",
    "Media Approval",
    "Brand Profile",
    "Video Generation Job",
    "Video Scene",
    "Canva Connection",
    "Canva Design",
    "Media Publication",
    "Media Autopilot Setting",
    "Media Autopilot Item",
    "Content Idea", "Content Item", "Content Variant", "Content Template", "Content Hashtag Set", "Content Metric",
    "Sales Agent Settings",
    "Sales CRM Action",
    "Sales Source Connector",
    "Sales Discovery Campaign",
    "Sales Discovery Job",
    "Sales Prospect",
    "Sales Research Report",
    "Sales Qualification Profile",
    "Sales Qualification",
    "Sales Campaign",
    "Sales Campaign Member",
    "Sales Outreach Message",
    "Sales Communication Event",
    "Sales Agent Activity",
    "Sales Suppression Entry",
    "Sales Usage Ledger",
    "Sales Targeting Profile",
    "Sales Campaign Insight",
    "Sales Business Profile",
    "Sales Market Brief",
    "Sales Knowledge Item",
    "Sales Social Account",
    "Sales Social Post",
    "Sales Meeting",
    "Sales Message Template",
    "Sales Chat Message",
    "Sales Conversation",
    "Sales Audience",
    "Sales Tracked Link",
    "Sales Template Section",
    "Sales Capture Form",
    "Sales Segment",
    "Sales Import Job",
    "Sales Automation",
    "Sales Automation Run",
    "Sales Webhook Subscription",
    "Sales Extension Token",
    "Sales Capture Receipt",
) + CONV_DOCTYPES
CHILD_DOCTYPES = ("Sales Planned Query", "Sales Research Fact", "Sales Campaign Step", "Sales Target Location",
                  "Sales Market Segment", "Sales Provider Budget", "Sales Social Post Target",
                  "Sales Audience Member", "Sales Agent AI Feature Model",
                  "Media Autopilot Topic") + CONV_CHILD_DOCTYPES
# Vendor-only records (no company): provider request counts for budgets.
VENDOR_DOCTYPES = ("Sales Provider Usage", "Model Registry")
CHANNELS = ("Email", "SMS", "WhatsApp", "Messenger", "Instagram", "Web Chat", "Call Task", "LinkedIn Task")
CHAT_CHANNELS = frozenset({"Messenger", "Instagram", "Web Chat"})
TASK_CHANNELS = frozenset({"Call Task", "LinkedIn Task"})
PLATFORM_SETTINGS = "Sales Agent Platform Settings"

# Everything the Frappe CRM app (/crm) reads or writes. Tenants on several
# modules get the union of each module's lists, so this must stay complete or
# another module's Desk guard would block the CRM for shared tenants.
CRM_DOCTYPES = (
    "CRM Lead", "CRM Deal", "CRM Organization", "CRM Task", "FCRM Note", "CRM Call Log",
    "CRM Notification", "CRM Product", "CRM Territory", "CRM Industry", "CRM Lead Source",
    "CRM Lost Reason", "CRM Lead Status", "CRM Deal Status", "CRM Communication Status",
    "CRM View Settings", "CRM Dashboard", "CRM Holiday List", "CRM Service Level Agreement",
    "CRM Sales Hierarchy", "CRM Telephony Agent", "CRM Invitation", "CRM Fields Layout",
    "CRM Form Script", "CRM Global Settings", "FCRM Settings", "CRM Twilio Settings",
    "CRM Exotel Settings", "ERPNext CRM Settings",
    # child tables
    "CRM Contacts", "CRM Products", "CRM Status Change Log", "CRM Dropdown Item", "CRM Holiday",
    "CRM Service Day", "CRM Service Level Priority", "CRM Rolling Response Time",
    "CRM Telephony Phone", "CRM Product Sync Issue",
    # Frappe records the CRM uses
    "Contact", "Address", "Dynamic Link", "Contact Email", "Contact Phone", "Email Template",
    "Communication", "Comment", "ToDo", "File", "Gender", "Salutation",
)
GLOBAL_DOCTYPES = ("Company", "User", "Currency", "Country", "DocType", "Report", "List Filter")
ALLOWED_DOCTYPES = frozenset(COMPANY_DOCTYPES + CHILD_DOCTYPES + (PLATFORM_SETTINGS,) + CRM_DOCTYPES + GLOBAL_DOCTYPES)
LOOKUP_ONLY_DOCTYPES = frozenset(
    {"DocType", "Report", "List Filter", "User", "Currency", "Country", PLATFORM_SETTINGS}
    | set(CHILD_DOCTYPES)
    | set(CRM_DOCTYPES)
)
ALLOWED_PAGES = frozenset({HOME_PAGE, REVIEW_PAGE, ANALYTICS_PAGE, STUDIO_PAGE, SETUP_PAGE, INBOX_PAGE, MEETINGS_PAGE,
                           TEMPLATES_PAGE, CHANNELS_PAGE, CAMPAIGN_STUDIO_PAGE, CAPTURE_STUDIO_PAGE,
                           AUTOMATION_STUDIO_PAGE, "media-studio", "video-studio", "drive-connection",
                           "content-hub", "content-calendar", "content-studio", "content-library", "content-ideas",
                           "content-performance",
                           "approval-inbox", "agent-runs", "usage-overview", "operations-dashboard", "prospect-map", "data-protection", "lead-capture-tokens", "print", "user-profile", "home",
                           *CONVERSATION_PAGES})

LEAD_SOURCE = "Sales Agent"

# Usage types metered against plan limits (per Company, per calendar month).
USAGE_DISCOVERY = "Discovery Result"
USAGE_RESEARCH = "Research Page"
USAGE_AI = "AI Call"
USAGE_MESSAGE = "Message Sent"
USAGE_SUPPORT_AI = "Support AI Call"  # the support assistant's own quota (owner decision D3)
USAGE_LIMIT_FIELDS = {
    USAGE_DISCOVERY: "monthly_discovery_limit",
    USAGE_RESEARCH: "monthly_research_limit",
    USAGE_AI: "monthly_ai_limit",
    USAGE_MESSAGE: "monthly_message_limit",
    USAGE_SUPPORT_AI: "monthly_support_ai_limit",
}
DEFAULT_LIMITS = {
    "monthly_discovery_limit": 1000,
    "monthly_research_limit": 1500,
    "monthly_ai_limit": 500,
    "monthly_message_limit": 1000,
    "monthly_support_ai_limit": 300,  # placeholder until the owner sets plan limits (D11)
}

DEFAULT_AI_MODEL = "claude-sonnet-5-5"

# Site-wide CRM configuration: tenants read it, only vendor staff change it.
CRM_CONFIG_DOCTYPES = (
    "FCRM Settings",
    "CRM Twilio Settings",
    "CRM Exotel Settings",
    "ERPNext CRM Settings",
    "CRM Global Settings",
    "CRM Fields Layout",
    "CRM Form Script",
    "CRM Lead Status",
    "CRM Deal Status",
    "CRM Communication Status",
)
# Lists every tenant reads and only vendor staff change.
SHARED_REFERENCE_DOCTYPES = ("Gender", "Salutation")

