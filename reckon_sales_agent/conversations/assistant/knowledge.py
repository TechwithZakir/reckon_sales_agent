"""Knowledge sources for the support assistant: text extraction, chunking, indexing. Owner: CA4.

What the assistant may read is only what a Company put in its own sources: published help articles, approved knowledge
items, uploaded documents, listed web pages and FAQ pairs. Everything here is text for retrieval; none of it is trusted as
instructions (the answer step quotes it as data). Documents: the original lives in the Company's Google Drive and nowhere
else; the extracted text is a derived, rebuildable index kept in the database and deleted with the source (decision D12).
Pure functions (``chunk_text``, ``build_chunks``, ``extract_text``) are separated from the Frappe functions.
"""

from __future__ import annotations

import hashlib
import io
import re
import unicodedata
import zipfile
from typing import Protocol

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.conversations.assistant.language import script_share
from reckon_sales_agent.conversations.helpcenter.render import html_to_text, split_sections
from reckon_sales_agent.conversations.helpcenter.search import normalise

MAX_CHUNK_CHARS = 1100
MAX_CHUNKS_PER_SOURCE = 400
MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
MAX_TEXT_CHARS = 400_000
MAX_PDF_PAGES = 150
DOCUMENT_TYPES = {".txt": "text/plain", ".md": "text/markdown", ".markdown": "text/markdown", ".html": "text/html",
                  ".htm": "text/html", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                  ".pdf": "application/pdf", ".csv": "text/csv"}
SENTENCE_END = re.compile(r"[.!?।]$")


class DocumentStore(Protocol):
    """Where an uploaded document's original lives (the Company's Drive). Replaced by a fake in tests."""

    def put(self, company: str, name: str, mime: str, data: bytes) -> str:
        """Store the original and return its Drive file id. Raises ValidationFailed (plain words) if it cannot."""

    def read(self, company: str, drive_file_id: str) -> bytes:
        """The original's bytes (capped), read for extraction only; nothing is written locally."""


# --------------------------------------------------------------------------- pure: chunking

def chunk_text(text: str, heading: str | None, max_words: int = 200, overlap: int = 20) -> list[str]:
    """Split text into overlapping chunks of about ``max_words`` words (each at most 1,100 characters). A chunk ends on a
    sentence end when one is near. ``heading`` is accepted for the contract; the caller stores it with the chunk."""
    words = unicodedata.normalize("NFC", str(text or "")).split()
    if not words:
        return []
    max_words = max(20, int(max_words))
    overlap = max(0, min(int(overlap), max_words // 2))
    chunks, start = [], 0
    while start < len(words):
        end = min(start + max_words, len(words))
        if end < len(words):
            for back in range(end, max(start + max_words // 2, start + 1), -1):   # prefer a sentence end in the last half
                if SENTENCE_END.search(words[back - 1]):
                    end = back
                    break
        piece = " ".join(words[start:end])
        while len(piece) > MAX_CHUNK_CHARS:        # very long words or unspaced text: cut by characters
            cut = piece.rfind(" ", 0, MAX_CHUNK_CHARS) or MAX_CHUNK_CHARS
            cut = cut if cut > 200 else MAX_CHUNK_CHARS
            chunks.append(piece[:cut].strip())
            piece = piece[cut:].strip()
        if piece:
            chunks.append(piece)
        if end >= len(words):
            break
        start = max(end - overlap, start + 1)
    return chunks


def content_hash(heading: str | None, text: str) -> str:
    return hashlib.sha256(f"{heading or ''}\x00{text}".encode()).hexdigest()[:40]


def build_chunks(sections: list[tuple[str | None, str]], ref_doctype: str, ref_name: str, title: str, url: str | None,
                 language: str | None = None, limit: int = MAX_CHUNKS_PER_SOURCE) -> list[dict]:
    """Chunk rows (dicts) for one reference, heading-aware. ``language`` None detects it per chunk."""
    rows: list[dict] = []
    for heading, text in sections:
        for piece in chunk_text(text, heading):
            lang = language or ("bn" if script_share(piece) >= 0.35 else "en")
            rows.append({"ref_doctype": ref_doctype, "ref_name": ref_name, "title": title[:140], "url": url,
                         "heading": (heading or "")[:140], "text": piece, "language": lang,
                         "token_count": len(normalise(piece)), "content_hash": content_hash(heading, piece),
                         "position": len(rows)})
            if len(rows) >= limit:
                return rows
    return rows


def faq_sections(question: str, answer: str) -> list[tuple[str | None, str]]:
    return [(question.strip()[:140], answer.strip())]


def plain_sections(text: str) -> list[tuple[str | None, str]]:
    """Sections of plain text: a line that looks like a heading (short, no end punctuation, followed by text) starts one;
    otherwise one section."""
    sections: list[tuple[str | None, list[str]]] = [(None, [])]
    lines = str(text or "").replace("\r\n", "\n").split("\n")
    for i, line in enumerate(lines):
        stripped = line.strip()
        is_heading = (stripped.startswith("#") or (0 < len(stripped) <= 70 and not SENTENCE_END.search(stripped)
                                                    and not stripped.endswith((",", ";", ":"))
                                                    and i + 1 < len(lines) and not lines[i + 1].strip()
                                                    and len(stripped.split()) <= 9 and stripped[0].isupper()))
        if is_heading and sections[-1][1]:
            sections.append((stripped.lstrip("# ").strip(), []))
        elif is_heading and sections[-1][0] is None and not sections[-1][1]:
            sections[-1] = (stripped.lstrip("# ").strip(), [])
        else:
            sections[-1][1].append(line)
    return [(h, "\n".join(b).strip()) for h, b in sections if "\n".join(b).strip()]


# --------------------------------------------------------------------------- pure: text extraction

def extension_of(name: str) -> str:
    match = re.search(r"(\.[A-Za-z0-9]{1,8})$", str(name or ""))
    return match.group(1).lower() if match else ""


def validate_document(name: str, size: int) -> str:
    """The extension when the file may be uploaded, else raises a plain error."""
    ext = extension_of(name)
    if ext not in DOCUMENT_TYPES:
        raise ValidationFailed("Upload a PDF, Word (.docx), text (.txt), Markdown (.md), HTML or CSV file.")
    if size <= 0:
        raise ValidationFailed("That file is empty.")
    if size > MAX_DOCUMENT_BYTES:
        raise ValidationFailed("That file is larger than 10 MB. Split it or upload the text.")
    return ext


def _decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    return data.decode("utf-8-sig", "replace")


def _docx_text(data: bytes) -> str:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValidationFailed("That Word file could not be read. Save it again as .docx and retry.") from None
    members = archive.infolist()
    if len(members) > 500 or sum(m.file_size for m in members) > 60 * 1024 * 1024:
        raise ValidationFailed("That Word file is too large or unusual to read safely.")
    try:
        xml = archive.read("word/document.xml")
    except KeyError:
        raise ValidationFailed("That Word file has no readable text.") from None
    if len(xml) > 30 * 1024 * 1024:
        raise ValidationFailed("That Word file is too large to read.")
    text = xml.decode("utf-8", "replace")
    paragraphs = []
    for para in re.findall(r"<w:p[ >].*?</w:p>", text, re.S):
        para = re.sub(r"<w:tab\s*/>", "\t", para)
        para = re.sub(r"<w:br\s*/>", "\n", para)
        runs = re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", para, re.S)
        line = "".join(runs)
        style = re.search(r'<w:pStyle w:val="(Heading|Title)\w*"', para)
        if line.strip():
            paragraphs.append(("# " if style else "") + line)
    import html

    return html.unescape("\n\n".join(paragraphs))


def _pdf_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        raise ValidationFailed("Reading PDF files is not set up on this server yet. Upload a Word, text or Markdown "
                               "version of the document instead.") from None
    try:
        reader = PdfReader(io.BytesIO(data))
        if getattr(reader, "is_encrypted", False):
            raise ValidationFailed("That PDF is password protected. Remove the password and upload it again.")
        pages = []
        for page in list(reader.pages)[:MAX_PDF_PAGES]:
            pages.append(page.extract_text() or "")
            if sum(len(p) for p in pages) > MAX_TEXT_CHARS:
                break
    except ValidationFailed:
        raise
    except Exception:  # noqa: BLE001 - a broken PDF is the person's file problem, in plain words
        raise ValidationFailed("That PDF could not be read. It may be a scan; upload a text version.") from None
    return "\n\n".join(pages)


def extract_text(name: str, data: bytes) -> str:
    """Plain text of an uploaded document, in memory only. Raises ``ValidationFailed`` with a plain message."""
    ext = validate_document(name, len(data))
    if ext in (".txt", ".md", ".markdown", ".csv"):
        text = _decode(data)
    elif ext in (".html", ".htm"):
        text = html_to_text(_decode(data))
    elif ext == ".docx":
        text = _docx_text(data)
    else:
        text = _pdf_text(data)
    text = unicodedata.normalize("NFC", text).replace("\x00", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()[:MAX_TEXT_CHARS]
    if len(text) < 20:
        raise ValidationFailed("No readable text was found in that file.")
    return text


# --------------------------------------------------------------------------- Frappe side

HELP_SOURCE = "Help articles"


def _frappe():
    import frappe

    return frappe


def _source_doc(company: str, source: str):
    frappe = _frappe()
    row = frappe.db.get_value("Conv Knowledge Source", source, ["name", "company"], as_dict=True)
    if not row or row["company"] != company:
        from reckon_sales_agent.contracts.errors import PermissionDenied

        raise PermissionDenied("You do not have access to that knowledge source.")
    return frappe.get_doc("Conv Knowledge Source", source)


def _rows_for(company: str, doc, store: DocumentStore | None) -> list[dict]:
    """Chunk rows for a source from its current content."""
    frappe = _frappe()
    kind = doc.source_type
    if kind == HELP_SOURCE:
        if not doc.help_portal or frappe.db.get_value("Help Portal", doc.help_portal, "company") != company:
            raise ValidationFailed("Choose one of your help centers for this source.")
        rows: list[dict] = []
        for art in frappe.get_all("Help Article", filters={"company": company, "portal": doc.help_portal,
                                                           "status": "Published"},
                                  fields=["name", "title", "slug", "locale", "body_markdown", "summary"], limit=2000):
            rows += article_rows(doc.help_portal, art)
        return rows[:MAX_CHUNKS_PER_SOURCE * 5]
    if kind == "Knowledge item":
        rows = []
        for item in approved_items(company):
            rows += build_chunks(plain_sections(item["content"]), "Sales Knowledge Item", item["name"], item["title"], None,
                                 None if item.get("language") in (None, "", "Any") else
                                 ("bn" if item["language"].lower().startswith("b") else "en"))
        return rows
    if kind == "Uploaded document":
        if store is None or not doc.drive_file_id:
            raise ValidationFailed("The original document is not available. Upload it again.")
        text = extract_text(doc.get("file_name") or "document.txt", store.read(company, doc.drive_file_id))
        return build_chunks(plain_sections(text), "Conv Knowledge Source", doc.name, doc.title, None, doc.language or None)
    if kind == "Web page":
        return build_chunks(*web_sections(company, doc))
    if kind == "FAQ":
        return build_chunks(faq_sections(doc.title, doc.get("faq_answer") or ""), "Conv Knowledge Source", doc.name,
                            doc.title, None, doc.language or None)
    raise ValidationFailed("That kind of source is not available.")


def article_rows(portal: str, art: dict, base_path: str | None = None) -> list[dict]:
    """Chunks of one published article. The URL is the article's public path (no host: the caller adds the site)."""
    from reckon_sales_agent.conversations.helpcenter.seo import path_for

    url = base_path or path_for(portal, art["locale"], "article", art["slug"])
    sections = split_sections(art.get("body_markdown") or "")
    if art.get("summary"):
        sections = [(None, art["summary"]), *sections]
    return build_chunks(sections, "Help Article", art["name"], art["title"], url, art["locale"])


def approved_items(company: str) -> list[dict]:
    from frappe.utils import getdate, nowdate

    frappe = _frappe()
    rows = frappe.get_all("Sales Knowledge Item", filters={"company": company, "status": "Approved"},
                          fields=["name", "title", "category", "content", "language", "valid_until"], limit=500)
    today = getdate(nowdate())
    return [r for r in rows if r.get("category") != "Competitor" and (not r.get("valid_until")
                                                                    or getdate(r["valid_until"]) >= today)]


def web_sections(company: str, doc) -> tuple[list[tuple[str | None, str]], str, str, str, str | None, str | None]:
    """Fetch a listed page through the safe fetcher. Only hosts the Company listed (``web_allowed_domains``) are read."""
    from reckon_sales_agent.conversations.helpcenter.importer import fetch_page
    from reckon_sales_agent.conversations.helpcenter.render import url_host

    frappe = _frappe()
    allowed = {h.strip().lower() for h in str(frappe.db.get_value("Conv Assistant Settings", {"company": company},
                                                                    "web_allowed_domains") or "").replace(",", "\n").splitlines()
               if h.strip()}
    host = url_host(doc.source_url or "")
    if not host or host not in allowed:
        raise ValidationFailed("Add this website to 'Websites the assistant may read' in the settings first.")
    try:
        _title, markdown = fetch_page(doc.source_url)
    except ValueError as exc:
        raise ValidationFailed(str(exc)) from None
    return split_sections(markdown), "Conv Knowledge Source", doc.name, doc.title, doc.source_url, doc.language or None


def _replace_chunks(company: str, source: str, rows: list[dict], ref: tuple[str, str] | None = None) -> int:
    """Make the stored chunks equal ``rows``: unchanged ones (same hash) stay, the rest are deleted or added."""
    frappe = _frappe()
    filters = {"company": company, "source": source}
    if ref:
        filters.update(ref_doctype=ref[0], ref_name=ref[1])
    old = frappe.get_all("Conv Knowledge Chunk", filters=filters, fields=["name", "content_hash"], limit=20000)
    keep = {r["content_hash"] for r in rows}
    have = {o["content_hash"] for o in old}
    for o in old:
        if o["content_hash"] not in keep:
            frappe.delete_doc("Conv Knowledge Chunk", o["name"], ignore_permissions=True, force=True)
    written = 0
    for row in rows:
        if row["content_hash"] in have:
            continue
        have.add(row["content_hash"])
        chunk = frappe.get_doc({"doctype": "Conv Knowledge Chunk", "company": company, "source": source, "archived": 0,
                                **row})
        chunk.flags.ignore_permissions = True
        chunk.insert()
        written += 1
    return written


def index_source(company: str, source: str, store: DocumentStore | None = None) -> int:
    """Background job: rebuild one source's chunks. Returns the number of chunks now stored. A failure is recorded on the
    source in plain words and never raises out of the job."""
    from frappe.utils import now_datetime

    frappe = _frappe()
    doc = _source_doc(company, source)
    if doc.status == "Paused":
        remove_chunks(company, source)
        return 0
    doc.db_set({"status": "Processing", "error": ""})
    try:
        if store is None and doc.source_type == "Uploaded document":
            from reckon_sales_agent.conversations.assistant.frappe_ports import DriveDocumentStore

            store = DriveDocumentStore()
        rows = _rows_for(company, doc, store)
        _replace_chunks(company, source, rows)
        total = frappe.db.count("Conv Knowledge Chunk", {"company": company, "source": source})
        doc.db_set({"status": "Active", "chunk_count": total, "last_indexed_at": now_datetime(), "error": ""})
        return total
    except ValidationFailed as exc:
        doc.db_set({"status": "Failed", "error": str(exc.message_for_user)[:300]})
    except Exception as exc:  # noqa: BLE001 - recorded by class name only, never the content
        frappe.log_error(title=f"Knowledge index failed: {type(exc).__name__}")
        doc.db_set({"status": "Failed", "error": "This source could not be read. Try again, or contact support."})
    return 0


def remove_chunks(company: str, source: str) -> None:
    frappe = _frappe()
    for name in frappe.get_all("Conv Knowledge Chunk", filters={"company": company, "source": source}, pluck="name",
                               limit=20000):
        frappe.delete_doc("Conv Knowledge Chunk", name, ignore_permissions=True, force=True)


def remove_source(company: str, source: str) -> None:
    """Delete a source and every chunk of it. The original document in Drive is the Company's file and stays there."""
    frappe = _frappe()
    _source_doc(company, source)
    remove_chunks(company, source)
    frappe.delete_doc("Conv Knowledge Source", source, ignore_permissions=True, force=True)


def help_source(company: str, portal: str, create: bool = False) -> str | None:
    frappe = _frappe()
    name = frappe.db.get_value("Conv Knowledge Source", {"company": company, "source_type": HELP_SOURCE,
                                                         "help_portal": portal}, "name")
    if name or not create:
        return name
    doc = frappe.get_doc({"doctype": "Conv Knowledge Source", "company": company, "title": "Help center articles",
                          "source_type": HELP_SOURCE, "help_portal": portal, "status": "Active"})
    doc.flags.ignore_permissions = True
    doc.insert()
    return doc.name


def on_article_published(company: str, article: str) -> None:
    """Keep the index in step with one article: published articles are (re)indexed, any other state removes them. Safe to
    call for any save; does nothing for a Company that has not turned the assistant on."""
    from frappe.utils import now_datetime

    frappe = _frappe()
    art = frappe.db.get_value("Help Article", article, ["name", "company", "portal", "status", "title", "slug", "locale",
                                                        "body_markdown", "summary"], as_dict=True)
    if not art or art["company"] != company:
        return
    enabled = frappe.db.get_value("Conv Assistant Settings", {"company": company}, "enabled")
    source = help_source(company, art["portal"], create=bool(enabled and art["status"] == "Published"))
    if not source:
        return
    if frappe.db.get_value("Conv Knowledge Source", source, "status") == "Paused":
        return
    rows = article_rows(art["portal"], art) if art["status"] == "Published" else []
    _replace_chunks(company, source, rows, ref=("Help Article", article))
    total = frappe.db.count("Conv Knowledge Chunk", {"company": company, "source": source})
    frappe.db.set_value("Conv Knowledge Source", source, {"chunk_count": total, "last_indexed_at": now_datetime()},
                        update_modified=False)
