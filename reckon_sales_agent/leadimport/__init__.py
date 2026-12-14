"""Bulk lead import v2: one path for CSV files and Google Sheets (docs/lead-agent/import.md).

``mapper``, ``clean``, ``classify``, ``sheets`` and ``errors`` are pure (no Frappe, no database) so they run with plain
unittest. ``service`` is the Frappe side: preview lookups, the background job and the status.
"""
