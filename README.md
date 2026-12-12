# Scenario S08 · F1 Insight Hub

## Member 3 backend and Member 4 handoff

### Member 4 start here

Use the revision containing the reviewed Member 3 changes before creating your
dashboard branch. The backend work is local until its PR is pushed, reviewed
and merged; a teammate's current main checkout will not gain these changes
automatically. Do not copy local token files between repositories.

Your job is to adapt `frontend-web/` into the two-car dashboard using these
interfaces. Keep the existing Nginx `/api/` proxy and use relative `/api/v1/...`
requests from the served dashboard, rather than opening index.html as a file.
API documentation is available at `http://127.0.0.1:18000/api/doc`.

| Purpose | Method and path | Input |
| --- | --- | --- |
| Current readings and rule indicators | GET `/api/v1/cars/{car_id}/readings` | Required `run_id` query |
| Engine-only reading | GET `/api/v1/cars/{car_id}/engine-temperature` | Required `run_id` query |
| Chart history | GET `/api/v1/cars/{car_id}/history` | `run_id`; optional sensor, dates and pagination |
| Send a command | POST `/api/v1/cars/{car_id}/commands` | Operator bearer token; JSON `run_id`, `command` |
| Inspect a command result | GET `/api/v1/cars/{car_id}/commands/{command_id}` | `run_id`; operator or viewer bearer token |

Use CAR-01 and CAR-02 with the same selected run. The local demo run is
`synthetic-run-01`; commands must match the backend's configured run. The detailed
startup and command examples below create local tokens and start the simulator.
To serve the existing frontend for development, add `frontend` to the documented
Compose startup command, then open `http://127.0.0.1:18080/`.

Build these dashboard behaviors:

1. Show both cars, all six saved readings, units, source event IDs and timestamps.
   Refresh current data about every five seconds with browser caching disabled.
   Clear old results when switching run/car and ignore responses for an obsolete
   selection. The six wire field names and units are listed in Member 2's section.
2. Read each value from `readings.<sensor_field>.value`; do not hardcode fixture
   values. `complete` means all six exist; `data_fresh` means all six are current.
   Show `stale_readings` and missing sensors while retaining last known values.
   Null cooling/tyre indicators mean unknown, not healthy.
3. Display `overtake.eligible` and its reasons as numeric eligibility. Disable
   command controls when data is not fresh, regardless of numeric eligibility.
   `cooling_required` and `tyre_warning` describe saved readings, not proof that
   the corresponding command was applied. The backend enforces these rules too.
4. Build charts from history `items`: `observed_at` is time, `value` is the number,
   and `unit` labels the series. Prefer one sensor per query; the default 100-item
   page can truncate an all-sensor result. Fetch more pages when `total` exceeds
   the returned count, reusing the returned start/end bounds.
5. Let an authorised user supply a token without putting it in source code,
   URLs or logs; keep it only in page memory and clear it on logout. A frontend
   role selector never grants permissions. POST JSON contains only `run_id` and
   `command`. HTTP 202 accepts a request; use its state and poll the returned
   command ID about once per second while pending, stopping on a terminal state.
6. Show pending, confirmed, no_change, timed_out and publication failure clearly.
   A fast device may already be confirmed in the POST response. The confirmation
   describes that command's initial reported effect, not a continuously active
   actuator flag: later simulation ticks can automatically disable overtake.
   Do not label a historical confirmation as "overtake currently active".
7. Handle 400 invalid input, 401 missing/invalid token, 403 viewer-only access,
   404 absent reading/status, 409 stale/rule/pending/run conflict and 503 unavailable
   services. History with no matching points is 200 with an empty list. Keep
   service errors distinct from valid empty history. Never automatically retry
   an uncertain command, because it may already have reached the car.

For browser acceptance, verify both cars at 390 px width, compare one displayed
event ID/value/unit against the API and SQL, show a confirmed command effect,
and stop/restart only the demo simulator to show stale detection and recovery.
Keep screenshots/supporting files outside `evidence/`; submission evidence there
must be YAML. Ask Member 3 about interface changes before modifying the backend.

### Handoff boundaries and remaining team work

The supplied local backend has been exercised with actual simulated MQTT
messages, raw/typed SQL, periodic freshness, rule boundaries, authorised command
feedback and history. Automated coverage includes car HTTP contracts, simulator
ticks and optional real PostgreSQL repository checks. The SQL tests create and
remove their own randomly named schema; set `CAR_TEST_DATABASE_URL` only to a
disposable test database. They skip when that variable is absent.

Member 4 owns the new dashboard and phone/browser evidence. Member 5 coordinates
the four full failure/recovery cases, run-scoped reset evidence, manual/prototype
timing, cost records and final artefact checks with the component owners.
An external `test.mosquitto.org` run still needs observed evidence; local broker
success is not evidence of internet transport. The real five-person roster and
the required group YAML records are not yet completed. Each student must write
their own AI-use record and reflection using their own identity and observations.
Command history is bounded and memory-only, and public MQTT device reports are
not cryptographically authenticated; these limitations are detailed below.

Before calling this ready for Canvas, finish those records, obtain a teammate's
PR review, pass the supplied project checks and validate the merged-commit ZIP.
Do not claim that the current local code is a completed group submission.

### Latest readings for all six sensors

```text
http://127.0.0.1:18000/api/v1/cars/CAR-01/readings?run_id=synthetic-run-01
```

This returns a `readings` object keyed by `speed`, `throttle`, `brake_pressure`,
`engine_temperature`, `tyre_temperature` and `battery_charge`, where available.
Each entry contains its saved `value`, `unit`, source `event_id`, `observed_at`
and `received_at`. Each sensor is selected independently by newest observation,
receipt time and event ID, within the requested car/run. These are not necessarily
simultaneous or fresh observations. `complete` means all six are available;
`missing_readings` lists sensors with no saved value. Partial data returns 200
without inventing values; no readings returns 404. Validation and SQL errors use
the same 400/503 behavior as the engine-temperature endpoint. CAR-02 is also supported.

The response also contains `overtake` with `eligible`, per-sensor `checks`,
human-readable `reasons` and guard-specific `missing_readings`. All four guards
must hold: speed 100–300 km/h inclusive, throttle >=70%, brake <5 bar and battery
>=20%. Missing guards produce null checks and eligibility false. Engine/tyre
readings are not overtake guards. The simulator and backend use the same rule.
This evaluates saved numeric values only: it does not establish freshness,
authorise a command, enable overtake or consume charge. The command endpoints
below enforce freshness and permissions and track separate device confirmation.

The combined response includes `cooling_required` (engine strictly above 105°C)
and `tyre_warning` (tyres below 80°C or above 110°C). A missing temperature
produces null for its status, not false. Both decisions refer to the saved
source reading under `readings`, including its event ID and timestamp. These
statuses do not confirm applied cooling or warning-display commands, do not
change the saved temperatures, and do not establish freshness. The simulator
uses the same temperature thresholds.

The combined response now flags freshness. Each reading has `fresh`,
`age_seconds` (since observation) and `received_age_seconds` (since receipt).
A reading is fresh only when both ages are nonnegative and strictly less than
15 seconds, matching the starter's status threshold. At exactly 15 seconds it
is stale. Future-dated timestamps also fail this check; an old observation
received just now does not become fresh. All ages use one UTC `checked_at`.
`data_fresh` is true only when all six readings exist and are fresh;
`stale_readings` lists saved sensors failing the check. `last_observed_at` and
`last_received_at` preserve the newest source times, not the query time.
`complete` still means available, not fresh. Missing sensors stay listed in
`missing_readings`. Numeric rule results still describe the saved readings and
may be true while `data_fresh` is false. Command submission rejects stale data;
the read-only result does not itself send or authorise an action.
The simulator with `--listen` refreshes all six readings every five seconds.
Stopping it naturally makes the saved readings stale. Replaying old data or
refreshing the browser does not renew them.

### Reading history for charts

```text
http://127.0.0.1:18000/api/v1/cars/CAR-01/history?run_id=synthetic-run-01&sensor_field=engine_temperature
```

Use CAR-02 for the other car. Omit `sensor_field` for all six sensors. Accepted
sensor names match `/readings`. Optional `start` and `end` are timezone-aware
ISO 8601 timestamps; offsets are accepted and normalised to UTC. The interval
includes start and excludes end. End defaults to the current UTC time; start
defaults to five minutes before end. Invalid or equal/reversed bounds return 400.

`items` contains original saved numeric `value`, `unit`, `event_id`, car/run,
sensor field, observation and receipt timestamps, ordered oldest first by
observation time then event ID. Metadata includes `total`, `limit` (default 100,
maximum 1000), `offset` (0–100000) and the resolved time window. Empty history
returns 200 with `items: []`, `total: 0`, rather than inventing data or returning
a latest-reading 404. Database outages return safe 503. Count and rows share a
read-only SQL snapshot within each request. Pages are not a persistent snapshot
across requests; reuse the returned start/end when fetching more pages, and
refresh if late-arriving records change page membership. This reads historical
points, not historical composite overtake state. No data is changed by a lookup.

### Single engine-temperature reading

The backend now reads the newest engine-temperature record for a specific car
and synthetic run from `car_telemetry_events`. It does not generate a reading
or change the simulator. Start/rebuild the backend after updating its source.
For an existing database, first apply Member 2's car migration below.

Open this URL after telemetry has been stored:

```text
http://127.0.0.1:18000/api/v1/cars/CAR-01/engine-temperature?run_id=synthetic-run-01
```

The response contains `car_id`, `run_id`, the original `event_id`, numeric
`engine_temperature`, `unit`, `observed_at`, `received_at` and `cooling_required`. The value comes
from the database; it is not always 108. Replace CAR-01 with CAR-02 to read the
other car, and use the actual run ID. The run ID is required and accepts 1–128
letters, digits, underscores or hyphens. Latest means greatest observation
timestamp, then receipt timestamp and event ID for ties. Old readings are
returned with their saved timestamps; this endpoint does not yet label
freshness. `cooling_required` is calculated from that saved reading: true
strictly above 105 degrees Celsius, false at or below 105. It does not mean a
cooling command has been sent or confirmed. Reading the endpoint never changes
the saved temperature. The simulator and backend share this threshold rule.

HTTP results: 200 for a saved reading, 404 when that car/run has no engine
reading, 400 for an invalid car or run, and safe 503 when SQL is unavailable.
The existing API documentation at `/api/doc` includes this endpoint.

Run the HTTP contract tests with the project's CI dependencies installed:

```sh
python -m unittest discover -s tests -p "test_car_*api.py"
```

### Authorised car commands and reported results

`POST /api/v1/cars/{car_id}/commands` takes exactly `run_id` and `command`.
Supported commands match the simulator: `enable overtake`, `deactivate overtake`,
`increase cooling`, `show warning`. Supply `Authorization: Bearer <token>`.
The backend reads `CAR_OPERATOR_TOKEN` from its environment; if unset it rejects
control with 503. An optional distinct `CAR_VIEWER_TOKEN` permits status reads
but cannot send commands (403). Missing/invalid credentials return 401. Tokens
must stay in local environment configuration, never committed or sent to MQTT.

The backend first checks access, run scope, all-six-sensor freshness and the
action's conditions. Stale or incomplete data returns 409 `stale_data` without
publishing. Ineligible overtake/cooling/warning actions return 409 with their
reason code. The command run must equal the backend's `PUBLIC_MQTT_RUN_ID`
(default `synthetic-run-01`). A disconnected/unsubscribed broker returns 503.

Accepted commands return HTTP 202 with a server-created `command_id`, source
reading IDs and `state`. A 202 only accepts the request. Poll
`GET /api/v1/cars/{car_id}/commands/{command_id}?run_id=...` with operator or
viewer access. `pending` changes to `confirmed` only after a separate live state
report matches the command, car, run and action, has a plausible timestamp and
valid reported effect. `no_change` is distinct from applied confirmation.
Unmatched/retained/invalid/late/repeated reports do not confirm an action.
Commands expire to `timed_out` after ten seconds without matching feedback.
One command may be pending per car; another returns 409. Broker publication
failure returns 503. There is no automatic retry, and a timeout does not prove
the car did nothing. Inspect before deliberately issuing another action.

Status history is in memory, bounded to 512 commands; terminal entries may be
evicted and restarting the backend loses it (then status returns 404).
This is synthetic teaching access control. Public MQTT itself does not
authenticate devices or prevent another broker user from publishing commands
or forged reports; scoped topics and IDs are not cryptographic authentication.
State reports show the simulator's reported effect, not independent physical
verification. Use only synthetic devices/data on this transport.

For the isolated Member 3 local demo in PowerShell, generate a local ignored
configuration once, then start the backend and ingestion:

```powershell
python -c "from pathlib import Path; import secrets; p=Path('.env.member3'); p.exists() or p.write_text('CAR_OPERATOR_TOKEN='+secrets.token_hex(32)+'\nCAR_VIEWER_TOKEN='+secrets.token_hex(32)+'\n', encoding='utf-8')"
docker compose --env-file .env.member3 -p s08-member3 up --build --wait backend ingestion
```

In another terminal at the repository root, run the actual two-car simulator
against this demo broker (requires the backend image built above):

```powershell
$carDemoRepo = (Get-Location).Path
docker run --rm --network s08-member3_default --mount "type=bind,source=$carDemoRepo,target=/workspace,readonly" -w /workspace -e CAR_MQTT_HOST=public-broker -e CAR_MQTT_PORT=1883 --entrypoint python s08-member3-backend car_simulator.py --listen
```

With `--listen`, the simulator sends all six readings at startup and every five
seconds, so both cars stay fresh while connected. `--interval` selects a positive
finite interval of at most ten seconds (default five). Without `--listen`, it
still publishes once and exits. Each active overtake tick adds the reported
0.5 m/s² boost and consumes two battery percentage points; the initial enable
command applies the first tick. At 20%, that tick reaches 18%; the next periodic
evaluation disables overtake without further charge consumption. Tick state
reports have status `tick` or `auto_disabled` and reference the source command
ID; they do not replace the original command's initial confirmation. Idle cars
consume no charge. Ticks skip clients known to be disconnected. QoS 1 may
still deliver previously queued messages after reconnection; their original
observation timestamps remain unchanged. Commands and ticks share a per-car lock, and MQTT ACK waits happen
outside that lock. Both cars queue their readings before sharing at most two
seconds of ACK waiting per cycle; monotonic deadlines preserve the tick cadence
and missed slots are skipped rather than replayed as charge-consuming bursts.
Each simulator connection bounds its outgoing queue to 256 messages. A stalled
CAR-01 connection therefore does not hold up CAR-02's scheduled publication.
Stop the simulator to demonstrate stale-data rejection.
The simulator also accepts `PUBLIC_MQTT_RUN_ID`, `CAR_MQTT_HOST` and
`CAR_MQTT_PORT` so it can match an external run/broker without source edits.

Back in the first terminal, send and inspect one cooling action:

```powershell
$carDemoSettings = Get-Content .env.member3 -Raw | ConvertFrom-StringData
$carDemoHeaders = @{ Authorization = "Bearer $($carDemoSettings.CAR_OPERATOR_TOKEN)" }
$carDemoBody = @{ run_id = 'synthetic-run-01'; command = 'increase cooling' } | ConvertTo-Json
$carDemoCommand = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:18000/api/v1/cars/CAR-01/commands' -Headers $carDemoHeaders -ContentType 'application/json' -Body $carDemoBody
Invoke-RestMethod -Uri "http://127.0.0.1:18000/api/v1/cars/CAR-01/commands/$($carDemoCommand.command_id)?run_id=synthetic-run-01" -Headers $carDemoHeaders
```

For independent observation, subscribe to the scoped command and state topics
before issuing the command and compare `event_id`/`command_id`. Inspect the
new engine-temperature telemetry in raw/processed SQL to corroborate the
reported 108-to-105 effect. Do not copy these examples as observed evidence.

Run the simulator behavior tests in addition to the API tests:

```sh
python -m unittest discover -s tests -p test_car_simulator.py
```

Draft for Academic Affairs. Follow the assessment instructions published by the Course Leader for the actual submission and controlled exam.

The source baseline is the IoT Lesson 11 practical at course repository commit `c12a023caf30fb917d59215850617c53470d53b1`. It supplies simulated devices, Gateway, ingestion, PostgreSQL, FastAPI and the web dashboard. The added files support Scenario S08 evidence and CI, and the optional broker overlay changes only the application-side MQTT connection and topic namespace. The [scenario](SCENARIO.md) identifies the prototype work.

## Start the stack

Run from this repository root. Use Docker with Compose v2, Python 3.12 and Node 22 for the supplied checks. The [Compose file](compose.yaml) builds the [simulator](Dockerfile), [API](backend-api/Dockerfile), [ingestion](ingestion/Dockerfile) and [frontend](frontend-web/Dockerfile). It starts the Gateway, simulator, local broker, PostgreSQL and web/API services. Published MQTT, API and web endpoints bind to loopback by default. [Group settings](group.yml) record the defaults and the [workflow guide](GITHUB-ACTIONS.md) gives the test commands. Keep the settings and documented commands aligned when customising the interface.

```sh
docker compose up --build --wait
docker compose ps
docker compose exec postgres pg_isready -U telemetry -d telemetry
docker compose exec public-broker mosquitto_pub -h localhost -t healthcheck -m ok
```

Open [the API readiness endpoint](http://127.0.0.1:18000/api/v1/health) and [the dashboard](http://127.0.0.1:18080/).

If startup fails, check `docker compose ps` and `docker compose logs gateway ingestion postgres backend`. Check the port mappings and use the browser's API requests to distinguish an empty history from a failed read. Restart with `docker compose down` followed by the startup command. This retains SQL data. For a disposable test, start with `docker compose -p s08-replay up --build --wait` and finish with `docker compose -p s08-replay down --volumes`. This erases that test project's database.

## Seed synthetic data

These instructions exercise the Lesson 11 baseline.

PostgreSQL init and backend startup apply the [migrations](database/). Use **Device registration** to register `t1` and `ac1`. Wait for Gateway activation and temperature history.

To test ingestion at the Gateway output boundary, publish [the baseline temperature fixture](fixtures/baseline-temperature.json) using a fresh event UUID and current Unix timestamp in a temporary copy. On Linux or macOS a local MQTT client can publish using the following command. On Windows use the same client options with PowerShell syntax.

```sh
mosquitto_pub -h 127.0.0.1 -p 11883 -q 1 -t my-house/gw/out -f reading.json
```

## Inspect readings and actuator state

Use the dashboard ON/OFF controls to check the reported actuator state, freshness and Environment feedback. The [OpenAPI page](http://127.0.0.1:18000/api/doc) documents registration and actuator endpoints. Use `GET /api/v1/actuators` to inspect status and `POST /api/v1/actuators/ac1/commands` with `{"command":"set_power","value":true}` to send the baseline command.

```sh
docker compose exec postgres psql -U telemetry -d telemetry
```

In the SQL client, substitute the emitted UUID for the example UUID in both queries.

```sql
SELECT event_id, raw_event FROM telemetry_events
WHERE event_id = 'b57c2762-e14a-40c5-96b1-7dc765304841';
SELECT event_id, metric, numeric_value, unit, observed_at FROM telemetry_events
WHERE event_id = 'b57c2762-e14a-40c5-96b1-7dc765304841';
```

The baseline stores the raw JSON envelope and transformed fields on the same PostgreSQL row. Read history at `GET /api/v1/telemetry?device_id=synthetic-probe` and traces at `GET /api/v1/traces?event_id=<UUID>`. Refresh the dashboard and inspect the temperature history. The default history window is five minutes. To observe the end-to-end device path, register `t1` and use its Gateway-generated event ID from the history endpoint instead of injecting directly at the output.

## External MQTT baseline test

Use the provided [external overlay](compose.external.yaml) in a disposable project with simulated devices and synthetic readings. Use a fresh unpredictable alphanumeric run ID for each attempt. The Gateway, ingestion and control publisher use unique run-prefixed client IDs, broker `test.mosquitto.org:1883` and QoS 1. The application input and output are `iot-class/<run-id>/gw/in` and `iot-class/<run-id>/gw/out`. Keep credentials, protected data and physical equipment off the public broker. The public connection is a test transport.

Stop the default stack to free the ports. Run these POSIX shell commands, or set `$env:IOT_RUN_ID` to a random value in PowerShell and use the equivalent environment variable expansion.

```sh
export IOT_RUN_ID="$(python -c 'import uuid; print(uuid.uuid4().hex)')"
docker compose -p s08-external -f compose.yaml -f compose.external.yaml up --build --wait
mosquitto_sub -h test.mosquitto.org -p 1883 -i "observe-${IOT_RUN_ID}" -q 1 -t "iot-class/${IOT_RUN_ID}/gw/out" -v
```

With the independent subscriber running, register `t1` and wait for its telemetry envelope. Match an observed UUID to the raw JSON, typed SQL and dashboard API results using the queries above. In a second terminal, a direct ingestion probe can publish a fresh fixture with `mosquitto_pub -h test.mosquitto.org -p 1883 -i "inject-${IOT_RUN_ID}" -q 1 -t "iot-class/${IOT_RUN_ID}/gw/out" -f reading.json`. Identify which observations came from the Gateway and which came from the injector. Record broker, topic, UUID, raw/SQL/UI results and limitations in group-answer YAML. Stop the independent subscriber and run `docker compose -p s08-external -f compose.yaml -f compose.external.yaml down --volumes` at the end of this disposable test. The local CI run uses the local broker.

## F1 Insight Hub transport

For the assessed prototype, adapt the application-side transport to `test.mosquitto.org:1883` with QoS 1 and UTF-8 JSON. Set a fresh synthetic run ID and use `128-354/s08/{run_id}/telemetry/{device_id}`, `128-354/s08/{run_id}/command/{device_id}` and `128-354/s08/{run_id}/state/{device_id}`. Assign each participant a distinct `s08-{run_id}-{role}` client ID. Use the observer role to subscribe independently to the scoped topics and record topic, timestamp, payload and event ID. The external baseline above continues to use its `iot-class/<run-id>/gw/out` topic.

Document the prototype injection, raw and processed lookups, 390 px browser view, authorised command, separate reported state referencing the command ID, and run-scoped reset. Use the [synthetic cases](fixtures/scenario-cases.yml) and preserve the observables when adapting the baseline.

## Project materials

- [Simulator configuration](configurations/) and source for [devices](devices/), [sensors](sensors/), [actuators](actuators/), [Environment](environment/), [Gateway](gateway/), [ingestion](ingestion/), [API](backend-api/) and [dashboard](frontend-web/)

- [Student guide](STUDENT-GUIDE.md), [scenario stories](SCENARIO.md), [synthetic cases](fixtures/scenario-cases.yml) and [rubric](RUBRIC.md)
- [AI evidence guide](AI-EVIDENCE.md) and [YAML schemas and examples](template/)
- [GitHub Actions guide](GITHUB-ACTIONS.md), [PR workflow](.github/workflows/check-project.yml) and [merge workflow](.github/workflows/build-submission.yml)
- [Device dependencies](requirements.txt), [API dependencies](backend-api/requirements.txt), [ingestion dependencies](ingestion/requirements.txt), [CI dependencies](requirements-ci.txt) and [baseline tests](tests/)
- [Student validation](tools/validate.py) and [build, runtime and ZIP command](tools/project.py). The merge generates `evidence/run.yml`, `evidence/runtime.yml` and `evidence/tests.yml`.

## Member 1 car simulator

Run these commands from the repository root with the project's Python environment active.

```bash
python -m pip install -r requirements.txt
docker compose up -d public-broker
```

In a second terminal, start the independent MQTT observer. Leave it open.

```bash
docker compose exec -T public-broker mosquitto_sub \
  -h localhost -p 1883 -q 1 -v \
  -i s08-synthetic-run-01-observer \
  -t '128-354/s08/synthetic-run-01/#'
```

In another terminal, start the simulator. It publishes six initial readings per car and then waits for commands. The connection and initial publish checks each use a five-second timeout.

```bash
python car_simulator.py --listen --fixture S08-X04
```

Press Control+C and rerun the simulator to reset both cars and their in-memory command history. Use `--fixture S08-X04` for the 108°C engine reading or `--fixture S08-X05` for the 115°C tyre reading. The selected reading keeps its fixture event ID.

### MQTT message examples

Messages use UTF-8 JSON with QoS 1. The topic prefix is `128-354/s08/synthetic-run-01`. Each car uses its own client ID. These payloads show the cooling example.

| Topic suffix | Example payload |
| --- | --- |
| `telemetry/CAR-01` | `{"run_id":"synthetic-run-01","event_id":"s08-event-04","device_id":"CAR-01","timestamp":"2026-12-10T10:28:04Z","sensor_field":"engine_temperature","sensor_type":"engine temperature deg C","value":108,"unit":"deg C"}` |
| `command/CAR-01` | `{"run_id":"synthetic-run-01","event_id":"example-command-id","device_id":"CAR-01","command":"increase cooling"}` |
| `state/CAR-01` | `{"run_id":"synthetic-run-01","event_id":"example-state-id","device_id":"CAR-01","timestamp":"2026-12-10T10:28:05Z","command_id":"example-command-id","command":"increase cooling","status":"applied","cooling":"high","engine_before_deg_c":108,"engine_after_deg_c":105}` |

### Send a local test command

Run this in a free terminal while the simulator and observer are running.

```bash
send_car01() {
  docker compose exec -T public-broker mosquitto_pub \
    -h localhost -p 1883 -q 1 \
    -t '128-354/s08/synthetic-run-01/command/CAR-01' \
    -m "{\"event_id\":\"$1\",\"run_id\":\"synthetic-run-01\",\"device_id\":\"CAR-01\",\"command\":\"$2\"}"
}

cooling_id=$(uuidgen)
send_car01 "$cooling_id" 'increase cooling'
send_car01 "$cooling_id" 'increase cooling'
```

Use `send_car01 "$(uuidgen)" 'enable overtake'` for an overtake check. For the tyre check, restart the simulator with `--fixture S08-X05` and run `send_car01 "$(uuidgen)" 'show warning'`.

### Observed local results

- The MQTT observer received readings from both cars. CAR-01 started at 108°C and CAR-02 at 90°C.
- The addressed cooling command produced a CAR-01 state reply with the matching command ID and a new reading of 105°C. Only CAR-01 replied.
- Repeating that command with the same event ID produced `CAR-01: ignored duplicate` in the simulator.
- The overtake command reported `enabled`, a 0.5 m/s² boost, and a battery drop from 30% to 28% for the first simulated tick.
- Fixture `S08-X05` published 115°C and CAR-01 reported `tyre_warning: true` with the matching command ID.


## Member 2 - Telemetry ingestion and database storage

### Responsibilities

Member 2 implements MQTT telemetry ingestion, validation,
raw message storage, processed SQL storage, duplicate
handling and database lookup functions for CAR-01 and CAR-02.

This implementation supports US-01 and US-06, including
F-01, F-02 and F-03.

### MQTT configuration

- Local broker: public-broker:1883
- External broker: test.mosquitto.org:1883
- Topic: 128-354/s08/{run_id}/telemetry/{device_id}
- QoS: 1
- Encoding: UTF-8 JSON
- Local run ID: synthetic-run-01
- External run ID: configured through PUBLIC_MQTT_RUN_ID

### Supported sensor readings

| Sensor field | Unit |
| --- | --- |
| speed | km/h |
| throttle | % |
| brake_pressure | bar |
| engine_temperature | deg C |
| tyre_temperature | deg C |
| battery_charge | % |

The validator checks event IDs, run IDs, car IDs,
timestamps, required fields, numeric values and units.
Invalid messages are rejected before raw or processed
storage.

### Database schema

Two tables are used within the same PostgreSQL database:

- car_raw_events: stores accepted original MQTT messages,
  event IDs, run IDs, car IDs, topics and timestamps.
- car_telemetry_events: stores validated numeric readings,
  sensor fields, units and source event IDs.

Event IDs are stored as text to support both simulator
UUIDs and official scenario fixture IDs.

Raw and processed writes use separate transactions.
If a processed write fails, the committed raw message
remains available.

Duplicate event IDs do not create additional records.

### Database migration

Fresh database volumes initialise the car tables through
Docker Compose.

For an existing database volume, run the following
PowerShell command:

```powershell
Get-Content database/car_telemetry.sql -Raw | docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U telemetry -d telemetry
```

The migration was tested and preserved all 15 existing
raw records and 14 processed records.

### Storage interfaces for Member 3

The Database class in ingestion/database.py provides:

- get_raw_event(event_id)
- get_processed_event(event_id)
- get_latest_readings(run_id, car_id)
- get_reading_history(run_id, car_id, sensor_field, limit=100)

Latest readings return the newest processed reading
for each available sensor. History returns readings
from newest to oldest.

### Read-only database queries

Inspect an accepted raw event:

```sql
SELECT event_id, run_id, car_id, observed_at, raw_message
FROM car_raw_events
WHERE event_id = 's08-trace-01';
```

Inspect the processed reading:

```sql
SELECT event_id, car_id, sensor_field,
       numeric_value, unit, observed_at
FROM car_telemetry_events
WHERE event_id = 's08-trace-01';
```

Inspect event processing stages:

```sql
SELECT event_id, stage, outcome, error_message
FROM ingestion_trace_events
WHERE event_id = 's08-trace-01'
ORDER BY occurred_at;
```

### Local verification commands

Start ingestion:

```powershell
docker compose up --build -d ingestion
```

Load the official fixture:

```powershell
$cases = Get-Content fixtures/scenario-cases.yml -Raw | ConvertFrom-Json
$fixture = $cases.fixtures | Where-Object { $_.id -eq "S08-X20" }
```

Publish the fixture:

```powershell
$fixture.payload | ConvertTo-Json -Compress | docker compose exec -T public-broker mosquitto_pub -h localhost -p 1883 -q 1 -t "128-354/s08/synthetic-run-01/telemetry/CAR-01" -s
```

Inspect stored records:

```powershell
docker compose exec postgres psql -U telemetry -d telemetry -c "SELECT event_id, car_id, sensor_field, numeric_value, unit FROM car_telemetry_events;"
```

Inspect ingestion logs:

```powershell
docker compose logs --tail=50 ingestion
```

### Observed local test results

| Case | Event ID | Raw | Processed | Result |
| --- | --- | --- | --- | --- |
| S08-X20 | s08-trace-01 | 1 | 1 | Passed |
| F-01 | s08-failure-01 | 1 | 1 | Passed |
| F-02 | s08-failure-02 | 1 | 0 | Passed |
| F-02 recovery | s08-failure-02-fresh | 1 | 1 | Passed |
| F-03 | s08-failure-03 | 0 | 0 | Passed |
| S08-X21 | s08-bad-01 | 0 | 0 | Passed |

F-01 was tested by publishing S08-X23 twice.
The duplicate outcome was recorded in the ingestion trace.

F-02 was tested using S08-X24 and a temporary SQL
constraint that rejected the processed event.
The raw message remained available. After removing
the constraint, the official fresh event was stored
successfully.

F-03 and S08-X21 were rejected with the reason
"Sensor value must be numeric".

### Recovery and integration limitations

Automatic replay is not implemented. The failed
processed event remains missed, while its accepted
raw message remains available for inspection.

External MQTT configuration is supported. TCP
connectivity to test.mosquitto.org:1883 was confirmed,
but MQTT connection attempts failed before receiving
a broker acknowledgement. External message delivery
has not been verified.

Independent observer evidence and scoped reset
verification remain pending.

The existing backend trace API expects UUID event IDs.
Member 3 needs to account for text event IDs during
backend integration.

Full browser, rule processing and command integration
are outside the local ingestion tests reported here.
