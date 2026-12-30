# Administration overview

This part is for people who install and operate InkScriptio. People who use the application should read the [user guide](../user/index.md).

InkScriptio runs as a set of containers (the web application, PostgreSQL, Redis and Celery workers for transcription and summaries). The supported platform is Linux with an NVIDIA GPU and Docker Compose; Windows 11 with Docker Desktop has been [tested](hardware.md#windows) too.

## Where to start

| You want to | Page |
|---|---|
| Install the application and sign in for the first time | [Installation](installation.md) |
| Turn on speaker diarisation, summaries, SSO, HTTPS, cloud services or email | [Configuration](configuration.md) |
| See which model supports which language and enable transcription languages | [Transcription languages](languages.md) |
| Change settings at runtime: models, retention, secure mode, live transcription, demo link | [Site Settings](site-settings.md) |
| Create accounts, send password links, restrict or deactivate a user | [Users](users.md) |
| Choose hardware or find out what runs without a GPU | [Hardware and platforms](hardware.md) |
| Reach the application remotely without a public IP address or a reverse proxy | [Remote access via Tailscale](tailscale.md) |
| Back up, upgrade, monitor and troubleshoot | [Operations](operations.md) |
| Know what is stored, what leaves the server and how deletion works | [Privacy and data flow](privacy-and-data-flow.md) |

## Where things are configured

- **The `.env` file** holds settings read when the containers start: secret keys, database access, model paths, cloud service keys, SMTP and SSO.
- **Django admin** (`/admin/`) holds settings that can be changed at runtime: enabled models, the default model and strategy, retention periods, secure mode, live transcription and user accounts. Most of it is on the **Site Settings** page, described field by field in [Site Settings](site-settings.md); accounts are covered in [Users](users.md).
