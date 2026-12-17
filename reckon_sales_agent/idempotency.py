"""Idempotency keys that cannot collide between companies.

The ``idempotency_key`` fields of the older DocTypes are unique across the whole site. A key built only from something
two companies can share (the Message-ID of an email sent to both, a provider id) would make one company's record look
like a duplicate of the other's, and drop it. Keys built from this module always carry the Company.
"""
from __future__ import annotations

MAX_LENGTH = 140          # the field length of the DocTypes that use these keys


def scoped_key(company: str, *parts: object) -> str:
    """``company:part:part``, cut to the field length. The Company comes first so cutting never removes it."""
    if not company or not str(company).strip():
        raise ValueError("an idempotency key needs the Company")
    return ":".join([str(company).strip(), *(str(p) for p in parts)])[:MAX_LENGTH]
