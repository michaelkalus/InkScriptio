# Provoz

## Zálohování a obnova

Vše podstatné je na dvou místech pod `DATA_DIR` (výchozí `./data`): databáze
PostgreSQL a adresář `media/`. Modely lze stáhnout znovu a zálohovat se
nemusí. Na bezpečném místě si uschovejte také kopii `.env`; obsahuje váš
tajný klíč a hesla.

### Záloha

Na Windows použijte [příkazy pro PowerShell](installation.md#windows),
přesměrování v příkazu níže tam zálohu poškodí.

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
APP_VERSION=$(git describe --tags --always) docker compose up -d --build
docker compose logs -f web
```

`APP_VERSION` zaznamená, která verze byla sestavena. Aplikace ji ukazuje
přihlášeným uživatelům (na přihlašovací stránce nikdy) v patičce stránek a na
stránce **O aplikaci** (`/about/`) spolu s tím, jak se
má k vydané verzi: buď „Vydaná verze v0.6.0", nebo vývojové sestavení s počtem
změn po tomto vydání. Image neobsahuje historii gitu, takže bez `APP_VERSION`
zná aplikace jen poslední vydání uvedené v `CHANGELOG.md` a u novějšího kódu
ukáže například `v0.6.0+dev`.

Migrace databáze proběhnou automaticky při startu kontejneru `web`; kontejnery
Celery i nativní macOS worker počkají, až budou hotové (nejvýš 15 minut,
`MIGRATION_WAIT_SECONDS`), a teprve pak se spustí. Nová
nastavení se objevují v `.env.example`; po každé aktualizaci ho porovnejte se
svým `.env`. Návrat ke starší verzi přes migrace není podporován: obnovte
místo toho zálohu pořízenou před aktualizací.

## Monitoring

- **Site Settings → System Diagnostics** otestuje SMTP, Ollamu, klíče
  cloudových poskytovatelů, Redis a Celery, přítomnost souborů modelů a SSO.
  Viz [System Diagnostics](site-settings.md#system-diagnostics).
- **Site Settings → Celery Workers & Queues** ukazuje workery, fronty a běžící
  úlohy a obnovuje se každých 10 sekund. Viz
  [Celery Workers & Queues](site-settings.md#celery-workers-queues).
- **Usage Report** v administračním rozhraní (superuživatelé) ukazuje
  statistiky využití podle období, strategie, modelu a uživatele. Viz
  [Usage Report](site-settings.md#usage-report).
- Logy jsou v `DATA_DIR/logs/`: `inkscriptio.log` (aplikace),
  `security.log` (přihlášení, zablokovaná nahrání, omezení počtu požadavků)
  a `errors.log`.
- `docker compose ps` ukazuje stav kontejnerů. Všechny služby se restartují
  automaticky (`restart: unless-stopped`).

HTTP endpoint pro kontrolu stavu (health check) zatím neexistuje. Pro externí
monitoring dotazujte přihlašovací stránku (`/en/accounts/login/`) a očekávejte
HTTP 200.

### Monitoring přes SNMP

`scripts/setup_snmp_monitoring.sh` připraví hostitele s Debianem nebo Ubuntu
pro monitorovací systém přes SNMP, například LibreNMS. Spouštějte ho na
hostiteli, ne v kontejneru:

```bash
sudo bash scripts/setup_snmp_monitoring.sh -c <community> -n 192.168.1.0/24
```

| Volba | Význam | Výchozí hodnota |
|---|---|---|
| `-c` | SNMP community string | `public` |
| `-n` | Síť, která se smí dotazovat, v zápisu CIDR | `0.0.0.0/0` |
| `-l` | `sysLocation` | `Server Room` |
| `-C` | `sysContact` | `admin@example.com` |

Skript nainstaluje `snmpd` (SNMPv2c), přidá servisní účet SNMP do skupiny
`docker`, otevře v `ufw` port UDP 161, pokud je firewall aktivní, a zaregistruje
extend skripty, které hlásí seznam kontejnerů a jejich spotřebu prostředků,
stav kontejnerů InkScriptio a GPU NVIDIA včetně procesů. Na konci vypíše
hodnoty, které zadáte do LibreNMS, a názvy extend položek.

Volby `-c` a `-n` zadávejte vždy. S výchozími hodnotami odpoví skript komukoli,
kdo se na port dostane, na všeobecně známý community string `public`.

## Chování úloh

- Lokální přepis i shrnutí zpracovávají vždy jednu úlohu najednou; cloudový
  přepis až čtyři.
- Úlohu, která běžela ve chvíli zastavení workeru, označí pravidelná úklidová
  úloha jako neúspěšnou a z rozhraní ji lze spustit znovu.
- Dlouhé nahrávky se zpracovávají po chuncích; chunk se zkusí nejvýše
  třikrát a jednotlivé neúspěšné chunky lze zopakovat ze stránky přepisu.
  Parakeet a Canary uvedou chunk bez výstupu modelu jako chybějící; takový
  chunk nelze zopakovat samostatně. Totéž platí pro neúspěšné chunky
  Qwen3-ASR (opakování jednoho chunku přepisuje přes WhisperX). Když WhisperX
  není mezi povolenými modely, opakování se odmítne.
- Úlohy nemají žádný globální časový limit. Zaseknutou úlohu lze zrušit
  z rozhraní nebo restartem workeru (`docker compose restart celery-local`).

## Služby a fronty

| Kontejner | Role | Fronta | GPU |
|---|---|---|---|
| `web` | Webová aplikace, endpoint WebSocket, lokální živý přepis | | ano |
| `postgres` | Databáze | | |
| `redis` | Zprostředkovatel zpráv a data o průběhu | | |
| `celery-local` | Lokální přepis, diarizace, extrakce zvuku z videa | `local_queue`, jedna úloha najednou; proces workeru se po 10 úlohách nahradí novým, aby se nehromadila paměť GPU, kterou knihovna modelu neuvolní | ano |
| `celery-summary` | Shrnutí | `summary_queue`, jedna úloha najednou | |
| `celery-cloud` | Cloudový přepis, e-mail | `celery`, až čtyři úlohy | |
| `celery-beat` | Spouští plánované úlohy uvedené níže | | |
| `ollama`, `nginx` | Volitelné, spouštějí se s `--profile ollama` / `--profile nginx` | | `ollama`: ano |

Když kontejner s workerem neběží, úlohy pro jeho frontu čekají, než se vrátí;
neztratí se. Bez `celery-cloud` se neodesílá žádný e-mail, ani uvítací zprávy.

## Plánované úlohy

Tyto úlohy spouští `celery-beat`. Když tento kontejner neběží, nic se
automaticky nemaže.

| Kdy | Úloha | Co dělá |
|---|---|---|
| Denně ve 3:00 | `cleanup_expired_files` | Smaže soubory, přepisy a shrnutí, kterým vypršela doba uchování, a živé relace, které zůstaly bez přepisu. Za každého dotčeného uživatele zapíše jednu auditní událost `Retention Cleanup` |
| Denně ve 3:30 | `cleanup_audit_logs` | Smaže auditní záznamy starší než `audit_retention_days` a vymaže názvy souborů ve stejně starých statistikách využití |
| Každou hodinu | `cleanup_expired_notes` | Odstraní dočasné poznámky nahrané přes API (`meta.ephemeral`) starší než `note_retention_hours` |
| Každých 10 minut a při startu workeru | `cleanup_orphaned_transcriptions` | Označí přepis jako neúspěšný, když je ve stavu „zpracovává se“, ale žádný worker na něm nepracuje. Při startu workeru navíc znovu zařadí úlohy, které čekaly a ztratily se |

Časy se řídí časovým pásmem aplikace (`TIME_ZONE`).

## Auditní záznamy

Na otázku „kdo co udělal“ odpovídají v administračním rozhraní dva záznamy:

- **Audit Events** (`/admin/accounts/auditevent/`): akce uživatelů a systému
  s uživatelem, časem a IP adresou. Mezi typy patří přihlášení a neúspěšná
  přihlášení (heslo, SSO, demo odkaz, API klíč), nahrání, exporty, mazání,
  shrnutí, vytvoření a zrušení API klíče, čtení a hledání přes API, odeslaný e-mail, `Retention Cleanup`
  a `Audit Log Cleanup`. Záznamy jsou jen pro čtení; smazat je může pouze
  superuživatel.
- **Log entries** (`/admin/auditlog/logentry/`): každá změna záznamu, včetně
  změn v Site Settings a v profilech uživatelů, s původní a novou hodnotou.

Ani jeden záznam neobsahuje text přepisů nebo shrnutí. Oba se po uplynutí
`audit_retention_days` promazávají (viz
[Organization-wide Limits](site-settings.md#organization-wide-limits)).

## Příkazy pro správu

Spouštějte je v kontejneru `web`:

```bash
docker compose exec web python manage.py <command>
```

| Příkaz | Co dělá |
|---|---|
| `cleanup_expired` | Spustí úklid podle retence a úklid poznámek hned, bez čekání na noc. S volbou `--dry-run` nic nesmaže a jen vypíše, po uživatelích a celkem, co by úklid smazal |
| `reset_test_data --dry-run` | Vypíše, kolik souborů, přepisů, shrnutí, štítků, záznamů o využití a auditních záznamů by se smazalo |
| `reset_test_data --confirm` | Po zadání `yes` smaže vše výše uvedené **všem** uživatelům, včetně souborů na disku. Uživatelské účty, Site Settings a šablony shrnutí zůstanou |
| `createsuperuser` | Vytvoří další administrátorský účet |

Příkaz `reset_test_data` slouží k vyčištění zkušební instalace před ostrým
provozem. Nelze ho vrátit zpět; nejdřív si udělejte zálohu.

## Řešení potíží

| Příznak | Příčina a náprava |
|---|---|
| `web` skončí s hlášením `SECRET_KEY is missing or still a placeholder` | Nastavte v `.env` skutečný `SECRET_KEY` |
| Po prvním spuštění neexistuje administrátorský účet, log hlásí zástupné heslo | Nastavte `DJANGO_SUPERUSER_PASSWORD` a restartujte, nebo spusťte `docker compose exec web python manage.py createsuperuser` |
| Kontejnery se na Windows restartují a log hlásí `exec /app/docker/entrypoint.sh: no such file or directory` | Klon má konce řádků pro Windows (verze 0.8.0 nebo starší). Přejděte na 0.8.1 nebo novější a naklonujte znovu |
| „CSRF verification failed“ při přihlášení přes `http://` z jiného počítače | Použijte HTTPS, nebo `http://localhost:8000` přímo na serveru |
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
