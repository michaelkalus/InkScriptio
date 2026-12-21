# Keycloak for the end-to-end SSO test

A throwaway Keycloak (development mode, plain http, fixed passwords) that
`core/tests/test_oidc_keycloak.py` signs in against. For tests on a developer
machine only: never expose it or reuse its secrets.

What the realm import (`realm-inkscriptio-test.json`) sets up:

- Keycloak 26.8.3 on http://localhost:8081, realm `inkscriptio-test`
- confidential client `inkscriptio`, secret `test-secret`, standard flow,
  PKCE S256, redirect URI `http://localhost:8765/oidc/callback/`,
  post-logout redirect `http://localhost:8765/*`
- a `groups` mapper that puts the group names (no full path) into the ID
  token as claim `groups`
- group `transcribers`
- user `anna` / `anna-test-1`, `anna@example.com` (verified), member of
  `transcribers`
- user `karel` / `karel-test-1`, `karel@other.test` (verified), no group

The Keycloak admin console (http://localhost:8081/admin/) uses
`admin` / `admin-test-1`.

## Start

From the repository root:

```bash
docker compose -f docker/keycloak-test/docker-compose.yml up -d
```

Keycloak needs a few seconds to import the realm. It is ready when this
answers 200:

```bash
curl -s -o /dev/null -w '%{http_code}\n' \
  http://localhost:8081/realms/inkscriptio-test/.well-known/openid-configuration
```

## Run the test

```bash
export DEBUG=True SECRET_KEY=k DB_ENGINE=django.db.backends.sqlite3 \
  DB_NAME="${TMPDIR:-/tmp}/ink-oidc-keycloak.sqlite3"
python manage.py collectstatic --noinput
OIDC_TEST_KEYCLOAK_URL=http://localhost:8081 python manage.py test core.tests.test_oidc_keycloak
```

`collectstatic` is needed once per checkout: the test serves real pages, and
the static files manifest must exist for them to render.

The test clears the configured Django cache before each test. `manage.py
test` always uses the in-process cache, whatever `CACHE_URL` says; never run
the test in a way that points it at a shared cache (for example the Redis of a
running installation), it would wipe that cache.

`DEBUG=True` keeps secure cookies and the https redirect off, which the test
needs over plain http. The test starts the app on port 8765 (the redirect URI
of the client), so that port must be free. Without `OIDC_TEST_KEYCLOAK_URL`
the five tests are skipped.

## Stop

```bash
docker compose -f docker/keycloak-test/docker-compose.yml down -v
```
