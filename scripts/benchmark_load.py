#!/usr/bin/env python3
"""
Load benchmark for an InkScriptio installation.

Three independent scenarios:

  queue   N recordings uploaded at once through API v1: queue wait, processing
          time, throughput, failed jobs
  live    N simultaneous live transcriptions over WebSocket: delay of the text
          behind the speech
  web     N simulated browser users: response times and errors

Standalone script - no Django. `queue` and `web` need only Python 3.9+; `live`
also needs `pip install websockets` and ffmpeg on the machine it runs on.

Secrets never go on the command line:
  INK_API_KEYS     one API key or several separated by commas (scope: upload)
  --accounts FILE  one "username:password" per line, local accounts

Usage:
    python3 scripts/benchmark_load.py queue --url http://localhost:8000 --audio a.wav --jobs 5
    python3 scripts/benchmark_load.py live --url http://localhost:8000 --audio a.wav \\
        --accounts accounts.txt --sessions 1 2 3 --model large-v3
    python3 scripts/benchmark_load.py web --url http://localhost:8000 \\
        --accounts accounts.txt --users 10 50 100

Use test accounts: the runs create real transcriptions and audit events. A
server other than localhost has to be confirmed with --allow-remote.
"""

import argparse
import asyncio
import http.client
import http.cookiejar
import itertools
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

LOCAL_HOSTS = {'localhost', '127.0.0.1', '::1'}
USER_AGENT = 'inkscriptio-load-benchmark'

# Limits enforced by the application (core/api_v1/jobs.py, settings.py)
API_UPLOADS_PER_HOUR = 20
API_POLLS_PER_MINUTE = 120
LOGINS_PER_MINUTE = 5

LIVE_CHUNK_SECONDS = 0.25   # same as MediaRecorder in the browser
LIVE_STAGGER_SECONDS = 2
LIVE_CLOSE_REASONS = {
    4001: 'not signed in',
    4003: 'live transcription is disabled or the model is not allowed',
    4004: 'max_concurrent_live_sessions reached',
    4005: 'the account already has an active session',
}

UUID_RE = re.compile(
    r'/transcriptions/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/')
CSRF_RE = re.compile(r'name="csrfmiddlewaretoken" value="([^"]+)"')


class BenchmarkError(Exception):
    """A problem that makes the run impossible; printed without a traceback."""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def percentile(values, pct):
    """Nearest-rank percentile; None for an empty list."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


def fmt(value, digits=1):
    return '-' if value is None else f'{value:.{digits}f}'


def print_table(headers, rows):
    """Markdown table, ready to paste into the documentation."""
    print('| ' + ' | '.join(headers) + ' |')
    print('|' + '---|' * len(headers))
    for row in rows:
        print('| ' + ' | '.join(str(cell) for cell in row) + ' |')
    print()


def audio_duration(path):
    """Length in seconds from ffprobe, None when it cannot be read."""
    if not shutil.which('ffprobe'):
        return None
    result = subprocess.run(
        ['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
         '-of', 'csv=p=0', path],
        capture_output=True, text=True)
    try:
        return float(result.stdout.strip())
    except ValueError:
        return None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Redirects are returned, not followed: a key must not travel elsewhere."""

    def redirect_request(self, *args, **kwargs):
        return None


def http_request(opener, url, data=None, headers=None, timeout=60):
    """Return (status, headers, body). Status 0 = no HTTP answer at all."""
    request = urllib.request.Request(
        url, data=data, headers={'User-Agent': USER_AGENT, **(headers or {})})
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as error:
        try:
            return error.code, error.headers, error.read()
        except (OSError, http.client.HTTPException):
            return error.code, error.headers, b''
    except (OSError, http.client.HTTPException) as error:
        return 0, {}, str(error).encode()


def api_error(status, body):
    """Short text of a failed API answer; an HTML error page is left out."""
    try:
        return f"HTTP {status}: {json.loads(body)['error']}"
    except (ValueError, KeyError, TypeError):
        return 'no answer: ' + body.decode('utf-8', 'replace') if status == 0 else f'HTTP {status}'


def retry_after(headers, default):
    try:
        return max(1.0, float(headers.get('Retry-After', default)))
    except (TypeError, ValueError):
        return default


class GpuSampler:
    """Samples memory and utilization of GPU 0 (the whole card) with nvidia-smi.

    target: 'local' or an SSH host on which nvidia-smi runs.
    """

    def __init__(self, target):
        self.target = target
        self.samples = []
        self.process = None

    def __enter__(self):
        if self.target:
            command = ['nvidia-smi', '-i', '0', '--query-gpu=memory.used,utilization.gpu',
                       '--format=csv,noheader,nounits', '-l', '1']
            if self.target != 'local':
                command = ['ssh', '-o', 'BatchMode=yes', '--', self.target, ' '.join(command)]
            try:
                self.process = subprocess.Popen(
                    command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL, text=True)
            except OSError as error:
                raise BenchmarkError(f'Cannot start GPU sampling: {error}')
            threading.Thread(target=self._read, daemon=True).start()
        return self

    def _read(self):
        for line in self.process.stdout:
            try:
                memory, load = (float(part) for part in line.split(','))
            except ValueError:
                continue
            self.samples.append((memory, load))

    def __exit__(self, *exc):
        if self.process:
            self.process.terminate()
            self.process.wait()

    def summary(self):
        if not self.target:
            return None
        if not self.samples:
            print('WARNING: no GPU samples were collected.\n')
            return None
        memory = [sample[0] for sample in self.samples]
        load = [sample[1] for sample in self.samples]
        result = {
            'peak_memory_mib': max(memory),
            'idle_memory_mib': memory[0],
            'mean_utilization_pct': sum(load) / len(load),
        }
        print(f"GPU: peak {result['peak_memory_mib'] / 1024:.1f} GiB "
              f"(at start {result['idle_memory_mib'] / 1024:.1f} GiB), "
              f"mean utilization {result['mean_utilization_pct']:.0f} %. "
              'Whole card, other software included.\n')
        return result


# ---------------------------------------------------------------------------
# Signed-in web sessions (live, web)
# ---------------------------------------------------------------------------

def read_accounts(path):
    accounts = []
    try:
        with open(path, encoding='utf-8') as handle:
            for line in handle:
                line = line.strip()
                if line and not line.startswith('#'):
                    username, separator, password = line.partition(':')
                    if not separator:
                        raise BenchmarkError(
                            f'{path}: every line must be "username:password"')
                    accounts.append((username, password))
    except OSError as error:
        raise BenchmarkError(f'Cannot read the accounts file: {error}')
    if not accounts:
        raise BenchmarkError(f'{path} contains no accounts')
    return accounts


def sign_in(base_url, username, password):
    """Return the Cookie header of a signed-in session."""
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(
        NoRedirect, urllib.request.HTTPCookieProcessor(jar))
    url = f'{base_url}/en/accounts/login/'
    status, _headers, body = http_request(opener, url)
    token = CSRF_RE.search(body.decode('utf-8', 'replace'))
    if status != 200 or not token:
        raise BenchmarkError(f'The sign-in page answered {status or body.decode()}')
    form = urllib.parse.urlencode({
        'csrfmiddlewaretoken': token.group(1),
        'username': username, 'password': password,
    }).encode()
    status, _headers, _body = http_request(opener, url, form, {'Referer': url})
    cookies = {cookie.name: cookie.value for cookie in jar}
    if status != 302 or 'sessionid' not in cookies:
        reason = 'sign-in rate limit' if status in (403, 429) else 'wrong password?'
        raise BenchmarkError(f'Sign-in of "{username}" failed (HTTP {status}, {reason})')
    return '; '.join(f'{name}={value}' for name, value in cookies.items())


def sign_in_all(base_url, accounts):
    """Sign in one account after another, within the limit of sign-ins per minute."""
    cookies = []
    for index, (username, password) in enumerate(accounts):
        if index and index % LOGINS_PER_MINUTE == 0:
            print(f'  waiting 61 s ({LOGINS_PER_MINUTE} sign-ins per minute allowed)')
            time.sleep(61)
        cookies.append(sign_in(base_url, username, password))
    return cookies


# ---------------------------------------------------------------------------
# Scenario: queue
# ---------------------------------------------------------------------------

def multipart_body(fields, filename, audio):
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"'
                     f'\r\n\r\n{value}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="audio"; '
                 f'filename="{filename}"\r\nContent-Type: application/octet-stream'
                 '\r\n\r\n'.encode())
    parts.append(audio)
    parts.append(f'\r\n--{boundary}--\r\n'.encode())
    # A list, not one string: the parallel uploads share one copy of the audio.
    return parts, {'Content-Type': f'multipart/form-data; boundary={boundary}',
                   'Content-Length': str(sum(map(len, parts)))}


def upload_job(opener, args, key, audio, run_id, index, started):
    """Upload one recording; returns the job record."""
    job = {'index': index, 'key': key, 'id': None, 'status': None, 'error': None,
           'uploaded': None, 'processing': None, 'finished': None}
    meta = json.dumps({
        'device_id': 'load-benchmark', 'recording_id': f'{run_id}-{index}',
        'title': f'load-benchmark-{run_id}-{index}', 'language': args.language,
        'notify_on_completion': False, 'delete_after_transcription': True,
    })
    extension = os.path.splitext(args.audio)[1] or '.wav'
    body, body_headers = multipart_body({'meta': meta}, f'audio{extension}', audio)
    upload_started = time.monotonic()
    status, _headers, answer = http_request(
        opener, f'{args.url}/api/v1/recordings', body,
        {'Authorization': f'Bearer {key}', **body_headers}, timeout=900)
    job['uploaded'] = time.monotonic() - started
    job['upload_s'] = time.monotonic() - upload_started
    try:
        job['id'] = json.loads(answer).get('job_id')
    except (ValueError, AttributeError):
        pass
    if status not in (200, 201, 202) or not job['id']:
        job['status'] = 'rejected'
        job['error'] = api_error(status, answer)
    return job


def poll_jobs(opener, args, jobs, started):
    """Poll until every job ends or the timeout passes."""
    # All keys may belong to one user and the limit is per user, so stay below
    # it as if they did.
    pause = 60 / (API_POLLS_PER_MINUTE * 0.8)
    deadline = time.monotonic() + args.timeout * 60
    while time.monotonic() < deadline:
        waiting = [job for job in jobs if job['status'] not in ('done', 'error', 'rejected')]
        if not waiting:
            return
        for job in waiting:
            status, headers, body = http_request(
                opener, f"{args.url}/api/v1/jobs/{job['id']}?fields=status",
                headers={'Authorization': f"Bearer {job['key']}"})
            now = time.monotonic() - started
            if status == 200:
                payload = json.loads(body)
                if payload['status'] != job['status']:
                    job['status'] = payload['status']
                    print(f"  {now:7.1f} s  job {job['index']}: {job['status']}")
                # A short job can end between two polls; its split stays unknown.
                if job['status'] == 'processing' and job['processing'] is None:
                    job['processing'] = now
                if job['status'] in ('done', 'error'):
                    job['finished'] = now
                    job['error'] = payload.get('error')
            elif status == 429:
                time.sleep(retry_after(headers, 10))
            elif status in (401, 403, 404):
                job['status'], job['error'] = 'error', f'HTTP {status} while polling'
            # Anything else (5xx, timeout) is temporary: ask again in the next round.
            time.sleep(pause)
    for job in jobs:
        if job['status'] not in ('done', 'error', 'rejected'):
            job['status'], job['error'] = 'timeout', f'not finished in {args.timeout} min'


def summarize_queue(jobs, duration):
    """Numbers of one queue run. Times in seconds."""
    done = [job for job in jobs if job['status'] == 'done']
    totals = [job['finished'] - job['uploaded'] for job in done]
    split = [job for job in done if job['processing'] is not None]
    waits = [job['processing'] - job['uploaded'] for job in split]
    work = [job['finished'] - job['processing'] for job in split]
    result = {
        'jobs': len(jobs), 'done': len(done), 'failed': len(jobs) - len(done),
        'wait_median_s': percentile(waits, 50), 'wait_max_s': max(waits, default=None),
        'processing_median_s': percentile(work, 50),
        'total_median_s': percentile(totals, 50), 'total_max_s': max(totals, default=None),
        'makespan_s': None, 'audio_hours_per_hour': None,
    }
    if done:
        result['makespan_s'] = (max(job['finished'] for job in done)
                                - min(job['uploaded'] for job in jobs))
        if duration and result['makespan_s'] > 0:
            result['audio_hours_per_hour'] = duration * len(done) / result['makespan_s']
    return result


def run_queue(args):
    keys = [key.strip() for key in os.environ.get('INK_API_KEYS', '').split(',') if key.strip()]
    if not keys:
        raise BenchmarkError('Set INK_API_KEYS to an API key with the upload scope')
    if args.jobs > API_UPLOADS_PER_HOUR * len(keys):
        raise BenchmarkError(
            f'{args.jobs} jobs need more keys: a user may upload {API_UPLOADS_PER_HOUR} '
            'recordings per hour through the API. Use keys of several users.')
    duration = audio_duration(args.audio)
    with open(args.audio, 'rb') as handle:
        audio = handle.read()
    opener = urllib.request.build_opener(NoRedirect)
    for number, key in enumerate(keys, 1):
        status, _headers, body = http_request(
            opener, f'{args.url}/api/v1/me', headers={'Authorization': f'Bearer {key}'})
        if status != 200:
            raise BenchmarkError(f'API key no. {number}: {api_error(status, body)}')

    run_id = uuid.uuid4().hex[:8]
    print(f'Queue: {args.jobs} x {os.path.basename(args.audio)} '
          f'({fmt(duration, 0)} s each), run {run_id}')
    print('The model is the default of the account that owns the key.\n')
    jobs = []
    started = time.monotonic()
    with GpuSampler(args.gpu) as gpu:
        threads = []
        for index, key in zip(range(1, args.jobs + 1), itertools.cycle(keys)):
            thread = threading.Thread(target=lambda i=index, k=key: jobs.append(
                upload_job(opener, args, k, audio, run_id, i, started)))
            thread.start()
            threads.append(thread)
        for thread in threads:
            thread.join()
        jobs.sort(key=lambda job: job['index'])
        poll_jobs(opener, args, jobs, started)

    print()
    print_table(
        ['Job', 'Upload s', 'Wait s', 'Processing s', 'Upload to transcript s', 'Result'],
        [[job['index'], fmt(job['upload_s']),
          fmt(job['processing'] - job['uploaded'] if job['processing'] is not None else None),
          fmt(job['finished'] - job['processing']
              if None not in (job['finished'], job['processing']) else None),
          fmt(job['finished'] - job['uploaded'] if job['finished'] is not None else None),
          job['status'] + (f" ({job['error']})" if job['error'] else '')] for job in jobs])
    result = summarize_queue(jobs, duration)
    print(f"Done {result['done']} of {result['jobs']}, all finished after "
          f"{fmt(result['makespan_s'], 0)} s. Throughput "
          f"{fmt(result['audio_hours_per_hour'])} h of audio per hour.")
    print('Times are accurate to the polling interval '
          f'(up to {args.jobs * 60 / (API_POLLS_PER_MINUTE * 0.8):.0f} s here).\n')
    for job in jobs:
        del job['key']
    return {'audio_seconds': duration, 'summary': result, 'jobs': jobs,
            'gpu': gpu.summary()}, result['failed'] == 0


# ---------------------------------------------------------------------------
# Scenario: live
# ---------------------------------------------------------------------------

def encode_webm(path, seconds, target):
    """WebM/Opus at a constant bitrate, like MediaRecorder; returns its chunks."""
    result = subprocess.run(
        ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', path,
         '-t', str(seconds), '-vn', '-ac', '1', '-c:a', 'libopus', '-b:a', '48k',
         '-vbr', 'off', '-cluster_time_limit', '250', target],
        capture_output=True, text=True)
    if result.returncode:
        raise BenchmarkError(f'ffmpeg failed: {result.stderr.strip()[:300]}')
    with open(target, 'rb') as handle:
        data = handle.read()
    length = audio_duration(target)
    if not length:
        raise BenchmarkError('Cannot read the length of the encoded audio (ffprobe)')
    # Constant bitrate: equal parts of the file are equal parts of the time.
    size = max(1, math.ceil(len(data) / (length / LIVE_CHUNK_SECONDS)))
    return [data[i:i + size] for i in range(0, len(data), size)], length


async def live_session(args, cookie, chunks, number):
    """One live transcription in real time."""
    import websockets

    session = {'session': number, 'start_s': None, 'delays': [], 'drain_s': None,
               'error': None}
    parts = urllib.parse.urlsplit(args.url)
    scheme = 'wss' if parts.scheme == 'https' else 'ws'
    # The server counts active sessions when a browser connects; people do not
    # press the button in the same millisecond either.
    await asyncio.sleep((number - 1) * LIVE_STAGGER_SECONDS)
    try:
        async with websockets.connect(
                f'{scheme}://{parts.netloc}/ws/live-transcription/', origin=args.url,
                additional_headers={'Cookie': cookie}, user_agent_header=USER_AGENT,
                open_timeout=30, ping_timeout=None, max_queue=None) as socket:
            opened = time.monotonic()
            await socket.send(json.dumps({
                'type': 'start', 'mode': 'live', 'strategy': 'local_secure',
                'model': args.model, 'language': args.language}))
            ready, stopped = asyncio.Event(), asyncio.Event()
            speech_started = None

            async def receive():
                try:
                    async for message in socket:
                        event = json.loads(message)
                        kind = event.get('type')
                        if kind == 'session_started':
                            session['start_s'] = time.monotonic() - opened
                            ready.set()
                        elif kind == 'transcript_final' and speech_started is not None:
                            session['delays'].append(
                                time.monotonic() - speech_started - event['end'])
                        elif kind == 'error':
                            session['error'] = event.get('message')
                            if not event.get('recoverable', True):
                                break
                        elif kind == 'session_stopped':
                            stopped.set()
                            return
                except websockets.ConnectionClosed as closed:
                    code = closed.rcvd.code if closed.rcvd else None
                    session['error'] = LIVE_CLOSE_REASONS.get(code, f'connection closed ({code})')
                finally:
                    session['error'] = session['error'] or (
                        None if stopped.is_set() else 'connection ended early')
                    ready.set()
                    stopped.set()

            receiver = asyncio.create_task(receive())
            try:
                await asyncio.wait_for(ready.wait(), 120)
                speech_started = time.monotonic()
                for index, chunk in enumerate(chunks):
                    # A chunk exists only after it has been recorded.
                    due = speech_started + (index + 1) * LIVE_CHUNK_SECONDS
                    await asyncio.sleep(max(0, due - time.monotonic()))
                    if stopped.is_set():
                        break
                    await socket.send(chunk)
            finally:
                # Always say stop: a session that only disconnects stays "active"
                # on the server and blocks the account and a live slot.
                if not stopped.is_set():
                    stop_sent = time.monotonic()
                    await socket.send(json.dumps({'type': 'stop'}))
                    await asyncio.wait_for(stopped.wait(), args.drain_timeout)
                    session['drain_s'] = time.monotonic() - stop_sent
                receiver.cancel()
    except websockets.InvalidStatus as error:
        session['error'] = (
            f'refused with HTTP {error.response.status_code}: live transcription is off, '
            'max_concurrent_live_sessions is reached, the account has an active session '
            'or is not signed in')
    except asyncio.TimeoutError:
        session['error'] = session['error'] or 'the server did not answer in time'
    except (OSError, websockets.WebSocketException) as error:
        session['error'] = session['error'] or str(error) or type(error).__name__
    return session


def run_live(args):
    try:
        import websockets  # noqa: F401
        from websockets import InvalidStatus  # noqa: F401  (websockets 13+)
    except ImportError:
        raise BenchmarkError('The live scenario needs: pip install "websockets>=14"')
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        raise BenchmarkError('The live scenario needs ffmpeg and ffprobe')
    accounts = read_accounts(args.accounts)
    most = max(args.sessions)
    if len(accounts) < most:
        raise BenchmarkError(
            f'{most} sessions need {most} accounts, an account can have one live session')
    with tempfile.TemporaryDirectory() as folder:
        chunks, length = encode_webm(args.audio, args.duration,
                                     os.path.join(folder, 'audio.webm'))
    cookies = sign_in_all(args.url, accounts[:most])

    steps, ok = [], True
    for count in args.sessions:
        print(f'Live: {count} session(s), {length:.0f} s of speech, model {args.model} ...')

        async def run_step():
            return await asyncio.gather(*(
                live_session(args, cookies[i], chunks, i + 1) for i in range(count)))

        with GpuSampler(args.gpu) as gpu:
            sessions = asyncio.run(run_step())
        for session in sessions:
            if session['error']:
                ok = False
                print(f"  session {session['session']}: {session['error']}")
            elif not session['delays']:
                ok = False
                session['error'] = 'no text came back'
                print(f"  session {session['session']}: no text came back")
        steps.append({'sessions': count, 'results': sessions, 'gpu': gpu.summary()})

    rows = []
    for step in steps:
        delays = [delay for session in step['results'] for delay in session['delays']]
        drains = [s['drain_s'] for s in step['results'] if s['drain_s'] is not None]
        starts = [s['start_s'] for s in step['results'] if s['start_s'] is not None]
        step['summary'] = {
            'segments': len(delays), 'start_max_s': max(starts, default=None),
            'delay_median_s': percentile(delays, 50), 'delay_p95_s': percentile(delays, 95),
            'delay_max_s': max(delays, default=None), 'drain_max_s': max(drains, default=None),
            'failed': sum(1 for session in step['results'] if session['error'])}
        numbers = step['summary']
        rows.append([step['sessions'], numbers['segments'], fmt(numbers['start_max_s']),
                     fmt(numbers['delay_median_s']), fmt(numbers['delay_p95_s']),
                     fmt(numbers['delay_max_s']), fmt(numbers['drain_max_s']),
                     numbers['failed']])
    print()
    print_table(['Sessions', 'Segments', 'Start s', 'Delay median s', 'Delay p95 s',
                 'Delay max s', 'Finish after stop s', 'Failed'], rows)
    print('Delay = how long after the end of a sentence (and the short pause that closes it) '
          'its\ntext arrives. A delay that grows during the run means the server cannot keep '
          'up.\nThe first run may include loading the model.\n')
    return {'model': args.model, 'audio_seconds': length, 'steps': steps}, ok


# ---------------------------------------------------------------------------
# Scenario: web
# ---------------------------------------------------------------------------

class WebStats:
    def __init__(self):
        self.lock = threading.Lock()
        self.requests = []   # (page, seconds, status)

    def add(self, page, seconds, status):
        with self.lock:
            self.requests.append((page, seconds, status))


def web_user(base_url, cookie, transcriptions, stats, stop, delay, think):
    """A person who opens pages; while a detail is open, its status is polled."""
    opener = urllib.request.build_opener(NoRedirect)

    def get(page, path):
        started = time.monotonic()
        status, _headers, _body = http_request(
            opener, base_url + path, headers={'Cookie': cookie}, timeout=60)
        stats.add(page, time.monotonic() - started, status)

    if stop.wait(delay):
        return
    while not stop.is_set():
        page = random.choices(['dashboard', 'list', 'detail'], [3, 3, 4])[0]
        if page == 'detail' and transcriptions:
            pk = random.choice(transcriptions)
            get('detail', f'/en/transcriptions/{pk}/')
            for _ in range(3):
                if stop.wait(2):   # hx-trigger="every 2s"
                    return
                get('status', f'/en/transcriptions/{pk}/status/')
        elif page == 'list':
            get('list', '/en/transcriptions/')
        else:
            get('dashboard', '/en/')
        stop.wait(random.uniform(0.5, 1.5) * think)


def summarize_web(requests, seconds):
    """Rows per page plus 'all'. Rate-limited answers are counted separately."""
    result = {}
    pages = sorted({request[0] for request in requests})
    for page in pages + ['all']:
        chosen = [r for r in requests if page in ('all', r[0])]
        times = [r[1] for r in chosen if r[2] == 200]
        limited = sum(1 for r in chosen if r[2] == 429)
        result[page] = {
            'requests': len(chosen), 'per_second': len(chosen) / seconds,
            'median_ms': _ms(percentile(times, 50)), 'p95_ms': _ms(percentile(times, 95)),
            'p99_ms': _ms(percentile(times, 99)), 'max_ms': _ms(max(times, default=None)),
            'rate_limited': limited,
            'errors': len(chosen) - len(times) - limited,
        }
    return result


def _ms(seconds):
    return None if seconds is None else seconds * 1000


def run_web(args):
    accounts = read_accounts(args.accounts)
    cookies = sign_in_all(args.url, accounts)
    opener = urllib.request.build_opener(NoRedirect)
    owned = []
    for (username, _password), cookie in zip(accounts, cookies):
        status, _headers, body = http_request(
            opener, f'{args.url}/en/transcriptions/', headers={'Cookie': cookie})
        if status != 200:
            raise BenchmarkError(f'The list of "{username}" answered HTTP {status}')
        owned.append(sorted(set(UUID_RE.findall(body.decode('utf-8', 'replace')))))
    print(f'Web: {len(accounts)} account(s), {sum(map(len, owned))} transcriptions on '
          'their first pages')
    if not all(owned):
        print('WARNING: an account without transcriptions opens only the dashboard and the list.')
    print()

    steps, ok = [], True
    for count in args.users:
        stats, stop = WebStats(), threading.Event()
        ramp = min(10.0, args.duration / 4)
        threads = [threading.Thread(target=web_user, daemon=True, args=(
            args.url, cookies[i % len(cookies)], owned[i % len(cookies)], stats, stop,
            ramp * i / count, args.think)) for i in range(count)]
        print(f'{count} users, {args.duration} s ...')
        started = time.monotonic()
        for thread in threads:
            thread.start()
        time.sleep(args.duration)
        stop.set()
        for thread in threads:
            thread.join(90)
        # Real length: requests that were running at the end are counted too.
        summary = summarize_web(stats.requests, time.monotonic() - started)
        statuses = {}
        for _page, _seconds, status in stats.requests:
            statuses[str(status)] = statuses.get(str(status), 0) + 1
        steps.append({'users': count, 'summary': summary, 'statuses': statuses})
        ok = ok and summary['all']['errors'] == 0
        print_table(
            ['Page', 'Requests', 'Requests/s', 'Median ms', 'p95 ms', 'p99 ms', 'Max ms',
             'Rate limited', 'Errors'],
            [[page, row['requests'], fmt(row['per_second']), fmt(row['median_ms'], 0),
              fmt(row['p95_ms'], 0), fmt(row['p99_ms'], 0), fmt(row['max_ms'], 0),
              row['rate_limited'], row['errors']] for page, row in summary.items()])
        if summary['all']['errors']:
            print(f'HTTP statuses: {statuses} (0 = no answer)\n')
    return {'accounts': len(accounts), 'duration_s': args.duration, 'steps': steps}, ok


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def positive_int(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError('must be at least 1')
    return value


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--url', required=True, help='address of the application')
    common.add_argument('--allow-remote', action='store_true',
                        help='confirm a run against a server other than localhost')
    common.add_argument('--json', metavar='FILE',
                        help='also write the results as JSON (without address and secrets)')
    media = argparse.ArgumentParser(add_help=False)
    media.add_argument('--audio', required=True, help='recording with speech')
    media.add_argument('--language', default='cs', help='language of the recording (cs)')
    media.add_argument('--gpu', metavar='local|SSH_HOST',
                       help='sample GPU memory with nvidia-smi, here or over SSH')

    parser = argparse.ArgumentParser(
        description='Load benchmark for an InkScriptio installation.')
    commands = parser.add_subparsers(dest='scenario', required=True)

    queue = commands.add_parser('queue', parents=[common, media],
                                help='recordings uploaded at once through the API')
    queue.add_argument('--jobs', type=positive_int, default=5)
    queue.add_argument('--timeout', type=positive_int, default=180, metavar='MINUTES')

    live = commands.add_parser('live', parents=[common, media],
                               help='simultaneous live transcriptions')
    live.add_argument('--accounts', required=True, metavar='FILE')
    live.add_argument('--sessions', type=positive_int, nargs='+', default=[1, 2, 3])
    live.add_argument('--model', default='large-v3')
    live.add_argument('--duration', type=positive_int, default=120, metavar='SECONDS',
                      help='length of speech to stream (120)')
    live.add_argument('--drain-timeout', type=positive_int, default=300, metavar='SECONDS',
                      help='longest wait for the remaining text after stop (300)')

    web = commands.add_parser('web', parents=[common], help='simulated browser users')
    web.add_argument('--accounts', required=True, metavar='FILE')
    web.add_argument('--users', type=positive_int, nargs='+', default=[10, 50, 100])
    web.add_argument('--duration', type=positive_int, default=60, metavar='SECONDS')
    web.add_argument('--think', type=float, default=4.0, metavar='SECONDS',
                     help='average pause between pages (4)')
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    args.url = args.url.rstrip('/')
    parts = urllib.parse.urlsplit(args.url)
    try:
        if parts.scheme not in ('http', 'https') or not parts.hostname:
            raise BenchmarkError('--url must start with http:// or https://')
        if parts.path:
            raise BenchmarkError('--url must not contain a path')
        if parts.hostname not in LOCAL_HOSTS and not args.allow_remote:
            raise BenchmarkError(
                'This is not localhost. The run loads the server and creates real data; '
                'repeat with --allow-remote if you operate it and nobody needs it now.')
        if getattr(args, 'audio', None) and not os.path.isfile(args.audio):
            raise BenchmarkError(f'File not found: {args.audio}')
        run = {'queue': run_queue, 'live': run_live, 'web': run_web}[args.scenario]
        started = time.strftime('%Y-%m-%dT%H:%M:%S%z')
        result, ok = run(args)
    except BenchmarkError as error:
        print(f'ERROR: {error}', file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print('\nInterrupted. Uploaded jobs keep running on the server.', file=sys.stderr)
        return 130
    if args.json:
        with open(args.json, 'w', encoding='utf-8') as handle:
            json.dump({'scenario': args.scenario, 'started': started, **result},
                      handle, indent=2)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
