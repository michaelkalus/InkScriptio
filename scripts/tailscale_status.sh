#!/bin/sh
# Status of the optional Tailscale sidecar (docker compose --profile tailscale).
#
# Usage: scripts/tailscale_status.sh [env-file]      (default: .env)
#
# Prints the state, the real tailnet address and what to fix. The address is
# read from the running sidecar, never built from the expected hostname.
# The auth key is never read or printed.
# Exit code: 0 = disabled, or connected with HTTPS and web reachable;
#            1 = anything else.

ROOT=$(cd "$(dirname "$0")/.." && pwd)
# Default: the .env next to docker-compose.yml. An explicit argument is
# resolved against the directory the script was called from.
if [ -n "$1" ]; then
  ENV_FILE="$1"
  case "$ENV_FILE" in
    /*) ;;
    *) ENV_FILE="$(pwd)/$ENV_FILE" ;;
  esac
else
  ENV_FILE="$ROOT/.env"
fi
cd "$ROOT" || exit 1

compose() {
  docker compose --profile tailscale "$@"
}

# Value of KEY=value from the env file: last occurrence, inline comment
# (" # ...") and quotes stripped, like docker compose reads it
env_value() {
  [ -f "$ENV_FILE" ] || return 0
  sed -n "s/^[[:space:]]*$1=//p" "$ENV_FILE" | tail -n 1 \
    | sed 's/[[:space:]][[:space:]]*#.*$//; s/[[:space:]]*$//' | tr -d "\"'\r"
}

WEB_PORT=$(env_value WEB_PORT)
WEB_BIND_IP=$(env_value WEB_BIND_IP)
case "$WEB_BIND_IP" in
  ""|0.0.0.0) LOCAL_HOST=localhost ;;
  *) LOCAL_HOST=$WEB_BIND_IP ;;
esac
echo_local() {
  echo "Local access:     http://${LOCAL_HOST}:${WEB_PORT:-8000}"
}

if ! command -v docker >/dev/null 2>&1; then
  echo "Tailscale status: Configuration error"
  echo "docker was not found in PATH."
  exit 1
fi

# A failing docker (daemon down, no permission, broken .env) must not look
# like "Disabled"
if ! ALL_IDS=$(compose ps -a -q tailscale 2>&1); then
  echo "Tailscale status: Configuration error"
  echo "docker compose failed:"
  printf '%s\n' "$ALL_IDS" | sed 's/^/  /'
  exit 1
fi

if [ -z "$ALL_IDS" ]; then
  echo "Tailscale status: Disabled"
  echo_local
  echo "Enable it with:   docker compose --profile tailscale up -d"
  exit 0
fi

if [ -z "$(compose ps -q tailscale 2>/dev/null)" ]; then
  echo "Tailscale status: Disconnected"
  echo_local
  echo "The tailscale container exists but is not running."
  echo "Start it with:    docker compose --profile tailscale up -d"
  echo "Logs:             docker compose --profile tailscale logs tailscale"
  exit 1
fi

if ! STATUS=$(compose exec -T tailscale tailscale status --json 2>/dev/null) \
    || [ -z "$STATUS" ]; then
  echo "Tailscale status: Configuration error"
  echo_local
  echo "The sidecar is running but does not answer. Check:"
  echo "  docker compose --profile tailscale logs tailscale"
  exit 1
fi

# "tailscale status --json" is pretty-printed, one field per line; plain sed
# is enough and keeps the host free of jq/python.
json_string() {
  printf '%s\n' "$STATUS" | sed -n "s/^[[:space:]]*\"$1\":[[:space:]]*\"\([^\"]*\)\".*/\1/p" | head -n 1
}
json_first_item() {
  printf '%s\n' "$STATUS" | sed -n "/^[[:space:]]*\"$1\":[[:space:]]*\[/{n;s/^[[:space:]]*\"\([^\"]*\)\".*/\1/p;}" | head -n 1
}

STATE=$(json_string BackendState)
AUTH_URL=$(json_string AuthURL)
# The first DNSName belongs to this node ("Self" precedes the peers)
FQDN=$(json_string DNSName | sed 's/\.$//')
IP=$(json_first_item TailscaleIPs)
CERT_DOMAIN=$(json_first_item CertDomains)

case "$STATE" in
  Running) ;;
  NeedsLogin|NeedsMachineAuth)
    echo "Tailscale status: Authentication required"
    echo_local
    if [ "$STATE" = "NeedsMachineAuth" ]; then
      echo "The device waits for approval in the Tailscale admin console (Machines)."
    else
      echo "Set TAILSCALE_AUTHKEY in .env (admin console -> Settings -> Keys) and run:"
      echo "  docker compose --profile tailscale up -d --force-recreate tailscale"
      [ -n "$AUTH_URL" ] && echo "Or log in interactively within a minute (the link is renewed every minute): $AUTH_URL"
    fi
    exit 1
    ;;
  Starting|NoState|"")
    echo "Tailscale status: Starting"
    echo_local
    echo "Run this script again in a few seconds."
    exit 1
    ;;
  Stopped)
    echo "Tailscale status: Disconnected"
    echo_local
    echo "Restart the sidecar: docker compose --profile tailscale restart tailscale"
    exit 1
    ;;
  *)
    echo "Tailscale status: Configuration error"
    echo_local
    echo "Unexpected backend state: $STATE"
    echo "Check: docker compose --profile tailscale logs tailscale"
    exit 1
    ;;
esac

if [ -z "$CERT_DOMAIN" ]; then
  echo "Tailscale status: Connected"
  echo_local
  echo "Tailscale name:   ${FQDN:-unknown}"
  echo "Tailscale IP:     ${IP:-unknown}"
  echo "HTTPS is not available: enable MagicDNS and HTTPS Certificates in the"
  echo "Tailscale admin console (DNS page), then run:"
  echo "  docker compose --profile tailscale restart tailscale"
  exit 1
fi

echo "Tailscale status: Connected (HTTPS available)"
echo_local
echo "Tailscale access: https://$CERT_DOMAIN"
echo "Tailscale IP:     ${IP:-unknown}"

RC=0
# Serve proxies to http://web:8000 over the compose network
if ! compose exec -T tailscale nc -z -w 3 web 8000 >/dev/null 2>&1; then
  echo "Warning: the web container does not answer on web:8000 (still starting"
  echo "or stopped). The Tailscale address returns 502 until it is up:"
  echo "  docker compose ps web"
  RC=1
fi

if [ ! -f "$ENV_FILE" ]; then
  echo "Note: $ENV_FILE not found, ALLOWED_HOSTS / CSRF_TRUSTED_ORIGINS not checked."
  echo "Both must contain the address above."
else
  MISSING=0
  case ",$(env_value ALLOWED_HOSTS)," in
    *",$CERT_DOMAIN,"*) ;;
    *) echo "Add to ALLOWED_HOSTS: $CERT_DOMAIN"; MISSING=1 ;;
  esac
  # Django strips spaces around CSRF origins (not around ALLOWED_HOSTS)
  case ",$(env_value CSRF_TRUSTED_ORIGINS | tr -d ' ')," in
    *",https://$CERT_DOMAIN,"*) ;;
    *) echo "Add to CSRF_TRUSTED_ORIGINS: https://$CERT_DOMAIN"; MISSING=1 ;;
  esac
  if [ "$MISSING" = 1 ]; then
    echo "Then apply it with: docker compose up -d"
  fi
fi
exit "$RC"
