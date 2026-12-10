# HypeX Cloud free coin collection

Logs in using GitHub Actions Secrets `HYPEX_EMAIL` and `HYPEX_PASSWORD`, collects free coins at most 10 per day with an 11-second wait per claim, and verifies both the balance and daily count by reloading the dashboard. Stops with an error on an unexpected result. A daily-limit skip is not an error.

The workflow runs daily at 18:16 UTC (01:16 Thailand time). It can also be triggered manually. A session is never printed or saved. It does not purchase coins, create hosts, renew hosts, or start hosts. The account had no hosts at implementation time, so renewal and start behavior still require testing when a host exists.
