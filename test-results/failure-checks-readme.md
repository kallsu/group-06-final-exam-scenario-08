# Local failure and recovery evidence

`failure-checks.json` contains observed results from the isolated local Docker
project `s08-failure-check`, run ID `s08failureisolated`, on 2026-12-13 UTC.
Codex executed the automated checks after the student's interactive checks;
the retained record distinguishes those contributions. It contains a separate
MQTT subscriber's captured payloads, event IDs, database counts, processing
traces, scoped reset output, and the safe HTTP 503 and recovered response status.
Both the initial attempt and fresh-ID rerun were exercised for F-01–F-04.

`duplicate-effect-observer.txt` separately captures the simulator receiving
the same cooling command twice and issuing one applied state report (108 to
105°C). The simulator log also reported the duplicate as ignored. This tests
duplicate command effect once, separately from the two telemetry deliveries;
duplicate suppression is in-memory and was not verified across restarts.

To reproduce the four automated cases in PowerShell from the repository root:

```powershell
$env:FAILURE_RUN_ID = 's08failureisolated'
$env:LESSON11_MQTT_PORT = '12883'
$env:LESSON11_API_PORT = '19000'
docker compose -p s08-failure-check -f compose.yaml -f test-results/failure-test-override.yml up --build --wait backend ingestion
python test-results/run_failure_checks.py
docker compose -p s08-failure-check -f compose.yaml -f test-results/failure-test-override.yml down
```

Use this procedure only with a dedicated `s08-failure-check` project. The script
temporarily renames a table, stops and restarts that project's PostgreSQL and
commits run-scoped deletes in its database; it resets `s08failureisolated` and
overwrites `failure-checks.json`. Back up any evidence before rerunning. The
table and database are restored using `finally` blocks where possible; inspect
the isolated stack if the process is forcibly interrupted. `down` retains the
test volume. The script does not reproduce the separate duplicate-command-effect
capture. No credentials or physical devices are used.

These are **local** broker checks. They do not establish the external
`test.mosquitto.org` transport, phone-browser acceptance or full submission
readiness. Those remain separate project requirements.
