# Installation

This guide installs InkScriptio with Docker Compose on a Linux host with an
NVIDIA GPU, which is the supported platform. On Windows, read the section
[Windows](#windows) as well. For other platforms see
[Hardware and platforms](hardware.md).

## 1. Prerequisites

- Linux host with **Docker** and **Docker Compose v2**
- **NVIDIA GPU** with a current driver and the
  [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html)
- About **25 GB of free disk space** for the image and the default models, plus
  space for your recordings
- **Internet access during installation** (image build and model downloads).
  See [network requirements](privacy-and-data-flow.md#network-requirements) for
  what is contacted and how to run offline afterwards.

Check that containers can see the GPU:

```bash
docker run --rm --gpus all nvidia/cuda:12.1.0-base-ubuntu22.04 nvidia-smi
```

## 2. Get the code

```bash
git clone https://github.com/michaelkalus/InkScriptio.git inkscriptio
cd inkscriptio
cp .env.example .env
```

## 3. Required settings

Edit `.env`. These values must be set before the first start:

| Variable | What to set |
|---|---|
| `SECRET_KEY` | A long random string. The application refuses to start with the placeholder. Generate one with `docker run --rm python:3.11-slim python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `DB_PASSWORD` and `POSTGRES_PASSWORD` | The same strong password in both. PostgreSQL is only reachable inside the Docker network, but do not keep the placeholder |
| `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_EMAIL`, `DJANGO_SUPERUSER_PASSWORD` | The first admin account. No account is created while the password is still `change-me`. Remove the password from `.env` after the first start |
| `ALLOWED_HOSTS` | Comma-separated host names and IP addresses users will type in the browser, for example `localhost,transcribe.example.com` |
| `SITE_URL` | Public URL of the application, used in emails, for example `https://transcribe.example.com` |
| `WHISPER_DEVICE` / `WHISPER_COMPUTE` | `cuda` / `float16` on an NVIDIA GPU (`cpu` / `int8` without a GPU) |

Keep `DEBUG=False`. `DEBUG=True` is for local development only.

If users reach the application through HTTPS on a reverse proxy, also set
`CSRF_TRUSTED_ORIGINS` (see [Configuration](configuration.md#reverse-proxy-and-https)).

## 4. Start

```bash
APP_VERSION=$(git describe --tags --always) docker compose up -d --build
docker compose logs -f web
```

The first build downloads several gigabytes of Python packages and takes a
while. On first start the `web` container automatically:

1. applies database migrations,
2. collects static files and compiles translations,
3. creates the admin account from the `DJANGO_SUPERUSER_*` variables,
4. downloads the speech model named in `WHISPER_DEFAULT_MODEL`
   (or the list in `WHISPER_DOWNLOAD_MODELS`),
5. downloads the pyannote diarization models if `WHISPERX_HF_TOKEN` is set,
6. downloads the optional models you enabled with `DOWNLOAD_*_MODEL=true`.

Open `http://localhost:8000` on the server (the port is configurable with
`WEB_PORT`). From other computers you can sign in only over
[HTTPS](configuration.md#reverse-proxy-and-https): the sign-in cookies are not
sent over plain HTTP, and the sign-in ends with "CSRF verification failed".

## 5. First login

1. Sign in with the admin account.
2. Open the admin interface at `/admin/` and go to **Site Settings**.
3. Review:
   - **Default model** and **default strategy**
   - **Enabled models** (which local and cloud models users can pick)
   - **Secure mode**: two switches, one for transcription and one for
     summaries (each disables that kind of cloud processing for everyone
     except superusers)
   - **Retention** (how long files, transcripts and summaries are kept)
4. Use the **System Diagnostics** panel on the same page to test the model
   files, Redis/Celery, Ollama and email.
5. Create accounts for your users under **Users** (see [Users](users.md)), or
   configure
   [single sign-on](sso.md).

Every field on the page is described in [Site Settings](site-settings.md).

## 6. Recommended next steps

- [Speaker diarization](configuration.md#speaker-diarization-pyannote), which
  needs a free Hugging Face token
- [Summaries with Ollama](configuration.md#summaries-with-ollama)
- [HTTPS behind a reverse proxy](configuration.md#reverse-proxy-and-https)
- [Backups](operations.md#backup-and-restore)

## Windows

On Windows the containers run in Docker Desktop, inside WSL 2. What was tested
is listed under [Hardware and platforms](hardware.md#windows). Follow the steps
above with these differences.

**1. Install the prerequisites.** You need a current NVIDIA driver for Windows.
The NVIDIA Container Toolkit is not needed, and no driver is installed inside
WSL. In PowerShell **as administrator**, one command after the other:

```powershell
dism /online /enable-feature /featurename:VirtualMachinePlatform /all /norestart
winget install -e --id Microsoft.WSL
winget install -e --id Git.Git
winget install -e --id Docker.DockerDesktop
```

Restart the computer, open Docker Desktop and accept its terms (you can skip the
sign-in). Docker Desktop needs a paid subscription in larger organizations;
check [its licence](https://docs.docker.com/subscription/desktop-license/).
When it shows **Engine running**, check the GPU with the `docker run` command
from step 1 in a new PowerShell window.

**2. Get the code and edit `.env`.** The commands from step 2 work in
PowerShell. The clone may be on drive `C:`. Edit the file with `notepad .env`.

**3. Start.** PowerShell sets the version differently:

```powershell
$env:APP_VERSION = git describe --tags --always
docker compose up -d --build
docker compose logs -f web
```

Open `http://localhost:8000` after the log shows the start of the server. Until
the speech models are downloaded the page does not answer; that is not an error.
Windows Firewall asks about **Docker Desktop Backend**: choose **Allow** only if
other computers should connect (they also need
[HTTPS](configuration.md#reverse-proxy-and-https)).

**4. Back up differently.** Do not use `>` for the database dump in Windows
PowerShell 5.1: it changes binary data, and the damage shows only when you
restore. Write the file in the container and copy it out:

```powershell
docker compose exec -T postgres sh -c 'pg_dump -U $POSTGRES_USER -Fc -f /tmp/inkscriptio.dump $POSTGRES_DB'
docker compose cp postgres:/tmp/inkscriptio.dump inkscriptio.dump
docker compose exec -T postgres rm /tmp/inkscriptio.dump
tar -C data -czf inkscriptio-media.tar.gz media
```

If you set `DATA_DIR`, use that folder instead of `data`. To restore:

```powershell
docker compose stop web celery-local celery-summary celery-cloud celery-beat
docker compose cp inkscriptio.dump postgres:/tmp/inkscriptio.dump
docker compose exec -T postgres sh -c 'pg_restore -U $POSTGRES_USER -d $POSTGRES_DB --clean --if-exists /tmp/inkscriptio.dump'
docker compose exec -T postgres rm /tmp/inkscriptio.dump
tar -C data -xzf inkscriptio-media.tar.gz
docker compose up -d
```

Good to know:

- After a restart of Windows the application does not start by itself. In Docker
  Desktop, turn on **Settings → General → Start Docker Desktop when you sign in
  to your computer**; the containers then start with it. Someone still has to
  sign in to Windows, so use Linux for an unattended server.
- With the data on drive `C:`, the first job after a start loads its model
  slowly: live text appeared after about 45 s, Parakeet needed 75 s to load.
  The NVIDIA models are loaded again for every job, which takes one to
  three minutes, see [measurements](hardware.md#rtx-5070-ti).
- By default WSL 2 may use half of the computer's memory. You can change the
  limit in `%UserProfile%\.wslconfig`.

## Useful commands

```bash
# Logs
docker compose logs -f web
docker compose logs -f celery-local

# Create another admin account
docker compose exec web python manage.py createsuperuser

# Download models manually
docker compose exec web python scripts/download_models.py large-v3
docker compose exec web python scripts/download_pyannote_models.py

# Stop
docker compose down
```

## Development setup without Docker

For working on the code you can run the application directly:

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install --no-deps -r requirements.txt   # full ML stack, large
cp .env.example .env                        # set DEBUG=True and a local database
python manage.py migrate
python manage.py runserver
celery -A inkscriptio worker -Q local_queue --concurrency=1 -l info
```

See [CONTRIBUTING.md](https://github.com/michaelkalus/InkScriptio/blob/main/CONTRIBUTING.md) for a lighter setup that is enough
to run the test suite.
