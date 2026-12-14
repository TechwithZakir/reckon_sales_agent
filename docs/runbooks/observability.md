# Runbook: health check and alerts

Page: Desk > Health check (`operations-dashboard`). Data from `api_v1_ops.get_dashboard`. System Managers see the
platform; Sales Agent Admin and Manager see their own company only.
Alerts: `observability.alerts.check` (schedule it about every 15 minutes) writes an Error Log and notifies System
Managers, once per alert per 6 hours. Thresholds can be overridden in site config key `rsa_alert_thresholds`.
Trace: the `trace_id` of an agent run appears on the run, its nodes and approvals. Media jobs do not carry it yet (F-8).
Unverified on a bench: the queue length source and some SQL; if the Queue section says "not available", that is why.
