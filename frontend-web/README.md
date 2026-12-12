# F1 Insight Hub

Open `http://localhost:18080/` with the team’s local demo stack and two-car
simulator running. Use the repository README’s Member 3 demo instructions
and include `frontend` in the Compose startup command. The default run ID
is `synthetic-run-01`. The control token is optional for reading telemetry.
For commands, enter your local operator token from your ignored
`.env.member3` file in the Control token field. Clear it when finished.
If the frontend files change, rebuild the frontend service in the same
Compose project.

## Browser verification and handoff

1. Set the browser’s responsive viewport to 390 CSS pixels. Load the run.
   Confirm both car panels and the shared chart are usable without horizontal
   scrolling. Expand the history for each car and confirm the units and timestamps.
2. Start a fresh simulator run in the documented local demo. Before sending
   cooling, compare the initial CAR-01 engine reading with the readings API.
   If the simulator supplies 108°C, check that the UI marks cooling as required
   and shows the same event ID, timestamp and unit. Confirm the matching event
   using the read-only query already documented in the repository README.
3. Load the operator token and select **Increase cooling** while cooling is
   required. Confirm the UI reports the device’s applied effect and command ID.
   Compare with the command status API. A fast simulator may confirm before
   the first poll. Try the same command once the reading is at or below 105°C
   and check that the denial is visible.
4. Stop only the simulator with Ctrl+C. Wait at least 15 seconds and allow the
   next dashboard refresh. The values and last timestamps should remain
   visible, with stale indicators and disabled controls. Restart the simulator
   and check that freshness and controls recover.
5. An unused run ID should show no readings for both cars and an empty history.
   To verify service failure, follow the team’s scoped F-04 SQL read-outage
   procedure. Check for a service-unavailable message without exception details
   and then check that the dashboard recovers when reads resume.
6. In a controlled test where a command can be accepted without a matching
   device report, verify that the UI shows pending followed by timed out. Save
   the observed command ID and outcome and distinguish this test from a broker
   publication failure.

Record actual outcomes and browser evidence for Member 5. Keep screenshots
outside the YAML evidence directory and keep tokens out of screenshots.

# Lesson 11 browser dashboard

Nginx serves the dashboard on port 80 inside Compose and publishes at <http://localhost:18080/> by default. It proxies `/api/` to the backend, directly available at <http://localhost:18000/>. Start from the student repository root with `docker compose up --build -d`. Host ports can be changed with `LESSON11_WEB_PORT` and `LESSON11_API_PORT`; MQTT defaults to loopback port `11883`.

## Existing dashboard controls at /lesson11.html

The existing **Device registration** section loads supported devices and saved registrations. It starts empty; select a supported sensor or actuator and submit the form. Registration persists in PostgreSQL. Do not use CLI or code to register devices.

In **Manual actuator control**, use the ON/OFF controls after Gateway activation. The interface distinguishes saved registration, activation and observed actuator state. A command acknowledgement does not confirm application; the actuator must report the result. State reports arrive every five seconds and become stale after fifteen seconds or disconnection. A command times out after ten seconds without matching status. Environment delivery shows pending, synced or unknown. Environment computes the simulated readings; no automatic control rules run.

The dashboard shows stored telemetry and the Traces view supports filtering and stage inspection. Existing telemetry and registration persistence, as well as actuator/Environment restart behavior, are described in the parent [starter README](../README.md).

## Personal and sensitive access exercise

Open **Personal and sensitive access exercise**. The displayed labels and controls are:

- **Demo actor** selector: A1: P1 / H1, sensitive grant; A2: P1 / H1, no sensitive grant; A3: P2 / H2, sensitive grant.
- **Requested person UUID** field: P1 is `11000000-0000-4000-8000-000000000001`; P2 is `11000000-0000-4000-8000-000000000002`.
- **List my personal records**, **Read requested personal record**, and **Read requested sensitive note** buttons.
- **Ordinary personal result** and **Separate sensitive result** panels.

Try A1 with P1: list and ordinary read succeed, and the separate sensitive read succeeds. Select A2 and keep P1: ordinary access still succeeds, while sensitive access is denied. Select A1 and replace P1 with P2: the record is unavailable. A3 with P2 can read that person's ordinary and sensitive records. A nonexistent UUID has the same unavailable result as an out-of-scope ID. Switching actors clears prior personal/sensitive results; wait for the visible loading or error state to settle.

All fixtures are invented, including Peter Parker and Bruce Wayne and the example accommodation notes. The selector sends fixed public demo credentials; anyone can impersonate these fictional actors. This demonstrates backend scope and grants, not production authentication. Direct API requests enforce the same policy. Ordinary DTOs omit sensitive fields, and a successful protected response is withheld unless its metadata audit commits. Audit failure is shown as an unavailable service. Protected responses are not cached. Full API routes, errors and audit details are in the parent README and `../backend-api/README.md`.

Synthetic telemetry, traces, registration and control remain public in this local demo and are not joined to personal data or access audits. Ingestion database write failures are traced without retry or replay.
