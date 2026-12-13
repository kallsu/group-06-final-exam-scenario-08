"""Reset the SQL data of ONE synthetic S08 run, leaving every other run untouched.

Default is a dry run: the deletes execute inside a transaction that is rolled
back, so the printed row counts are exact but nothing changes. Add --execute to
commit.

Examples (repository root):
  python tools/reset_run.py --run-id synthetic-run-01
  python tools/reset_run.py --run-id synthetic-run-01 --execute
  python tools/reset_run.py --run-id s08-f03 --event-id s08-failure-03 --execute
  python tools/reset_run.py --run-id r1 --database-url postgresql://u:p@host/db

Scope rules:
  * car_telemetry_events and car_raw_events are matched by run_id.
  * ingestion_trace_events has no run_id, so rows are matched by the event IDs of
    that run's raw rows plus any --event-id you pass. Use --event-id for rejected
    messages (F-03, S08-X21): they leave trace rows but no raw row.
  * Only SQL is reset. Restart the simulator/backend to clear in-memory command
    history, and stop any observer subscriber yourself.
"""
import argparse
import re
import subprocess
import sys

RUN_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
EVENT_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}")

# Values reach SQL only as psql variables (:'name'), never by string formatting.
SCRIPT = """\\set ON_ERROR_STOP on
BEGIN;
CREATE TEMP TABLE reset_scope ON COMMIT DROP AS
    SELECT event_id FROM car_raw_events WHERE run_id = :'run_id'
    UNION
    SELECT unnest(string_to_array(:'extra_ids', ','));
\\echo telemetry rows removed:
DELETE FROM car_telemetry_events WHERE run_id = :'run_id';
\\echo trace rows removed:
DELETE FROM ingestion_trace_events WHERE event_id IN (SELECT event_id FROM reset_scope);
\\echo raw rows removed:
DELETE FROM car_raw_events WHERE run_id = :'run_id';
{end};
"""


def validated(run_id, event_ids):
    if not RUN_ID.fullmatch(run_id):
        raise ValueError("run ID must be 1-128 letters, digits, underscores or hyphens")
    for item in event_ids:
        if not EVENT_ID.fullmatch(item):
            raise ValueError(f"unsafe event ID: {item!r}")
    return run_id, ",".join(sorted(set(event_ids)))


def build_script(execute):
    return SCRIPT.format(end="COMMIT" if execute else "ROLLBACK")


def psql_command(args, run_id, extra_ids):
    variables = ["-v", f"run_id={run_id}", "-v", f"extra_ids={extra_ids}"]
    if args.database_url:
        return ["psql", args.database_url, *variables, "-X"]
    compose = ["docker", "compose"] + (["-p", args.project] if args.project else [])
    return compose + ["exec", "-T", "postgres", "psql", "-U", "telemetry", "-d", "telemetry",
                      *variables, "-X"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--event-id", action="append", default=[], help="extra event ID to clear from trace rows")
    parser.add_argument("--project", help="Docker Compose project name (e.g. s08-replay)")
    parser.add_argument("--database-url", help="use a direct psql connection instead of Docker Compose")
    parser.add_argument("--execute", action="store_true", help="commit the deletes (default: dry run)")
    args = parser.parse_args(argv)
    try:
        run_id, extra = validated(args.run_id, args.event_id)
    except ValueError as exc:
        sys.exit(f"Refusing to run: {exc}")
    print(f"{'EXECUTE' if args.execute else 'DRY RUN (rolled back)'}: run {run_id}", flush=True)
    result = subprocess.run(psql_command(args, run_id, extra), input=build_script(args.execute), text=True)
    if result.returncode:
        sys.exit("Reset failed; the transaction was not committed.")


if __name__ == "__main__":
    main()
