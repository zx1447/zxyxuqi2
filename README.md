# Antasia Peaceful renewal

Only service `cmw60xc2b02j601r1dqajtrkq` is managed. The GitHub workflow runs daily at 07:19 UTC to read the expiry. It does not confirm a renewal until the remaining time is at most four days. Then it checks the subscription's pending invoice and confirms it only if the actual invoice is PENDING, explicitly zero cost, and linked to this service; it verifies that the expiry advances.

Power is inspected every five UTC calendar days, anchored to 2026-12-11, and also whenever renewal is attempted or expiry cannot be determined. The script tries to start if explicitly offline, or suspended with unknown power, including if renewal failed. It does not stop or restart the server, modify files, or accept the Minecraft EULA. GitHub scheduling may be delayed, and missed scheduled runs are not replayed automatically.

Requires repository secrets `ANTASIA_EMAIL` and `ANTASIA_PASSWORD`. Site blocking, unavailable invoices, or provider-side failures can prevent renewal or startup; failures are shown in Actions.
