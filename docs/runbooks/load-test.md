# Runbook: load test

`scripts/load_test.py` calls the read-only dashboard endpoint on the **sandbox** only. Limits: concurrency 8, 2000
requests, 10 calls per second. It stops by itself above 5% failures or p95 over 5 seconds. It refuses `app.reckon.tech`
and needs `--i-understand-this-is-not-production`. Run it outside business hours and watch `top` on the server.
