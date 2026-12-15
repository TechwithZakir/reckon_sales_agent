"""The registry of data skills the Support assistant may call. Owner: data-skills lane. Pure: no Frappe, no model.

A data skill is a named, read-only lookup of the *current contact's own* records. Each entry fixes, in code, everything a
model could otherwise be tempted to choose: the DocType, the field that ties a row to the contact, the Company field, the
fields that may be read (an allowlist: never secrets, internal notes, cost or margin), the forced filters, the row cap and
the few arguments a model may supply (a closed set of enum values or short references, validated by a pydantic model that
forbids anything else). The model supplies a skill name and those arguments and nothing more.
"""

from __future__ import annotations

import importlib
import logging
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Kind = Literal["text", "date", "datetime", "status", "money", "number"]
# How the contact's key is resolved on the server. ``prospect_phone``: the contact's verified phone, matched on its last 10
# digits against ``owner_field`` (a normalised column the extension keeps). ``company``: no contact key, the Company filter
# only (catalogue facts the whole business may share).
Owner = Literal["prospect", "crm_lead", "erp_customer", "prospect_phone", "company"]
HOOK = "sales_agent_data_skills"
log = logging.getLogger(__name__)
REFERENCE_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9\-_/.]{0,39}$"


@dataclass(frozen=True)
class FieldSpec:
    name: str
    label: str                      # plain language, shown to the contact and the model
    kind: Kind = "text"


@dataclass(frozen=True)
class DataSkill:
    name: str
    title: str                      # plain language, shown to the team
    description: str                # what the model reads when it chooses; no instructions inside
    doctype: str
    owner: Owner                    # how the contact's key is resolved on the server (see ``Identity``)
    owner_field: str                # the field of ``doctype`` that holds that key
    company_field: str
    fields: tuple[FieldSpec, ...]
    args_model: type[BaseModel]
    sensitive: bool = False         # money or personal data: never auto-sent (policy.apply_data_policy)
    forced: tuple[tuple[str, str, object], ...] = ()      # (field, operator, value): always applied
    arg_filters: tuple[tuple[str, str], ...] = ()         # (argument, field): the argument is an equality filter
    like_args: tuple[tuple[str, str], ...] = ()           # (argument, field): the argument is a "contains" filter (a name search)
    time_arg: tuple[str, str] | None = None               # (argument, field): upcoming/past/any, evaluated on the server
    enum_filters: tuple[tuple[str, str, tuple[tuple[str, str, object], ...]], ...] = ()   # (argument, value, filters)
    order_by: str = "modified desc"
    max_rows: int = 5
    max_chars: int = 1200
    default_args: dict = field(default_factory=dict)

    def field_names(self) -> tuple[str, ...]:
        return tuple(f.name for f in self.fields)


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoArgs(_Args):
    pass


class MeetingArgs(_Args):
    when: Literal["upcoming", "past", "any"] = "upcoming"


class ConversationArgs(_Args):
    state: Literal["open", "resolved", "any"] = "open"


class OrderArgs(_Args):
    status: Literal["open", "completed", "any"] = "open"
    reference: str | None = Field(default=None, pattern=REFERENCE_PATTERN)


class InvoiceArgs(_Args):
    status: Literal["unpaid", "paid", "any"] = "unpaid"
    reference: str | None = Field(default=None, pattern=REFERENCE_PATTERN)


BUILTIN_SKILLS: dict[str, DataSkill] = {s.name: s for s in (
    DataSkill(
        name="my_meetings", title="Meetings and appointments",
        description="The contact's own meetings or appointments with this business: when, how and where.",
        doctype="Sales Meeting", owner="prospect", owner_field="prospect", company_field="company",
        fields=(FieldSpec("title", "Meeting"), FieldSpec("status", "Status", "status"),
                FieldSpec("starts_on", "Starts", "datetime"), FieldSpec("ends_on", "Ends", "datetime"),
                FieldSpec("mode", "How"), FieldSpec("location", "Where")),
        args_model=MeetingArgs, time_arg=("when", "starts_on"), order_by="starts_on asc", max_rows=5),
    DataSkill(
        name="my_conversations", title="Your earlier requests",
        description="The status of the contact's own earlier conversations or support requests with this business.",
        doctype="Sales Conversation", owner="prospect", owner_field="prospect", company_field="company",
        fields=(FieldSpec("display_id", "Request number"), FieldSpec("title", "Subject"),
                FieldSpec("status", "Status", "status"), FieldSpec("last_activity_at", "Last update", "datetime"),
                FieldSpec("resolved_on", "Resolved on", "datetime")),
        args_model=ConversationArgs, forced=(("deleted_on", "is", "not set"),),
        enum_filters=(("state", "open", (("status", "in", ("Open", "Pending", "Snoozed")),)),
                      ("state", "resolved", (("status", "=", "Resolved"),))),
        order_by="last_activity_at desc", max_rows=5),
    DataSkill(
        name="my_lead_status", title="Enquiry status",
        description="The status of the contact's own enquiry or lead with this business.",
        doctype="CRM Lead", owner="crm_lead", owner_field="name", company_field="rsa_company",
        fields=(FieldSpec("status", "Status", "status"), FieldSpec("modified", "Last update", "datetime")),
        args_model=NoArgs, max_rows=1),
    DataSkill(
        name="my_orders", title="Orders and delivery",
        description="The contact's own sales orders: order number, date, status, delivery progress and total.",
        doctype="Sales Order", owner="erp_customer", owner_field="customer", company_field="company",
        fields=(FieldSpec("name", "Order"), FieldSpec("transaction_date", "Order date", "date"),
                FieldSpec("status", "Status", "status"), FieldSpec("delivery_status", "Delivery", "status"),
                FieldSpec("per_delivered", "Delivered (%)", "number"), FieldSpec("currency", "Currency"),
                FieldSpec("grand_total", "Total", "money")),
        args_model=OrderArgs, sensitive=True, forced=(("docstatus", "=", 1),),
        enum_filters=(("status", "open", (("status", "not in", ("Completed", "Closed", "Cancelled")),)),
                      ("status", "completed", (("status", "in", ("Completed", "Closed")),))),
        arg_filters=(("reference", "name"),), order_by="transaction_date desc", max_rows=5),
    DataSkill(
        name="my_invoices", title="Invoices and payment status",
        description="The contact's own invoices: number, date, due date, amount, what is still unpaid and the payment status.",
        doctype="Sales Invoice", owner="erp_customer", owner_field="customer", company_field="company",
        fields=(FieldSpec("name", "Invoice"), FieldSpec("posting_date", "Date", "date"),
                FieldSpec("due_date", "Due date", "date"), FieldSpec("status", "Status", "status"),
                FieldSpec("currency", "Currency"), FieldSpec("grand_total", "Total", "money"),
                FieldSpec("outstanding_amount", "Still to pay", "money")),
        args_model=InvoiceArgs, sensitive=True, forced=(("docstatus", "=", 1),),
        enum_filters=(("status", "unpaid", (("outstanding_amount", ">", 0),)),
                      ("status", "paid", (("status", "=", "Paid"),))),
        arg_filters=(("reference", "name"),), order_by="posting_date desc", max_rows=5),
)}


_extension_cache: dict[str, DataSkill] | None = None


def _hook_paths() -> list[str]:
    try:
        import frappe

        return list(frappe.get_hooks(HOOK) or [])
    except Exception:  # noqa: BLE001 - no Frappe (unit tests) or no site: no extensions
        return []


def _unsafe(spec: DataSkill) -> list[str]:
    """Why a skill from another app may not be loaded: a field that could hold a secret, a note or a cost, no Company field,
    no contact key for a contact-owned skill, or a row cap outside 1-20. The built-in skills pass the same check in tests."""
    from reckon_sales_agent.conversations.assistant import data_guard

    return data_guard.skill_problems(spec)


def extension_skills() -> dict[str, DataSkill]:
    """Skills registered by other apps through the ``sales_agent_data_skills`` hook. Loaded once per process; a path that
    cannot be imported, a function that raises or an entry that is not a ``DataSkill`` is logged and skipped. A name that is
    already built in (or already taken by an earlier extension) is refused: an extension cannot replace a shipped skill."""
    global _extension_cache
    if _extension_cache is not None:
        return _extension_cache
    found: dict[str, DataSkill] = {}
    for path in _hook_paths():
        try:
            module, _, attr = str(path).rpartition(".")
            skills = getattr(importlib.import_module(module), attr)()
            for spec in skills or ():
                if not isinstance(spec, DataSkill):
                    log.warning("data skill hook %s returned a non-DataSkill entry; skipped", path)
                elif spec.name in BUILTIN_SKILLS or spec.name in found:
                    log.warning("data skill %s from %s clashes with an existing skill; skipped", spec.name, path)
                elif _unsafe(spec):
                    log.warning("data skill %s from %s breaks the safety rules (%s); skipped", spec.name, path, _unsafe(spec))
                else:
                    found[spec.name] = spec
        except Exception:  # noqa: BLE001 - a broken extension never breaks the assistant
            log.warning("data skill hook %s failed; skipped", path, exc_info=True)
    _extension_cache = found
    return found


def reset_extension_cache() -> None:
    global _extension_cache
    _extension_cache = None


class _Registry(Mapping):
    """Built-in skills plus the extension skills, merged lazily (the hook is read on first use, not at import)."""

    def _all(self) -> dict[str, DataSkill]:
        return {**BUILTIN_SKILLS, **extension_skills()}

    def __getitem__(self, name: str) -> DataSkill:
        return self._all()[name]

    def __iter__(self) -> Iterator[str]:
        return iter(self._all())

    def __len__(self) -> int:
        return len(self._all())


SKILLS = _Registry()


def get(name: str) -> DataSkill | None:
    return SKILLS.get(str(name or "").strip())


def skill_names() -> list[str]:
    return list(SKILLS)


def catalog_text(skills: list[DataSkill]) -> str:
    """The list the model chooses from: name, description and the arguments it may give. Nothing about tables."""
    lines = []
    for s in skills:
        args = s.args_model.model_json_schema().get("properties", {})
        shown = ", ".join(f"{k} ({'/'.join(map(str, v['enum'])) if 'enum' in v else v.get('description') or 'a reference such as an order number'})"
                          for k, v in args.items()) or "none"
        lines.append(f"- {s.name}: {s.description} Arguments: {shown}.")
    return "\n".join(lines)
