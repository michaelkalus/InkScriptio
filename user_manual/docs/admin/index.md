# Přehled pro správce

Tato část je pro ty, kdo InkScriptio instalují a provozují. Uživatelům aplikace je určena [uživatelská příručka](../user/index.md).

InkScriptio běží jako sada kontejnerů (webová aplikace, PostgreSQL, Redis a pracovní procesy Celery pro přepis a shrnutí). Podporovanou a testovanou platformou je Linux s grafickou kartou NVIDIA a Docker Compose.

## Kde začít

| Chcete | Stránka |
|---|---|
| Nainstalovat aplikaci a poprvé se přihlásit | [Instalace](installation.md) |
| Zapnout rozlišení mluvčích, shrnutí, SSO, HTTPS, cloudové služby nebo e-mail | [Konfigurace](configuration.md) |
| Vybrat hardware nebo zjistit, co poběží bez GPU | [Hardware a platformy](hardware.md) |
| Zálohovat, aktualizovat, sledovat provoz a řešit potíže | [Provoz](operations.md) |
| Vědět, co se ukládá, co opouští server a jak funguje mazání | [Soukromí a tok dat](privacy-and-data-flow.md) |

## Kde se co nastavuje

- **Soubor `.env`** obsahuje nastavení, které se čte při startu kontejnerů: tajné klíče, přístupy k databázi, cesty k modelům, klíče cloudových služeb, SMTP a SSO.
- **Administrace Django** (`/admin/`, rozhraní je anglicky) obsahuje nastavení, které lze měnit za běhu: povolené modely, výchozí model a strategii, doby uchování dat, secure mode, živý přepis a uživatelské účty. Většina z toho je na stránce **Site Settings**.
