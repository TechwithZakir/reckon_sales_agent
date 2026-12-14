# Runbook: incident response

First: open the Health check page, read the alerts, note the time. Severity: **S1** customers cannot work or data is at
risk, **S2** one feature or one company is broken, **S3** degraded. For S1, tell the owner at once.

## Google Drive access revoked (one company)
Signs: saves fail with "reconnect Google Drive"; alert "drive connection revoked". Effect: nothing is lost; approved
pictures wait as temporary files and the approval stays recorded. Action: tell the company's admin to reconnect from
the Drive screen. After reconnecting, press Retry on failed jobs (or wait for the automatic retry). Temp files older than
the retention window are cleaned and must be generated again.

## Provider outage (OpenAI, Gemini, video, TTS, Canva)
Signs: jobs failing with `provider_unavailable`; alert on failure rate. Effect: budget reserved is released, nothing
stored. Action: confirm on the provider's status page; do nothing else, customers can retry. If it lasts hours, switch
the default model in the registry to the fallback. Do not retry in bulk.

## Cost running away
Signs: usage alert, a company near or over its monthly limit, many reserved rows. Action: find the company on the
dashboard, lower or set its limit to zero (budget check refuses new work), cancel its queued jobs, then look for a loop
(a campaign re-queuing, a retry storm). Reserved money is released when jobs fail; confirm `Reserved` rows drain.

## Stuck queue
Signs: queue length rising, oldest job age over the threshold. Action: `bench doctor`; check workers
(`supervisorctl status`); restart only the worker group. Jobs are idempotent, so a restart is safe. Jobs "uploading" or
"generating" past the stale limit are recovered by `recover_stale`. Never flush Redis queues blindly.

## Always afterwards
Write what happened, the cause, and the fix. Add a test if code was at fault.
