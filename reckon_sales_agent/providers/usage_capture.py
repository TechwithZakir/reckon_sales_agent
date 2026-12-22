"""One place where every AI call reports what it used. Pure: no Frappe, no SDK, no prompt text.

A provider (``providers.llm``) calls :func:`emit` after each request, successful or not. :func:`capture` collects the
records made inside a ``with`` block (a skill runner uses it to see what ONE call cost). Registered sinks (the Frappe
recorder in ``providers.usage_sink``) turn records into ledger rows and run-log steps. A sink must never raise into the
caller: an accounting problem never fails the work.

A record holds counts, names and a plain-language error. It never holds a prompt, an answer, a key or an address.
"""

from __future__ import annotations

import contextvars
import time
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class CallRecord:
    provider: str = ""                 # anthropic, openai, local
    model: str = ""
    effort: str = ""
    feature: str = ""                  # the ai_features key (media, video, ...), "" when not set
    company: str = ""
    ok: bool = True
    error: str = ""                    # plain words (llm.plain_message), never the provider's raw text
    blocked: bool = False              # the provider refused because the account itself is out of credit or at its limit
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float | None = None      # None: no price for this model
    duration_ms: int = 0
    started_at: float = field(default_factory=time.time)
    ended_at: float = 0.0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens + self.cache_read_tokens + self.cache_write_tokens


_captures: contextvars.ContextVar[tuple[list[CallRecord], ...]] = contextvars.ContextVar("rsa_ai_captures", default=())
_sinks: list[Callable[[CallRecord], None]] = []


def add_sink(sink: Callable[[CallRecord], None]) -> None:
    if sink not in _sinks:
        _sinks.append(sink)


def remove_sink(sink: Callable[[CallRecord], None]) -> None:
    if sink in _sinks:
        _sinks.remove(sink)


class capture:  # noqa: N801 - used as ``with capture() as records``
    """Collect the records emitted inside the block."""

    def __enter__(self) -> list[CallRecord]:
        self.records: list[CallRecord] = []
        self._token = _captures.set((*_captures.get(), self.records))
        return self.records

    def __exit__(self, *exc) -> bool:
        _captures.reset(self._token)
        return False


def emit(record: CallRecord) -> None:
    """Hand a finished call to every open capture and every sink. Never raises."""
    for records in _captures.get():
        records.append(record)
    for sink in list(_sinks):
        try:
            sink(record)
        except Exception:  # noqa: BLE001
            pass
