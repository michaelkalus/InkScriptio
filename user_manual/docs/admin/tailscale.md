# Vzdálený přístup přes Tailscale

[Tailscale](https://tailscale.com) je služba třetí strany, která mezi vašimi
zařízeními vytvoří soukromou šifrovanou síť (*tailnet*). Volitelný profil
`tailscale` v Docker Compose přidá malý pomocný kontejner (sidecar), který se
připojí do **vašeho** tailnetu a zpřístupní v něm webové rozhraní InkScriptio
přes HTTPS, například na `https://inkscriptio.vas-tailnet.ts.net`.

InkScriptio funguje i bez něj. Dokud profil nezapnete, nic se nemění, a lze
jej kombinovat s [reverzní proxy](configuration.md#reverzni-proxy-a-https).

## Co získáte a co ne

- Přístup odkudkoli bez veřejné IP adresy, přesměrování portů a reverzní
  proxy.
- Tailscale se neinstaluje na hostitele, na kterém běží Docker.
- Platný HTTPS certifikát a stálé jméno (MagicDNS), takže funguje i živé
  nahrávání z mikrofonu.
- Lokální přístup (`http://host:WEB_PORT`) funguje dál, i když Tailscale
  neběží.

Omezení:

- **Jen soukromý přístup.** Každé klientské zařízení potřebuje Tailscale a
  musí být ve vašem tailnetu. Veřejné sdílení (Tailscale Funnel) se záměrně
  nepoužívá.
- Zveřejněno je jen webové rozhraní. PostgreSQL, Redis, workery ani samotný
  hostitel nejsou z tailnetu dostupné.
- Sidecar používá váš vlastní účet Tailscale; platí pro něj limity a podmínky
  vašeho tarifu.

## 1. Připravte tailnet

1. Založte si účet na [tailscale.com](https://tailscale.com) a nainstalujte
   Tailscale na zařízení, ze kterých se chcete připojovat (počítač, telefon).
2. V administraci Tailscale otevřete **DNS** a zapněte **MagicDNS** a
   **HTTPS Certificates**. Jména zařízení s HTTPS se objevují ve veřejných
   záznamech o vydaných certifikátech (certificate transparency), proto do
   `TAILSCALE_HOSTNAME` nedávejte nic citlivého.
3. Otevřete **Settings → Keys → Generate auth key**. Volby *Reusable* a
   *Ephemeral* nechte vypnuté (zařízení typu ephemeral se odstraní, kdykoli
   přejde do stavu offline). Klíč se použije jednou, při prvním přihlášení.

## 2. Zapněte profil

Postup je stejný pro novou i stávající instalaci. Do `.env` doplňte:

```ini
COMPOSE_PROFILES=tailscale        # s dalšími profily: COMPOSE_PROFILES=nginx,tailscale
TAILSCALE_AUTHKEY=tskey-auth-...
TAILSCALE_HOSTNAME=inkscriptio    # změňte, pokud provozujete více instancí
```

Spusťte a zkontrolujte stav:

```bash
docker compose up -d
scripts/tailscale_status.sh
```

```
Tailscale status: Connected (HTTPS available)
Local access:     http://localhost:8000
Tailscale access: https://inkscriptio.vas-tailnet.ts.net
Tailscale IP:     100.x.y.z
Add to ALLOWED_HOSTS: inkscriptio.vas-tailnet.ts.net
Add to CSRF_TRUSTED_ORIGINS: https://inkscriptio.vas-tailnet.ts.net
```

Použijte adresu, kterou skript vypíše, ne tu, kterou čekáte: je-li jméno ve
vašem tailnetu už obsazené, Tailscale k němu přidá příponu (`inkscriptio-1`).

Bez klíče skript ve stavu `Authentication required` vypíše přihlašovací
odkaz. Sidecar jej každou minutu obnovuje, takže odkaz funguje jen tehdy,
když jej otevřete a zařízení schválíte během té minuty; spolehlivou cestou
je klíč.

## 3. Povolte adresu v aplikaci

Obě hodnoty, které skript vypíše, doplňte do `.env` (stávající položky
ponechte, oddělují se čárkou) a změnu použijte:

```ini
ALLOWED_HOSTS=localhost,192.168.1.10,inkscriptio.vas-tailnet.ts.net
CSRF_TRUSTED_ORIGINS=https://inkscriptio.vas-tailnet.ts.net
```

```bash
docker compose up -d
```

Do té doby adresa odpovídá `Bad Request (400)`.

## 4. Odstraňte klíč

Jakmile se zařízení objeví v administraci Tailscale, smažte
`TAILSCALE_AUTHKEY` z `.env` a znovu spusťte `docker compose up -d`.
Aplikační kontejnery načítají celý `.env`, takže by jim klíč jinak zůstal
v prostředí.

Identita je uložena v `DATA_DIR/tailscale` a přežije restarty i aktualizace
aplikace. Zvažte vypnutí expirace klíče zařízení (**Machines → … → Disable
key expiry**); jinak je po uplynutí lhůty (výchozí 180 dní) nutné zařízení
ověřit znovu.

S profilem zapsaným v `.env` nemusíte myslet na `--profile tailscale`: obyčejné
`docker compose up -d`, i po aktualizaci, nechá sidecar běžet. Bez něj
k příkazům na této stránce přidejte `--profile tailscale`.

## Používání

- Připojte počítač nebo telefon do svého tailnetu a otevřete adresu
  `https://…ts.net`. Do InkScriptio se přihlašujete jako obvykle; Tailscale
  zajišťuje jen síťovou cestu.
- `SITE_URL` zůstává adresou používanou v odkazech v e-mailech. Na adresu
  `ts.net` ji nastavte jen tehdy, když tailnet používají všichni příjemci.
- Zařízení bez Tailscale se na adresu nedostanou, ani přes subnet router:
  sidecar nepřijímá žádné směrované podsítě a jméno `ts.net` se mimo tailnet
  nepřeloží. Nainstalujte Tailscale na klientské zařízení.

### Jednotné přihlášení (SSO)

Místní účty fungují na adrese v tailnetu bez dalšího nastavení. Přihlášení
přes [Microsoft Entra ID](configuration.md#jednotne-prihlaseni-microsoft-entra-id)
vrací uživatele na adresu, ze které přišel, takže je nutné zaregistrovat i
adresu v tailnetu: v registraci aplikace přidejte vedle adresy pro hlavní
doménu druhou redirect URI
`https://inkscriptio.vas-tailnet.ts.net/oidc/callback/` (typ Web).

## Aktualizace, vypnutí, reset

```bash
# Aktualizace aplikace (sidecar a jeho identita zůstanou beze změny)
docker compose up -d --build

# Vypnutí: zastavte a odstraňte sidecar, pak odeberte "tailscale"
# z COMPOSE_PROFILES. Data aplikace i identita zůstanou zachovány.
docker compose --profile tailscale rm -sf tailscale

# Opětovné zapnutí: vraťte profil a spusťte "docker compose up -d".
# Použije se uložená identita; dokud platí, nový klíč není potřeba.

# Reset identity: vypněte podle postupu výše, smažte stavový adresář
# a odstraňte zařízení v administraci Tailscale.
sudo rm -rf data/tailscale   # nebo $DATA_DIR/tailscale
```

K odebrání zařízení nepoužívejte `tailscale logout` uvnitř sidecaru:
kontejner se ukončí, jakmile opustí připojený stav, příkaz skončí chybou a
zařízení v seznamu zůstane. Odstraňte je v administraci.

Chcete-li aktualizovat samotný Tailscale, změňte značku image služby
`tailscale` v `docker-compose.yml`; verze je připnutá záměrně.

`docker compose down` bez profilu nechá sidecar běžet. Použijte
`docker compose --profile tailscale down`, nebo ponechte profil
v `COMPOSE_PROFILES`.

## Řešení potíží

`scripts/tailscale_status.sh` hlásí jeden z těchto stavů. Klíč nikdy
nevypisuje.

| Stav | Význam a náprava |
|---|---|
| `Disabled` | Profil není zapnutý. Lokální přístup není dotčen |
| `Starting` | Počkejte několik sekund a spusťte skript znovu |
| `Authentication required` | Chybí platná identita: nastavte `TAILSCALE_AUTHKEY` (nový klíč, pokud byl starý už použit nebo vypršel) a spusťte `docker compose --profile tailscale up -d --force-recreate tailscale` |
| `Connected` | Zařízení je v tailnetu, ale HTTPS není dostupné: na stránce DNS zapněte MagicDNS a HTTPS Certificates, pak `docker compose restart tailscale` |
| `Connected (HTTPS available)` | Vše funguje; skript vypíše adresu |
| `Disconnected` | Kontejner sidecaru je zastavený: `docker compose --profile tailscale up -d` |
| `Configuration error` | Selhal Docker nebo sidecar; viz `docker compose --profile tailscale logs tailscale` |

| Projev na adrese `ts.net` | Příčina |
|---|---|
| `502 Bad Gateway` | Kontejner `web` teprve startuje nebo je zastavený (`docker compose ps web`) |
| `Bad Request (400)` | Jméno chybí v `ALLOWED_HOSTS` |
| `CSRF verification failed` při přihlášení | V `CSRF_TRUSTED_ORIGINS` chybí `https://<jméno>` |
| První požadavek trvá několik sekund | Certifikát se vydává při prvním použití |

## Bezpečnostní poznámky

- Na adrese v tailnetu je dostupný jen HTTPS port 443. Tailscale Serve jej
  předává kontejneru `web` po vnitřní síti Dockeru a hlavičky
  `X-Forwarded-For` a `X-Forwarded-Proto` nastavuje sám; hodnoty poslané
  klientem nahradí. V auditním logu je proto adresa klientského zařízení
  v tailnetu.
- Sidecar běží se síťováním v uživatelském prostoru: bez `NET_ADMIN`, bez
  `/dev/net/tun`, bez privilegovaného režimu a bez přístupu k socketu
  Dockeru. Tailscale SSH, směrování podsítí, exit node ani Funnel nejsou
  zapnuté.
- Neměňte službu `tailscale` tak, aby sdílela síť s `web`
  (`network_mode: service:web`), a nepřidávejte do sidecaru nic, co
  naslouchá na portu. Se síťováním v uživatelském prostoru je každý port,
  který v něm naslouchá, dostupný z celého tailnetu mimo Serve.
- Ve výchozím stavu může adresu otevřít každé zařízení ve vašem tailnetu.
  Omezte to [pravidly přístupu Tailscale](https://tailscale.com/kb/1018/acls),
  například zařízení označte tagem a port 443 povolte jen vybraným
  uživatelům.
- Přihlášení do InkScriptio, omezení počtu požadavků a auditní log platí dál.
- S klíčem zacházejte jako s heslem: je jen v `.env` (nikdy jej neukládejte
  do repozitáře) a po prvním přihlášení jej odstraníte. `DATA_DIR/tailscale`
  obsahuje identitu zařízení; chraňte jej stejně jako zbytek `DATA_DIR`.

## Co bylo ověřeno

Kompletně ověřeno na Linuxu (amd64) s NVIDIA GPU a v Dockeru na macOS
(arm64): přihlášení místním účtem i přes Microsoft Entra ID, nahrání souboru
a přepis, živé nahrávání a živý přepis v prohlížeči a přístup z telefonu.
Docker Desktop na Windows ověřen nebyl.
