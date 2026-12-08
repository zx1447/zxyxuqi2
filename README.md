# VolyxHost daily and AFK

Code in `volyxhost`, workflow in `main`. Credentials only in `VOLYX_EMAIL` and `VOLYX_PASSWORD` repository Secrets. Direct official HTTPS; no proxy. Does not create, renew, or start servers.

Schedule checks 00:19, 06:19, 12:19, 18:19 UTC. The first check after reset aims to use the remaining AFK daily cap with up to 180 ticks spaced by at least 61s, about 3+ hours if empty. Later checks stop if the cap is already reached; they can catch up after interruption or delay. User explicitly requested full quota and authorized a longer run. Job timeout 210 minutes, no chaining or self-dispatch. Check logs; GitHub cron may be delayed or skipped.

Daily claim only when `last_daily_at` is at least 24 hours 30 seconds ago; server source indicates a rolling 24-hour cooldown. Daily AFK usage is checked before every heartbeat, including immediately after waiting; stop at cap or errors. Balance is read around each reward. POSTs never retry automatically. Account had zero servers at setup. GitHub-hosted runner AFK usage may violate GitHub runner terms.

## ShortLinks

A separate workflow checks at minute 19 and 49 UTC each hour. It claims at most one `VolyxHost Link Boost` reward per check, waits 11s as the page instructs and confirms a new ledger transaction. It skips when any ShortLink was claimed less than 30 minutes ago or the provider limit is full. If the API's 40 transactions cannot establish the last 30 minutes, it fails safely. If the provider starts requiring an external link, it stops rather than skipping that external flow or asserting ad completion. Manual tests obey the same 30-minute guard. GitHub cron can be delayed or skipped.
