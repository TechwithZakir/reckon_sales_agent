"""Frappe doc_events glue (Help Article reindex). Registered in hooks.py by the lead. Owner: CA4."""

from __future__ import annotations


def on_help_article_update(doc, method: str | None = None) -> None:
    """A Help Article was saved: queue a re-sync of the assistant's copy so the assistant never serves old or unpublished text.

    Cheap and safe to call on every save; the worker re-checks the Company and the article (``knowledge.on_article_published``).
    """
    import frappe

    company, name = getattr(doc, "company", None), getattr(doc, "name", None)
    if not company or not name:
        return
    frappe.enqueue("reckon_sales_agent.conversations.assistant.knowledge.on_article_published", queue="short",
                   company=company, article=name, enqueue_after_commit=True, job_id=f"help-article-sync:{name}",
                   deduplicate=True)
