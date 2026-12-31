# Instalace

Tento návod nainstaluje InkScriptio pomocí Docker Compose na linuxový server
s grafickou kartou NVIDIA, což je podporovaná platforma. Na Windows si přečtěte
i část [Windows](#windows). Ostatní platformy popisuje stránka
[Hardware a platformy](hardware.md).

## 1. Předpoklady

- Linuxový server s **Dockerem** a **Docker Compose v2**
- **GPU NVIDIA** s aktuálním ovladačem a nainstalovaným
  [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html)
- Přibližně **25 GB volného místa na disku** pro image a výchozí modely,
  k tomu místo pro vaše nahrávky
- **Přístup k internetu během instalace** (sestavení image a stažení modelů).
  Kam se server připojuje a jak ho potom provozovat offline, popisují
  [síťové požadavky](privacy-and-data-flow.md#sitove-pozadavky).

Ověřte, že kontejnery vidí GPU:

```bash
docker run --rm --gpus all nvidia/cuda:12.1.0-base-ubuntu22.04 nvidia-smi
```

## 2. Stažení kódu

```bash
git clone https://github.com/michaelkalus/InkScriptio.git inkscriptio
cd inkscriptio
cp .env.example .env
```

## 3. Povinná nastavení

Upravte `.env`. Tyto hodnoty je nutné nastavit před prvním spuštěním:

| Proměnná | Co nastavit |
|---|---|
| `SECRET_KEY` | Dlouhý náhodný řetězec. S výchozí zástupnou hodnotou se aplikace odmítne spustit. Vygenerujete ho příkazem `docker run --rm python:3.11-slim python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `DB_PASSWORD` a `POSTGRES_PASSWORD` | Stejné silné heslo v obou. PostgreSQL je dostupný jen uvnitř sítě Dockeru, zástupnou hodnotu ale přesto nenechávejte |
| `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_EMAIL`, `DJANGO_SUPERUSER_PASSWORD` | První administrátorský účet. Dokud je heslo `change-me`, žádný účet se nevytvoří. Po prvním spuštění heslo z `.env` odstraňte |
| `ALLOWED_HOSTS` | Čárkami oddělené názvy hostitelů a IP adresy, které budou uživatelé zadávat do prohlížeče, například `localhost,transcribe.example.com` |
| `SITE_URL` | Veřejná adresa aplikace, používá se v e-mailech, například `https://transcribe.example.com` |
| `WHISPER_DEVICE` / `WHISPER_COMPUTE` | `cuda` / `float16` na GPU NVIDIA (`cpu` / `int8` bez GPU) |

Ponechte `DEBUG=False`. `DEBUG=True` je jen pro lokální vývoj.

Pokud se uživatelé k aplikaci připojují přes HTTPS na reverzní proxy, nastavte
také `CSRF_TRUSTED_ORIGINS` (viz [Konfigurace](configuration.md#reverzni-proxy-a-https)).

## 4. Spuštění

```bash
APP_VERSION=$(git describe --tags --always) docker compose up -d --build
docker compose logs -f web
```

První sestavení stahuje několik gigabajtů balíčků Pythonu a chvíli trvá. Při
prvním spuštění kontejner `web` automaticky:

1. provede migrace databáze,
2. shromáždí statické soubory a zkompiluje překlady,
3. vytvoří administrátorský účet z proměnných `DJANGO_SUPERUSER_*`,
4. stáhne model pro přepis uvedený ve `WHISPER_DEFAULT_MODEL`
   (nebo seznam z `WHISPER_DOWNLOAD_MODELS`),
5. stáhne modely pyannote pro diarizaci, pokud je nastaven `WHISPERX_HF_TOKEN`,
6. stáhne volitelné modely, které jste povolili pomocí `DOWNLOAD_*_MODEL=true`.

Na serveru otevřete `http://localhost:8000` (port lze změnit proměnnou
`WEB_PORT`). Z jiných počítačů se přihlásíte jen přes
[HTTPS](configuration.md#reverzni-proxy-a-https): přihlašovací cookies se přes
prosté HTTP neposílají a přihlášení skončí chybou „CSRF verification failed“.

## 5. První přihlášení

1. Přihlaste se administrátorským účtem.
2. Otevřete administrační rozhraní na `/admin/` a přejděte do **Site Settings**.
3. Zkontrolujte:
   - **Default model** a **default strategy** (výchozí model a strategie)
   - **Enabled models** (které lokální a cloudové modely si uživatelé mohou vybrat)
   - **Secure mode**: dva přepínače, jeden pro přepis a jeden pro shrnutí
     (každý vypne daný druh cloudového zpracování pro všechny kromě
     superuživatelů)
   - **Retention** (jak dlouho se uchovávají soubory, přepisy a shrnutí)
4. Panelem **System Diagnostics** na téže stránce otestujte soubory modelů,
   Redis/Celery, Ollamu a e-mail.
5. Vytvořte uživatelům účty v sekci **Users** (viz [Uživatelé](users.md)),
   nebo nastavte
   [jednotné přihlášení](sso.md).

Každé pole na stránce popisuje [Site Settings](site-settings.md).

## 6. Doporučené další kroky

- [Diarizace mluvčích](configuration.md#diarizace-mluvcich-pyannote), ke které
  potřebujete bezplatný token Hugging Face
- [Shrnutí přes Ollamu](configuration.md#shrnuti-pres-ollamu)
- [HTTPS za reverzní proxy](configuration.md#reverzni-proxy-a-https)
- [Zálohy](operations.md#zalohovani-a-obnova)

## Windows

Na Windows běží kontejnery v Docker Desktopu, uvnitř WSL 2. Co bylo otestováno,
uvádí stránka [Hardware a platformy](hardware.md#windows). Postupujte podle
kroků výše s těmito rozdíly.

**1. Instalace předpokladů.** Potřebujete aktuální ovladač NVIDIA pro Windows.
NVIDIA Container Toolkit potřeba není a uvnitř WSL se žádný ovladač neinstaluje.
V PowerShellu **jako správce** spusťte postupně:

```powershell
dism /online /enable-feature /featurename:VirtualMachinePlatform /all /norestart
winget install -e --id Microsoft.WSL
winget install -e --id Git.Git
winget install -e --id Docker.DockerDesktop
```

Restartujte počítač, otevřete Docker Desktop a potvrďte podmínky (přihlášení
můžete přeskočit). Ve větších organizacích je Docker Desktop placený, ověřte si
[jeho licenci](https://docs.docker.com/subscription/desktop-license/). Až
ukáže **Engine running**, ověřte v novém okně PowerShellu GPU příkazem
`docker run` z kroku 1.

**2. Stažení kódu a úprava `.env`.** Příkazy z kroku 2 fungují i v PowerShellu.
Klon může být na disku `C:`. Soubor upravíte příkazem `notepad .env`.

**3. Spuštění.** Verze se v PowerShellu nastavuje jinak:

```powershell
$env:APP_VERSION = git describe --tags --always
docker compose up -d --build
docker compose logs -f web
```

Až log ukáže spuštění serveru, otevřete `http://localhost:8000`. Dokud se
nestáhnou modely pro přepis, stránka neodpovídá; není to chyba. Brána Windows
Firewall se zeptá na **Docker Desktop Backend**: **Povolit** zvolte jen tehdy,
když se mají připojovat i jiné počítače (ty navíc potřebují
[HTTPS](configuration.md#reverzni-proxy-a-https)).

**4. Zálohování jinak.** Pro zálohu databáze nepoužívejte ve Windows PowerShellu
5.1 přesměrování `>`: změní binární data a poškození se ukáže až při obnově.
Soubor vytvořte v kontejneru a zkopírujte ven:

```powershell
docker compose exec -T postgres sh -c 'pg_dump -U $POSTGRES_USER -Fc -f /tmp/inkscriptio.dump $POSTGRES_DB'
docker compose cp postgres:/tmp/inkscriptio.dump inkscriptio.dump
docker compose exec -T postgres rm /tmp/inkscriptio.dump
tar -C data -czf inkscriptio-media.tar.gz media
```

Pokud máte nastavenou proměnnou `DATA_DIR`, použijte místo `data` tuto složku.
Obnova:

```powershell
docker compose stop web celery-local celery-summary celery-cloud celery-beat
docker compose cp inkscriptio.dump postgres:/tmp/inkscriptio.dump
docker compose exec -T postgres sh -c 'pg_restore -U $POSTGRES_USER -d $POSTGRES_DB --clean --if-exists /tmp/inkscriptio.dump'
docker compose exec -T postgres rm /tmp/inkscriptio.dump
tar -C data -xzf inkscriptio-media.tar.gz
docker compose up -d
```

Dobré vědět:

- Po restartu Windows se aplikace sama nespustí. V Docker Desktopu zapněte
  **Settings → General → Start Docker Desktop when you sign in to your
  computer**, kontejnery se pak spustí s ním. Do Windows se i tak musí někdo
  přihlásit, pro bezobslužný server proto použijte Linux.
- S daty na disku `C:` se model pro první úlohu po spuštění načítá pomalu: živý
  text se objevil asi po 45 s, Parakeet se načítal 75 s. Modely
  NVIDIA se načítají znovu pro každou úlohu, což trvá jednu až tři minuty, viz
  [měření](hardware.md#rtx-5070-ti).
- WSL 2 smí ve výchozím stavu použít polovinu paměti počítače. Limit změníte
  v souboru `%UserProfile%\.wslconfig`.

## Užitečné příkazy

```bash
# Logy
docker compose logs -f web
docker compose logs -f celery-local

# Vytvoreni dalsiho administratorskeho uctu
docker compose exec web python manage.py createsuperuser

# Rucni stazeni modelu
docker compose exec web python scripts/download_models.py large-v3
docker compose exec web python scripts/download_pyannote_models.py

# Zastaveni
docker compose down
```

## Vývojové prostředí bez Dockeru

Pro práci na kódu můžete aplikaci spustit přímo:

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install --no-deps -r requirements.txt   # cely ML stack, velky
cp .env.example .env                        # nastavte DEBUG=True a lokalni databazi
python manage.py migrate
python manage.py runserver
celery -A inkscriptio worker -Q local_queue --concurrency=1 -l info
```

Lehčí prostředí, které stačí ke spuštění testů, popisuje
[CONTRIBUTING.md](https://github.com/michaelkalus/InkScriptio/blob/main/CONTRIBUTING.md).
