"""Reproducible failure checks against the isolated s08-failure-check stack only."""
import json
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

RUN = "s08failureisolated"
PROJECT = "s08-failure-check"
TOPIC = f"128-354/s08/{RUN}/telemetry/CAR-01"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "test-results" / "failure-checks.json"
events = []


def command(*args, input=None, check=True, timeout=30):
    result = subprocess.run(args, input=input, capture_output=True, text=True, cwd=ROOT, timeout=timeout)
    if check and result.returncode:
        raise RuntimeError(f"Command failed {args[:4]}: {result.stderr} {result.stdout}")
    return result.stdout.strip()


def docker(*args, **kwargs):
    return command("docker", *args, **kwargs)


def sql(statement):
    return docker("exec", f"{PROJECT}-postgres-1", "psql", "-U", "telemetry", "-d", "telemetry", "-At", "-v", "ON_ERROR_STOP=1", "-c", statement)


def counts(event):
    return sql(f"SELECT (SELECT count(*) FROM car_raw_events WHERE event_id='{event}'), (SELECT count(*) FROM car_telemetry_events WHERE event_id='{event}');")


def stages(event):
    return sql(f"SELECT stage||':'||outcome||':'||coalesce(error_message,'') FROM ingestion_trace_events WHERE event_id='{event}' ORDER BY occurred_at,trace_event_id;").splitlines()


def reading(value=108):
    return dict(event_id=str(uuid4()), run_id=RUN, device_id="CAR-01", timestamp=datetime.now(timezone.utc).isoformat(), sensor_field="engine_temperature", value=value, unit="deg C")


def observe_and_publish(messages):
    observer = subprocess.Popen(["docker", "exec", f"{PROJECT}-public-broker-1", "mosquitto_sub", "-h", "localhost", "-q", "1", "-v", "-t", TOPIC, "-C", str(len(messages)), "-W", "15"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        time.sleep(0.7)
        for message in messages:
            docker("exec", "-i", f"{PROJECT}-public-broker-1", "mosquitto_pub", "-h", "localhost", "-q", "1", "-t", TOPIC, "-s", input=json.dumps(message))
        out, err = observer.communicate(timeout=20)
        if observer.returncode != 0:
            raise RuntimeError("Observer failed: " + err)
        lines = out.strip().splitlines()
        assert len(lines) == len(messages), (lines, messages)
        for line, message in zip(lines, messages):
            assert line.startswith(TOPIC + " ") and json.loads(line[len(TOPIC)+1:])["event_id"] == message["event_id"]
        return lines
    finally:
        if observer.poll() is None:
            observer.terminate()
            observer.wait(timeout=5)


def wait_for(event, expected):
    for _ in range(100):
        trace = stages(event)
        if any(item.startswith(expected + ":") for item in trace):
            return trace
        time.sleep(0.1)
    raise RuntimeError(f"Missing {expected} trace for {event}: {stages(event)}")


def reset(extra=()):
    args = ["python", "tools/reset_run.py", "--project", PROJECT, "--run-id", RUN]
    for event in extra:
        args.extend(["--event-id", event])
    dry = command(*args)
    done = command(*args, "--execute")
    assert "DRY RUN" in dry and "EXECUTE" in done
    assert sql(f"SELECT count(*) FROM car_raw_events WHERE run_id='{RUN}'") == "0"
    assert sql(f"SELECT count(*) FROM car_telemetry_events WHERE run_id='{RUN}'") == "0"
    return dict(dry_run=dry, committed=done)


def test_f01():
    m = reading()
    assert counts(m["event_id"]) == "0|0"
    captured = observe_and_publish([m, m])
    trace = wait_for(m["event_id"], "database_duplicate")
    observed = counts(m["event_id"])
    assert observed == "1|1"
    return dict(id=m["event_id"], observer=captured, counts=observed, trace=trace,
                limitation="Tests telemetry deduplication; repeated actuator command effects checked separately.")


def test_f02():
    failed, fresh = reading(), reading()
    assert counts(failed["event_id"]) == "0|0" and counts(fresh["event_id"]) == "0|0"
    sql("ALTER TABLE car_telemetry_events RENAME TO car_telemetry_events_failure_hold;")
    try:
        observer = observe_and_publish([failed])
        trace = wait_for(failed["event_id"], "database_write_failed")
    finally:
        sql("ALTER TABLE car_telemetry_events_failure_hold RENAME TO car_telemetry_events;")
    failed_count = counts(failed["event_id"])
    assert failed_count == "1|0", failed_count
    observer += observe_and_publish([fresh])
    fresh_trace = wait_for(fresh["event_id"], "database_inserted")
    fresh_count = counts(fresh["event_id"])
    assert fresh_count == "1|1" and counts(failed["event_id"]) == "1|0"
    return dict(failed_id=failed["event_id"], fresh_id=fresh["event_id"], observer=observer,
                failed_counts=failed_count, fresh_counts=fresh_count, failed_trace=trace,
                fresh_trace=fresh_trace, recovery="failed event remains missed; no replay invoked")


def test_f03():
    bad = reading("not-a-number")
    assert counts(bad["event_id"]) == "0|0"
    observer = observe_and_publish([bad])
    trace = wait_for(bad["event_id"], "message_rejected")
    result = counts(bad["event_id"])
    assert result == "0|0" and any("Sensor value must be numeric" in item for item in trace)
    return dict(id=bad["event_id"], observer=observer, counts=result, trace=trace)


def history():
    url = f"http://127.0.0.1:19000/api/v1/cars/CAR-01/history?run_id={RUN}&sensor_field=engine_temperature"
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_f04():
    m = reading()
    assert counts(m["event_id"]) == "0|0"
    observer = observe_and_publish([m])
    trace = wait_for(m["event_id"], "database_inserted")
    before_counts = counts(m["event_id"])
    code, before = history()
    assert code == 200 and any(row["event_id"] == m["event_id"] for row in before["items"])
    try:
        docker("stop", "-t", "3", f"{PROJECT}-postgres-1", timeout=20)
        code, failure = history()
        assert code == 503 and failure == {"error": {"code": "service_unavailable", "message": "Telemetry data is temporarily unavailable."}}, (code, failure)
    finally:
        docker("start", f"{PROJECT}-postgres-1")
    for _ in range(60):
        try:
            recovered_code, after = history()
            if recovered_code == 200:
                break
        except (OSError, ValueError):
            pass
        time.sleep(0.5)
    assert recovered_code == 200 and any(row["event_id"] == m["event_id"] for row in after["items"])
    assert counts(m["event_id"]) == before_counts == "1|1"
    return dict(id=m["event_id"], observer=observer, counts=before_counts, trace=trace,
                outage_status=code, outage_body=failure, recovered_status=recovered_code,
                recovered_event_id=m["event_id"])


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    # Save completed observations even if a later test fails.
    for label, test in (("F-01", test_f01), ("F-02", test_f02), ("F-03", test_f03), ("F-04", test_f04)):
        original = test()
        extra = [original["id"]] if label == "F-03" else []
        reset_result = reset(extra)
        replay = test()
        if label == "F-03":
            extra.append(replay["id"])
        reset_final = reset(extra)
        result = dict(case=label, run_id=RUN, observed_at=datetime.now(timezone.utc).isoformat(),
                      initial=original, scoped_reset=reset_result, rerun=replay, final_reset=reset_final)
        events.append(result)
        OUT.write_text(json.dumps(dict(cases=events), indent=2) + "\n", encoding="utf-8")
        print(label, "initial + scoped reset + rerun passed", flush=True)
    print("Results:", OUT, flush=True)


if __name__ == "__main__":
    main()
