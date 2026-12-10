# TheBerryHost tasks

Independent branch. The main workflow runs daily at 02:22 UTC (after UK midnight in both summer and winter), and manual runs execute all tasks. Schedule-delivery delays may occur.

- Daily: inspect the free account and claim its free daily coins when eligible. Verify an increase in earned total and the new cooldown. If already claimed, skip; never blindly repeat an ambiguous POST. `THEBERRYHOST_API_KEY` is an Actions Secret.
- Every fixed four UTC days from the initial check (not day-of-month): read `/eula.txt` on `26da6aab` and `/package.json` on `cb34a593` via the file contents API. No file data is logged or changed. The platform's free-server `pauses_at` is checked before and after. A successful read does **not** guarantee that the provider counts the server as active; initial tests did not change this timestamp.
- Every fixed two UTC days from the initial check: inspect both server power states; start only if offline and poll for `running`. Running servers are left alone. Unknown or suspended states fail explicitly; no forced restart.

All tasks are independent within the run and aggregate failures. Every job has a 15-minute limit. Daily claiming and an actual stopped-server start require real-world verification when eligible.
