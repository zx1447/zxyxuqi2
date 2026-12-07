# RelayHosting AFK

The real Chromium session authenticates the authorized Discord account and opens RelayHosting's AFK page. The job keeps the tab open until close to the GitHub-hosted job's 6-hour limit, reserving approximately 5 minutes from the start of job steps for final balance verification and cleanup. Setup time is included in this budget. The page/WebSocket is checked periodically and the actual coin balance is compared before and after; failure stops the cycle. No CAPTCHA is bypassed, ad views are not fabricated, and servers are not controlled.

Run `RelayHosting AFK` in `continuous` mode to start the cycle. When a long AFK job succeeds, the cooldown job waits at least 3600 seconds and dispatches the next continuous run via its scoped `GITHUB_TOKEN`. Queue and setup time add delay. A failed, cancelled or timed-out AFK job does not trigger another run. To stop, cancel the active workflow including its cooldown job; also check for any already queued next run. There is no cron or watchdog to restart a broken chain. Avoid manually starting concurrent continuous runs.

For tests, `smoke` opens the real AFK page briefly with no follow-up. `chain-test` runs a short real AFK test and a five-second cooldown that dispatches exactly one non-chaining `smoke` run. Tests can earn real coins. 6-hour continuity and 1-hour cooldown are not proven by a short test.

Secret `RELAY_DISCORD_TOKEN` is the authorized Discord user account token; never commit it. OAuth scopes are identify, email, guilds, and guilds.join. Using a user token for automation may violate Discord rules. GitHub-hosted runners are not intended for unrelated sustained AFK activity and this usage can result in restrictions or suspension. The provider's AFK automation rules are not independently confirmed; an hourly cooldown job also consumes a GitHub runner. Balance changes from other activity can affect attribution. Verify the service and provider rules and monitor runs.

## Most recent connectivity check

The authorized Discord account still signs in and the AFK page works in a local browser; a short real check verified a one-coin increase. On GitHub-hosted Ubuntu 24.04, the same authenticated browser receives HTTP 403 and a Cloudflare security verification page on `/afk`. The workflow fails visibly without bypassing it. Do not start a continuous cycle until a supported runner/network can access the page and the actual long run and cooldown are verified. The prior long run ended after about 27 minutes, not six hours.
