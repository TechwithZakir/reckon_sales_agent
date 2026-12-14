"""Social Content Agent back end (SC1): items, approval workflow, calendar, library, bridge to the publishers.

Pure core (no Frappe import): ``channel_rules``, ``workflow``, ``calendar``, ``items``, ``plan``, ``library``,
``templates``, ``publishing_bridge`` and the typed ``ports``. Frappe versions of the ports are in ``frappe_ports``;
in-memory ones for tests are in ``fakes``. The contract is in docs/content-agent/contracts.md.
"""
