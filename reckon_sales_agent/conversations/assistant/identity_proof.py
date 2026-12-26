"""Which email address or phone number the channel itself proves for a conversation. Pure: no Frappe.

A customer's orders and invoices are matched only on these values, never on what the contact record happens to hold: a
prospect's email or phone may have been typed into a form, imported, or merged from somewhere else.

* WhatsApp: the sending number, reported by the provider. Every incoming message must come from the number the reply goes to.
* Email: the contact's address, and only when every incoming message came from it. A reply is sent to that address, so a
  forged sender gets nothing back.
* Every other channel (website, Messenger, Instagram, Telegram, API) proves an account, not an email or a phone: nothing.
"""

from __future__ import annotations


def proven_contact(channel: str | None, thread_ref: str | None, prospect_email: str | None,
                   senders) -> tuple[str | None, str | None]:
    """``(email, phone)`` proven for the conversation, ``None`` where nothing is proven. ``senders`` are the distinct
    ``(message channel, sender address)`` pairs of the incoming messages."""
    pairs = [(str(c or ""), str(a or "").strip().lower()) for c, a in senders or ()]
    if not pairs or any(c != channel or not a for c, a in pairs):
        return None, None
    addresses = {a for _c, a in pairs}
    if len(addresses) != 1:
        return None, None
    address = next(iter(addresses))
    if channel == "WhatsApp" and address == str(thread_ref or "").strip().lower():
        return None, address
    if channel == "Email" and address == str(prospect_email or "").strip().lower():
        return address, None
    return None, None
