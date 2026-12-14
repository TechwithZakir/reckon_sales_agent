"""Lead source analytics, cost and failure observability (Lead Agent sprint LA3).

``metrics`` and ``breaker`` are pure (no Frappe) so every rule is unit-tested without a bench.
``report`` reads the Company's own rows and ``deadletter`` lists and retries failed planned searches.
"""
