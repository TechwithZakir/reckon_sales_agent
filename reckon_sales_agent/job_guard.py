"""Background jobs started from a public (Guest) request: who they run as, and what the worker checks first.

A job runs in the worker as the user that was signed in when it was queued. A public visitor or a webhook caller is
``Guest``, and the platform's tenant check (``reckon_saas_platform.tenant_security``) refuses Guest because it has no
Company: the job then dies with "Guest users do not have a tenant context".

The rule, from the project's standing decisions:

* The Company is decided on the SERVER before queueing (widget key, signed webhook, token) and passed to the job as
  ``company``. It is never taken from browser input.
* A verified public event is queued as the system user (the same rule the Meta, Twilio, Brevo and capture receivers
  already follow with ``frappe.set_user("Administrator")``), and only the queueing call runs as that user.
* The worker calls ``require_company_context`` first: no Company, or a Guest session, is refused with a plain message
  before anything is read. The worker then re-checks Company ownership of the records, permission and budget as before.

Decision logic is pure so it is tested without a database.
"""

from __future__ import annotations

from contextlib import contextmanager

SYSTEM_USER = "Administrator"
GUEST_USERS = ("", "guest")


class JobRefused(Exception):
    """A background job must not run. The message is plain language and safe to show or log (no data, no secrets)."""


def is_guest(user: str | None) -> bool:
    return str(user or "").strip().lower() in GUEST_USERS


def queue_user(session_user: str | None, company: str | None) -> str:
    """Pure: the user a job should be queued as. A Guest request needs a server-resolved Company and then runs as the system."""
    if not str(company or "").strip():
        raise JobRefused("This task was not started because it does not belong to a company. Nothing was done.")
    return SYSTEM_USER if is_guest(session_user) else str(session_user)


def require_company_context(company: str | None, session_user: str | None) -> str:
    """Pure: the first line of a worker that may have been queued from a public request. Returns the Company."""
    if not str(company or "").strip():
        raise JobRefused("This task was stopped because it does not say which company it is for. Nothing was read or changed.")
    if is_guest(session_user):
        raise JobRefused("This task was stopped because it was queued by a public visitor without a signed-in company. "
                         "Nothing was read or changed.")
    return str(company)


@contextmanager
def queued_as(company: str | None, frappe):
    """Run the queueing call as the right user, then put the request's own user back (even on an error)."""
    session = frappe.session.user
    user = queue_user(session, company)
    if user != session:
        frappe.set_user(user)
    try:
        yield user
    finally:
        if user != session:
            frappe.set_user(session)


def enqueue_for_company(method: str, company: str, frappe=None, **kwargs) -> None:
    """``frappe.enqueue`` for a job that is about one Company. ``company`` is passed to the job explicitly."""
    if frappe is None:
        import frappe  # noqa: PLC0415
    with queued_as(company, frappe):
        frappe.enqueue(method, company=company, **kwargs)


def worker_guard(company: str | None) -> str:
    """Worker side: call before reading anything. Raises ``JobRefused`` for no Company or a Guest session."""
    import frappe  # noqa: PLC0415

    return require_company_context(company, getattr(frappe.session, "user", None))
