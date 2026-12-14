"""Save to Reckon: the server side of the Chrome extension (sprint LC1).

Contract: ``docs/lead-agent/leadcapture-api.md``. The extension captures a business by reference (page address and title plus
what the user typed); nothing here reads a Google page. Pure helpers (``scopes``, ``tokens``, ``limits``, ``idempotency``,
``inputs``) import no Frappe; ``store`` and ``service`` hold everything that touches the database.
"""
