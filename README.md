# HypeX Cloud free coins

Runs every six hours, checks today's quota, and attempts to claim until the site's daily limit of 10 is reached. Each claim waits at least 11 seconds and verifies the balance and daily count from the dashboard. A failed or ambiguous request is reconciled against the dashboard before any retry; retries are bounded, and a persistent error fails the job rather than claiming success. Later scheduled runs provide additional recovery opportunities. Schedule delays or site outages mean full daily collection is not guaranteed.

GitHub Actions Secrets: `HYPEX_EMAIL`, `HYPEX_PASSWORD`. Session information is not printed or saved. No paid purchases, host creation, host renewal, or host starts are performed. As of initial inspection there were no hosts; renewal and start are not implemented or verified.
