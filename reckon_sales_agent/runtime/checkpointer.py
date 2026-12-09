"""Checkpoint storage for graph runs, kept apart from Frappe business records (ADR-002 implementation note).

``PersistentSaver`` is LangGraph's in-memory saver plus a write-through snapshot per thread in a ``ThreadStore``.
A worker that restarts builds a new saver, which loads the thread's snapshot from the store on first use.
The store is scoped by Company: a thread written for one Company cannot be loaded by another.
No Frappe imports here; the Frappe-backed store lives in ``runtime/ports.py``.
"""

from __future__ import annotations

import base64
import json
import threading
from collections.abc import Iterator
from typing import Any, Protocol

from langgraph.checkpoint.memory import InMemorySaver

SNAPSHOT_VERSION = 1


class CheckpointAccessDenied(PermissionError):
    """A thread belongs to another Company."""


class ThreadStore(Protocol):
    def load(self, tenant_id: str, thread_id: str) -> str | None: ...
    def save(self, tenant_id: str, thread_id: str, payload: str) -> None: ...
    def delete(self, tenant_id: str, thread_id: str) -> None: ...


class MemoryThreadStore:
    """Process-local store for tests; behaves like the database store (Company-scoped, survives a new saver)."""

    def __init__(self) -> None:
        self.rows: dict[str, tuple[str, str]] = {}

    def load(self, tenant_id: str, thread_id: str) -> str | None:
        row = self.rows.get(thread_id)
        if row is None:
            return None
        if row[0] != tenant_id:
            raise CheckpointAccessDenied("This checkpoint belongs to another Company.")
        return row[1]

    def save(self, tenant_id: str, thread_id: str, payload: str) -> None:
        row = self.rows.get(thread_id)
        if row is not None and row[0] != tenant_id:
            raise CheckpointAccessDenied("This checkpoint belongs to another Company.")
        self.rows[thread_id] = (tenant_id, payload)

    def delete(self, tenant_id: str, thread_id: str) -> None:
        row = self.rows.get(thread_id)
        if row is not None and row[0] != tenant_id:
            raise CheckpointAccessDenied("This checkpoint belongs to another Company.")
        self.rows.pop(thread_id, None)


# --------------------------------------------------------------------------- snapshot encoding (JSON, no pickle)


def _enc(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray)):
        return {"__b": base64.b64encode(bytes(value)).decode("ascii")}
    if isinstance(value, tuple):
        return {"__t": [_enc(v) for v in value]}
    if isinstance(value, dict):
        return {"__d": [[_enc(k), _enc(v)] for k, v in value.items()]}
    if isinstance(value, list):
        return [_enc(v) for v in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError(f"Cannot snapshot {type(value).__name__}")


def _dec(value: Any) -> Any:
    if isinstance(value, list):
        return [_dec(v) for v in value]
    if isinstance(value, dict):
        if "__b" in value:
            return base64.b64decode(value["__b"])
        if "__t" in value:
            return tuple(_dec(v) for v in value["__t"])
        if "__d" in value:
            return {_dec(k): _dec(v) for k, v in value["__d"]}
    return value


class PersistentSaver(InMemorySaver):
    """Checkpointer for one Company. ``thread_id`` is the Agent Execution name.

    LangGraph may call ``put`` / ``put_writes`` from background threads, but Frappe's ``frappe.db`` is one connection
    and is not thread-safe. So the saver never touches the store from those threads: it updates memory under a lock and
    marks the thread dirty; the thread that built the saver (the one that owns ``frappe.db``) calls ``flush()``.
    Reading from the store likewise happens only on the owning thread (``hydrate`` before the graph starts).
    """

    def __init__(self, tenant_id: str, store: ThreadStore, **kwargs: Any) -> None:
        if not tenant_id:
            raise ValueError("A checkpointer needs a Company.")
        super().__init__(**kwargs)
        self.tenant_id = tenant_id
        self.store = store
        self._loaded: set[str] = set()
        self._dirty: set[str] = set()
        self._lock = threading.RLock()
        self._owner = threading.get_ident()

    # -- persistence
    def hydrate(self, thread_id: str) -> None:
        """Load a thread's snapshot. Call on the owning thread before running the graph."""
        self._hydrate(thread_id)

    def _hydrate(self, thread_id: str) -> None:
        if thread_id in self._loaded:
            return
        if threading.get_ident() != self._owner:
            raise RuntimeError("Checkpoints must be loaded on the thread that owns the database connection.")
        payload = self.store.load(self.tenant_id, thread_id)  # raises for another Company's thread
        self._loaded.add(thread_id)
        if not payload:
            return
        data = json.loads(payload)
        if data.get("v") != SNAPSHOT_VERSION:
            raise ValueError("Unsupported checkpoint snapshot version.")
        self.storage[thread_id] = type(self.storage[thread_id])()  # fresh defaultdict(dict) for this thread
        for ns, checkpoints in _dec(data["storage"]).items():
            self.storage[thread_id][ns] = dict(checkpoints)
        for key, value in _dec(data["writes"]):
            self.writes[tuple(key)] = value
        for key, value in _dec(data["blobs"]):
            self.blobs[tuple(key)] = value

    def _flush(self, thread_id: str) -> None:
        """Mark dirty; write now only when already on the owning thread."""
        self._dirty.add(thread_id)
        if threading.get_ident() == self._owner:
            self.flush()

    def flush(self) -> None:
        """Write every changed thread to the store. Owning thread only."""
        if threading.get_ident() != self._owner:
            raise RuntimeError("Checkpoints must be saved on the thread that owns the database connection.")
        with self._lock:
            dirty, self._dirty = self._dirty, set()
            for thread_id in dirty:
                self._write(thread_id)

    def _write(self, thread_id: str) -> None:
        data = {
            "v": SNAPSHOT_VERSION,
            "storage": _enc({ns: dict(cps) for ns, cps in self.storage.get(thread_id, {}).items()}),
            "writes": _enc([[list(k), v] for k, v in self.writes.items() if k[0] == thread_id]),
            "blobs": _enc([[list(k), v] for k, v in self.blobs.items() if k[0] == thread_id]),
        }
        self.store.save(self.tenant_id, thread_id, json.dumps(data, separators=(",", ":")))

    @staticmethod
    def _thread(config) -> str:
        return config["configurable"]["thread_id"]

    # -- saver API (sync)
    def get_tuple(self, config):
        with self._lock:
            self._hydrate(self._thread(config))
            return super().get_tuple(config)

    def list(self, config, *, filter=None, before=None, limit=None) -> Iterator:
        if config is not None:
            self._hydrate(self._thread(config))
        return super().list(config, filter=filter, before=before, limit=limit)

    def put(self, config, checkpoint, metadata, new_versions):
        thread_id = self._thread(config)
        with self._lock:
            self._hydrate(thread_id)
            result = super().put(config, checkpoint, metadata, new_versions)
            self._dirty.add(thread_id)
        self._flush(thread_id)
        return result

    def put_writes(self, config, writes, task_id, task_path: str = "") -> None:
        thread_id = self._thread(config)
        with self._lock:
            self._hydrate(thread_id)
            super().put_writes(config, writes, task_id, task_path)
            self._dirty.add(thread_id)
        self._flush(thread_id)

    def delete_thread(self, thread_id: str) -> None:
        if threading.get_ident() != self._owner:
            raise RuntimeError("Checkpoints must be deleted on the thread that owns the database connection.")
        self.store.delete(self.tenant_id, thread_id)  # raises for another Company's thread
        with self._lock:
            super().delete_thread(thread_id)
            self._loaded.discard(thread_id)
            self._dirty.discard(thread_id)

    def has_checkpoint(self, thread_id: str) -> bool:
        return self.get_tuple({"configurable": {"thread_id": thread_id}}) is not None
