# Conversation Agent: shared contracts (to freeze before CA1-CA4 start in parallel)

Status: **FROZEN 2026-12-14** (Step 0; owner approved the plan). Only the lead changes this file. Helper types the signatures name but this file did not define are in `types.py` under "Added at Step 0"; `conversations/errors.py` holds `ChannelError`, `ChannelNotAvailable`, `InvalidToken`, `QuotaExceeded`. Sprints code against these
names; internals are free. Rules shared by every function below:

- `company: str` is the Frappe Company, resolved on the server. It is the **first argument** of every service function and
  is re-checked against each record touched. It is never read from a browser field.
- Types live in `reckon_sales_agent/conversations/types.py` (frozen dataclasses, no Frappe imports, lead-owned). Services
  live in the modules named in the headings. Errors: raise `contracts.SalesAgentError` subclasses with plain messages
  (no tokens, no signed URLs, no message bodies).
- Pure functions are marked **pure** (no DB, no clock except an explicit `now` argument).
- Every function that sends something to a customer goes through `agents/policy.py:decide` first.
- `UserCtx` is built once per request by `permissions.user_ctx()` and passed down.

## 1. Types (`conversations/types.py`, lead-owned)

```python
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol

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
```

## 2. Permissions (`conversations/permissions.py`, CA1)

```python
def user_ctx(user: str | None = None) -> UserCtx                                  # server-side, from Tenant User Assignment + roles
def can_view(ctx: UserCtx, facts: "ConversationFacts") -> bool                    # pure
def can(ctx: UserCtx, action: str, facts: "ConversationFacts | None" = None) -> bool   # pure; actions in ACTIONS
def list_filter(ctx: UserCtx) -> "ListFilter"                                     # pure; translated to query-builder conditions
def assert_can(ctx: UserCtx, action: str, conversation: str | None = None) -> None  # raises PermissionDenied (plain message)
def permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str   # hooks, no string-built user input
def has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool            # hooks
```

`ConversationFacts` = `inbox, visibility_mode, assigned_to, team, status, company`. `ACTIONS` is a frozen tuple in the module
(`view, reply, note, assign, set_status, set_priority, label, delete, manage_config, manage_help, manage_assistant,
enable_auto_reply, view_reports, export, erase_contact`).

## 3. Conversation service (`conversations/service.py`, CA1)

```python
def get(company: str, conversation: str) -> "Doc"                                  # checks company
def list_rows(company: str, ctx: UserCtx, filters: "ConversationFilters", tab: Literal["mine","unassigned","all"],
              cursor: str | None, limit: int = 30) -> tuple[list[ConversationRow], str | None, dict[str, int]]   # rows, next cursor, counts
def open_or_create(company: str, inbox: str, contact: str, thread_ref: str, channel: ChannelType, now: datetime) -> tuple[str, bool]
def set_status(company: str, conversation: str, status: Status, actor: str, until: datetime | None = None) -> None
def set_priority(company: str, conversation: str, priority: Priority, actor: str) -> None
def assign(company: str, conversation: str, actor: str, user: str | None, team: str | None = None) -> None
def add_label(company: str, conversation: str, label: str, actor: str) -> None
def remove_label(company: str, conversation: str, label: str, actor: str) -> None
def mark_read(company: str, conversation: str, user: str) -> None
def wake_snoozed(now: datetime | None = None) -> int                               # cron, returns count
def validate_filters(raw: dict) -> "ConversationFilters"                           # pure; raises on unknown fields/operators
def counts(company: str, ctx: UserCtx) -> dict[str, int]
def delete(company: str, conversation: str, actor: str) -> None                    # soft delete
def erase_contact(company: str, prospect: str, actor: str) -> dict                 # privacy erase; returns counts
def export_contact(company: str, prospect: str, actor: str) -> dict
```

## 4. Messages (`conversations/messages.py`, `conversations/intake.py`, CA1)

```python
# intake.py: the ONLY way a customer message enters
def receive_message(company: str, inbound: InboundMessage) -> ReceiveResult

# messages.py
def add_note(company: str, conversation: str, actor: str, text: str, mentions: tuple[str, ...] = ()) -> str
def add_activity(company: str, conversation: str, text: str, actor: str | None = None) -> str
def send_reply(company: str, conversation: str, actor: str, text: str,
               attachments: tuple[AttachmentRef, ...] = (), reply_to: str | None = None) -> "SendOutcome"
def queue_assistant_reply(company: str, conversation: str, answer: AssistantAnswer, decision: SendDecision) -> "SendOutcome"
def approve_draft(company: str, message: str, actor: str, edited_text: str | None = None) -> "SendOutcome"
def discard_draft(company: str, message: str, actor: str) -> None
def deliver(company: str, message: str) -> SendResult                              # background job; uses channel adapters
def retry_delivery(company: str, message: str, actor: str) -> "SendOutcome"
def preview_text(text: str, limit: int = 140) -> str                               # pure; strips markup and control chars
def sanitise_html(html: str) -> str                                                # pure; allowlist
```

`SendOutcome` = frozen dataclass `{message: str, status: DeliveryStatus, reason: str | None}`.

## 5. Assignment, rules, SLA, hours, CSAT (CA1)

```python
# assignment.py
def pick_assignee(candidates: list[AgentLoad], strategy: Literal["Round robin","Least busy"], last_assigned: str | None) -> str | None   # pure
def auto_assign(company: str, conversation: str) -> str | None
def set_my_status(company: str, user: str, status: Literal["Online","Busy","Offline"]) -> None
def mark_stale_offline(now: datetime | None = None) -> int                         # cron

# rules.py
ACTIONS: tuple[str, ...]                                                           # closed list, see design 5.4
def matches(rule: "RuleSpec", facts: dict) -> bool                                 # pure
def run(company: str, event: str, conversation: str, message: str | None = None, depth: int = 0) -> list[str]   # ids of rules that ran
def run_macro(company: str, conversation: str, macro: str, actor: str) -> None
def validate_action(action: str, params: dict) -> dict                             # pure; raises on unknown action / bad params

# canned.py
def render_template(text: str, variables: dict[str, str]) -> str                   # pure; whitelisted variables only
def search_canned(company: str, ctx: UserCtx, query: str, inbox: str | None) -> list[dict]

# sla.py / hours.py
def compute_deadlines(policy: "SlaSpec", start: datetime, hours: "HoursSpec | None") -> Deadlines   # pure
def sla_state(deadlines: Deadlines, now: datetime, first_reply_at: datetime | None, resolved_at: datetime | None,
              at_risk_percent: int = 80, start: datetime | None = None) -> SlaState               # pure
def is_open(hours: "HoursSpec", at: datetime) -> bool                              # pure
def minutes_between(hours: "HoursSpec | None", a: datetime, b: datetime) -> int    # pure
def check_sla(now: datetime | None = None) -> int                                  # cron

# csat.py
def request(company: str, conversation: str) -> str | None                         # returns Conv CSAT name; None if skipped (reason logged)
def submit(token: str, rating: int, comment: str | None) -> bool                   # guest-callable via API; one use; hash compare

# notify.py / realtime.py
def notify(company: str, user: str, kind: str, conversation: str, subject: str, email: str | None = None) -> None
def publish(company: str, event: ConvEvent) -> None                                # per permitted user; never raises
def changes_since(company: str, ctx: UserCtx, since: str, limit: int = 200) -> tuple[list[ConvEvent], str]

# reports.py (all pure aggregators take rows already fetched with Company+date bounds)
def overview(company: str, ctx: UserCtx, start: datetime, end: datetime) -> dict
def by_dimension(company: str, ctx: UserCtx, dimension: Literal["agent","team","label","channel","inbox"],
                 start: datetime, end: datetime) -> list[dict]
def csv_rows(rows: list[dict]) -> list[list[str]]                                  # pure; escapes leading = + - @
```

## 6. Channels and widget (CA3)

```python
# channels/base.py
class ChannelAdapter(Protocol):
    channel_type: ChannelType
    capabilities: ChannelCapabilities
    def verify_inbound(self, request: "RawInbound", inbox: "InboxRef") -> bool: ...
    def parse_inbound(self, request: "RawInbound", inbox: "InboxRef") -> list[InboundMessage]: ...
    def send(self, inbox: "InboxRef", message: OutboundMessage) -> SendResult: ...
    def health(self, inbox: "InboxRef") -> ChannelHealth: ...
    def can_reply(self, conversation: "ConversationRef", now: datetime) -> ReplyWindow: ...

def get_adapter(channel_type: ChannelType) -> ChannelAdapter                       # raises ChannelError for unknown
def register_adapter(adapter: ChannelAdapter) -> None

# widget/session.py
def issue_token(inbox: str, session_id: str, now: datetime, token_version: int = 1, issued_at: datetime | None = None) -> str  # signed; HKDF(site key, inbox); CA3 added the two defaulted arguments (revocation version, refresh keeps first issue time)
def verify_token(token: str, now: datetime) -> "VisitorClaims"                     # constant-time; raises InvalidToken (uniform message)
def revoke_session(company: str, session_id: str) -> None
def origin_allowed(origin: str | None, allowed: str | None) -> bool               # pure; EMPTY allowed -> False
def frame_ancestors(allowed: str | None) -> str                                    # pure; CSP value, "'none'" when empty

# widget/abuse.py
def spam_score(text: str, recent: list[str], signals: dict) -> float               # pure, 0..1
def allow_request(company: str, inbox: str, session_id: str | None, ip_hash: str, kind: str, now: datetime, limits: dict | None = None) -> tuple[bool, int]  # ok, retry_after
def hash_ip(ip: str, day: str) -> str                                              # HMAC with daily salt

# widget/config.py
def widget_public_config(public_key: str) -> "PublicWidgetConfig | None"           # uniform None for unknown/disabled
def embed_snippet(company: str, inbox: str, site_url: str) -> str                  # pure given inputs
def validate_origins(text: str) -> list[str]                                       # pure; normalised exact origins, raises on junk
```

Adapters for Website, Email, WhatsApp, Messenger/Instagram, Telegram (stub raising `ChannelNotAvailable`), API implement the
protocol. Attachment helpers call the Drive module (`storage/`): `upload_inbound_attachment(company, name, mime, stream) -> AttachmentRef` and `open_attachment(company, drive_file_id) -> Iterator[bytes]` (Drive owner; stubbed with a fake in tests until it exists).

## 7. Help Center (CA4)

```python
# helpcenter/articles.py
def save_article(company: str, actor: str, data: dict, name: str | None = None) -> str
def publish(company: str, article: str, actor: str) -> None                        # renders body_html, triggers reindex
def archive(company: str, article: str, actor: str) -> None
def render_markdown(md: str, image_hosts: tuple = (), link_base_hosts: tuple = ()) -> str                                                # pure; sanitised HTML via allowlist
def slugify(title: str, taken: set[str]) -> str                                    # pure; Bangla-safe (keeps Bengali letters, transliteration NOT required)

# helpcenter/portals.py
def resolve_portal(host: str, path: str) -> "PortalRef | None"                     # pure over a lookup callable; reserved slugs refused
def public_article(portal: str, locale: str, slug: str) -> "ArticlePublic | None"  # published only

# helpcenter/search.py
def search(company: str, portal: str, locale: str, query: str, limit: int = 10) -> list["SearchHit"]
def score(query_tokens: list[str], doc_tokens: dict[str, list[str]]) -> float      # pure
def normalise(text: str) -> list[str]                                              # pure; NFC, casefold, Bangla-aware tokens

# helpcenter/feedback.py
def record_feedback(portal: str, article: str, helpful: bool, comment: str | None, ip_hash: str) -> bool   # one per IP-hash per day
```

## 8. Support assistant (CA4)

```python
# assistant/knowledge.py
def index_source(company: str, source: str, store: "DocumentStore | None" = None) -> int                                 # background job; returns chunks written
def chunk_text(text: str, heading: str | None, max_words: int = 200, overlap: int = 20) -> list[str]   # pure
def remove_source(company: str, source: str) -> None
def on_article_published(company: str, article: str) -> None                       # hook from CA4 helpcenter

# assistant/retrieve.py
def search(company: str, query: str, language: str, k: int = 6) -> list[Passage]
def rank(query_tokens: list[str], chunks: list[dict], k: int) -> list[tuple[dict, float]]   # pure BM25

# assistant/answer.py
def answer(company: str, conversation: str, message: str, trace_id: str) -> AssistantAnswer   # runs graph nodes; never sends
def verify_answer(text: str, citations: list[CitationRef], passages: list[Passage], settings: dict) -> list[str]   # pure; returns issues
def filter_links(text: str, allowed_hosts: set[str]) -> str                        # pure

# assistant/policy.py
def decide_send(facts: SendFacts) -> SendDecision                                  # pure; uses agents.policy.decide inside
def is_sensitive(text: str, blocked_topics: list[str], language: str) -> bool      # pure (rules; model check is extra, additive only)

# assistant/copilot.py
def suggest_reply(company: str, ctx: UserCtx, conversation: str, instruction: str | None = None) -> dict   # text + citations, never sent
def summarize(company: str, ctx: UserCtx, conversation: str) -> str
def rewrite(company: str, ctx: UserCtx, text: str, tone: str) -> str
def translate(company: str, ctx: UserCtx, text: str, to: Literal["en","bn"]) -> str
def suggest_labels(company: str, ctx: UserCtx, conversation: str) -> list[str]

# assistant/usage.py
def reserve_ai(company: str, conversation: str | None, reference=None) -> None     # raises QuotaExceeded
def record_answer(company: str, **fields) -> str                                   # Conv AI Answer name
def auto_resolve_due(now: datetime | None = None) -> int                           # cron
def run_for_message(company: str, conversation: str, message: str) -> None         # worker entry; re-checks Company, permission, budget
```

## 9. Usage and settings names (lead-owned registrations)

`constants.py`: `USAGE_SUPPORT_AI = "Support AI Call"`, `USAGE_LIMIT_FIELDS[USAGE_SUPPORT_AI] = "monthly_support_ai_limit"`,
`DEFAULT_LIMITS["monthly_support_ai_limit"]`, `VIEWER_ROLE = "Reckon Sales Agent Viewer"`, `COMPANY_DOCTYPES += [...]` for every new
DocType in design 4.2, `CONV_REALTIME_EVENT = "rsa_conv"`.

## 10. HTTP contract summary

Function names per file are listed in `design.md` section 7. Shared response shape:
`{"ok": true, "data": ...}` or `{"ok": false, "error": "<plain sentence>"}`; paging uses an opaque `cursor`; times are ISO 8601
UTC; ids are Frappe names. Public (guest) calls: POST only, `Content-Type: text/plain` JSON body, tokens in the body, never in the URL.

## 11. Compatibility promises until CA2 ships
`agents.chat.receive_chat`, `agents.conversations.get/touch_inbound/handoff`, `agents.omni.draft_reply`, `api_conversations.*`,
`api_channels.webchat_*` and the `rsa_inbox` realtime event stay callable. `receive_chat` becomes a thin wrapper around
`intake.receive_message` in CA1 (same arguments, same return value: the message name or `None`).
