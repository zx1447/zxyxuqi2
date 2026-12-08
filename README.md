# VolyxHost daily and AFK

Code in `volyxhost`, workflow in `main`. Credentials only in `VOLYX_EMAIL` and `VOLYX_PASSWORD` repository Secrets. Direct official HTTPS; no proxy. Does not create, renew, or start servers.

Schedule checks 00:19, 06:19, 12:19, 18:19 UTC. The first check after reset aims to use the remaining AFK daily cap with up to 180 ticks spaced by at least 61s, about 3+ hours if empty. Later checks stop if the cap is already reached; they can catch up after interruption or delay. User explicitly requested full quota and authorized a longer run. Job timeout 210 minutes, no chaining or self-dispatch. Check logs; GitHub cron may be delayed or skipped.

Daily claim only when `last_daily_at` is at least 24 hours 30 seconds ago; server source indicates a rolling 24-hour cooldown. Daily AFK usage is checked before every heartbeat, including immediately after waiting; stop at cap or errors. Balance is read around each reward. POSTs never retry automatically. Account had zero servers at setup. GitHub-hosted runner AFK usage may violate GitHub runner terms.

## ShortLinks

User requested maximum practical claims per workflow: up to nine, spaced at least 40 minutes after each verified claim, then stop cleanly. A 345-minute time budget and 350-minute job timeout keep it below GitHub's 6-hour limit. The scheduler is 03:42, 09:42, 15:42, 21:42 UTC, with no self-dispatch or job chaining. GitHub cron may be delayed; a delayed previous run can overlap and cause a queued run under GitHub concurrency rules. One manual initial run may overlap a schedule if delayed. The code respects the provider's 24-per-12h cap, checks ledger time before each claim, observes the site's 10-second countdown, and verifies ledger transactions. The API returns only 40 ledger entries; if they do not cover the 40-minute cooldown, the job fails closed. If an external verification link becomes necessary, it stops rather than bypassing it. Runner idle time counts as usage; this may violate GitHub runner terms.
