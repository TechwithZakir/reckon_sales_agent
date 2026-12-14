"""Research facts as evidence items (design 4.2: every important claim has a source or is marked unverified). Pure."""

from __future__ import annotations

from typing import Any

MAX_EVIDENCE = 20


def evidence_from_facts(facts: list[dict], retrieved_at: Any = None) -> list[dict]:
    """``facts``: Sales Research Fact rows. A fact is verified only when it quotes a source and is not an inference;
    everything else is kept and marked unverified, never dropped and never promoted."""
    out = []
    for fact in facts[:MAX_EVIDENCE]:
        statement = " ".join(str(fact.get("statement") or "").split())
        if not statement:
            continue
        url = fact.get("evidence_url") or None
        out.append({"source_url": url, "summary": statement[:500],
                    "retrieved_at": retrieved_at.isoformat() if hasattr(retrieved_at, "isoformat") else retrieved_at,
                    "verified": bool(url) and not int(fact.get("is_inference") or 0)})
    return out
