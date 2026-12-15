"""Chunking for the knowledge base: heading-aware, overlapping, language-tagged, de-duplicated. Owner: CA4. Pure.

``knowledge.py`` re-exports these names, so older imports keep working. Nothing here touches the database.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata

from reckon_sales_agent.conversations.assistant.answer import scan_injection
from reckon_sales_agent.conversations.assistant.language import BANGLISH_WORDS, script_share
from reckon_sales_agent.conversations.helpcenter.search import normalise

MAX_CHUNK_CHARS = 1100
MAX_CHUNKS_PER_SOURCE = 400
DEFAULT_WORDS = 160
DEFAULT_OVERLAP = 20
NEAR_DUPLICATE = 0.9
SENTENCE_END = re.compile(r"[.!?।]$")
_LATIN_WORD = re.compile(r"^[a-z]+$")


def chunk_text(text: str, heading: str | None, max_words: int = 200, overlap: int = DEFAULT_OVERLAP) -> list[str]:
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


def tag_language(text: str) -> str:
    """``bn`` (Bengali script), ``banglish`` (Bangla in Latin letters: a real share of romanised Bangla words) or ``en``."""
    if script_share(text) >= 0.35:
        return "bn"
    words = [t for t in normalise(text) if _LATIN_WORD.match(t)]
    hits = sum(1 for t in words if t in BANGLISH_WORDS)
    return "banglish" if hits >= 3 and hits / max(len(words), 1) >= 0.15 else "en"


def embedding_text(row: dict) -> str:
    """What is embedded for a chunk: its title and heading give the passage its context."""
    head = " › ".join(p for p in (row.get("title"), row.get("heading")) if p)
    return f"{head}\n{row.get('text') or ''}".strip()


def dedupe(rows: list[dict]) -> list[dict]:
    """Drop a chunk whose words are the same as, or almost all inside, an earlier chunk of the same language (repeated
    footers, copied paragraphs). The overlap between neighbouring chunks of one section is kept: it is deliberate."""
    kept: list[dict] = []
    sets: list[set[str]] = []
    for row in rows:
        words = set(normalise(row.get("text") or ""))
        if not words:
            continue
        duplicate = False
        for other, other_words in zip(kept, sets, strict=True):
            if other.get("language") != row.get("language"):
                continue
            same_section = (other.get("heading"), other.get("ref_name")) == (row.get("heading"), row.get("ref_name"))
            small, big = (words, other_words) if len(words) <= len(other_words) else (other_words, words)
            if small and len(words & other_words) / len(small) >= NEAR_DUPLICATE and (not same_section or words == other_words):
                duplicate = True
                break
        if not duplicate:
            kept.append(row)
            sets.append(words)
    for position, row in enumerate(kept):
        row["position"] = position
    return kept


def build_chunks(sections: list[tuple[str | None, str]], ref_doctype: str, ref_name: str, title: str, url: str | None,
                 language: str | None = None, limit: int = MAX_CHUNKS_PER_SOURCE) -> list[dict]:
    """Chunk rows (dicts) for one reference, heading-aware. ``language`` None tags it per chunk (en, bn or banglish)."""
    rows: list[dict] = []
    for heading, text in sections:
        for piece in chunk_text(text, heading, DEFAULT_WORDS):
            rows.append({"ref_doctype": ref_doctype, "ref_name": ref_name, "title": title[:140], "url": url,
                         "heading": (heading or "")[:140], "text": piece, "language": language or tag_language(piece),
                         "token_count": len(normalise(piece)), "content_hash": content_hash(heading, piece),
                         "position": len(rows), "flagged": 1 if scan_injection(piece) else 0})
    return dedupe(rows)[:limit]


def faq_sections(question: str, answer: str) -> list[tuple[str | None, str]]:
    return [(question.strip()[:140], answer.strip())]


_QA_LINE = re.compile(r"^\s*(?:q(?:uestion)?\s*[:.)\-]|প্রশ্ন\s*[:.)\-])\s*(.+)$", re.I)
_ANSWER_LINE = re.compile(r"^\s*(?:a(?:nswer)?\s*[:.)\-]|উত্তর\s*[:.)\-])\s*(.*)$", re.I)


def faq_pairs(title: str, answer: str) -> list[tuple[str | None, str]]:
    """Sections of a pasted FAQ. Text written as ``Q: ... A: ...`` pairs (also ``Question:``/``Answer:`` and Bangla
    ``প্রশ্ন:``/``উত্তর:``) gives one section per pair; anything else is one section headed by ``title`` (one question)."""
    pairs: list[tuple[str, list[str]]] = []
    for line in str(answer or "").replace("\r\n", "\n").split("\n"):
        q = _QA_LINE.match(line)
        a = _ANSWER_LINE.match(line)
        if q:
            pairs.append((q.group(1).strip()[:140], []))
        elif a and pairs:
            pairs[-1][1].append(a.group(1))
        elif pairs:
            pairs[-1][1].append(line)
    sections = [(q, " ".join(" ".join(body).split())) for q, body in pairs if " ".join(" ".join(body).split())]
    return sections or faq_sections(title, answer)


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
