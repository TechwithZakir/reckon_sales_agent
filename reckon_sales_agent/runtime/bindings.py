"""Approval bindings: what a person's approval of a customer-facing step is tied to.

``nodes.approval_payload`` already covers the action and its inputs. For ``launch_campaign`` and
``send_approved_message`` that is not enough: a person who approves "launch campaign X" approves the campaign as it is
now. This module adds the campaign's content, audience and schedule (``approvals.campaign_payload``) and, for sending,
the exact approved messages and their own fingerprints, so editing the campaign or the messages after the approval makes
the fingerprint differ and the step stops again instead of running under an approval it never had.

``compute`` is pure over plain dicts (tested without Frappe). ``frappe_binding`` loads the records, checking that each
belongs to the Company, and is what the Frappe execution service lends to the graph.
"""

from __future__ import annotations

from reckon_sales_agent.agents.approvals import campaign_payload, fingerprint

BOUND_ACTIONS = frozenset({"launch_campaign", "send_approved_message"})


def compute(action: str, campaign: dict | None, messages: list[dict] | None = None) -> dict:
    """The extra facts an approval covers. ``campaign`` is the campaign record as a dict (with its ``steps``);
    ``messages`` the approved outreach messages that would go out (name and their approval fingerprint)."""
    if action not in BOUND_ACTIONS:
        return {}
    out: dict = {"campaign_content": fingerprint(campaign_payload(campaign or {}))}
    if action == "send_approved_message":
        out["messages"] = sorted((m.get("name") or "", m.get("approval_fingerprint") or "") for m in messages or [])
        out["messages"] = [list(pair) for pair in out["messages"]]
    return out


def frappe_binding(task: dict, tenant_id: str) -> dict:
    """Load the campaign (and approved messages) for ``task`` from Frappe, refusing another Company's records."""
    action = task["action"]
    if action not in BOUND_ACTIONS:
        return {}
    import frappe

    from reckon_sales_agent.contracts import PermissionDenied

    name = task["input_data"]["campaign"]
    owner = frappe.db.get_value("Sales Campaign", name, "company")
    if not owner or owner != tenant_id:
        raise PermissionDenied("You do not have access to that record.", detail=f"Sales Campaign {name}")
    campaign = frappe.get_doc("Sales Campaign", name)
    messages = []
    if action == "send_approved_message":
        messages = frappe.get_all("Sales Outreach Message", filters={"company": tenant_id, "campaign": name,
                                                                     "status": "Approved"},
                                  fields=["name", "approval_fingerprint"], order_by="creation asc",
                                  limit=int(task["input_data"].get("limit") or 50))
    return compute(action, campaign, messages)
