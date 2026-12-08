#!/usr/bin/env bash
# Start a throwaway local InkScriptio instance for scripts/manual_walkthrough.py.
#
# It runs straight from this checkout with SQLite, a fresh database, the small
# Whisper "base" model on the CPU and one Celery worker for all queues. Nothing
# is installed system-wide. The database, the Whisper model and the logs of the
# two processes live in <state-dir>; uploaded recordings go to media/ and the
# manual build to static/user_manual in this checkout (both git-ignored).
#
# Needs: a Python environment with requirements-ci.txt plus faster-whisper,
# mkdocs with the manual plugins, ffmpeg, and Redis on localhost (database 9
# is used and emptied). Summaries need Ollama with the model in OLLAMA_MODEL.
#
# Usage:
#   scripts/walkthrough_instance.sh start <state-dir>   # prints URL and users
#   scripts/walkthrough_instance.sh stop  <state-dir>
#
# Environment: PYTHON (default python3), MKDOCS (default mkdocs),
# PORT (default 8137), OLLAMA_MODEL (default qwen3:8b), WALKTHROUGH_PASSWORD.
set -euo pipefail

ACTION="${1:?usage: walkthrough_instance.sh start|stop <state-dir>}"
STATE="${2:?usage: walkthrough_instance.sh start|stop <state-dir>}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${PYTHON:-python3}"
MKDOCS="${MKDOCS:-mkdocs}"
PORT="${PORT:-8137}"
PASSWORD="${WALKTHROUGH_PASSWORD:-Manual-Test-2026}"

stop_instance() {
  for name in web worker; do
    if [ -f "$STATE/$name.pid" ]; then
      kill "$(cat "$STATE/$name.pid")" 2>/dev/null || true
      rm -f "$STATE/$name.pid"
    fi
  done
}

if [ "$ACTION" = "stop" ]; then
  stop_instance
  echo "Stopped. State left in $STATE; the next start creates a fresh database."
  exit 0
fi

mkdir -p "$STATE"
STATE="$(cd "$STATE" && pwd)"
stop_instance
rm -f "$STATE/db.sqlite3"

export DEBUG=True
export SECRET_KEY=walkthrough-instance-not-a-real-key
export DB_ENGINE=django.db.backends.sqlite3
export DB_NAME="$STATE/db.sqlite3"
export CELERY_BROKER_URL=redis://localhost:6379/9
export CELERY_RESULT_BACKEND=redis://localhost:6379/9
export WHISPER_DEVICE=cpu
export WHISPER_COMPUTE=int8
export WHISPER_MODELS_DIR="$STATE/models/whisper"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://localhost:11434/v1}"
export OLLAMA_MODEL="${OLLAMA_MODEL:-qwen3:8b}"
export SITE_URL="http://127.0.0.1:$PORT"
export ALLOWED_HOSTS=localhost,127.0.0.1
export NO_MKDOCS_2_WARNING=1
# macOS: the Celery worker forks after Objective-C libraries are loaded
export OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES

cd "$ROOT"
redis-cli -n 9 flushdb >/dev/null
"$PYTHON" manage.py migrate -v 0
"$PYTHON" manage.py compilemessages --ignore=.venv >/dev/null
( cd user_manual && "$MKDOCS" build -q --strict )
"$PYTHON" manage.py collectstatic --noinput -v 0
"$PYTHON" scripts/download_models.py base >/dev/null

WALKTHROUGH_PASSWORD="$PASSWORD" "$PYTHON" manage.py shell -c "
import os
from django.contrib.auth.models import User
password = os.environ['WALKTHROUGH_PASSWORD']
admin = User.objects.create_superuser('admin', 'admin@example.com', password)
for username, first, last, language in (('jana', 'Jana', 'Novakova', 'cs'), ('emma', 'Emma', 'Clarke', 'en')):
    user = User.objects.create_user(username, username + '@example.com', password, first_name=first, last_name=last)
    user.profile.language = language
    user.profile.save()
"

nohup "$PYTHON" manage.py runserver "127.0.0.1:$PORT" --noreload > "$STATE/web.log" 2>&1 &
echo $! > "$STATE/web.pid"
nohup "$PYTHON" -m celery -A inkscriptio worker -Q celery,local_queue,summary_queue \
  --concurrency=1 -P solo -l info -n walkthrough@%h > "$STATE/worker.log" 2>&1 &
echo $! > "$STATE/worker.pid"

for _ in $(seq 1 30); do
  if curl -s -o /dev/null "http://127.0.0.1:$PORT/"; then break; fi
  sleep 1
done

cat <<INFO
Instance: http://127.0.0.1:$PORT
Users:    admin (superuser), jana (Czech), emma (English); password: $PASSWORD
Logs:     $STATE/web.log, $STATE/worker.log
Stop:     scripts/walkthrough_instance.sh stop $STATE
INFO
