# S08 - F1 Insight Hub

Lesson 11 starter simulates connected-home devices and manual air-conditioner/fan control with reported state, but has no race-car model or automatic overtake rule. Extend its telemetry, SQL, dashboard and command pattern with one reusable six-sensor car model instantiated as CAR-01 and CAR-02, one four-guard overtake rule, cooling, tyre warning and a shared two-car history view.

Use synthetic car IDs CAR-01 and CAR-02 and one invented Grand Prix run; no live race feed, driver identity or real location.

Use the seven US codes in issues and the [group answer](template/group-answer.schema.yml). Trace the cases, requirements and fixtures through the [synthetic case matrix](fixtures/scenario-cases.yml). Record run and event IDs, observed results, broker, raw, SQL, browser and log evidence. Use fresh event IDs except for deliberate duplicate delivery.

## US-01 - Read current conditions from a phone

As a race team engineer, I want to see the latest readings on my phone so that I can decide where to act first.

Trace `S08-C20 - S08-R20 - S08-X20`.

```gherkin
Scenario: AC-01 S08-C20
  Given CAR-01 engine_temperature is 108 deg C with scoped synthetic event ID.
  When Publish fixed event; inspect independent MQTT observation, raw row, SQL row and phone view.
  Then One raw and one SQL row for s08-trace-01: engine_temperature = 108 deg C, cooling_required = true; phone browser at 390 px shows identical source event ID, value, unit and status.
```

## US-02 - Enable overtake only when the car is eligible

As a race team engineer, I want overtake to follow the same conditions for both cars so that I can explain why each command succeeded or was denied.

Trace `S08-C01 - S08-R01 - S08-X01`.

```gherkin
Scenario: AC-02 S08-C01
  Given Synthetic CAR-01 reading satisfies speed 100 to 300 km/h.
  When Inject S08-X01 and issue enable overtake through authorised network control.
  Then overtake control reports enabled; acceleration rises by 0.5 m/s^2.
```

Trace `S08-C02 - S08-R02 - S08-X02`.

```gherkin
Scenario: AC-03 S08-C02
  Given Synthetic CAR-01 reading satisfies throttle at least 70%.
  When Inject S08-X02 and issue enable overtake through authorised network control.
  Then overtake control reports enabled; acceleration rises by 0.5 m/s^2.
```

Trace `S08-C03 - S08-R03 - S08-X03`.

```gherkin
Scenario: AC-04 S08-C03
  Given Synthetic CAR-01 reading satisfies brake below 5 bar.
  When Inject S08-X03 and issue enable or deactivate overtake through authorised network control.
  Then overtake control reports enabled or disabled; braking deactivates overtake and acceleration returns to baseline.
```

Trace `S08-C06 - S08-R06 - S08-X06`.

```gherkin
Scenario: AC-05 S08-C06
  Given Synthetic CAR-01 reading satisfies charge at least 20%.
  When Inject S08-X06 and issue enable overtake through authorised network control.
  Then overtake control reports enabled; active overtake consumes 2 percentage points charge.
```

Trace `S08-C07 - S08-R07 - S08-X07`.

```gherkin
Scenario: AC-06 S08-C07
  Given Fixed synthetic fields: {"battery_pct": 30, "brake_bar": 0, "speed_kmh": 100, "throttle_pct": 70}.
  When Inject the fixture and inspect raw, SQL, browser and reported state; reset and test the adjacent boundary described by the rule.
  Then both cars enable when all four guards hold at speed 100 km/h, throttle 70%, brake 0 bar, charge 30%; SQL/browser agree on source event ID and status.
```

Trace `S08-C10 - S08-R10 - S08-X10`.

```gherkin
Scenario: AC-07 S08-C10
  Given Fixed synthetic fields: {"battery_pct": 30, "brake_bar": 0, "cars": [{"device_id": "CAR-01", "speed_kmh": 99}, {"device_id": "CAR-02", "speed_kmh": 100}], "throttle_pct": 70}.
  When Inject the fixture and inspect raw, SQL, browser and reported state; reset and test the adjacent boundary described by the rule.
  Then CAR-01 at 99 km/h denied; CAR-02 at 100 km/h eligible in one model and view; SQL/browser agree on source event ID and status.
```

Trace `S08-C31 - S08-R31 - S08-X32`.

```gherkin
Scenario: AC-08 S08-C31
  Given One simulator run has CAR-01 and CAR-02, each with speed 100 km/h, throttle 70%, brake 0 bar, charge 20%.
  When Enable both; then independently change speed to 99 km/h, throttle to 69%, brake to 5 bar and charge to 19% on CAR-01, resetting before each check.
  Then At 100 and 300 km/h inclusive, throttle 70%, brake 0 bar and charge 20%, initial enable commands for both cars are accepted. One active tick adds 0.5 m/s^2 acceleration and consumes 2 charge percentage points. On the next evaluation, both cars at 18% disable. In separate reset variants 99 or 301 km/h, throttle 69%, brake 5 bar or charge 19% denies or deactivates only CAR-01 while CAR-02 at 100 km/h, 70%, 0 bar and 30% remains enabled.
```

## US-03 - Protect engine and tyre operating ranges

As a race team engineer, I want to see cooling feedback and tyre warnings so that I can recognise a car running beyond its test limits.

Trace `S08-C04 - S08-R04 - S08-X04`.

```gherkin
Scenario: AC-09 S08-C04
  Given Synthetic CAR-01 reading satisfies temperature above 105 deg C.
  When Inject S08-X04 and issue increase cooling through authorised network control.
  Then cooling control reports high; engine temperature falls by 3 deg C.
```

Trace `S08-C05 - S08-R05 - S08-X05`.

```gherkin
Scenario: AC-10 S08-C05
  Given Synthetic CAR-01 reading satisfies outside 80 to 110 deg C.
  When Inject S08-X05 and issue show warning through authorised network control.
  Then warning display reports warning; team warning is visible.
```

Trace `S08-C08 - S08-R08 - S08-X08`.

```gherkin
Scenario: AC-11 S08-C08
  Given Fixed synthetic fields: {"engine_temperature_deg_c": 108}.
  When Inject the fixture and inspect raw, SQL, browser and reported state; reset and test the adjacent boundary described by the rule.
  Then cooling high; temperature falls 108 to 105 deg C; SQL/browser agree on source event ID and status.
```

Trace `S08-C09 - S08-R09 - S08-X09`.

```gherkin
Scenario: AC-12 S08-C09
  Given Fixed synthetic fields: {"tyre_temperature_deg_c": 115}.
  When Inject the fixture and inspect raw, SQL, browser and reported state; reset and test the adjacent boundary described by the rule.
  Then tyre warning visible at 115 deg C; SQL/browser agree on source event ID and status.
```

## US-04 - Distinguish a stale car from a current one

As a race team engineer, I want stale data flagged and new commands blocked so that I know when to investigate the connection.

Trace `S08-C11 - S08-R11 - S08-X11`.

```gherkin
Scenario: AC-13 S08-C11
  Given Fixed synthetic fields: {"car_id": "CAR-01", "last_command": "off", "link_state": "stale"}.
  When Inject the fixture and inspect raw, SQL, browser and reported state; reset and test the adjacent boundary described by the rule.
  Then CAR-01 stale alert; new command denied and last timestamp retained; SQL/browser agree on source event ID and status.
```

## US-05 - Confirm the result of a remote command

As a race team engineer, I want a state report from the device so that I can verify the effect of an accepted command.

Trace `S08-C22 - S08-R22 - S08-X22`.

```gherkin
Scenario: AC-14 S08-C22
  Given Authorised operator and synthetic device.
  When Send the authorised enable-overtake command for CAR-01 and observe the separate correlated state report.
  Then When all guards hold, overtake reports enabled and acceleration rises by 0.5 m/s^2; state identifies the command.
```

## US-06 - Trace a reading and verify recovery

As a system operator, I want to find where a reading failed so that I can explain what happened and check that service has recovered.

Trace `S08-C21 - S08-R21 - S08-X21`.

```gherkin
Scenario: AC-15 S08-C21
  Given Required numeric value is missing.
  When Inject malformed JSON value through simulator.
  Then Rejected; no raw row and no SQL row for event ID.
```

### F-01 Duplicate delivery

Trace `S08-C23 - S08-R23 - S08-X23`.

```gherkin
Scenario: AC-16 S08-C23
  Given Clean synthetic run with known event-ID lookup.
  When Publish same event ID twice
  Then Exactly one raw and one SQL record; duplicate recorded without duplicate effect.
```

Inspect the correlated event IDs in broker, raw and SQL queries and service logs. Restore only this run, reset its scoped data, rerun and record the observed outcome.

### F-02 Failed SQL write

Trace `S08-C24 - S08-R24 - S08-X24`.

```gherkin
Scenario: AC-17 S08-C24
  Given Clean run; failed and fresh event IDs absent from raw and SQL.
  When Inject one SQL write failure for failed ID, restore writes, query failed ID, then publish fresh post-restore ID.
  Then Failed ID: raw present, SQL absent (missed unless explicit documented replay is run). Fresh ID: one raw and one SQL row. Evidence states whether failed ID was missed or recovered; no implicit retry claim.
```

Inspect the correlated event IDs in broker, raw and SQL queries and service logs. Restore only this run, reset its scoped data, rerun and record the observed outcome.

### F-03 Invalid telemetry

Trace `S08-C25 - S08-R25 - S08-X25`.

```gherkin
Scenario: AC-18 S08-C25
  Given Clean synthetic run with known event-ID lookup.
  When Publish invalid numeric field
  Then Rejected with reason; neither raw nor SQL row created.
```

Inspect the correlated event IDs in broker, raw and SQL queries and service logs. Restore only this run, reset its scoped data, rerun and record the observed outcome.

### F-04 SQL read outage

Trace `S08-C26 - S08-R26 - S08-X26`.

```gherkin
Scenario: AC-19 S08-C26
  Given Clean synthetic run with known event-ID lookup.
  When Stop SQL read or inject read failure
  Then API returns safe HTTP 503 without internal details; after restart, same event is readable.
```

Inspect the correlated event IDs in broker, raw and SQL queries and service logs. Restore only this run, reset its scoped data, rerun and record the observed outcome.

## US-07 - Measure the time saved on a routine check

As a team lead, I want to compare the manual task with the prototype so that I can judge whether the change saves staff time.

Trace `S08-C30 - S08-R30 - S08-X30 - S08-X31`.

```gherkin
Scenario: AC-20 S08-C30
  Given Fixed synthetic task: CAR-01 has speed 99 km/h and CAR-02 has speed 100 km/h; both throttle 70%, brake 0 bar and charge 30%. Correct answer: CAR-01 is overtake-ineligible; CAR-02 is eligible.
  When Present the identical task to the same role; time manual baseline and implemented prototype from task presentation to correct answer with the same stopwatch procedure.
  Then Record two observed elapsed times in s and their prototype-minus-baseline difference in s; answer is correct in both runs. Before execution, elapsed times and difference are null; annual net/payback remain null without sourced frequency/cost data.
```

## Six workstreams

- W1: Device and gateway - verify S08-C01, S08-C23.
- W2: Ingestion and raw storage - verify S08-C02, S08-C24.
- W3: Processing and SQL - verify S08-C03, S08-C25.
- W4: Dashboard and control - verify S08-C04, S08-C26.
- W5: Failure and recovery - verify S08-C05, S08-C30.
- W6: Reproducibility and cost - verify S08-C06, S08-C30.

Use QoS 1, JSON, a distinct observer and scoped reset. Use the namespace and client IDs in the case matrix. Record commands, read-only queries, state and effect, reset and timeouts in your README. Follow the [student guide](STUDENT-GUIDE.md) and [rubric](RUBRIC.md).
