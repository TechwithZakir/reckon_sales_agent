"""Knowledge sources for the support assistant: text extraction, chunking, indexing. Owner: CA4.

What the assistant may read is only what a Company put in its own sources: published help articles, approved knowledge
items, uploaded documents, listed web pages and FAQ pairs. Everything here is text for retrieval; none of it is trusted as
instructions (the answer step quotes it as data). Documents: the original lives in the Company's Google Drive and nowhere
else; the extracted text is a derived, rebuildable index kept in the database and deleted with the source (decision D12).
Pure functions (``chunk_text``, ``build_chunks``, ``extract_text``) are separated from the Frappe functions.
"""

from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from typing import Protocol

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.conversations.assistant.chunking import (  # noqa: F401 - re-exported: older code imports these from here
    MAX_CHUNK_CHARS,
    MAX_CHUNKS_PER_SOURCE,
    SENTENCE_END,
    build_chunks,
    chunk_text,
    content_hash,
    dedupe,
    faq_pairs,
    faq_sections,
    plain_sections,
    tag_language,
)
from reckon_sales_agent.conversations.helpcenter.render import html_to_text, split_sections
from reckon_sales_agent.conversations.i18n import Msg

MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
MAX_TEXT_CHARS = 400_000
MAX_PDF_PAGES = 150
DOCUMENT_TYPES = {".txt": "text/plain", ".md": "text/markdown", ".markdown": "text/markdown", ".html": "text/html",
                  ".htm": "text/html", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                  ".pdf": "application/pdf", ".csv": "text/csv"}
EXTRACT_TIMEOUT_SECONDS = 40
EXTRACT_MEMORY_BYTES = 1024 * 1024 * 1024


class DocumentStore(Protocol):
    """Where an uploaded document's original lives (the Company's Drive). Replaced by a fake in tests."""

    def put(self, company: str, name: str, mime: str, data: bytes) -> str:
        """Store the original and return its Drive file id. Raises ValidationFailed (plain words) if it cannot."""

    def read(self, company: str, drive_file_id: str) -> bytes:
        """The original's bytes (capped), read for extraction only; nothing is written locally."""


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
        raise ValidationFailed(Msg("That file is {0:.1f} MB and the limit is {1} MB. Split it into smaller files or upload the text.", size / 1048576, MAX_DOCUMENT_BYTES // 1048576))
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


_WORKER = (
    "import sys, json\n"
    "try:\n"
    "    import resource\n"
    "    resource.setrlimit(resource.RLIMIT_AS, (int(sys.argv[3]), int(sys.argv[3])))\n"
    "except Exception:\n"
    "    pass\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "from reckon_sales_agent.conversations.assistant import knowledge as k\n"
    "data = sys.stdin.buffer.read(k.MAX_DOCUMENT_BYTES + 1)\n"
    "try:\n"
    "    out = {'ok': True, 'text': k.extract_text(sys.argv[2], data)}\n"
    "except k.ValidationFailed as exc:\n"
    "    out = {'ok': False, 'error': str(exc.message_for_user)}\n"
    "sys.stdout.write(json.dumps(out))\n"
)


def extract_isolated(name: str, data: bytes, timeout: int = EXTRACT_TIMEOUT_SECONDS) -> str:
    """Plain text of an uploaded document, read by a separate short-lived Python process: no access to the site's
    configuration (a minimal environment), a memory ceiling where the system has one, a time limit, the same size and page
    caps. A hostile or broken file can crash or hang that process, never the worker that asked. Raises ``ValidationFailed``."""
    import json
    import os
    import subprocess
    import sys
    from pathlib import Path

    validate_document(name, len(data))
    root = str(Path(__file__).resolve().parents[3])
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "LANG", "LC_ALL")}
    try:
        done = subprocess.run([sys.executable, "-I", "-c", _WORKER, root, extension_of(name) and f"file{extension_of(name)}",
                               str(EXTRACT_MEMORY_BYTES)], input=data, capture_output=True, timeout=timeout, env=env,
                              check=False)
    except subprocess.TimeoutExpired:
        raise ValidationFailed("That file took too long to read. Split it into smaller files or upload the text.") from None
    except OSError:
        raise ValidationFailed("Documents could not be read on this server right now. Try again later.") from None
    try:
        result = json.loads(done.stdout.decode("utf-8"))
    except ValueError:
        raise ValidationFailed("That file could not be read safely. Save it again or upload a text version.") from None
    if not result.get("ok"):
        raise ValidationFailed(str(result.get("error") or "That file could not be read."))
    return str(result["text"])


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
        slug = frappe.db.get_value("Help Portal", doc.help_portal, "slug")
        for art in frappe.get_all("Help Article", filters={"company": company, "portal": doc.help_portal,
                                                           "status": "Published"},
                                  fields=["name", "title", "slug", "locale", "body_markdown", "summary"], limit=2000):
            rows += article_rows(slug, art)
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
        text = extract_isolated(doc.get("file_name") or "document.txt", store.read(company, doc.drive_file_id))
        return build_chunks(plain_sections(text), "Conv Knowledge Source", doc.name, doc.title, None, doc.language or None)
    if kind == "Web page":
        return build_chunks(*web_sections(company, doc))
    if kind == "FAQ":
        return build_chunks(faq_pairs(doc.title, doc.get("faq_answer") or ""), "Conv Knowledge Source", doc.name,
                            doc.title, None, doc.language or None)
    raise ValidationFailed("That kind of source is not available.")


def article_rows(portal_slug: str, art: dict, base_path: str | None = None) -> list[dict]:
    """Chunks of one published article. The URL is the article's public path (no host: the caller adds the site).
    ``portal_slug`` is the help center's address (slug), not its record name: the public path is built from it."""
    from reckon_sales_agent.conversations.helpcenter.seo import path_for

    url = base_path or path_for(portal_slug, art["locale"], "article", art["slug"])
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


def fetch_web(url: str, fetcher=None) -> tuple[str, str]:
    """Read one listed page: robots.txt first (a site that says no, or whose rules cannot be read now, is not read), the safe
    fetcher (public addresses only, every hop checked), and the page must end on the same host it started on (a redirect to
    another site is refused). Returns (title, markdown) or raises ``ValidationFailed`` in plain words."""
    from reckon_sales_agent.conversations.helpcenter.importer import html_to_markdown
    from reckon_sales_agent.conversations.helpcenter.render import url_host
    from reckon_sales_agent.research.politeness import Politeness
    from reckon_sales_agent.research.url_safety import FetchError, UnsafeURL, fetch

    if fetcher is None:
        from reckon_sales_agent.research.url_safety import validate_url

        try:
            validate_url(url)          # a private or odd address is refused up front, in its own words
        except UnsafeURL:
            raise ValidationFailed("That address cannot be used. Use the public address of a web page (https://...).") from None
    fetcher = fetcher or fetch
    agent = "ReckonSalesAgent/1.0"
    try:
        from reckon_sales_agent.usage import platform_settings

        platform = platform_settings()
        agent, timeout, max_bytes = platform.user_agent or agent, platform.fetch_timeout or 10, (platform.max_page_kb or 1024) * 1024
    except Exception:  # noqa: BLE001 - settings are optional here (tests)
        timeout, max_bytes = 10, 1024 * 1024
    try:
        verdict = Politeness(agent, fetcher=fetcher, timeout=timeout).check(url)
        if verdict == "disallowed":
            raise ValidationFailed("That website asks software not to read it (robots.txt), so it was not added.")
        if verdict == "unavailable":
            raise ValidationFailed("That website could not be checked right now. Try again later.")
        result = fetcher(url, user_agent=agent, timeout=timeout, max_bytes=max_bytes)
    except UnsafeURL:
        raise ValidationFailed("That address cannot be used. Use the public address of a web page (https://...).") from None
    except FetchError:
        raise ValidationFailed("That page could not be read. Check the address and try again.") from None
    if url_host(result.url) != url_host(url):
        raise ValidationFailed("That page sends visitors to another website, which is not allowed. Use the final address.")
    title, markdown = html_to_markdown(result.text, result.url)
    if not markdown.strip():
        raise ValidationFailed("No readable text was found on that page.")
    return title, markdown


CRAWL_DEFAULT, CRAWL_MOST = 25, 50
_NOT_PAGES = re.compile(r"\.(png|jpe?g|gif|webp|svg|ico|css|js|json|xml|pdf|zip|mp4|mp3|woff2?|ttf)$", re.I)
_PRIVATE_PATHS = re.compile(r"^/(app|desk|api|login|logout|signin|signup|update-password|private|files|assets|me|cart|checkout)(/|$)", re.I)
_HREF = re.compile(r"""<a\s[^>]*?href\s*=\s*["']([^"'<>]+)["']""", re.I)
_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.I)


def page_links(found: list[str], base: str) -> list[str]:
    """Pure: the public pages of the same website among ``found`` links, absolute, without query or fragment, once each."""
    from urllib.parse import urljoin, urlsplit

    home = urlsplit(base)
    out: dict[str, None] = {}
    for link in found:
        try:
            parts = urlsplit(urljoin(base, str(link).strip().replace("&amp;", "&")))
        except ValueError:
            continue
        path = parts.path or "/"
        if (parts.scheme != "https" or parts.netloc.lower() != home.netloc.lower() or _NOT_PAGES.search(path)
                or _PRIVATE_PATHS.search(path) or len(path) > 300):
            continue
        out.setdefault(f"https://{parts.netloc.lower()}{path.rstrip('/') or '/'}", None)
    return list(out)


def discover_pages(start: str, limit: int = CRAWL_DEFAULT, fetcher=None) -> list[str]:
    """The pages to read from a website: the address given, what it links to and what its sitemap lists (same website
    only). Public addresses only, robots.txt respected. Reading and indexing each page happens later, one source each."""
    from reckon_sales_agent.research.politeness import Politeness
    from reckon_sales_agent.research.url_safety import FetchError, UnsafeURL, fetch, validate_url

    if fetcher is None:
        try:
            validate_url(start)
        except UnsafeURL:
            raise ValidationFailed("That address cannot be used. Use the public address of a web page (https://...).") from None
    fetcher = fetcher or fetch
    agent = "ReckonSalesAgent/1.0"
    if Politeness(agent, fetcher=fetcher, timeout=10).check(start) != "ok":
        raise ValidationFailed("That website asks software not to read it (robots.txt), so it was not added.")
    found = [start]
    try:
        page = fetcher(start, user_agent=agent, timeout=10, max_bytes=2 * 1024 * 1024)
    except (UnsafeURL, FetchError):
        raise ValidationFailed("That page could not be read. Check the address and try again.") from None
    found += _HREF.findall(page.text or "")
    try:
        from urllib.parse import urljoin

        sitemap = fetcher(urljoin(start, "/sitemap.xml"), user_agent=agent, timeout=10, max_bytes=2 * 1024 * 1024)
        found += _LOC.findall(sitemap.text or "")
    except (UnsafeURL, FetchError):
        pass                            # most small sites have no sitemap: the links are enough
    return page_links(found, start)[: max(1, min(int(limit or CRAWL_DEFAULT), CRAWL_MOST))]


def web_sections(company: str, doc) -> tuple[list[tuple[str | None, str]], str, str, str, str | None, str | None]:
    """Fetch a listed page. Only hosts the Company listed (``web_allowed_domains``) are read."""
    from reckon_sales_agent.conversations.helpcenter.render import url_host

    frappe = _frappe()
    allowed = {h.strip().lower() for h in str(frappe.db.get_value("Conv Assistant Settings", {"company": company},
                                                                    "web_allowed_domains") or "").replace(",", "\n").splitlines()
               if h.strip()}
    host = url_host(doc.source_url or "")
    if not host or host not in allowed:
        raise ValidationFailed("Add this website to 'Websites the assistant may read' in the settings first.")
    _title, markdown = fetch_web(doc.source_url)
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


def _queue_embeddings(company: str, source: str | None) -> None:
    """Queue the embedding job after rows changed. Never lets a queue problem break indexing."""
    try:
        from reckon_sales_agent.conversations.assistant.embeddings import queue_embeddings

        queue_embeddings(company, source)
    except Exception:  # noqa: BLE001 - search works without vectors
        return


def _on_index_failed(company: str, doc, message: str) -> None:
    """A source that could not be rebuilt. If it already has chunks (a page that is down for a day, a document moved in Drive)
    the last good copy stays usable but is marked stale, so it counts for less and is dropped after ``STALE_DROP_DAYS``;
    otherwise the source is Failed. Either way the message is plain words for the Company."""
    from frappe.utils import now_datetime

    frappe = _frappe()
    have = frappe.db.count("Conv Knowledge Chunk", {"company": company, "source": doc.name})
    if have and doc.source_type in ("Web page", "Uploaded document"):
        values = {"status": "Active", "stale": 1, "error": f"Showing the last saved copy. {message}"[:300]}
        if not doc.get("stale_since"):
            values["stale_since"] = now_datetime()
        doc.db_set(values)
    else:
        doc.db_set({"status": "Failed", "error": message[:300]})


PARTLY_READ = "Partly read: "


def partial_note(rows: list[dict]) -> str:
    """A plain note when a source was longer than what is kept (the source still works; the rest is simply not used). Pure."""
    if len(rows) >= MAX_CHUNKS_PER_SOURCE:
        return f"{PARTLY_READ}only the first {MAX_CHUNKS_PER_SOURCE} passages are used. Split the source to use the rest."
    if sum(len(r.get("text") or "") for r in rows) >= MAX_TEXT_CHARS * 0.98:
        return (f"{PARTLY_READ}only the first {MAX_TEXT_CHARS // 1000:,},000 characters are used "
                f"(about {MAX_PDF_PAGES} PDF pages). Split the document to use the rest.").replace(",000,000", ",000")
    return ""


def source_state(row: dict, now=None) -> dict:
    """What a source's state means, in plain words, for the sources list. Pure. ``row`` has status, stale, stale_since,
    error, chunk_count, last_indexed_at, refresh_days and source_type. Returns ``state`` (a short label), ``tone`` (green,
    orange, red, gray), ``text`` (what is happening and what to do) and ``template`` plus ``args`` (the same sentence for the
    page to translate: ``text == template.format(*args)``)."""
    from datetime import datetime

    from reckon_sales_agent.conversations.assistant.retrieve import STALE_DROP_DAYS

    now = now or datetime.now()
    status, kind = row.get("status"), row.get("source_type")
    last, since = row.get("last_indexed_at"), row.get("stale_since")
    detail = str(row.get("error") or "")

    def out(state, tone, template, *args):
        return {"state": state, "tone": tone, "template": template, "args": list(args), "text": template.format(*args)}

    def read_ago():
        if not isinstance(last, datetime):
            return ("", [])
        days = max((now - last).days, 0)
        if days == 0:
            return (" Read today.", [])
        if days == 1:
            return (" Read yesterday.", [])
        return (" Read {1} days ago.", [days])

    if status == "Paused":
        return out("Paused", "gray", "Paused: the assistant does not use this source. Press Resume to use it again.")
    if status == "Processing":
        return out("Reading", "orange", "Being read now. This usually takes a minute; the list updates by itself.")
    if status == "Failed":
        return out("Could not be read", "red", "{0} Fix the problem, then press Refresh.", detail or "This source could not be read.")
    if row.get("stale"):
        if isinstance(since, datetime):
            days_left = STALE_DROP_DAYS - (now - since).days
            if days_left > 0:
                return out("Out of date", "orange", "{0} The last saved copy is still used, but counts for less. It stops being used in {1} days.",
                           detail or "The last refresh failed.", days_left)
        return out("Out of date", "orange", "{0} The last saved copy is still used, but counts for less. It is about to stop being used.",
                   detail or "The last refresh failed.")
    if detail.startswith(PARTLY_READ):
        return out("Partly read", "orange", "{0}", detail)
    tail, ago = read_ago()
    args = [int(row.get("chunk_count") or 0), *ago]
    refresh = ""
    if kind == "Web page":
        refresh = " Refreshed by itself every {" + str(len(args)) + "} days."
        args.append(int(row.get("refresh_days") or DEFAULT_REFRESH_DAYS))
    return out("Ready", "green", "Ready: {0} passages." + tail + refresh, *args)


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
        doc.db_set({"status": "Active", "chunk_count": total, "last_indexed_at": now_datetime(), "error": partial_note(rows),
                    "stale": 0, "stale_since": None})
        _queue_embeddings(company, source)
        return total
    except ValidationFailed as exc:
        _on_index_failed(company, doc, str(exc.message_for_user))
    except Exception as exc:  # noqa: BLE001 - recorded by class name only, never the content
        frappe.log_error(title=f"Knowledge index failed: {type(exc).__name__}")
        _on_index_failed(company, doc, "This source could not be read. Try again, or contact support.")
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
    slug = frappe.db.get_value("Help Portal", art["portal"], "slug")
    rows = article_rows(slug, art) if art["status"] == "Published" and slug else []
    _replace_chunks(company, source, rows, ref=("Help Article", article))
    total = frappe.db.count("Conv Knowledge Chunk", {"company": company, "source": source})
    frappe.db.set_value("Conv Knowledge Source", source, {"chunk_count": total, "last_indexed_at": now_datetime()},
                        update_modified=False)
    _queue_embeddings(company, source)


# --------------------------------------------------------------------------- freshness and the Settings summary

DEFAULT_REFRESH_DAYS = 7


def is_overdue(last_indexed, refresh_days: int, now) -> bool:
    """Whether a source indexed at ``last_indexed`` is due for a refresh. Pure. Never indexed counts as overdue."""
    if not last_indexed:
        return True
    return (now - last_indexed).total_seconds() >= max(int(refresh_days or DEFAULT_REFRESH_DAYS), 1) * 86400


def refresh_web_sources() -> int:
    """Daily job (the lead registers it): re-read each Company's web page sources that are due, so changed pages replace old
    chunks and pages that vanished become stale. Returns the number queued. Documents and help articles do not need it."""
    from frappe.utils import get_datetime, now_datetime

    frappe = _frappe()
    now, queued = now_datetime(), 0
    rows = frappe.get_all("Conv Knowledge Source", filters={"source_type": "Web page", "status": ["in", ["Active", "Failed"]]},
                          fields=["name", "company", "last_indexed_at", "refresh_days"], limit=2000)
    for r in rows:
        last = get_datetime(r["last_indexed_at"]) if r.get("last_indexed_at") else None
        if is_overdue(last, r.get("refresh_days") or DEFAULT_REFRESH_DAYS, now):
            from reckon_sales_agent.conversations.assistant.admin import _queue_index

            _queue_index(r["company"], r["name"])
            queued += 1
    return queued


def knowledge_summary(company: str) -> dict:
    """Numbers for the Settings page (Company-scoped, read-only, safe to return to the browser):

    ``sources`` per status and kind, ``chunks`` (total, embedded, flagged, per language), ``embeddings`` (available, state,
    cap), ``last_indexed_at``, ``stale`` (count) and ``attention`` (a short plain-language list of sources that need a look).
    """
    frappe = _frappe()
    from reckon_sales_agent.conversations.assistant.embeddings import (
        MAX_EMBEDDED_PER_COMPANY,
        summarise_states,
    )

    rows = frappe.get_all("Conv Knowledge Source", filters={"company": company},
                          fields=["name", "title", "source_type", "status", "stale", "error", "last_indexed_at",
                                  "chunk_count", "embedding_state"], limit=500)
    by_status: dict[str, int] = {}
    by_kind: dict[str, int] = {}
    attention = []
    for r in rows:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
        by_kind[r["source_type"]] = by_kind.get(r["source_type"], 0) + 1
        if r["status"] == "Failed" or r.get("stale"):
            attention.append({"source": r["name"], "title": r["title"], "problem": r.get("error") or
                              ("This source is out of date." if r.get("stale") else "This source needs a look.")})
    chunk_filters = {"company": company, "archived": 0}
    languages = {lang: frappe.db.count("Conv Knowledge Chunk", {**chunk_filters, "language": lang})
                 for lang in ("en", "bn", "banglish")}
    embedded = frappe.db.count("Conv Knowledge Chunk", {**chunk_filters, "embedding": ["is", "set"]})
    try:
        from reckon_sales_agent.providers.embeddings import get_embedder

        available = get_embedder(company) is not None
    except Exception:  # noqa: BLE001
        available = False
    from reckon_sales_agent.conversations.assistant import claude_search
    from reckon_sales_agent.conversations.assistant import retrieve as retrieve_mod

    mode = retrieve_mod.retrieval_mode(company)
    try:
        claude_on = claude_search.enabled() and claude_search._llm(company) is not None
    except Exception:  # noqa: BLE001
        claude_on = False
    all_fits = None
    if mode == retrieve_mod.MODE_ALL:
        all_fits = claude_search.fits(retrieve_mod.still_valid(company, retrieve_mod.load_chunks(company, [], everything=True)))
    stamps = [str(r["last_indexed_at"]) for r in rows if r.get("last_indexed_at")]
    return {"sources": {"total": len(rows), "by_status": by_status, "by_kind": by_kind},
            "chunks": {"total": sum(int(r.get("chunk_count") or 0) for r in rows), "embedded": embedded,
                       "flagged": frappe.db.count("Conv Knowledge Chunk", {**chunk_filters, "flagged": 1}),
                       "by_language": languages},
            "embeddings": {"available": available, "state": summarise_states([r.get("embedding_state") or "Not used"
                                                                               for r in rows]) if available else "Not used",
                           "capacity": MAX_EMBEDDED_PER_COMPANY},
            "mode": mode, "claude_step": claude_on, "all_fits": all_fits,
            "last_indexed_at": max(stamps) if stamps else "", "stale": sum(1 for r in rows if r.get("stale")),
            "attention": attention[:20]}


EMBEDDING_WORDS = {
    "Not used": "Off: the assistant finds answers by the words in your question.",
    "Pending": "On: the meaning index is still being built, so some answers still use words only.",
    "Done": "On: the assistant also finds answers by meaning, including questions written in Banglish.",
    "Budget reached": "On, but paused: this month's AI limit is used up, so the assistant uses words only until it resets.",
    "Cap reached": "On: your knowledge is larger than the meaning index holds, so part of it is found by words only.",
    "Error": "Needs a look: the meaning index could not be built. The assistant still answers by words.",
}


MODE_WORDS = {
    "Keyword and Claude": ("Keyword search, with Claude's help",
                           "The assistant finds articles by the words in the question (also Bangla and Banglish, and your own "
                           "synonyms). When the words match badly, Claude suggests better search words and puts the best "
                           "articles in order. This is the usual choice."),
    "All articles to Claude": ("Small help centre: Claude reads everything",
                               "For a small help centre: the assistant sends all your articles to Claude with each question and "
                               "lets it choose. If your articles are too many to fit, it uses keyword search instead."),
    "Vector search": ("Advanced: needs a separate embeddings provider",
                      "Finds articles by meaning. It only works when someone adds a separate embeddings provider; until then "
                      "the assistant quietly uses keyword search."),
}


def plain_summary(summary: dict) -> dict:
    """The Settings numbers as short plain sentences for the Support assistant page. Pure; no ids of other Companies, no
    technical terms. ``embedding_on`` is true only when vector search is chosen, available and has something to use."""
    sources, chunks, emb = summary["sources"], summary["chunks"], summary["embeddings"]
    by_status = sources.get("by_status") or {}
    failed = int(by_status.get("Failed", 0))
    state = emb.get("state") or "Not used"
    mode = summary.get("mode") or "Keyword and Claude"
    on = mode == "Vector search" and bool(emb.get("available")) and state != "Not used"
    label, text = MODE_WORDS.get(mode, MODE_WORDS["Keyword and Claude"])
    notes = []
    if mode == "All articles to Claude" and summary.get("all_fits") is False:
        notes.append("Your articles are too many for this choice right now, so keyword search is used instead.")
    if mode == "Vector search":
        notes.append(EMBEDDING_WORDS.get(state, EMBEDDING_WORDS["Not used"]) if emb.get("available")
                     else "No embeddings provider is added, so keyword search is used instead.")
    attention = [{"source": a["source"], "title": a["title"], "problem": a["problem"]} for a in summary.get("attention") or []]
    if not sources["total"]:
        headline = "The assistant knows nothing yet. Add a source and it will start answering from it."
    elif failed or summary.get("stale"):
        headline = f"{failed + int(summary.get('stale') or 0)} of your {sources['total']} sources need a look."
    else:
        headline = f"All {sources['total']} sources are up to date."
    return {"headline": headline, "sources": int(sources["total"]), "passages": int(chunks["total"]),
            "last_refresh": summary.get("last_indexed_at") or "", "stale": int(summary.get("stale") or 0), "failed": failed,
            "mode": mode, "mode_label": label, "mode_text": text, "mode_notes": notes,
            "claude_on": bool(summary.get("claude_step")),
            "embedding_on": on, "embedding_text": EMBEDDING_WORDS.get(state, EMBEDDING_WORDS["Not used"]) if emb.get("available")
            else EMBEDDING_WORDS["Not used"], "attention": attention}
