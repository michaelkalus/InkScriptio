#!/usr/bin/env python
"""Wait until every database migration is applied, then exit 0.

Used by containers that do not migrate themselves (RUN_MIGRATIONS=false in
docker/entrypoint.sh) and by the native macOS worker: only the web container
runs `migrate`, everyone else waits here for it.

Each probe is `manage.py migrate --check` in a child process with its own time
limit, so a probe stuck on a database lock cannot outlive the overall limit.
The limit is wall-clock time: MIGRATION_WAIT_SECONDS (default 900). On time-out
the output of the last probe is printed and the script exits 1.

Usage: python scripts/wait_for_migrations.py [path/to/manage.py]
"""
import os
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_WAIT_SECONDS = 900
PROBE_TIMEOUT_SECONDS = 60
INTERVAL_SECONDS = 5


def wait_limit(raw):
    """MIGRATION_WAIT_SECONDS as a positive integer; anything else falls back to the default."""
    if raw is None or raw == '':
        return DEFAULT_WAIT_SECONDS
    try:
        value = int(raw)
    except ValueError:
        value = 0
    if value <= 0:
        print(f"WARNING: MIGRATION_WAIT_SECONDS={raw!r} is not a positive number of seconds, "
              f"using {DEFAULT_WAIT_SECONDS}", flush=True)
        return DEFAULT_WAIT_SECONDS
    return value


def probe(manage_py, timeout):
    """(applied, output) of one `migrate --check` run."""
    try:
        done = subprocess.run(
            [sys.executable, str(manage_py), 'migrate', '--check'],
            capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return False, f'migrate --check did not answer within {timeout}s'
    return done.returncode == 0, (done.stdout + done.stderr).strip()


def wait(manage_py, limit, probe=probe, clock=time.monotonic, sleep=time.sleep):
    deadline = clock() + limit
    print('Waiting for database migrations (applied by the web container)...', flush=True)
    while True:
        remaining = deadline - clock()
        applied, output = probe(manage_py, max(1, min(PROBE_TIMEOUT_SECONDS, int(remaining) + 1)))
        if applied:
            print('Database migrations are applied.', flush=True)
            return 0
        remaining = deadline - clock()
        if remaining <= 0:
            print(f'ERROR: migrations still not applied after {limit}s - is the web container running?',
                  flush=True)
            if output:
                print('Last check said:', flush=True)
                print('\n'.join(output.splitlines()[-15:]), flush=True)
            return 1
        sleep(min(INTERVAL_SECONDS, remaining))


def main(argv):
    manage_py = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent.parent / 'manage.py'
    return wait(manage_py, wait_limit(os.environ.get('MIGRATION_WAIT_SECONDS')))


if __name__ == '__main__':
    sys.exit(main(sys.argv))
