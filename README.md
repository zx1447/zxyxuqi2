# GemHost six-hour status check

The only scheduled GemHost workflow is in `zxyxuqi2/main` at `.github/workflows/gemhost_keepalive.yml`; this branch contains its code. It runs every six hours, times out after 15 minutes, has no long-running dwell and does not chain or self-dispatch.

Secrets `GEMHOST_EMAIL` and `GEMHOST_PASSWORD` stay in GitHub Actions. Sessions are kept only in memory: no cookie cache, commits, stop or restart. After login, discover every server. If `running`, do nothing; if `starting`, wait and report accurately. If explicitly `offline` and not suspended, send one `start` and poll status; an HTTP 200 is not enough. Unknown, suspended, failed startup or unresolved transitions fail visibly. One failed server does not skip other servers. A possibly timed-out POST is never blindly replayed.

GemHost free sessions have a 360-minute maximum; GitHub's six-hour scheduler can be delayed or skipped, so the server may be offline between checks. Start may be refused by the free node's concurrency limit. This automation cannot guarantee continuous uptime.

Run tests: `python -m unittest -q test_gemhost.py`.
