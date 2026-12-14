"""Operations visibility for Reckon Sales Agent (design section 16): one typed snapshot, plain-language alerts.

* ``metrics``  - the registry that gathers the snapshot functions other modules provide (runtime, media, video,
  publishing) plus queue, database, Drive and release numbers. Providers are imported lazily; a missing one is reported
  as "not available", never an error.
* ``alerts``   - ``check()`` turns a snapshot into alerts for failures that could affect customer data, cost or
  publishing, and writes them to Error Log and to System Managers' notifications (scheduled by the lead).
* ``api_v1_ops`` (package root) shows the snapshot to System Managers (whole site) and managers (their Company).

Nothing here reads or returns prompts, file names, tokens, Drive ids or customer content: counts, ages and costs only.
"""
