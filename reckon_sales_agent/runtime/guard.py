"""Idempotency guard for steps that both the hourly autopilot and a graph run can do.

``research_market``, ``draft_campaign`` and ``draft_replies`` exist as autopilot steps (``agents/orchestrator.py``) and
as graph actions (``runtime/nodes.py``). Without a guard a graph run and the next hourly autopilot could do the same
step twice for one Company. Both paths claim the step first; the second finds the claim and skips.

A claim names (Company, step, reference). It is held while the step runs and, after success, for a window that matches
how often the step makes sense (a market brief is not redone within hours). A failed step releases its claim so the
next attempt can run. The claim store is a port: Frappe's cache in production, memory in tests.
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Protocol

DEFAULT_WINDOW = 30 * 60
WINDOWS = {"research_market": 6 * 3600, "draft_campaign": 6 * 3600, "draft_replies": 15 * 60}
IN_FLIGHT_SECONDS = 30 * 60  # a crashed worker's claim expires on its own after this long


class ClaimStore(Protocol):
    def claim(self, key: str, ttl_seconds: int, owner: str = "") -> bool: ...
    def extend(self, key: str, ttl_seconds: int, owner: str = "") -> None: ...
    def release(self, key: str) -> None: ...


class MemoryClaimStore:
    def __init__(self, now=time.time):
        self.now, self.items = now, {}

    def claim(self, key: str, ttl_seconds: int, owner: str = "") -> bool:
        held = self.items.get(key)
        if held and held[0] > self.now() and held[1] != owner:
            return False  # another caller holds it; the same owner (a recovered run) may continue
        self.items[key] = (self.now() + ttl_seconds, owner)
        return True

    def extend(self, key: str, ttl_seconds: int, owner: str = "") -> None:
        self.items[key] = (self.now() + ttl_seconds, owner)

    def release(self, key: str) -> None:
        self.items.pop(key, None)


class FrappeClaimStore:
    """Redis through ``frappe.cache``. ``SET NX EX`` makes the claim atomic across workers."""

    @staticmethod
    def _cache():
        import frappe

        return frappe.cache

    def claim(self, key: str, ttl_seconds: int, owner: str = "") -> bool:
        cache = self._cache()
        try:
            if cache.set(cache.make_key(key), owner or "-", nx=True, ex=int(ttl_seconds)):
                return True
        except TypeError:  # a cache wrapper without nx/ex: best effort, not atomic
            held = cache.get_value(key)
            if not held:
                cache.set_value(key, owner or "-", expires_in_sec=int(ttl_seconds))
                return True
            return held == (owner or "-")
        held = cache.get_value(key)  # lost the race: still fine when this very run (a recovery) holds it
        return bool(owner) and held == owner

    def extend(self, key: str, ttl_seconds: int, owner: str = "") -> None:
        self._cache().set_value(key, owner or "-", expires_in_sec=int(ttl_seconds))

    def release(self, key: str) -> None:
        self._cache().delete_value(key)


_store: ClaimStore | None = None


def use_store(store: ClaimStore | None) -> None:
    """Tests (and the bench smoke) swap the store; ``None`` restores the Frappe one."""
    global _store
    _store = store


def _default_store() -> ClaimStore:
    return _store or FrappeClaimStore()


# Which reference fields say *what* a step works on; counts and hints in the reference do not (the autopilot passes
# counts, a graph run does not, and both must land on the same claim).
IDENTITY = {"draft_campaign": ("discovery",)}


def step_key(company: str, step: str, ref: dict | None = None) -> str:
    ref = {k: (ref or {}).get(k) for k in IDENTITY.get(step, ())}
    digest = hashlib.sha256(json.dumps([company, step, ref], sort_keys=True, default=str,
                                       ensure_ascii=False).encode("utf-8")).hexdigest()[:40]
    return f"reckon_sales_agent:step:{digest}"


def claim_step(company: str, step: str, ref: dict | None = None, owner: str = "",
               store: ClaimStore | None = None) -> bool:
    """True when this caller may do the step now; False when someone did it or is doing it.

    ``owner`` names the caller (a graph task id): the same owner may claim again, so a run recovered after a worker crash
    continues its own step instead of skipping it."""
    return (store or _default_store()).claim(step_key(company, step, ref), IN_FLIGHT_SECONDS, owner)


def complete_step(company: str, step: str, ref: dict | None = None, owner: str = "",
                  store: ClaimStore | None = None) -> None:
    """The step succeeded: keep the claim for the step's window so nobody repeats it."""
    (store or _default_store()).extend(step_key(company, step, ref), WINDOWS.get(step, DEFAULT_WINDOW), owner)


def release_step(company: str, step: str, ref: dict | None = None, store: ClaimStore | None = None) -> None:
    """The step failed: free the claim so a retry can run."""
    (store or _default_store()).release(step_key(company, step, ref))
