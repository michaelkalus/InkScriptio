# Provoz

## Zálohování a obnova

Vše podstatné je na dvou místech pod `DATA_DIR` (výchozí `./data`): databáze
PostgreSQL a adresář `media/`. Modely lze stáhnout znovu a zálohovat se
nemusí. Na bezpečném místě si uschovejte také kopii `.env`; obsahuje váš
tajný klíč a hesla.

### Záloha

```bash
# Databaze (konzistentni snimek za behu aplikace)
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > inkscriptio-$(date +%F).dump

# Soubory medii
tar -C "${DATA_DIR:-./data}" -czf inkscriptio-media-$(date +%F).tar.gz media
```

Nejdřív pořiďte výpis databáze a hned po něm archiv médií, aby každý soubor,
na který databáze odkazuje, v archivu existoval. Zálohy obsahují nahrávky
a přepisy v čitelné podobě: ukládejte je šifrovaně a uplatňujte na ně stejnou
retenci, jakou slibujete uživatelům.

### Obnova

```bash
docker compose up -d postgres
docker compose exec -T postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists' < inkscriptio-2026-01-31.dump
tar -C "${DATA_DIR:-./data}" -xzf inkscriptio-media-2026-01-31.tar.gz
docker compose up -d
```

Než se na zálohy začnete spoléhat, vyzkoušejte obnovu na jiném stroji.

## Aktualizace

```bash
# 1. Zalohujte (viz vyse) a prectete si v CHANGELOG.md verze, ktere preskakujete
git pull
docker compose up -d --build
docker compose logs -f web
```

Migrace databáze proběhnou automaticky při startu kontejneru `web`. Nová
nastavení se objevují v `.env.example`; po každé aktualizaci ho porovnejte se
svým `.env`. Návrat ke starší verzi přes migrace není podporován: obnovte
místo toho zálohu pořízenou před aktualizací.

## Monitoring

- **Site Settings → System Diagnostics** otestuje SMTP, Ollamu, klíče
  cloudových poskytovatelů, Redis a Celery a přítomnost souborů modelů.
- **Site Settings → Celery monitoring** ukazuje workery, fronty a běžící
  úlohy.
- **Usage report** v administračním rozhraní (superuživatelé) ukazuje
  statistiky využití.
- Logy jsou v `DATA_DIR/logs/`: `inkscriptio.log` (aplikace),
  `security.log` (přihlášení, zablokovaná nahrání, omezení počtu požadavků)
  a `errors.log`.
- `docker compose ps` ukazuje stav kontejnerů. Všechny služby se restartují
  automaticky (`restart: unless-stopped`).

HTTP endpoint pro kontrolu stavu (health check) zatím neexistuje. Pro externí
monitoring dotazujte přihlašovací stránku (`/en/accounts/login/`) a očekávejte
HTTP 200.

## Chování úloh

- Lokální přepis i shrnutí zpracovávají vždy jednu úlohu najednou; cloudový
  přepis až čtyři.
- Úlohu, která běžela ve chvíli zastavení workeru, označí pravidelná úklidová
  úloha jako neúspěšnou a z rozhraní ji lze spustit znovu.
- Dlouhé nahrávky se zpracovávají po chuncích; neúspěšný chunk se zkusí
  třikrát znovu a jednotlivé neúspěšné chunky lze zopakovat ze stránky přepisu.
- Úlohy nemají žádný globální časový limit. Zaseknutou úlohu lze zrušit
  z rozhraní nebo restartem workeru (`docker compose restart celery-local`).

## Řešení potíží

| Příznak | Příčina a náprava |
|---|---|
| `web` skončí s hlášením `SECRET_KEY is missing or still a placeholder` | Nastavte v `.env` skutečný `SECRET_KEY` |
| Po prvním spuštění neexistuje administrátorský účet, log hlásí zástupné heslo | Nastavte `DJANGO_SUPERUSER_PASSWORD` a restartujte, nebo spusťte `docker compose exec web python manage.py createsuperuser` |
| `could not select device driver "nvidia"` | Chybí NVIDIA Container Toolkit, nebo server nemá GPU NVIDIA (použijte `docker-compose.cpu.yml`) |
| `CUDA failed with error out of memory` | GPU používá jiný proces, nebo je délka chunku pro daný model příliš velká. Snižte **chunk duration** v Site Settings, nebo viz „Sdílení GPU“ v [Konfiguraci](configuration.md#sdileni-gpu-s-jinym-softwarem) |
| Přepis nemá mluvčí | Chybí `WHISPERX_HF_TOKEN`, nebo nebyly na Hugging Face přijaty podmínky modelů pyannote |
| „Ollama server is not running“ | Ověřte `OLLAMA_BASE_URL` zevnitř kontejneru: `docker compose exec web python -c "import urllib.request,os;print(urllib.request.urlopen(os.environ['OLLAMA_BASE_URL'].replace('/v1','')+'/api/tags').status)"`. Ollama musí naslouchat na adrese dostupné z Dockeru |
| „Background worker is not running“ | `docker compose ps`; zkontrolujte `docker compose logs celery-summary` nebo `celery-local` |
| HTTP 403 „CSRF verification failed“ po přihlášení | Přidejte svou veřejnou adresu do `CSRF_TRUSTED_ORIGINS` |
| HTTP 400 „Bad Request“ na každé stránce | Název hostitele chybí v `ALLOWED_HOSTS` |
| Živý přepis se nikdy nepřipojí | Reverzní proxy nepředává WebSockety pro `/ws/`, nebo stránka neběží přes HTTPS |
| Prohlížeč nenabízí mikrofon | Přístup k mikrofonu vyžaduje HTTPS (nebo `localhost`) |
| Rozhraní se zobrazuje bez stylů | Prohlížeč se nedostane na CDN uvedené na stránce [Soukromí a tok dat](privacy-and-data-flow.md#sitove-pozadavky) |
| Google STT: `The model "chirp_3" does not exist in location "global"` | Nastavte `GOOGLE_STT_REGION=eu` (nebo jiný konkrétní region) |
| Google STT: `403 ... storage.objects.create` | Přidělte servisnímu účtu roli `roles/storage.objectAdmin` na bucketu |
| „The URL points to a private or internal address“ | Nahrávání z URL odmítá interní adresy; viz `URL_DOWNLOAD_ALLOW_PRIVATE` v [Konfiguraci](configuration.md#nahravani-z-url-a-sharepoint) |
| Na přihlašovací stránce narazí na omezení počtu požadavků všichni najednou | Reverzní proxy neposílá `X-Forwarded-For` |
