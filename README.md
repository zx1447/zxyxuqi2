# RelayHosting AFK

A real Chromium session logs into the RelayHosting dashboard with the authorized Discord account and opens its AFK page. It checks that the WebSocket remains connected and compares freshly loaded coin balances; a missing increase fails the run. It does not control servers, fabricate ad views, or solve security challenges.

Required GitHub Actions secret: `RELAY_DISCORD_TOKEN` (the authorized Discord account token). Never commit it. Discord OAuth grants the RelayHosting application `identify`, `email`, `guilds`, and `guilds.join`. Changing the account requires updating the identity check.

The workflow runs every six hours with a 15-minute hard timeout. Its normal AFK period is 10 minutes; its manual smoke-test mode is 85 seconds. It does not run continuously, so rewards are limited and scheduling may be delayed or skipped. Security verification or service changes may stop a run; no verification is bypassed. Opening the AFK page can earn coins and may be subject to provider and Discord rules; those rules have not been independently verified for automation. Balance changes by other activities can affect attribution.
