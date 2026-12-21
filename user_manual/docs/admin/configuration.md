# Konfigurace

Všechna nastavení jsou v souboru `.env` vedle `docker-compose.yml`;
`.env.example` popisuje každou proměnnou. Nastavení, která administrátoři mění
za běhu (povolené modely, retence, secure mode, přepínač SSO), jsou
v administračním rozhraní v sekci **Site Settings**.

Po změně `.env` spusťte `docker compose up -d`, aby se kontejnery vytvořily
znovu.

## Modely pro přepis

```ini
WHISPER_DEVICE=cuda            # nebo cpu
WHISPER_COMPUTE=float16        # int8 na CPU
WHISPER_DEFAULT_MODEL=whisperx-large-v3
# Stazeni vice modelu Whisper pri startu (oddelene carkami):
# WHISPER_DOWNLOAD_MODELS=large-v3,turbo
# Po stazeni modelu zakazte aplikaci, aby se kvuli nim pripojovala
# na Hugging Face:
WHISPER_LOCAL_FILES_ONLY=False
```

Názvy modelů Whisper: `tiny`, `base`, `small`, `medium`, `large-v3`, `turbo`.
`whisperx-large-v3` používá váhy `large-v3` se zarovnáním na úrovni slov.

Volitelné modely se stáhnou při příštím startu, když nastavíte:

```ini
DOWNLOAD_PARAKEET_MODEL=true   # NVIDIA Parakeet TDT 0.6B v3, asi 2.5 GB
DOWNLOAD_CANARY_MODEL=true     # NVIDIA Canary 1B v2, asi 6.4 GB
DOWNLOAD_QWEN3_MODEL=true      # Qwen3-ASR 1.7B, asi 3 GB
```

Potom je povolte v **Site Settings → Enabled Models**. Když není zaškrtnuto
nic, znamená to „nabízejí se všechny modely“.

Které jazyky přepisu si uživatelé mohou vybrat, se nastavuje v **Site Settings
→ Transcription Languages** (ve výchozím stavu čeština a angličtina). Co který
model podporuje, popisuje stránka [Jazyky přepisu](languages.md).

Dlouhé nahrávky se dělí na chunky (výchozí délka 10 minut s 5sekundovým
překryvem, **Site Settings → Chunking**). Na GPU s menší pamětí délku chunku
snižte.

## Diarizace mluvčích (pyannote)

Diarizace označuje, kdo kdy mluvil. Používá modely `pyannote` s podmíněným
přístupem, jejichž podmínky musíte jednou přijmout na Hugging Face:

1. Vytvořte si bezplatný účet na [huggingface.co](https://huggingface.co).
2. Vytvořte přístupový token s oprávněním ke čtení na
   [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens).
3. Jako přihlášený uživatel otevřete stránky obou modelů a přijměte jejich
   podmínky:
   - [pyannote/segmentation-3.0](https://huggingface.co/pyannote/segmentation-3.0)
   - [pyannote/speaker-diarization-3.1](https://huggingface.co/pyannote/speaker-diarization-3.1)
4. Přidejte token do `.env` a restartujte:

```ini
WHISPERX_HF_TOKEN=hf_...
```

Modely (asi 500 MB) se stáhnou při příštím startu. Samotná diarizace běží
lokálně a žádný zvuk server neopouští, token ale musí zůstat platný: knihovna
při každém načtení pipeline ověřuje soubory modelů u Hugging Face. Pokud je
token zneplatněn, přepis se přesto dokončí, jen bez označení mluvčích. Bez
tokenu přepis také funguje, jen bez označení mluvčích.

Které části nahrávky obsahují řeč, určuje WhisperX detektorem Silero. Ten se
jednou stáhne z GitHubu přes `torch.hub` do svazku `torch_cache`; na serveru
bez přístupu k internetu zkopírujte tuto cache z jiné instalace. Pokud se
Silero nepodaří načíst, použije se detektor pyannote z WhisperX a zapíše se
varování; lze ho zvolit i ručně přes `WHISPERX_VAD_METHOD=pyannote`, v našem
testu ale vynechával celé pasáže (viz [hardware](hardware.md)).

## Shrnutí přes Ollamu

Shrnutí generuje server [Ollama](https://ollama.com), který provozujete vy.
Text přepisu se posílá na tento server a nikam jinam.

**Ollama na hostiteli (doporučeno):**

```ini
OLLAMA_BASE_URL=http://host.docker.internal:11434/v1
```

`host.docker.internal` je v `docker-compose.yml` namapován na hostitele. Ollama
musí naslouchat na adrese dostupné z kontejnerů (například
`OLLAMA_HOST=0.0.0.0`); tento port chraňte firewallem.

**Ollama v Dockeru:**

```bash
docker compose --profile ollama up -d
```

```ini
OLLAMA_BASE_URL=http://ollama:11434/v1
```

**Modely a kontextové okno.** Přepisy jsou dlouhé, takže model potřebuje větší
kontextové okno, než je výchozí hodnota Ollamy. Pomocný skript stáhne základní
model a vytvoří variantu s velikostí kontextu, kterou zadáte:

```bash
python3 scripts/setup_ollama_model.py qwen3:8b 24000     # vejde se na GPU s 12 GB
python3 scripts/setup_ollama_model.py qwen3:8b 120000    # velky kontext, bezi castecne nebo zcela na CPU
python3 scripts/setup_ollama_model.py                    # vypise nainstalovane modely
```

```ini
OLLAMA_MODEL=qwen3-8b-24k          # vychozi model
OLLAMA_MODEL_LARGE=qwen3-8b-120k   # volitelne, pouzije se automaticky pro dlouhe prepisy
```

Použít lze jakýkoli model Ollamy. Když necháte `OLLAMA_MODEL_LARGE` prázdné,
použije se vždy výchozí model; velmi dlouhé přepisy pak mohou překročit jeho
kontextové okno. Na GPU s 12 GB a méně nastavte na serveru Ollama
`OLLAMA_NUM_PARALLEL=1`, aby se model vešel celý na GPU. Ollama si paměť pro
kontext vyhradí pro každý souběžný požadavek zvlášť, takže vyšší hodnota ji
násobí a část modelu skončí na CPU. InkScriptio posílá vždy jen jedno shrnutí
najednou, takže o nic nepřijdete. Je-li Ollama na hostiteli nainstalovaná jako
služba systemd:

```bash
sudo systemctl edit ollama
# pod [Service] pridejte:
#   Environment="OLLAMA_NUM_PARALLEL=1"
sudo systemctl daemon-reload && sudo systemctl restart ollama
```

Velký model se zvolí automaticky, když je přepis delší než přibližně
45 000 odhadovaných tokenů.

Tři proměnné `OLLAMA_*` pouze předvyplní **Site Settings** při prvním startu
aplikace. Potom se adresa i názvy modelů čtou ze
[Site Settings](site-settings.md#ai-summarization-ollama), takže pozdější změny
patří tam.

`scripts/benchmark_ollama.py` měří počet tokenů za sekundu proti libovolnému
serveru Ollama a nemá žádné závislosti:

```bash
python3 scripts/benchmark_ollama.py http://localhost:11434 qwen3-8b-24k
```

Šablony shrnutí si uživatelé spravují v **Nastavení → Šablony shrnutí**; globální šablony se
spravují v administračním rozhraní. Výstup LLM může být chybný nebo neúplný:
berte shrnutí jako koncept a ověřujte ho proti přepisu.

## Jednotné přihlášení (Microsoft Entra ID)

InkScriptio podporuje přihlášení přes Microsoft Entra ID (Azure AD) pomocí
OpenID Connect, souběžně s lokálními účty. Jiní poskytovatelé identity zatím
podporováni nejsou (viz [roadmapa](https://github.com/michaelkalus/InkScriptio/blob/main/ROADMAP.md)).

1. V portálu Azure vytvořte **App registration** (single tenant).
2. Přidejte redirect URI `https://<vase-domena>/oidc/callback/` (typ Web).
3. Vytvořte client secret.
4. Volitelně, chcete-li omezit přístup podle skupin: **Token configuration →
   Add groups claim → Groups assigned to the application** a skupinu aplikaci
   přiřaďte. Viz [Omezení přístupu podle skupin](#omezeni-pristupu-podle-skupin);
   nevolte „Security groups“.
5. Přidejte do `.env` a restartujte:

```ini
AZURE_SSO_CLIENT_ID=...
AZURE_SSO_CLIENT_SECRET=...
AZURE_SSO_TENANT_ID=<ID vaseho tenantu, ne "common">
```

6. V **Site Settings** zapněte **SSO enabled** a případně vyplňte Object ID
   povolených skupin. Dokud je tento přepínač vypnutý, server přihlášení přes
   SSO odmítá.

Na co pamatovat:

- **Prázdný seznam skupin povolí každý účet ve vašem tenantu**, včetně
  hostovských účtů. Pro produkční provoz nastavte aspoň jednu skupinu.
- Účet je navázán na identitu u poskytovatele (vydavatel a subjekt
  přihlašovacího tokenu), **ne na e-mailovou adresu**. Přihlášení s e-mailovou
  adresou existujícího účtu, který na tuto identitu navázán není, je odmítnuto;
  administrátor může navázání povolit pro jedno přihlášení, viz
  [Navázání existujícího účtu na SSO](users.md#navazani-existujiciho-uctu-na-sso).
- Tokeny vydané pro jiný tenant než `AZURE_SSO_TENANT_ID` jsou odmítnuty.
- Uživatelé vytvoření přes SSO nemají lokální heslo.
- Odebrání uživatele z tenantu nezruší API klíče, které si vytvořil. Při
  odchodu uživatele deaktivujte jeho účet v administračním rozhraní.

### Omezení přístupu podle skupin

Aplikace při každém přihlášení přes SSO porovná claim `groups` v přihlašovacím
tokenu se seznamem v **Site Settings → `sso_allowed_group_ids`**. Když žádná ze
skupin uživatele na seznamu není, přihlášení se odmítne. Aby claim v tokenu
byl, je v Entra ID potřeba nastavit tři věci. Názvy nabídek níže jsou od
Microsoftu a mohou se změnit.

1. **App registration → Token configuration → Add groups claim** a zvolte
   **Groups assigned to the application**.
2. **Enterprise applications → vaše aplikace → Users and groups → Add
   user/group**, vyberte skupinu a zvolte **Assign**. Bez tohoto přiřazení se
   claim neposílá, ani když je krok 1 hotový.
3. **Groups → vaše skupina** a zkopírujte její **Object ID**. Zadejte ho do
   Site Settings jako seznam JSON, například
   `["a1b2c3d4-e5f6-7890-abcd-ef1234567890"]`. Více skupin patří do téhož
   seznamu.

Proč ne „Security groups“: tato volba vkládá do tokenu všechna členství
uživatele ve skupinách a Entra ID claim úplně vynechá, když je uživatel ve více
než zhruba 200 skupinách. Aplikace pak nevidí žádné skupiny a uživatele
odmítne, přestože je ve správné skupině. „Groups assigned to the application“
posílá jen skupiny přiřazené v kroku 2, bez ohledu na jejich celkový počet.

Nastavení si můžete ověřit v **Manifestu** aplikace:
`"groupMembershipClaims": "ApplicationGroup"`.

### Řešení potíží s SSO

Odmítnutý uživatel vidí vždy stejnou obecnou hlášku, důvod proto hledejte
v auditu (**Audit Events**, typ `SSO Login Failed`) a v `inkscriptio.log`.

| Projev | Příčina a řešení |
|---|---|
| Microsoft zobrazí `AADSTS50011` nebo nesoulad redirect URI | Redirect URI v App registration musí být přesně `https://<vase-domena>/oidc/callback/`, včetně lomítka na konci |
| Na přihlašovací stránce chybí tlačítko SSO | Chybí některá proměnná `AZURE_SSO_*`, aplikace nebyla po jejich doplnění restartována, nebo je vypnuté **SSO enabled**. Při uložení Site Settings se zobrazí upozornění na chybějící proměnné |
| „SSO sign-in failed due to a configuration error“ | Požadavek na Microsoft selhal: chybný nebo prošlý client secret, chybné ID tenantu |
| Uživatel z povolené skupiny je odmítnut; v logu je `not in allowed groups` | Skupina není aplikaci přiřazená, nebo je claim nastavený jako „Security groups“ a uživatel je v příliš mnoha skupinách. Viz výše |
| Nový uživatel je odmítnut, přestože skupiny sedí | `sso_auto_create_users` je vypnuté a daná osoba nemá účet navázaný na svou identitu |
| Osoba s existujícím účtem je odmítnuta; v auditním logu je `SSO Link Refused` | Účet s touto e-mailovou adresou není na tuto identitu navázán (`link_not_allowed`), adresu mají dva účty (`ambiguous_email`) nebo ji jiný účet používá jako uživatelské jméno (`username_taken`). Viz [Navázání existujícího účtu na SSO](users.md#navazani-existujiciho-uctu-na-sso) |
| **SSO / Azure AD** v System Diagnostics hlásí nedostupný endpoint JWKS | Server potřebuje odchozí HTTPS na `login.microsoftonline.com` |

## Reverzní proxy a HTTPS

Provozujte InkScriptio za reverzní proxy, která ukončuje TLS (Caddy, Nginx
Proxy Manager, Traefik, nginx). Prohlížeče povolují nahrávání z mikrofonu jen
přes HTTPS (nebo na `localhost`), takže živé nahrávání HTTPS vyžaduje.

```ini
ALLOWED_HOSTS=transcribe.example.com
SITE_URL=https://transcribe.example.com
CSRF_TRUSTED_ORIGINS=https://transcribe.example.com
SECURE_SSL_REDIRECT=False      # proxy uz presmerovava HTTP na HTTPS
# Webovy port zverejnete jen na rozhrani, ktere pouziva proxy:
WEB_BIND_IP=127.0.0.1          # nebo LAN adresa hostitele
```

Požadavky na proxy:

- **Podpora WebSocketů** pro `/ws/` (živý přepis). V Nginx Proxy Manageru
  zapněte u proxy hostu „Websockets Support“.
- **Velká těla požadavků** pro nahrávání souborů (`client_max_body_size`
  v nginx).
- Předávání hlaviček `X-Forwarded-Proto` a `X-Forwarded-For`. Aplikace pro
  omezení počtu požadavků a pro auditní log důvěřuje **poslední** položce
  `X-Forwarded-For` jako adrese klienta, takže uživatelé nesmějí mít možnost
  dostat se na webový port přímo, mimo proxy. K tomu slouží `WEB_BIND_IP`.

Přibalený profil nginx (`docker compose --profile nginx up -d`) naslouchá na
portu 80 bez TLS. Je přednastaven pro statické soubory, WebSockety a nahrávání
do 500 MB a počítá s tím, že před ním stojí prvek ukončující TLS. Nahraná
média nginx nikdy neservíruje; veškeré přehrávání a stahování jde přes
aplikaci, která ověřuje, že soubor patří přihlášenému uživateli.

Soukromý přístup z vlastních zařízení bez veřejné adresy a reverzní proxy
popisuje stránka [Vzdálený přístup přes Tailscale](tailscale.md).

### nginx s vlastním certifikátem

Nemáte-li jiný prvek, který ukončuje TLS, zvládne to přibalený nginx. Vyjděte
z `docker/nginx.conf` a jeho blok `server` nahraďte dvěma bloky níže; potom
v override souboru Compose zveřejněte port 443 a do služby `nginx` připojte
adresář s certifikátem.

```nginx
# HTTP -> HTTPS
server {
    listen 80;
    server_name transcribe.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    http2 on;
    server_name transcribe.example.com;
    client_max_body_size 500M;

    ssl_certificate     /etc/letsencrypt/live/transcribe.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/transcribe.example.com/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;

    location /static/ {
        alias /app/staticfiles/;
        expires 30d;
        add_header Cache-Control "public, immutable";
    }

    # Zivy prepis: WebSocket, dlouhy timeout
    location /ws/ {
        proxy_pass http://django;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto https;
        proxy_read_timeout 7200s;
    }

    location / {
        proxy_pass http://django;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto https;
        proxy_read_timeout 300s;
        proxy_connect_timeout 300s;
    }
}
```

- Blok `upstream django` z původního souboru ponechte.
- Hlavička `X-Forwarded-For` se adresou klienta **přepisuje**, nepřipojuje se
  k ní, takže klient nemůže svou adresu podvrhnout pro omezení počtu požadavků
  a pro audit.
- Nepřidávejte `location /media/`. Nahrávky se nikdy nesmějí servírovat přímo
  z disku.
- `client_max_body_size` je limit velikosti nahrávaného souboru; zvyšujte ho
  spolu s limitem na případné proxy před ním.

## Cloudoví poskytovatelé (volitelné)

Cloudoví poskytovatelé se nepoužijí nikdy, dokud administrátor nenastaví API
klíč.

| Poskytovatel | Proměnné | K čemu slouží |
|---|---|---|
| OpenAI Whisper API | `OPENAI_API_KEY` | Přepis |
| Google Cloud STT (Chirp 3) | `GOOGLE_APPLICATION_CREDENTIALS`, `GOOGLE_STT_BUCKET`, `GOOGLE_STT_REGION` | Přepis; zvuk se dočasně nahrává do vašeho bucketu GCS |
| ElevenLabs Scribe v2 | `ELEVENLABS_API_KEY` | Přepis |
| Deepgram Nova-3 | `DEEPGRAM_API_KEY`, `DEEPGRAM_REGION` | Přepis, živý přepis |
| Anthropic Claude | `ANTHROPIC_API_KEY` | Shrnutí; navíc vyžaduje zapnuté **Cloud summarization enabled** v Site Settings |

Důležité: jakmile je API klíč poskytovatele přepisu nastaven, jeho model se
nabízí uživatelům, kteří nejsou v secure mode, pokud seznam neomezíte v **Site
Settings → Enabled Models**. Chcete-li instalaci udržet čistě lokální,
nenastavujte klíče poskytovatelů a jako druhou pojistku zapněte v Site Settings
**Secure mode**. Viz [Soukromí a tok dat](privacy-and-data-flow.md).

Pro Google Cloud STT vytvořte bucket s pravidlem životního cyklu na jeden den,
přidělte na něm servisnímu účtu roli `roles/storage.objectAdmin` a použijte
konkrétní region (`eu`, `us`, …), protože Chirp 3 není v regionu `global`
dostupný. Příkazy najdete v `.env.example`.

**Náklady.** Cloudoví poskytovatelé účtují to, co jim pošlete, a InkScriptio
útratu nesleduje ani se nezastaví na rozpočtu.
[Usage Report](site-settings.md#usage-report) ukazuje délku zvuku a tokeny podle
uživatelů a modelů, ne peníze. Než poskytovatele zapnete:

- nastavte v konzoli poskytovatele rozpočet nebo limit využití a upozornění;
- v **Enabled Models** nabídněte jen modely, za které chcete platit;
- účtům, které mají zůstat lokální, vynuťte secure mode (viz
  [Uživatelé](users.md#admin-controls)).

## Nahrávání z URL a SharePoint

Uživatelé mohou vložit přímý odkaz na mediální soubor. Server odmítá odkazy,
které vedou na soukromé nebo interní adresy (localhost, vaše LAN, síť Dockeru).
Pokud potřebujete stahovat nahrávky z vlastní sítě, nastavte
`URL_DOWNLOAD_ALLOW_PRIVATE=True`.

Odkazy SharePointu a OneDrivu sdílené jako „kdokoli s odkazem“ fungují bez
konfigurace. Odkazy omezené na organizaci vyžadují samostatnou registraci
aplikace v Azure (`AZURE_AD_CLIENT_ID`, `AZURE_AD_CLIENT_SECRET`,
`AZURE_AD_TENANT_ID`, `AZURE_AD_REDIRECT_URI`) s delegovanými oprávněními
`Files.Read` a `User.Read`.

## E-mail

```ini
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.example.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=...
EMAIL_HOST_PASSWORD=...
DEFAULT_FROM_EMAIL=InkScriptio <noreply@example.com>
```

E-mail se používá pro uvítací zprávy s odkazem na nastavení hesla a pro
volitelná upozornění „přepis je hotový“. Bez nastavení SMTP se e-maily zapisují
do logu kontejneru.

## Datové adresáře

Všechna trvalá data jsou pod `DATA_DIR` (výchozí `./data` vedle
`docker-compose.yml`):

| Podadresář | Obsah |
|---|---|
| `postgres/` | Databáze |
| `media/` | Nahraný a zaznamenaný zvuk a video |
| `models/` | Stažené modely pro přepis a diarizaci |
| `logs/` | Logy aplikace |
| `redis/` | Stav front |
| `static/` | Shromážděné statické soubory |
| `torch_cache/` | Model pro detekci hlasové aktivity, který používá lokální živý přepis, a modely diarizace mluvčích pyannote (`torch_cache/pyannote/`) |
| `ollama/` | Modely Ollamy (jen s profilem `ollama`) |
| `tailscale/` | Identita zařízení pro sidecar Tailscale (jen s profilem `tailscale`) |

```ini
DATA_DIR=/srv/inkscriptio
```

## Sdílení GPU s jiným softwarem

CUDA nemá priority, takže si dva programy na jedné GPU mohou navzájem vyčerpat
paměť. InkScriptio nabízí volitelný kooperativní zámek v podobě souboru: před
lokálním přepisem, diarizací nebo shrnutím přes Ollamu worker zapíše
`<GPU_LOCK_DIR>/gpu.lock`, uvolní ze serveru Ollama všechny modely a po
skončení úlohy soubor odstraní. Ostatní software může soubor sledovat a svou
práci na GPU pozastavit.

```ini
GPU_LOCK_HOST_DIR=/data/gpu-lock   # adresar na hostiteli pripojeny jako /gpu-lock
GPU_LOCK_DIR=/gpu-lock             # prazdne = funkce vypnuta (vychozi)
GPU_LOCK_UNLOAD_OLLAMA=True
GPU_LOCK_SUMMARY=True
GPU_LOCK_STALE_SECONDS=7200
GPU_LOCK_UNLOAD_TIMEOUT=60
```

## Ostatní nastavení

| Proměnná | Účel |
|---|---|
| `ADMIN_URL` | Cesta k administračnímu rozhraní (výchozí `admin/`) |
| `SECURITY_CONTACT` | Kontakt zveřejněný na `/.well-known/security.txt`, například `mailto:security@example.com`. Prázdné: soubor se nezveřejní |
| `CACHE_URL` | Úložiště počítadel limitů (přihlášení, nahrávání). `redis://redis:6379/1` je uloží do Redisu, kde přežijí restart a sdílejí je všechny procesy; databáze 0 patří Celery. Prázdné: malá cache v paměti webového procesu (300 položek, po restartu prázdná). Při nedostupném Redisu skončí přihlášení a další omezované akce chybou serveru |
| `API_MAX_UPLOAD_MB` | Limit velikosti souboru nahrávaného přes `POST /api/v1/recordings` (výchozí 200) |
| `WEB_PORT`, `WEB_BIND_IP` | Zveřejněný port a adresa, na které webový kontejner naslouchá |
