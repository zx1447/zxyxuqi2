# VolyxHost daily and AFK

Code on `volyxhost`; workflow on `main`. Credentials only in `VOLYX_EMAIL` and `VOLYX_PASSWORD` repository Secrets. Direct official HTTPS; no proxy. Does not create, renew, or start servers.

Workflow checks at 00:19, 06:19, 12:19, 18:19 UTC, 11 ticks max per run, 61 seconds each, within the user's default 15-minute limit. That is approximately 44 AFK minutes/day, not the 180-minute daily cap. No workflow chaining. Manual smoke test can request 0–11 ticks.

Daily claim only when `last_daily_at` is at least 24h30s ago; server implementation indicates a rolling 24-hour cooldown, not necessarily a calendar-day reset. The script checks current daily AFK usage, stops at cap or errors, and reads balance around every reward. POSTs are never automatically retried. The account had zero servers at setup. GitHub cron may be delayed or skipped; check logs. GitHub-hosted runner AFK usage may violate GitHub runner terms.
