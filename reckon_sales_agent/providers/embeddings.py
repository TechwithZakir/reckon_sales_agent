"""Text embeddings behind one typed interface. Owner: CA4 (knowledge base with RAG).

Business code asks ``get_embedder(company)`` and gets an ``EmbeddingProvider`` or ``None``. ``None`` means "stay lexical":
no AI is set up for the Company, the provider has no embedding endpoint (Anthropic has none), or no embedding model is
named. It is never an error the customer sees. Only this module talks to a vendor (a plain HTTPS call to an
OpenAI-compatible ``/embeddings`` endpoint, using the key the Company's AI settings already hold); there is no SDK here.

The fake provider is deterministic and offline: hashed word and character n-gram features plus an optional concept map so
tests can show a question matching a passage by meaning (including Banglish) without a model.

Vectors are stored as int8 text (``pack_vector``): about a quarter of the size of JSON floats and portable to any database.
"""

from __future__ import annotations

import base64
import hashlib
import math
import re
import unicodedata
from array import array
from typing import Protocol

DEFAULT_MODEL = "text-embedding-3-small"
DEFAULT_DIMENSIONS = 512
MAX_BATCH = 64
MAX_INPUT_CHARS = 6000
PACK_PREFIX = "q8:"


class EmbeddingError(Exception):
    """An embedding call failed. The message is plain words for an administrator; keys and texts never appear in it."""


class EmbeddingProvider(Protocol):
    model: str
    dimensions: int

    def embed(self, texts: list[str]) -> list[list[float]]:
        """One unit-length vector per text, in order. Raises ``EmbeddingError``."""


# --------------------------------------------------------------------------- vectors (pure)

def normalise_vector(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec))
    return [x / norm for x in vec] if norm else [0.0 for _ in vec]


def pack_vector(vec: list[float]) -> str:
    """Unit vector to a compact text: ``q8:`` and base64 of one signed byte per value."""
    unit = normalise_vector(list(vec))
    return PACK_PREFIX + base64.b64encode(bytes(array("b", (max(-127, min(127, round(x * 127))) for x in unit)))).decode("ascii")


def unpack_vector(text: str | None) -> list[float] | None:
    """The vector in ``pack_vector`` text, or None when the text is empty or not ours."""
    if not text or not str(text).startswith(PACK_PREFIX):
        return None
    try:
        raw = base64.b64decode(str(text)[len(PACK_PREFIX):], validate=True)
    except ValueError:
        return None
    values = array("b")
    values.frombytes(raw)
    return [v / 127.0 for v in values]


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity, 0 for empty or mismatched vectors (a different model's vectors are never compared)."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


# --------------------------------------------------------------------------- fake

_WORD = re.compile(r"[^\W_]+", re.UNICODE)


class FakeEmbeddingProvider:
    """Deterministic offline embeddings. ``concepts`` maps a word to a concept name; words sharing a concept share a
    feature, so "delivery" and "ডেলিভারি" (or Banglish "delivery") can match without a model. Texts with no common
    feature are near orthogonal."""

    model = "fake-embedding"

    def __init__(self, dimensions: int = 96, concepts: dict[str, str] | None = None, fail: bool = False):
        self.dimensions = dimensions
        self.concepts = {k.casefold(): v for k, v in (concepts or {}).items()}
        self.fail = fail
        self.calls = 0
        self.texts_seen = 0

    def _slot(self, feature: str) -> int:
        return int(hashlib.sha256(feature.encode()).hexdigest()[:8], 16) % self.dimensions

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self.dimensions
        for word in _WORD.findall(unicodedata.normalize("NFC", str(text)).casefold()):
            vec[self._slot("w:" + word)] += 1.0
            concept = self.concepts.get(word)
            if concept:
                vec[self._slot("c:" + concept)] += 5.0
        return normalise_vector(vec)

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        if self.fail:
            raise EmbeddingError("The embedding service did not answer. Try again shortly.")
        self.texts_seen += len(texts)
        return [self._vector(t) for t in texts]


# --------------------------------------------------------------------------- OpenAI-compatible

class OpenAIEmbeddingProvider:
    """``POST {base_url}/embeddings`` on OpenAI or a local OpenAI-compatible server. Plain ``requests``; the key goes in a
    header and is never logged or placed in an error."""

    def __init__(self, api_key: str | None, model: str = DEFAULT_MODEL, base_url: str = "https://api.openai.com/v1",
                 dimensions: int = DEFAULT_DIMENSIONS, session=None, timeout: float = 30.0):
        self.api_key = api_key or ""
        self.model = model
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self.dimensions = int(dimensions)
        self.session = session
        self.timeout = timeout

    def embed(self, texts: list[str]) -> list[list[float]]:
        import requests

        if not texts:
            return []
        out: list[list[float]] = []
        for start in range(0, len(texts), MAX_BATCH):
            batch = [str(t)[:MAX_INPUT_CHARS] or " " for t in texts[start:start + MAX_BATCH]]
            payload: dict = {"model": self.model, "input": batch}
            if self.model.startswith("text-embedding-3"):
                payload["dimensions"] = self.dimensions
            headers = {"Content-Type": "application/json"}
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
            try:
                response = (self.session or requests).post(f"{self.base_url}/embeddings", json=payload, headers=headers,
                                                           timeout=self.timeout)
            except requests.RequestException:
                raise EmbeddingError("The embedding service could not be reached. Try again shortly.") from None
            if response.status_code in (401, 403):
                raise EmbeddingError("The embedding service did not accept the key. Ask your administrator to check it.")
            if response.status_code == 429:
                raise EmbeddingError("The embedding service is busy right now. Try again in a few minutes.")
            if response.status_code >= 400:
                raise EmbeddingError("The embedding service could not handle the request.")
            try:
                rows = sorted(response.json()["data"], key=lambda r: r["index"])
                vectors = [normalise_vector([float(x) for x in r["embedding"]]) for r in rows]
            except (ValueError, KeyError, TypeError):
                raise EmbeddingError("The embedding service returned an unexpected answer.") from None
            if len(vectors) != len(batch):
                raise EmbeddingError("The embedding service returned an unexpected answer.")
            out.extend(vectors)
        if out:
            self.dimensions = len(out[0])
        return out


# --------------------------------------------------------------------------- choosing one

def choose_embedder(kind: str, api_key: str | None, base_url: str, model: str | None, dimensions: int | None) -> EmbeddingProvider | None:
    """Pure choice from already-read settings: OpenAI needs a key; a local server needs a named model; Anthropic and
    anything unknown have no embeddings (None, stay lexical)."""
    if kind == "openai":
        return OpenAIEmbeddingProvider(api_key, model or DEFAULT_MODEL, base_url, dimensions or DEFAULT_DIMENSIONS) if api_key else None
    if kind == "local":
        return OpenAIEmbeddingProvider(api_key, model, base_url, dimensions or DEFAULT_DIMENSIONS) if model and base_url else None
    return None


def get_embedder(company: str) -> EmbeddingProvider | None:
    """The Company's embedding provider, or None. Reads the existing AI provider settings (``providers.factory.get_llm``
    holds the key logic, pause-on-billing-error and the Company override rules); adds only the embedding model name from
    site config ``rsa_embedding_model`` and ``rsa_embedding_dimensions``. ``rsa_fake_embeddings`` (site config) gives the
    offline fake for a sandbox."""
    import frappe

    conf = getattr(frappe, "conf", None) or {}
    if conf.get("rsa_fake_embeddings"):
        return FakeEmbeddingProvider()
    from reckon_sales_agent.providers.factory import get_llm
    from reckon_sales_agent.providers.llm import OpenAICompatibleProvider

    try:
        llm = get_llm(company)
    except Exception:  # noqa: BLE001 - settings not readable: no embeddings, stay lexical
        return None
    if not isinstance(llm, OpenAICompatibleProvider):
        return None
    model = str(conf.get("rsa_embedding_model") or "").strip() or None
    dims = conf.get("rsa_embedding_dimensions")
    return choose_embedder(llm.kind, llm.api_key, llm.base_url, model, int(dims) if dims else None)
