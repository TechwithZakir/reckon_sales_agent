"""Computing and storing chunk embeddings (a background job). Owner: CA4.

Vectors live on the chunk (``embedding`` text, ``embedding_model``): the simplest portable design, no vector extension
needed; search compares them in Python (``retrieve.hybrid_rank``). Rules:

* The job runs only when the Company has an embedding provider; otherwise the source is marked "Not used" and nothing else
  changes (silent lexical).
* Every batch is one metered call (``usage.reserve_ai``) made *before* the provider is called; a spent budget stops the job and
  the source says so ("Budget reached"), the rest is picked up next time.
* A Company holds at most ``MAX_EMBEDDED_PER_COMPANY`` vectors (about 2 MB at 512 dimensions); chunks beyond that stay lexical.
* The text sent is the chunk's title, heading and body with instruction-like sentences removed (nothing secret is in it: it is
  the Company's own published knowledge). Texts and keys are never logged.
Pure helpers come first; the job is the only part that touches Frappe.
"""

from __future__ import annotations

from reckon_sales_agent.conversations.assistant.answer import defang
from reckon_sales_agent.conversations.assistant.chunking import embedding_text
from reckon_sales_agent.providers.embeddings import EmbeddingError, EmbeddingProvider, pack_vector

MAX_EMBEDDED_PER_COMPANY = 3000
BATCH_SIZE = 32
MAX_BATCHES_PER_RUN = 40          # one run embeds at most this many batches (1,280 chunks); the rest waits for the next run
STATES = ("Not used", "Pending", "Done", "Budget reached", "Cap reached", "Error")


def text_for(row: dict) -> str:
    """The text to embed for a chunk row (title, heading and body, injection-like sentences removed)."""
    clean, _removed = defang(embedding_text(row))
    return clean[:4000]


def embed_rows(embedder: EmbeddingProvider, rows: list[dict]) -> list[tuple[str, str, str]]:
    """``(chunk name, packed vector, model)`` for each row. Raises ``EmbeddingError``. Pure apart from the provider call."""
    if not rows:
        return []
    vectors = embedder.embed([text_for(r) for r in rows])
    if len(vectors) != len(rows):
        raise EmbeddingError("The embedding service returned an unexpected answer.")
    return [(r["name"], pack_vector(v), embedder.model) for r, v in zip(rows, vectors, strict=True)]


def plan(pending: int, embedded: int, cap: int = MAX_EMBEDDED_PER_COMPANY) -> tuple[int, str]:
    """How many chunks to embed now and the state it leaves: ``(count, state)``."""
    room = max(cap - embedded, 0)
    if pending <= 0:
        return 0, "Done"
    if room <= 0:
        return 0, "Cap reached"
    return min(pending, room), ("Cap reached" if pending > room else "Pending")


def summarise_states(states: list[str]) -> str:
    """One state for a Company from its sources' states, worst first."""
    for state in ("Error", "Budget reached", "Cap reached", "Pending", "Done"):
        if state in states:
            return state
    return "Not used"


# --------------------------------------------------------------------------- the job (Frappe)

def _frappe():
    import frappe

    return frappe


def queue_embeddings(company: str, source: str | None = None) -> None:
    """Queue the embedding job (one at a time per Company). Cheap and harmless when the Company has no embedding provider."""
    _frappe().enqueue("reckon_sales_agent.conversations.assistant.embeddings.embed_pending", queue="long", company=company,
                      source=source, enqueue_after_commit=True, job_id=f"kb-embed:{company}", deduplicate=True)


def _set_state(source: str | None, company: str, state: str, note: str = "") -> None:
    frappe = _frappe()
    names = [source] if source else frappe.get_all("Conv Knowledge Source", filters={"company": company, "status": "Active"},
                                                   pluck="name", limit=500)
    for name in names:
        frappe.db.set_value("Conv Knowledge Source", name, {"embedding_state": state, "embedding_note": note[:300]},
                            update_modified=False)


def _count_embedded(company: str, source: str | None = None) -> int:
    filters = {"company": company, "embedding": ["is", "set"]}
    if source:
        filters["source"] = source
    return _frappe().db.count("Conv Knowledge Chunk", filters)


def embed_pending(company: str, source: str | None = None) -> dict:
    """Embed this Company's chunks that have no vector (or a vector of another model). Returns a small report. Never raises."""
    frappe = _frappe()
    from reckon_sales_agent.conversations.assistant.retrieve import MODE_VECTOR, retrieval_mode
    from reckon_sales_agent.conversations.assistant.usage import QuotaExceeded, reserve_ai
    from reckon_sales_agent.providers.embeddings import get_embedder

    report = {"embedded": 0, "state": "Not used"}
    try:
        embedder = get_embedder(company) if retrieval_mode(company) == MODE_VECTOR else None
        if embedder is None:
            _set_state(source, company, "Not used")
            return report
        for _ in range(MAX_BATCHES_PER_RUN):
            filters = {"company": company, "archived": 0}
            if source:
                filters["source"] = source
            rows = frappe.get_all("Conv Knowledge Chunk", filters=filters,
                                  or_filters=[["embedding", "is", "not set"], ["embedding_model", "!=", embedder.model]],
                                  fields=["name", "title", "heading", "text", "source"], limit=BATCH_SIZE + 1)
            embedded = _count_embedded(company)
            count, state = plan(len(rows), embedded)
            if count == 0:
                report["state"] = state
                break
            batch = rows[:min(count, BATCH_SIZE)]
            try:
                reserve_ai(company, None)
            except QuotaExceeded:
                report["state"] = "Budget reached"
                break
            for name, packed, model in embed_rows(embedder, batch):
                frappe.db.set_value("Conv Knowledge Chunk", name, {"embedding": packed, "embedding_model": model},
                                    update_modified=False)
            report["embedded"] += len(batch)
            report["state"] = "Pending" if len(rows) > len(batch) else "Done"
        else:
            report["state"] = "Pending"
        _set_state(source, company, report["state"], "")
        for name in {source} if source else frappe.get_all("Conv Knowledge Source", filters={"company": company}, pluck="name",
                                                            limit=500):
            frappe.db.set_value("Conv Knowledge Source", name, "embedded_count", _count_embedded(company, name),
                                update_modified=False)
        frappe.db.commit()
    except EmbeddingError as exc:
        report["state"] = "Error"
        _set_state(source, company, "Error", str(exc))
    except Exception as exc:  # noqa: BLE001 - class name only: never the text or a key
        frappe.log_error(title=f"Knowledge embedding failed: {type(exc).__name__}")
        report["state"] = "Error"
        _set_state(source, company, "Error", "Embeddings could not be computed. Search still works by words.")
    return report
