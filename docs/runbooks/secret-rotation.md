# Runbook: secret rotation

Secrets live in site config or encrypted Password fields, never in the repository (CI secret scan enforces this).

| Secret | Where | Rotate |
|---|---|---|
| Provider keys (OpenAI, Gemini, TTS, video) | site_config / company settings | create new key, set it, test one job, revoke old |
| Google OAuth client secret | site_config | create new secret in the Google console, set it, reconnect Drive for one company to test, delete old |
| Webhook secrets `rsa_webhook_secret_media`, `_video`, `_canva` | site_config | the receiver accepts a list: add new, switch the sender, remove old |
| Canva client secret | site_config | same as OAuth |
| Site `encryption_key` | site_config | do NOT rotate casually: stored tokens become unreadable. Plan a re-encryption first |
| Deploy/SSH keys | server | add new key, test login, remove old |

Suspected leak: revoke first, rotate second, then search logs for use. Never paste a secret into chat, an issue or a log.
