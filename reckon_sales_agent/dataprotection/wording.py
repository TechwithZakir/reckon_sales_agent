"""The plain-language consent and first-message texts shown on the import screen, in the Chrome extension and in the
Review queue. One place, so every screen says the same thing. Not legal advice."""

from __future__ import annotations

from frappe import _


def consent_wording() -> dict:
    return {
        "consent_source": _("Where did this person agree to hear from us? For example: filled in our website form, "
                            "replied YES to our message, or told us in the shop."),
        "consent_date": _("The day they agreed."),
        "import_statement": _("I confirm these people shared their contact details with us, or have a real business "
                              "reason to hear from us, and they can ask us to stop at any time."),
        "extension": _("Save only details that the business shows publicly for business contact."),
        "review_queue": _("Check where this contact came from before you approve a first message."),
        "disclaimer": _("These are your own rules, not legal advice. Ask your lawyer to check them."),
    }
