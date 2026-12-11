# Scenario S08 · F1 Insight Hub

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
