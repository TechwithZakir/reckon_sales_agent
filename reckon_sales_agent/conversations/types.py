"""Typed contracts for Conversations (docs/conversation-agent/contracts.md section 1). Lead-owned, FROZEN at Step 0.

Frozen dataclasses only, no Frappe imports, so pure services and tests can use them. Names at the top come straight from
contracts.md. The block "Added at Step 0" holds the helper types that contracts.md names but does not define; a sprint
needing another field asks the lead for a contract change.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

Status = Literal["Open", "Pending", "Snoozed", "Resolved"]
Priority = Literal["None", "Low", "Medium", "High", "Urgent"]
ChannelType = Literal["Website", "Email", "WhatsApp", "Messenger", "Instagram", "Telegram", "API"]
MessageType = Literal["Incoming", "Outgoing", "Note", "Activity"]
SenderType = Literal["Contact", "Agent", "Assistant", "Rule", "System"]
DeliveryStatus = Literal["Draft", "Pending approval", "Queued", "Sent", "Delivered", "Read", "Failed", "Cancelled"]
SlaState = Literal["None", "Ok", "At risk", "Breached"]
AssistantMode = Literal["Off", "Copilot only", "Draft for approval", "Auto reply"]
Role = Literal["admin", "manager", "agent", "viewer"]
VisibilityMode = Literal["All members", "Assigned and team", "Assigned only"]

@dataclass(frozen=True)
class UserCtx:
    user: str
    company: str
    role: Role
    teams: tuple[str, ...]
    inboxes: tuple[str, ...]               # inbox names the user is a member of
    is_platform_staff: bool = False

@dataclass(frozen=True)
class AttachmentRef:
    drive_file_id: str
    name: str
    mime: str
    size: int
    scan_state: Literal["Pending", "Clean", "Blocked", "Skipped"] = "Pending"

@dataclass(frozen=True)
class InboundMessage:                       # what a channel adapter returns
    channel: ChannelType
    inbox: str
    external_id: str                        # idempotency key, unique per (company, channel)
    thread_ref: str                         # email root id, wa_id, PSID, visitor session id, API thread id
    sender_ref: str                         # platform id / address (not trusted as identity for Website)
    sender_name: str | None
    sender_email: str | None                # verified only for Email / API-verified
    sender_phone: str | None
    text: str                               # plain text, max 10000
    html: str | None                        # email only, raw; sanitised by intake
    at: datetime
    attachments: tuple[AttachmentRef, ...] = ()
    language: str | None = None
    verified_identity: bool = False         # True only when the channel proves it (email SPF/DKIM pass, WhatsApp number, Meta id)
    meta: dict = field(default_factory=dict)  # small, non-secret, channel-specific (e.g. page url without query)

@dataclass(frozen=True)
class OutboundMessage:
    message: str                            # Sales Chat Message name
    conversation: str
    text: str
    attachments: tuple[AttachmentRef, ...]
    reply_to_external_id: str | None
    template: str | None = None             # approved template name where the channel needs one
    recipient_ref: str | None = None        # who to write to on channels that need an address (CA3 request)

@dataclass(frozen=True)
class SendResult:
    ok: bool
    external_id: str | None
    error: str | None                       # plain reason, no tokens
    retryable: bool = False

@dataclass(frozen=True)
class ReceiveResult:
    conversation: str
    message: str | None                     # None when it was a duplicate
    created_conversation: bool
    duplicate: bool

@dataclass(frozen=True)
class ConversationRow:                      # list item, no message bodies beyond a 140-char plain preview
    name: str
    display_id: int
    inbox: str
    channel: ChannelType
    contact: str                            # Sales Prospect name
    contact_name: str
    status: Status
    priority: Priority
    assigned_to: str | None
    team: str | None
    labels: tuple[str, ...]
    last_activity_at: datetime
    preview: str
    unread: int
    sla_state: SlaState
    waiting_since: datetime | None
    ai_mode: str

@dataclass(frozen=True)
class AgentLoad:
    user: str
    open_count: int
    status: Literal["Online", "Busy", "Offline"]
    capacity: int | None
    last_assigned_at: datetime | None

@dataclass(frozen=True)
class Deadlines:
    first_response_due: datetime | None
    resolution_due: datetime | None

@dataclass(frozen=True)
class CitationRef:
    chunk: str
    ref_doctype: str
    ref_name: str
    title: str
    url: str | None
    score: float

@dataclass(frozen=True)
class Passage:
    chunk: str
    ref_doctype: str
    ref_name: str
    title: str
    heading: str | None
    text: str
    url: str | None
    score: float
    language: str

@dataclass(frozen=True)
class SendFacts:                            # facts only, never a model's confidence as permission
    company: str
    inbox_mode: AssistantMode
    conversation_ai_mode: str               # effective_mode result
    auto_reply_enabled: bool
    inside_business_hours: bool
    require_business_hours: bool
    kill_switch: bool
    contact_blocked: bool
    suppressed: bool
    consent_withdrawn: bool
    channel_allows_auto: bool
    topic_blocked: bool
    sensitive: bool
    verified: bool
    citations: int
    min_citations: int
    ai_turns_used: int
    ai_turns_max: int
    quota_ok: bool

@dataclass(frozen=True)
class SendDecision:
    outcome: Literal["auto", "draft", "handoff", "block"]
    reasons: tuple[str, ...]

@dataclass(frozen=True)
class AssistantAnswer:
    answer_id: str                          # Conv AI Answer name
    text: str
    citations: tuple[CitationRef, ...]
    decision: SendDecision
    language: str
    handoff_reason: str | None

@dataclass(frozen=True)
class ChannelCapabilities:
    attachments: bool
    reply_window_hours: int | None          # 24 for WhatsApp and Meta, None for none
    templates: bool
    typing: bool
    read_receipts: bool

@dataclass(frozen=True)
class ReplyWindow:
    open: bool
    reason: str | None
    needs_template: bool

@dataclass(frozen=True)
class ChannelHealth:
    ok: bool
    detail: str                              # plain language
    checked_at: datetime

@dataclass(frozen=True)
class ConvEvent:
    type: Literal["conversation_created", "conversation_updated", "message_created",
                  "assignment_changed", "typing", "presence", "unread"]
    conversation: str
    inbox: str
    at: datetime


# ---------------------------------------------------------------------------------------------------------------
# Added at Step 0: types that contracts.md sections 2 to 8 name without defining. Fields are the minimum the
# signatures need; owners may read them but not change them.
# ---------------------------------------------------------------------------------------------------------------

ACTION_NAMES = ("view", "reply", "note", "assign", "set_status", "set_priority", "label", "delete", "manage_config",
                "manage_help", "manage_assistant", "enable_auto_reply", "view_reports", "export", "erase_contact")


@dataclass(frozen=True)
class ConversationFacts:                    # what permissions.can_view needs, nothing more
    company: str
    inbox: str
    visibility_mode: VisibilityMode
    assigned_to: str | None = None
    team: str | None = None
    status: Status = "Open"


@dataclass(frozen=True)
class ListFilter:                           # translated to query-builder conditions by CA1, never to a SQL string
    company: str
    all_inboxes: bool = False               # admin and manager
    inboxes: tuple[str, ...] = ()
    user: str | None = None
    teams: tuple[str, ...] = ()
    visibility_modes: tuple[VisibilityMode, ...] = ()
    deny_all: bool = False


@dataclass(frozen=True)
class ConversationFilters:                  # validated filter schema (design 5.2)
    status: tuple[Status, ...] = ()
    assignee: str | None = None             # "me", "unassigned" or a user
    team: str | None = None
    inbox: tuple[str, ...] = ()
    channel: tuple[ChannelType, ...] = ()
    label: tuple[str, ...] = ()
    priority: tuple[Priority, ...] = ()
    sla_state: tuple[SlaState, ...] = ()
    waiting: bool | None = None
    created_between: tuple[datetime, datetime] | None = None
    last_activity_between: tuple[datetime, datetime] | None = None
    text: str | None = None
    attribute: dict = field(default_factory=dict)


@dataclass(frozen=True)
class SendOutcome:
    message: str
    status: DeliveryStatus
    reason: str | None = None


@dataclass(frozen=True)
class RuleSpec:
    event: str
    match_mode: Literal["All", "Any"]
    conditions: tuple[tuple[str, str, str], ...]     # (field, operator, value)
    actions: tuple[tuple[str, dict], ...] = ()       # (action, params)


@dataclass(frozen=True)
class SlaSpec:
    first_response_minutes: int | None
    resolution_minutes: int | None
    only_business_hours: bool = False
    at_risk_percent: int = 80


@dataclass(frozen=True)
class HoursDay:
    weekday: int                            # 0 = Monday
    open_minute: int                        # minutes after midnight, local
    close_minute: int
    closed: bool = False


@dataclass(frozen=True)
class HoursSpec:
    time_zone: str
    days: tuple[HoursDay, ...]
    holidays: tuple[str, ...] = ()          # ISO dates


@dataclass(frozen=True)
class RawInbound:                           # what a webhook or poll hands to an adapter, already size-capped
    headers: dict
    body: bytes
    query: dict = field(default_factory=dict)
    received_at: datetime | None = None


@dataclass(frozen=True)
class InboxRef:
    company: str
    name: str
    channel_type: ChannelType
    settings: dict = field(default_factory=dict)     # non-secret; secrets are read by the adapter from Frappe


@dataclass(frozen=True)
class ConversationRef:
    company: str
    name: str
    inbox: str
    channel: ChannelType
    thread_ref: str
    last_inbound_at: datetime | None = None


@dataclass(frozen=True)
class VisitorClaims:
    inbox: str
    session_id: str
    token_version: int
    issued_at: datetime
    expires_at: datetime


@dataclass(frozen=True)
class PublicWidgetConfig:                   # the only widget settings a browser may see: no Company, no secrets
    public_key: str
    title: str
    welcome_text: str
    tagline: str
    colour: str
    position: Literal["Left", "Right"]
    launcher_label: str
    locale: str
    prechat_enabled: bool
    collect_email_mode: Literal["Off", "Ask", "Required"]
    consent_text: str | None
    consent_link: str | None
    allow_visitor_attachments: bool
    show_assistant_label: bool
    open_now: bool


@dataclass(frozen=True)
class PortalRef:
    name: str
    company: str
    slug: str
    default_locale: str
    locales: tuple[str, ...]
    hide_from_search_engines: bool


@dataclass(frozen=True)
class ArticlePublic:
    name: str
    portal: str
    locale: str
    slug: str
    title: str
    summary: str
    body_html: str                          # already sanitised
    category: str | None
    published_at: datetime | None
    translations: dict = field(default_factory=dict)    # locale -> slug


@dataclass(frozen=True)
class SearchHit:
    article: str
    title: str
    slug: str
    snippet: str
    score: float
