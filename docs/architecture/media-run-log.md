# Media run log, AI usage capture and finish alerts

Status: built (December 2026). Owner decision: every media generation must show model, tokens, cost and a readable log,
and tell the person when it finishes.

## What it records

One ordered list of **steps** per job (`Media Run Log`, one row per step; `run_doctype` + `run_name` point at the Media Generation
Job or Video Generation Job). A step has: kind (AI call, Picture, Video, Voice, Check, Retry, Revision, Upload, Notice), result
(Done, Failed, Blocked, Info), a plain title and sentence, provider, model, effort, tokens in/out/cache read/cache write, cost in
USD (empty = the model has no price), duration, start and end, attempt. Totals are always computed from the steps
(`media/runlog.totals`) and copied onto the job (`ai_*`, `total_run_cost`, `retry_count`, `run_*` fields) so lists show them
without a join. A carousel's totals include its slides. A planning or preview call made before a job exists is a Company-level
step (`run_name` empty).

## Where the numbers come from (one path)

```
ClaudeProvider / OpenAICompatibleProvider  --report_call-->  providers/usage_capture.emit(CallRecord)
        (providers/llm.py, tokens from the response)                 |                     \
                                                                      v                      v
                               media/runlog.sink  (step in the current job)     usage.record_ai_usage
                                                                                 (tokens + cost on the AI Call row of the
                                                                                  Sales Usage Ledger the caller reserved)
```

* `providers/llm.py` is the only place that reads a provider's `usage`; it also reports failed, refused and cut-off calls (tokens are
  billed for them) and `blocked` for the usage-limit / no-credit errors. A record has counts and names only: no prompt, answer, key or URL.
* `providers/ai_pricing.py` holds the **one price table** (USD per million tokens; cache read and write default to 10% and 125% of the input
  price). A site overrides or adds rows in site config `rsa_ai_prices`. A model with no price gives `None`, shown as "price not set",
  never zero. The built-in prices are list prices to be confirmed against the provider's price page; the provider's invoice is the truth.
* `providers.factory.get_llm` sets `company` and `feature` on the provider and registers the sinks, so every feature (not only media)
  now writes model, tokens and cost on its `Sales Usage Ledger` AI Call row. Media AI calls also write a non-spending `llm` row in
  `Media Generation Usage` (real tokens, effort, cache tokens, cost in `actual_cost`; Metric rows are never counted in the picture budget).
* `media/llm_skills.SkillRunner` labels each call (`runlog.step_label`) with a plain title and marks an unusable answer as a failed step
  followed by a Retry step. The service adds the picture/video/voice, quality-check, revision and Drive-upload steps.

## Finish alert

`MediaStudioService.run_generation` and `VideoStudioService.run_job` call `notify_finished` when the job ends ready, failed or blocked
(not when the person cancelled; a carousel announces once, when its last slide ends). `media/run_alerts.queue_alert` only enqueues
(`frappe.enqueue`, `enqueue_after_commit`, deduplicated by job). The worker `send_finish_alert(run_doctype, run_name)` takes no Company
argument: it reads the Company from the job, reads the Company's `Sales Agent Settings` (`media_alert_enabled`, `media_alert_to_requester`,
`media_alert_recipients`; default on), re-checks that the requester may still view media in that Company (`FrappeMediaChecks.user_can`),
drops extra users who belong to another Company, then writes a Notification Log row and sends one email with `frappe.sendmail(delayed=True)`
(the same outbound path as the digests). One alert per job (Sales Agent Activity `media_run_alert`). This is an internal note to the user,
not a customer message, so no approval is involved. The words are built by the pure `media/runalert.compose` (HTML escaped).

## Screens

`get_run_log(job_id, job_type)` in `api_v1_media.py` (GET, role check, Company from the server; a foreign job answers like a missing one;
platform staff read any Company as on the desk). Media Studio and Video Studio job lists show a summary line and **What it used and cost**;
the three desk forms show the log under **Step by step** (`public/js/rsa_run_log.js`, loaded with `doctype_js`). All text is escaped in the browser.
`get_usage_overview` adds `ai` (calls, tokens, cost per model for the month).

## Playing what was made

Everything a job made can be seen or played on its own page, with no copy kept anywhere but the customer's Drive.

- `media/playback.py` (pure): kind of item (image, video, audio, document), the inline **content-type allowlist**
  (png, jpeg, webp, gif, mp4, webm, mp3/mp4/wav/ogg audio, pdf; anything else is sent as a download only), Range parsing
  and slicing, and the plain-word empty states.
- `api_v1_media.asset_file` is the one server endpoint that streams bytes. It resolves the Company on the server, checks
  the person can read the record (a foreign Company's file answers like a missing one), proxies the Drive bytes and sets
  the type, `nosniff`, `Cache-Control: private, no-store` and a CSP (a PDF gets no sandbox so the browser viewer works;
  everything else stays sandboxed). **Range** is honoured for video and audio (206, 416, `Accept-Ranges`), never for a
  download. The browser is never given a Drive link, token or signed URL.
- `api_v1_media.get_playback(job_id, job_type | asset)` lists the items for a job (a carousel's slides in order) or one
  saved item, with a plain message when there is nothing to play yet ("This video is still being made", "Google Drive is not
  connected"). `can_download` follows the person's read permission on the record.
- `public/js/rsa_player.js` renders it: picture preview, carousel Previous/Next, native video and audio players (play,
  pause, seek, full screen), document Open link, Download button. It sits at the top of the Media Generation Job, Video
  Generation Job and Media Asset forms and opens from **Play** in Media Studio and Video Studio.
- Trade-off: proxying video through the web worker uses a worker for the length of the stream. It keeps the "no Drive link
  in the browser" rule and the per-request permission check; a short-lived per-user link would offload bandwidth but hands
  the browser a Drive address. Not chosen; revisit only if very large videos strain the workers.
- Tests: `tests/test_media_playback.py` (allowlist, ranges, 206/416, foreign Company, role, no internals in the answer).

## Security

No prompt, answer, key, token or signed URL is stored: `runlog.redact` removes key shapes and signed addresses and cuts text; log text is
untrusted and escaped on screen. Only the server writes `Media Run Log` (no create/write permission for tenant roles; the controller refuses
edits and cross-Company links). Reading uses the platform Company permission for Company-owned DocTypes.

## Known limits

* The Anthropic SDK retries a failed request itself (`max_retries=2`); those hidden retries are not visible, so a retry shown here is the app's own.
* The existing daily media-cost alert (`observability/alerts.py`) still counts picture/video spend only, not AI token cost.
* Old jobs have no steps ("Nothing has been recorded") and need no backfill.
