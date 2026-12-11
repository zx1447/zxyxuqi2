# Antasia Peaceful renewal

Only service `cmw60xc2b02j601r1dqajtrkq` is managed. Every six hours and on manual dispatch, headed Chrome signs in, looks for the subscription's pending invoice, and confirms it only if the actual invoice is PENDING, explicitly zero cost and linked to this service. It compares expiry before and after; a successful HTTP response alone is not considered renewal. It also checks power status and attempts start if offline, or suspended with unknown status, including when renewal failed. It never modifies files or accepts the Minecraft EULA.

Requires repository secrets `ANTASIA_EMAIL` and `ANTASIA_PASSWORD`. This workflow cannot guarantee renewal if invoices are unavailable, if site access is blocked, or if the provider cannot restore the service.
