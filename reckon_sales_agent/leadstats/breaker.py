"""A circuit breaker per provider, so a vendor that keeps failing stops costing every Company time and money.

The state machine is pure (``step``); ``record`` and ``allow`` keep the state in the site cache, shared by all workers,
keyed by provider family. After ``FAILURE_THRESHOLD`` failed searches in a row the breaker opens for ``COOLDOWN_SECONDS``;
then one trial search is allowed (half-open): success closes it, failure re-opens it.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

FAILURE_THRESHOLD = 5
COOLDOWN_SECONDS = 15 * 60
STATE_TTL = 24 * 3600
# Failures that say nothing about the vendor's health: a switch that is off, or our own budget cap.
NOT_THE_PROVIDERS_FAULT = frozenset({"not_permitted", "provider_budget", "quota_exceeded", "provider_paused"})


@dataclass(frozen=True)
class State:
    failures: int = 0
    opened_at: float | None = None
    trial_at: float | None = None  # when the half-open trial was handed out

    def to_dict(self) -> dict:
        return {"failures": self.failures, "opened_at": self.opened_at, "trial_at": self.trial_at}

    @classmethod
    def from_dict(cls, data: dict | None) -> State:
        data = data or {}
        return cls(int(data.get("failures") or 0), data.get("opened_at"), data.get("trial_at"))


def counts_against_provider(code: str | None) -> bool:
    return (code or "source_error") not in NOT_THE_PROVIDERS_FAULT


def status(state: State, now: float, cooldown: int = COOLDOWN_SECONDS) -> str:
    """"closed", "open" (refuse) or "half_open" (cooldown over: one trial may go)."""
    if state.opened_at is None:
        return "closed"
    if now - state.opened_at < cooldown:
        return "open"
    return "half_open"


def step(state: State, ok: bool, now: float, threshold: int = FAILURE_THRESHOLD) -> State:
    """The state after one finished search."""
    if ok:
        return State()
    failures = state.failures + 1
    if state.opened_at is not None or failures >= threshold:
        return State(failures, now, None)  # a failed trial (or the threshold) opens it again from now
    return State(failures)


def may_try(state: State, now: float, cooldown: int = COOLDOWN_SECONDS) -> tuple[bool, State]:
    """Whether a search may go to the provider now; hands out the single half-open trial."""
    kind = status(state, now, cooldown)
    if kind == "closed":
        return True, state
    if kind == "open":
        return False, state
    if state.trial_at is not None and now - state.trial_at < cooldown:
        return False, state  # someone else holds the trial
    return True, State(state.failures, state.opened_at, now)


# ------------------------------------------------------------------------------------------- cache storage


def _key(provider: str) -> str:
    return f"rsa_breaker:{provider}"


def _cache():
    import frappe

    return frappe.cache


def load(provider: str) -> State:
    try:
        return State.from_dict(_cache().get_value(_key(provider)))
    except Exception:  # noqa: BLE001 - a broken cache must never stop discovery
        return State()


def _save(provider: str, state: State) -> None:
    try:
        if state == State():
            _cache().delete_value(_key(provider))
        else:
            _cache().set_value(_key(provider), state.to_dict(), expires_in_sec=STATE_TTL)
    except Exception:  # noqa: BLE001
        pass


def allow(provider: str, now: float | None = None) -> bool:
    ok, new = may_try(load(provider), time.time() if now is None else now)
    _save(provider, new)
    return ok


def record(provider: str, ok: bool, code: str | None = None, now: float | None = None) -> State:
    if not ok and not counts_against_provider(code):
        return load(provider)
    new = step(load(provider), ok, time.time() if now is None else now)
    _save(provider, new)
    return new


def open_providers(providers: list[str], now: float | None = None) -> list[dict]:
    """Providers whose breaker is open or half-open right now, for the failure view and the alert."""
    stamp = time.time() if now is None else now
    out = []
    for provider in providers:
        state = load(provider)
        kind = status(state, stamp)
        if kind != "closed":
            out.append({"provider": provider, "status": kind, "failures": state.failures,
                        "retry_in_seconds": max(int(COOLDOWN_SECONDS - (stamp - (state.opened_at or stamp))), 0)})
    return out
