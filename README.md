# PingLess AFK

Dedicated branch. Dashboard credentials are in repository Secret `PINGLESS_DISCORD_TOKEN`; no token, cookies or session data are written to files or repository logs. Uses official Discord OAuth (identify, email, guilds.join) and the dashboard AFK WebSocket.

Three independent scheduled runs at 00:11, 07:11 and 14:11 UTC. The first two are at most 350 minutes each and the third at most 140 minutes, with the third shortened to meet the 14-hour UTC daily maximum. Before starting, the script uses GitHub Actions step timestamps from previous runs as a conservative proxy for AFK duration, refuses to start until at least 3600 seconds after the previous AFK step ended, cuts sessions at UTC midnight, and fails closed if history cannot be read. Concurrency prevents overlapping runs. GitHub may skip or delay schedules, so actual rest may exceed one hour and actual daily AFK may be less than 14 hours. Manual dispatch also obeys the same limits. No self-dispatch or chained jobs.

This only earns AFK credits; it does not renew a server, spend credits, operate power or create resources. The provider terms prohibit unattended automated AFK and may suspend the account or server. The user was informed of this risk. Always verify rewards in the actual run; a scheduled or in-progress run is not evidence of earnings.
