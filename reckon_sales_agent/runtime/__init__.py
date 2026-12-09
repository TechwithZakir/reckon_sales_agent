"""Agent runtime (ADR-002, ADR-003): LangGraph wraps the existing agents; Frappe stays the system of record.

Importing this package never imports Frappe: state, graph, nodes and the checkpointer are pure and unit-testable.
Frappe is reached only through ``runtime/ports.py`` and the whitelisted ``api_v1_agents`` module.
"""
