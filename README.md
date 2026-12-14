# RamNaym Cloud renewal — project 2214

Uses a real Chromium session to log in and follow the provider's sponsored renewal page, wait for its countdown and press its own continuation buttons. It does not skip the countdown, forge ad events, or click third-party advertisements. The browser may display or open sponsor content as part of the provider's own flow; no claim is made that an ad impression was recorded. It checks the actual UTC expiry after the flow, independently checks the project's panel state and sends a single Start only when explicitly offline/stopped, then verifies Running. Unknown states, challenges and unverified expiry are failures.

The workflow checks every 12 hours (`47 */12 * * *`) and may also be run manually. Timeout is 15 minutes, without self-dispatch or chaining. GitHub's schedule may be delayed or skipped, and a 24-hour timer offers no availability guarantee. The 24-hour renewal was measured from the panel; a sponsor page has also said 8 hours, so verify each run.

Credentials belong in GitHub Secrets `RAMNAYM_USERNAME` and `RAMNAYM_PASSWORD`; do not commit login credentials, cookies, or one-time renewal URLs. Automation policy for this particular sponsored flow is not explicitly confirmed. The site's acceptable-use policy prohibits click fraud and bypassing restrictions; automated use may carry account risk. Do not claim ad views or fabricate traffic. GitHub-hosted runner policies may also limit unrelated automation.

Two consecutive successful renewals were observed about 80 seconds apart. No published cooldown was found, but the observations do not prove no rate limits exist.

The configured proxy nodes are tested sequentially; if none connect, the workflow falls back to direct connection. Challenges are not bypassed; expiry must actually advance.
