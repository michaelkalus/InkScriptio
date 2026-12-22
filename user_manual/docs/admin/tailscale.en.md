# Remote access via Tailscale

[Tailscale](https://tailscale.com) is a third-party service that builds a
private, encrypted network (a *tailnet*) between your own devices. The optional
`tailscale` Compose profile adds a small sidecar container that joins **your**
tailnet and publishes the InkScriptio web interface there over HTTPS, for
example `https://inkscriptio.your-tailnet.ts.net`.

InkScriptio works without it. Nothing changes unless you enable the profile,
and it can be combined with a [reverse proxy](configuration.md#reverse-proxy-and-https).

## What you get and what you do not

- Access from anywhere without a public IP address, port forwarding or a
  reverse proxy.
- No Tailscale installation on the Docker host.
- A valid HTTPS certificate and a stable name (MagicDNS), so live recording
  from the microphone works.
- Local access (`http://host:WEB_PORT`) keeps working, also when Tailscale is
  down.

Limits:

- **Private access only.** Every client device needs Tailscale and must be in
  your tailnet. Public sharing (Tailscale Funnel) is intentionally not used.
- Only the web interface is published. PostgreSQL, Redis, the workers and the
  host itself are not reachable from the tailnet.
- The sidecar uses your own Tailscale account; its plan limits and terms
  apply.

## 1. Prepare your tailnet

1. Create an account at [tailscale.com](https://tailscale.com) and install
   Tailscale on the devices you want to connect from (computer, phone).
2. In the Tailscale admin console open **DNS** and enable **MagicDNS** and
   **HTTPS Certificates**. Machine names of HTTPS-enabled devices appear in
   public certificate transparency logs, so do not put anything sensitive in
   `TAILSCALE_HOSTNAME`.
3. Open **Settings → Keys → Generate auth key**. Leave *Reusable* and
   *Ephemeral* off (an ephemeral device is removed whenever it goes offline).
   The key is used once, for the first login.

## 2. Enable the profile

This works the same on a new and on an existing installation. Add to `.env`:

```ini
COMPOSE_PROFILES=tailscale        # with other profiles: COMPOSE_PROFILES=nginx,tailscale
TAILSCALE_AUTHKEY=tskey-auth-...
TAILSCALE_HOSTNAME=inkscriptio    # change it when you run more instances
```

Start it and check the state:

```bash
docker compose up -d
scripts/tailscale_status.sh
```

```
Tailscale status: Connected (HTTPS available)
Local access:     http://localhost:8000
Tailscale access: https://inkscriptio.your-tailnet.ts.net
Tailscale IP:     100.x.y.z
Add to ALLOWED_HOSTS: inkscriptio.your-tailnet.ts.net
Add to CSRF_TRUSTED_ORIGINS: https://inkscriptio.your-tailnet.ts.net
```

Use the address the script prints, not the one you expect: when the name is
already taken in your tailnet, Tailscale adds a suffix (`inkscriptio-1`).

Without a key the script prints a login link in the `Authentication required`
state. The sidecar renews it every minute, so the link only works when you
open it and approve the device within that minute; the auth key is the
reliable way.

## 3. Allow the address in the application

Add the two values the script prints to `.env` (keep the existing entries,
comma-separated) and apply them:

```ini
ALLOWED_HOSTS=localhost,192.168.1.10,inkscriptio.your-tailnet.ts.net
CSRF_TRUSTED_ORIGINS=https://inkscriptio.your-tailnet.ts.net
```

```bash
docker compose up -d
```

Until then the address answers `Bad Request (400)`.

## 4. Remove the auth key

Once the device shows up in the Tailscale admin console, delete
`TAILSCALE_AUTHKEY` from `.env` and run `docker compose up -d` again. The
application containers load the whole `.env`, so the key would otherwise stay
in their environment.

The identity is stored in `DATA_DIR/tailscale` and survives restarts and
application updates. Consider disabling key expiry for the device (**Machines
→ … → Disable key expiry**); otherwise it has to be authenticated again after
the expiry period (180 days by default).

With the profile set in `.env` you never have to remember
`--profile tailscale`: a plain `docker compose up -d`, also after an update,
keeps the sidecar running. Without it, add `--profile tailscale` to the
commands on this page.

## Using it

- Connect the computer or phone to your tailnet and open the `https://…ts.net`
  address. You still sign in to InkScriptio as usual; Tailscale only provides
  the network path.
- `SITE_URL` stays the address used in email links. Set it to the `ts.net`
  address only if every recipient uses the tailnet.
- Devices without Tailscale cannot reach the address, also not through a
  Tailscale subnet router: the sidecar accepts no subnet routes and the
  `ts.net` name does not resolve outside the tailnet. Install Tailscale on the
  client device.

### Single sign-on

Local accounts work on the tailnet address without further setup. Sign-in
through [Microsoft Entra ID](configuration.md#single-sign-on-microsoft-entra-id)
sends the user back to the address they came from, so the tailnet address has
to be registered too: in the App registration add a second redirect URI
`https://inkscriptio.your-tailnet.ts.net/oidc/callback/` (type Web) next to
the one for your primary address.

## Updating, disabling, resetting

```bash
# Update the application (the sidecar and its identity are left untouched)
docker compose up -d --build

# Disable: stop and remove the sidecar, then remove "tailscale" from
# COMPOSE_PROFILES. Application data and the identity are kept.
docker compose --profile tailscale rm -sf tailscale

# Re-enable later: put the profile back and run "docker compose up -d".
# The stored identity is reused; no new auth key is needed while it is valid.

# Reset the identity: disable as above, delete the state directory and remove
# the machine in the Tailscale admin console.
sudo rm -rf data/tailscale   # or $DATA_DIR/tailscale
```

Do not use `tailscale logout` inside the sidecar to remove the device: the
container stops as soon as it leaves the connected state, the command ends
with an error and the device stays listed. Remove it in the admin console.

To update Tailscale itself, change the image tag of the `tailscale` service in
`docker-compose.yml`; the version is pinned on purpose.

`docker compose down` without the profile leaves the sidecar running. Use
`docker compose --profile tailscale down`, or keep the profile in
`COMPOSE_PROFILES`.

## Troubleshooting

`scripts/tailscale_status.sh` reports one of these states. It never prints the
auth key.

| Status | Meaning and fix |
|---|---|
| `Disabled` | The profile is not enabled. Local access is unaffected |
| `Starting` | Wait a few seconds and run the script again |
| `Authentication required` | No valid identity: set `TAILSCALE_AUTHKEY` (a new key if the old one was used or expired) and run `docker compose --profile tailscale up -d --force-recreate tailscale` |
| `Connected` | In the tailnet, but HTTPS is not available: enable MagicDNS and HTTPS Certificates on the DNS page, then `docker compose restart tailscale` |
| `Connected (HTTPS available)` | Everything works; the script prints the address |
| `Disconnected` | The sidecar container is stopped: `docker compose --profile tailscale up -d` |
| `Configuration error` | Docker or the sidecar failed; see `docker compose --profile tailscale logs tailscale` |

| Symptom on the `ts.net` address | Cause |
|---|---|
| `502 Bad Gateway` | The `web` container is still starting or is stopped (`docker compose ps web`) |
| `Bad Request (400)` | The name is missing in `ALLOWED_HOSTS` |
| `CSRF verification failed` on sign-in | `https://<name>` is missing in `CSRF_TRUSTED_ORIGINS` |
| The first request takes a few seconds | The certificate is issued on first use |

## Security notes

- Only HTTPS port 443 is reachable on the tailnet address. Tailscale Serve
  forwards it to the `web` container over the internal Docker network and sets
  `X-Forwarded-For` and `X-Forwarded-Proto` itself; values sent by a client
  are replaced. The audit log therefore shows the tailnet address of the
  client device.
- The sidecar runs with userspace networking: no `NET_ADMIN`, no
  `/dev/net/tun`, no privileged mode, no access to the Docker socket.
  Tailscale SSH, subnet routes, exit node and Funnel are not enabled.
- Do not change the `tailscale` service to share the network of `web`
  (`network_mode: service:web`) and do not add anything that listens inside
  the sidecar. With userspace networking every port listening there becomes
  reachable from the whole tailnet, bypassing Serve.
- By default every device in your tailnet can open the address. Restrict it
  with [Tailscale access controls](https://tailscale.com/kb/1018/acls), for
  example tag the device and allow only selected users to reach port 443.
- InkScriptio's own sign-in, rate limits and audit log stay in force.
- Treat the auth key like a password: it lives only in `.env` (never commit
  it) and you remove it after the first login. `DATA_DIR/tailscale` holds the
  device identity; keep it as private as the rest of `DATA_DIR`.

## What was tested

Tested end to end on Linux (amd64) with an NVIDIA GPU and with Docker on
macOS (arm64): sign-in with a local account and through Microsoft Entra ID,
file upload and transcription, live recording and live transcription in a
browser, and access from a phone. Docker Desktop on Windows was not tested.
