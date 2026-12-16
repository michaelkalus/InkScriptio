# Jednotné přihlášení (SSO)

InkScriptio umí přihlašovat uživatele přes libovolného poskytovatele identity,
který mluví protokolem **OpenID Connect**: Microsoft Entra ID, Google
Workspace, Keycloak, AD FS, Authentik, Okta a další. Přihlášení přes SSO
funguje souběžně s lokálními účty (jméno a heslo).

Tato stránka popisuje, co je potřeba nastavit u poskytovatele, v souboru
`.env` a v **Site Settings**, jak se aplikace chová k přihlášeným uživatelům
a jak hledat chyby.

## Co je podporováno

- **Jeden poskytovatel na instalaci.** Přihlašovací stránka nabízí jedno
  tlačítko SSO; více poskytovatelů najednou nastavit nelze.
- **Libovolný poskytovatel OpenID Connect**, který zveřejňuje konfigurační
  dokument na adrese `<issuer>/.well-known/openid-configuration`. Adresy pro
  přihlášení, tokeny a podpisové klíče si z něj aplikace zjistí sama, ručně se
  nezadávají.
- **Holé LDAP ani místní Active Directory aplikace přímo neumí.** Postavte
  před ně poskytovatele OpenID Connect, viz
  [LDAP a místní Active Directory](#ldap-a-mistni-active-directory).

## Nastavení v souboru `.env`

Údaje o poskytovateli se čtou ze souboru `.env` při startu aplikace. **Po každé
změně aplikaci restartujte** (`docker compose up -d`), jinak se změna
neprojeví.

| Proměnná | Výchozí | Význam |
|---|---|---|
| `OIDC_ISSUER` | prázdné | Adresa vydavatele (issuer) u poskytovatele, například `https://keycloak.example.com/realms/acme`. Musí přesně odpovídat hodnotě `issuer` v konfiguračním dokumentu poskytovatele. |
| `OIDC_CLIENT_ID` | prázdné | ID klienta (aplikace), které vám vydá poskytovatel. |
| `OIDC_CLIENT_SECRET` | prázdné | Tajný klíč klienta (client secret). |
| `OIDC_SCOPES` | `openid email profile` | Rozsahy (scopes), o které aplikace žádá. Měňte jen podle návodu k poskytovateli (AD FS). |
| `OIDC_SIGN_ALGO` | `RS256` | Algoritmus podpisu tokenu ID. Aplikace přijímá právě jeden. |
| `OIDC_GROUPS_CLAIM` | `groups` | Claim, ve kterém poskytovatel posílá skupiny nebo role. Vnořený claim se zapíše s tečkou, například `realm_access.roles`. Potřebný jen tehdy, když omezujete přístup podle skupin. |
| `OIDC_EMAIL_CLAIM` | `email` | Claim s e-mailovou adresou uživatele. Pro AD FS bez claimu `email` například `upn`. |
| `OIDC_ALLOW_INSECURE_HTTP` | `false` | Povolí poskytovatele na nešifrovaném `http://`. Jen pro testy na vlastním počítači, nikdy v provozu. |
| `OIDC_MAX_UNCHECKED_SECONDS` | `28800` (8 hodin) | Nejdelší doba, po kterou relace SSO smí běžet bez úspěšné kontroly u poskytovatele, v sekundách. Nejmenší možná hodnota je `4500`; menší nebo nečíselná hodnota se nahradí minimem, resp. výchozí hodnotou. Viz [Kontroly relace](#kontroly-relace-a-odhlaseni). |

Zkratka pro **Microsoft Entra ID**. `AZURE_SSO_CLIENT_ID` a
`AZURE_SSO_CLIENT_SECRET` se použijí vždy, když je odpovídající proměnná
`OIDC_*` prázdná (i při vyplněném `OIDC_ISSUER`); `AZURE_SSO_TENANT_ID` platí
jen tehdy, když je `OIDC_ISSUER` prázdné:

| Proměnná | Význam |
|---|---|
| `AZURE_SSO_CLIENT_ID` | Použije se, když `OIDC_CLIENT_ID` je prázdné. |
| `AZURE_SSO_CLIENT_SECRET` | Použije se, když `OIDC_CLIENT_SECRET` je prázdné. |
| `AZURE_SSO_TENANT_ID` | ID tenantu (GUID), jen při prázdném `OIDC_ISSUER`. Aplikace z něj sestaví vydavatele `https://login.microsoftonline.com/<ID tenantu>/v2.0` a navíc odmítne tokeny s jiným tenantem (claim `tid`). |

U poskytovatele zaregistrujte jako **adresu pro přesměrování (redirect URI)**
přesně:

```text
https://<vase-domena>/oidc/callback/
```

včetně lomítka na konci a bez jazykové předpony (`/cs/`, `/en/`).

Tlačítko SSO se na přihlašovací stránce objeví, jen když jsou nastavené
všechny tři údaje (vydavatel, ID klienta, tajný klíč) a v Site Settings je
zapnuté `sso_enabled`.

## Nastavení v Site Settings

**Administrace → Site Settings → SSO (OpenID Connect)**:

| Pole | Výchozí | Význam |
|---|---|---|
| `sso_enabled` | vypnuto | Zobrazí tlačítko SSO na přihlašovací stránce. Dokud je vypnuto, server přihlášení přes SSO odmítá. |
| `sso_provider_name` | Microsoft | Text na tlačítku: „Sign in with …“. Napište název, který uživatelé znají (Microsoft, Google, Keycloak…). |
| `sso_auto_create_users` | zapnuto | Při prvním přihlášení vytvoří nový účet. Je-li vypnuto, přihlásí se jen ti, kdo už mají účet navázaný na svou identitu (nebo účet, u kterého jste navázání povolili). |
| `sso_allowed_group_ids` (**Povolené skupiny**) | prázdné | Skupiny nebo role, které se smějí přihlásit, jako seznam JSON, například `["transcribers"]`. Hodnoty zapisujte **přesně tak, jak je poskytovatel posílá** (Entra ID: Object ID skupiny; Keycloak: název skupiny; AD FS: název skupiny), bez mezer na začátku a na konci; rozlišují se velká a malá písmena. Prázdný seznam = každý, kdo se u poskytovatele přihlásí. |
| `sso_allowed_email_domains` (**Povolené e-mailové domény**) | prázdné | Domény e-mailových adres, které se smějí přihlásit, oddělené čárkou, například `example.com, example.org`. Platí jen přesná shoda: `example.com` nepustí adresu `jan@sub.example.com`. Prázdné = bez omezení. **Pro Google povinné.** |

Obě omezení se kontrolují při každém přihlášení i při každé tiché kontrole
relace, nejen při založení účtu. Když jsou vyplněné obě, musí uživatel splnit
obě.

Jako sdíleného vydavatele pro mnoho organizací aplikace rozpozná jen Google.
U jakéhokoli jiného veřejného poskytovatele identit, kde se může
zaregistrovat kdokoli, pustí prázdné **Povolené skupiny** a **Povolené
e-mailové domény** každého, kdo se tam přihlásí. V takovém případě vždy
vyplňte jeden z obou seznamů.

Ponechte si alespoň jednoho lokálního superuživatele s heslem (ne účet jen
přes SSO). Chybná hodnota v **Povolených skupinách** nebo výpadek
poskytovatele by jinak zablokovaly všechny administrátory, včetně toho, kdo
hodnotu uložil: jeho relace skončí při příští kontrole.

Do pole domén lze zadat jen obyčejné domény ze znaků ASCII; doménu
s diakritikou (IDN) aplikace porovnat neumí, a proto ji formulář odmítne.

Pokud zapnete `sso_enabled` a v `.env` některý údaj chybí, stránka po uložení
zobrazí varování a tlačítko se neobjeví.

## Postupy pro jednotlivé poskytovatele

Názvy nabídek u poskytovatelů se čas od času mění; hledejte nejbližší
odpovídající volbu. Ve všech příkladech nahraďte `example.com` svou doménou.

### Microsoft Entra ID

**U Microsoftu** (Microsoft Entra admin center):

1. **App registrations → New registration.** Supported account types:
   **Accounts in this organizational directory only** (jeden tenant).
   Redirect URI: typ **Web**, `https://<vase-domena>/oidc/callback/`.
2. Na stránce **Overview** si opište **Application (client) ID** a
   **Directory (tenant) ID** (GUID ve tvaru `00000000-0000-0000-0000-000000000000`).
3. **Certificates & secrets → New client secret.** Opište si hodnotu
   (**Value**); později už ji neuvidíte. Poznamenejte si, kdy vyprší.
4. **API permissions:** delegovaná oprávnění Microsoft Graph `openid`,
   `email` a `profile`.
5. Chcete-li omezit přístup podle skupin:
    1. **Token configuration → Add groups claim** a zvolte **Groups assigned
       to the application**.
    2. **Enterprise applications → vaše aplikace → Users and groups → Add
       user/group**, vyberte skupinu a **Assign**. Bez přiřazení se skupina
       v tokenu neobjeví.
    3. **Groups → vaše skupina** a opište si **Object ID**.

    Volba **Security groups** také funguje (posílá Object ID všech skupin
    uživatele), ale když je uživatel ve více než zhruba 200 skupinách, Entra
    ID claim vynechá a pošle jen odkaz na Microsoft Graph. Tento případ
    aplikace nepodporuje: takový uživatel pro ni není v žádné skupině a je
    odmítnut. Proto doporučujeme **Groups assigned to the application**.

**V `.env`** (zkratka pro Entra ID) a restart:

```ini
AZURE_SSO_CLIENT_ID=<Application (client) ID>
AZURE_SSO_CLIENT_SECRET=<Value tajneho klice>
AZURE_SSO_TENANT_ID=<Directory (tenant) ID, GUID>
```

Jako ID tenantu zadejte vždy GUID, ne název domény a ne `common` nebo
`organizations`. S jinou hodnotou se vydavatel v konfiguračním dokumentu
neshoduje a diagnostika hlásí `issuer_mismatch`.

**V Site Settings:** zapněte `sso_enabled`, `sso_provider_name` nechte
`Microsoft` a do **Povolené skupiny** zapište Object ID, například
`["11111111-2222-3333-4444-555555555555"]`.

**Jak ověřit:** v Site Settings spusťte diagnostiku **SSO (OpenID Connect)**
(viz [Diagnostika](#diagnostika)); musí být zelená. Pak se v anonymním okně
prohlížeče přihlaste tlačítkem **Sign in with Microsoft** účtem z povolené
skupiny.

### Google Workspace

**U Googlu** (Google Cloud console, projekt patřící vaší organizaci):

1. **APIs & Services → OAuth consent screen** (nově **Google Auth Platform**):
   typ uživatelů **Internal**, aby se mohli přihlásit jen lidé z vaší
   organizace Google Workspace.
2. **Credentials → Create credentials → OAuth client ID**, typ aplikace
   **Web application**. Do **Authorized redirect URIs** zadejte
   `https://<vase-domena>/oidc/callback/`.
3. Opište si **Client ID** a **Client secret**.

**V `.env`** a restart:

```ini
OIDC_ISSUER=https://accounts.google.com
OIDC_CLIENT_ID=<Client ID>
OIDC_CLIENT_SECRET=<Client secret>
```

**V Site Settings:**

- **Povolené e-mailové domény jsou povinné**, například `example.com`.
  Google obsluhuje účty všech organizací i soukromé účty Gmail; bez povolené
  domény se nepřihlásí nikdo. Uložení Site Settings na to upozorní a
  diagnostika skončí chybou.
- Používáte-li v Google Workspace i sekundární domény, zapište primární
  doménu organizace i všechny domény, ze kterých mají uživatelé adresy.
- **Povolené skupiny nechte prázdné.** Google skupiny v tokenu neposílá;
  s vyplněnými skupinami by neprošel nikdo.
- `sso_provider_name` nastavte na `Google`.

Aplikace od Googlu přijme e-mailovou adresu jen tehdy, když ji Google označí
jako ověřenou (`email_verified`), a přihlášení odmítne, když v tokenu chybí
claim `hd` (doména organizace Google Workspace) nebo když `hd` není mezi
povolenými doménami. Soukromé účty Gmail claim `hd` nemají, proto neprojdou.

**Jak ověřit:** diagnostika **SSO (OpenID Connect)** musí být zelená (ukazuje
i počet povolených domén). Pak se v anonymním okně přihlaste účtem z vaší
domény a pro kontrolu i soukromým účtem Gmail, který musí být odmítnut.

### Keycloak

**V Keycloaku** (administrační konzole, vlastní realm, ne `master`):

1. **Clients → Create client.** Client type **OpenID Connect**, Client ID
   například `inkscriptio`.
2. **Capability config:** **Client authentication** zapnuto, **Standard
   flow** zapnuto, ostatní toky vypnuté.
3. **Login settings:** **Valid redirect URIs**
   `https://<vase-domena>/oidc/callback/`; chcete-li používat odhlášení
   u poskytovatele, také **Valid post logout redirect URIs**
   `https://<vase-domena>/en/accounts/login/` (viz [Odhlášení](#odhlaseni)).
4. Na kartě **Credentials** si opište **Client secret**.
5. Skupiny do tokenu: **Clients → inkscriptio → Client scopes →
   inkscriptio-dedicated → Configure a new mapper → Group Membership**.
   Name i **Token Claim Name** `groups`, **Full group path vypnuto**, **Add to
   ID token** zapnuto. Do Povolených skupin pak píšete názvy skupin, například
   `["transcribers"]`. (Se zapnutou plnou cestou by hodnota byla
   `/transcribers` a takto ji musíte i zapsat.) Tento postup s mapperem
   skupin ověřuje automatický test proti Keycloaku 26.8.

    Místo skupin můžete použít role realmu: v `.env` nastavte
    `OIDC_GROUPS_CLAIM=realm_access.roles` a v **Client scopes → roles →
    Mappers → realm roles** zapněte **Add to ID token**. Do Povolených skupin
    pak píšete názvy rolí. Varianta s rolemi nebyla ověřena na živé
    instalaci Keycloaku; zda role do tokenu dorazí, ukáže diagnostika SSO
    a zkušební přihlášení.

6. Uživatelé musí mít v Keycloaku vyplněný e-mail a označený jako ověřený
   (**Email verified**). Keycloak posílá `email_verified`; neověřenou adresu
   aplikace nepoužije, takže nový účet nevznikne a povolené domény
   neprojdou.

**V `.env`** a restart:

```ini
OIDC_ISSUER=https://keycloak.example.com/realms/<realm>
OIDC_CLIENT_ID=inkscriptio
OIDC_CLIENT_SECRET=<Client secret>
```

**V Site Settings:** zapněte `sso_enabled`, `sso_provider_name` například
`Keycloak`, případně Povolené skupiny.

**Jak ověřit:** diagnostika **SSO (OpenID Connect)** musí být zelená. Pak se
v anonymním okně přihlaste uživatelem z povolené skupiny a pro kontrolu
uživatelem mimo ni, který musí být odmítnut.

### AD FS

Platí pro AD FS 2016 a novější.

!!! note "Neověřeno"
    Tento postup nebyl vyzkoušen na živé instalaci AD FS. Zda přihlášení
    funguje a skupiny dorazí, ukáže diagnostika SSO a zkušební přihlášení.

**V AD FS Management:**

1. **Application Groups → Add Application Group**, šablona **Server
   application accessing a web API**.
2. **Server application:** opište si **Client Identifier** a přidejte
   **Redirect URI** `https://<vase-domena>/oidc/callback/`.
3. **Configure Application Credentials:** **Generate a shared secret** a
   opište si ho.
4. **Configure Web API:** jako **Identifier** zadejte stejný Client
   Identifier jako v kroku 2. Zvolte řízení přístupu (Access control policy),
   například povolení jen pro určitou skupinu.
5. **Configure Application Permissions:** zaškrtněte `openid`, `email`,
   `profile` a `allatclaims`. Rozsah `allatclaims` způsobí, že AD FS vloží
   claimy z pravidel níže do tokenu ID. Ani tento krok nebyl ověřen na živé
   instalaci AD FS; zda skupiny dorazí, ukáže diagnostika SSO a zkušební
   přihlášení.
6. Ve vlastnostech Web API, **Issuance Transform Rules → Add Rule → Send LDAP
   Attributes as Claims**, úložiště **Active Directory**:
    - `E-Mail-Addresses` → do pole odchozího typu napište `email`,
    - `User-Principal-Name` → `upn`,
    - `Token-Groups - Unqualified Names` → napište `groups`.

**V `.env`** a restart:

```ini
OIDC_ISSUER=https://adfs.example.com/adfs
OIDC_CLIENT_ID=<Client Identifier>
OIDC_CLIENT_SECRET=<shared secret>
OIDC_SCOPES=openid email profile allatclaims
# jen kdyz AD FS neposila claim email:
# OIDC_EMAIL_CLAIM=upn
```

S `OIDC_EMAIL_CLAIM=upn` se jako e-mailová adresa používá UPN uživatele;
mělo by tedy odpovídat jeho e-mailu, jinak nesedí povolené domény ani
navázání existujících účtů.

**V Site Settings:** zapněte `sso_enabled`; do Povolených skupin zapište
názvy skupin tak, jak je posílá pravidlo `Token-Groups - Unqualified Names`
(například `["Transcribers"]`, rozlišují se velká a malá písmena).

**Jak ověřit:** diagnostika **SSO (OpenID Connect)** musí být zelená. Pak se
v anonymním okně přihlaste doménovým účtem z povolené skupiny.

### Jiní poskytovatelé (Authentik, Okta…)

Postup je vždy stejný:

1. U poskytovatele založte **důvěrnou webovou aplikaci** (confidential client)
   s tokem **authorization code** a redirect URI
   `https://<vase-domena>/oidc/callback/`.
2. Opište si adresu vydavatele (issuer), ID klienta a tajný klíč. Vydavatel
   vypadá například takto: Authentik
   `https://authentik.example.com/application/o/<aplikace>/`, Okta
   `https://example.okta.com/oauth2/default`.
3. Pokud chcete omezit přístup podle skupin, nastavte u poskytovatele, aby
   skupiny vkládal do **tokenu ID** (claim `groups`, nebo jiný název, který
   pak zapíšete do `OIDC_GROUPS_CLAIM`).
4. Vyplňte `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, restartujte
   a v Site Settings zapněte `sso_enabled`.

**Jak ověřit:** diagnostika **SSO (OpenID Connect)**, pak zkušební
přihlášení.

## LDAP a místní Active Directory

Aplikace se k LDAP ani k řadiči domény Active Directory přímo nepřipojuje.
Máte-li uživatele jen v místním adresáři, postavte před něj poskytovatele
OpenID Connect a aplikaci připojte k němu:

- **Keycloak** s federací uživatelů z LDAP (**User federation → Add LDAP
  provider**), pak postup [Keycloak](#keycloak);
- **AD FS** nad Active Directory, postup [AD FS](#ad-fs);
- případně **Authentik** se zdrojem LDAP.

## Přechod ze starší verze (Entra ID)

Instalace, které už používají přihlášení přes Entra ID, **nemusí v `.env` nic
měnit**: proměnné `AZURE_SSO_CLIENT_ID`, `AZURE_SSO_CLIENT_SECRET` a
`AZURE_SSO_TENANT_ID` dál fungují a redirect URI zůstává stejná.

Po aktualizaci zkontrolujte:

1. `AZURE_SSO_TENANT_ID` je **GUID tenantu**. Pokud tam máte název domény
   (například `example.onmicrosoft.com`), nahraďte ho GUID ze stránky
   Overview a restartujte; jinak diagnostika hlásí `issuer_mismatch` a nikdo
   se nepřihlásí.
2. Server má dál odchozí HTTPS na `login.microsoftonline.com` (konfigurační
   dokument a podpisové klíče se stahují odtud).
3. V Site Settings spusťte diagnostiku **SSO (OpenID Connect)**; musí být
   zelená.
4. Jednou se přihlaste existujícím účtem SSO.

Během aktualizace mějte po ruce heslo lokálního superuživatele pro případ,
že přihlášení přes SSO hned nebude fungovat.

Uživatelé přihlášení během aktualizace zůstanou přihlášeni. Nové pole
**Povolené e-mailové domény** je prázdné, tedy bez omezení, takže se chování
nemění, dokud ho nevyplníte.

Uložený seznam **Povolené skupiny**, který obsahuje prázdnou položku, nově
odmítne každé přihlášení. Diagnostika SSO to ohlásí; spusťte ji hned po
aktualizaci.

Jméno, příjmení a e-mail účtu se nově berou nejdřív z tokenu ID a z koncového
bodu userinfo jen tam, kde je token ID nemá (dříve měla přednost odpověď
userinfo). Kde se obě hodnoty liší, změní se e-mail účtu (ukládá se malými
písmeny) a jméno jednou, při prvním přihlášení nebo tiché kontrole uživatele
po aktualizaci. Uživatelské jméno se nemění.

Co se mění pro uživatele: tichá kontrola u poskytovatele, kterou poskytovatel
odmítne, nově relaci ukončí (dříve ji nechala běžet) a relace, která dlouho
neprošla kontrolou, končí po době `OIDC_MAX_UNCHECKED_SECONDS`. Viz
[Kontroly relace a odhlášení](#kontroly-relace-a-odhlaseni).

## Účty a jejich navázání

- Účet je navázaný na **identitu u poskytovatele** (vydavatel a subjekt `sub`
  z tokenu ID), **ne na e-mailovou adresu**. Změna e-mailu u poskytovatele
  nezaloží nový účet a stejný e-mail u jiné identity cizí účet neotevře.
  Navázané identity najdete v administraci pod **Identity SSO**.
- Nový účet vznikne při prvním přihlášení, pokud je zapnuté
  `sso_auto_create_users`. Uživatelské jméno i e-mail jsou adresa z claimu
  `OIDC_EMAIL_CLAIM`; bez použitelné adresy účet nevznikne.
- **Existující účet se stejným e-mailem** (například lokální účet) se při
  prvním přihlášení přes SSO **nenaváže sám**. Administrátor to musí jednou
  povolit: stránka uživatele → **Profile & Settings → Admin Controls** →
  zaškrtnout **`sso_link_allowed`** → uložit. Příští přihlášení přes SSO
  s touto adresou účet naváže a přepínač se sám vypne. Podrobně v kapitole
  [Uživatelé](users.md#navazani-existujiciho-uctu-na-sso).
- Jméno, příjmení a e-mail účtu se při každém přihlášení aktualizují podle
  poskytovatele.
- Deaktivace účtu v administraci ukončí i běžící relace SSO, a to hned.

## Kontroly relace a odhlášení

### Kontroly relace

- Přihlášeného uživatele SSO aplikace každých **15 minut** tiše ověří
  u poskytovatele, a to při běžném načtení stránky. Uživatel nic nevidí,
  prohlížeč jen krátce odskočí k poskytovateli a zpět.
- Když poskytovatel kontrolu odmítne (uživatel byl zablokován, vyřazen
  z povolené skupiny, jeho relace u poskytovatele skončila), aplikace
  uživatele **odhlásí**. Odhlásí ho také, když se z kontroly vrátí jiný
  uživatel, než který byl přihlášen.
- Když je poskytovatel ze serveru aplikace **nedostupný**, relace zůstane
  zachována a kontrola se zkouší znovu po minutě, nejdéle však **60 minut**
  od poslední úspěšné kontroly; pak je uživatel odhlášen. (Je-li poskytovatel
  nedostupný i pro prohlížeč, kontrola skončí na jeho chybové stránce;
  aplikace začne znovu fungovat, jakmile je poskytovatel zpět.)
- **Horní mez `OIDC_MAX_UNCHECKED_SECONDS`** (výchozí 8 hodin): relace, která
  tak dlouho neprošla úspěšnou kontrolou, se už neobslouží. Běžné načtení
  stránky nejdřív projde tichou kontrolou; jakýkoli jiný požadavek (uložení
  úpravy, nahrání nahrávky, dotazy na pozadí) relaci ukončí a uživatel se
  musí znovu přihlásit; nové spojení pro živý přepis se odmítne. Mez se týká
  hlavně záložky, která jen ukládá na pozadí a stránku nenačte, nebo dlouhého
  živého nahrávání.

Co to znamená v praxi:

- Odebrání uživatele u poskytovatele se projeví **do 15 minut** u někoho, kdo
  v aplikaci prochází stránky, a **nejpozději po uplynutí horní meze** (výchozí
  8 hodin) u záložky, která žádnou stránku nenačte.
- **Nesnižujte horní mez pod délku nejdelší očekávané nahrávky.** Živé
  nahrávání stránku nenačítá; když nahrávání trvá déle než mez, nahrání
  záznamu po jeho skončení se odmítne a uživatel je odhlášen. Stránka
  nahrávání pak nabídne záznam ke stažení, aby ho šlo po novém přihlášení
  nahrát.
- Okamžité odebrání přístupu zajistí deaktivace účtu v administraci.
  Odebrání uživatele u poskytovatele neruší API klíče, které si vytvořil;
  čtecí klíče přestanou fungovat po době `api_read_sign_in_max_age_days`,
  viz [Site Settings](site-settings.md).

Co odebrání uživatele u poskytovatele **neukončí**:

- Heslo lokálního účtu, který byl navázán na SSO, dál funguje. Účet
  deaktivujte, nebo mu nastavte nepoužitelné heslo.
- Už otevřené spojení pro živý přepis běží, dokud se nezavře; kontroluje se
  jen nové spojení.
- Když z `.env` odeberete proměnné SSO (`OIDC_*`, případně `AZURE_SSO_*`),
  existující relace SSO se přestanou kontrolovat úplně a platí až do běžného
  vypršení relace.

### Odchod uživatele

Zablokování účtu u poskytovatele samo nestačí: otevřená záložka, která žádnou
stránku nenačte, může fungovat až do horní meze (výchozí 8 hodin). Při odchodu
uživatele proto udělejte obojí:

1. Zablokujte nebo odeberte účet u poskytovatele.
2. Hned poté **deaktivujte účet v InkScriptiu** (zrušte zaškrtnutí **Active**,
   viz [Uživatelé](users.md#deaktivace-a-smazani-uctu)). Deaktivace platí
   okamžitě: běžící relace přestane fungovat s dalším požadavkem, přestane
   fungovat lokální heslo i všechny API klíče účtu.

Jediné, co deaktivace nepřeruší, je už otevřené spojení pro živý přepis; to
běží, dokud se nezavře, ale jeho záznam se už neuloží.

### Odhlášení

- **Odhlásit se** v menu aplikace ukončí jen relaci v InkScriptiu. Relace
  u poskytovatele běží dál, takže další klik na tlačítko SSO přihlásí
  uživatele bez hesla.
- Aplikace má také adresu `/oidc/logout/` (požadavek POST), která po
  odhlášení pošle prohlížeč k poskytovateli, pokud ten zveřejňuje
  `end_session_endpoint`, aby ukončil i relaci u něj. V menu aplikace na ni
  odkaz není. Chcete-li ji používat, zaregistrujte u poskytovatele jako
  adresu pro návrat po odhlášení (post-logout redirect URI) přesně:

    ```text
    https://<vase-domena>/en/accounts/login/
    ```

    Adresa je vždy ve výchozím jazyce webu (`en`), bez ohledu na jazyk
    uživatele, takže stačí zaregistrovat jedinou. Někteří poskytovatelé se
    uživatele na odhlášení ještě zeptají.

## Komu aplikace věří e-mailovou adresu

Povolené domény a navázání existujícího účtu stojí na e-mailové adrese
z tokenu. Proto je důležité, odkud adresa pochází:

- **Google:** adresa platí, jen když ji Google označí jako ověřenou
  (`email_verified` je pravda). Vždy vyplňte povolené domény; bez nich se
  nikdo nepřihlásí (uložení Site Settings varuje, diagnostika selže, server
  přihlášení odmítne).
- **Entra ID a AD FS** příznak `email_verified` neposílají. Adrese se věří
  proto, že ji spravuje váš tenant nebo adresář. Používejte proto vždy
  **vydavatele konkrétního tenantu** (`https://login.microsoftonline.com/<GUID>/v2.0`),
  nikdy sdíleného vydavatele pro více organizací. Hostovské účty a účty, kde
  si uživatel může adresu nastavit sám, omezte skupinami.
- **Ostatní poskytovatelé** (Keycloak…): pošle-li poskytovatel
  `email_verified` s hodnotou nepravda, aplikace adresu nepoužije. Když
  příznak chybí, adrese se věří. Když je `OIDC_EMAIL_CLAIM` jiný claim než
  `email` (například `upn`), použije se bez kontroly ověření.

Přihlášení přes SSO je chráněné omezením 30 pokusů za minutu z jedné IP
adresy (adresa `/oidc/authenticate/`).

## Podporované podrobnosti protokolu

- Tok **authorization code s PKCE**.
- Ověření klienta metodou `client_secret_post`; `client_secret_basic` jen
  tehdy, když poskytovatel jinou z těchto dvou nenabízí.
- Token ID musí být podepsaný algoritmem `OIDC_SIGN_ALGO` (výchozí `RS256`)
  klíčem z JWKS poskytovatele. Aplikace kontroluje vydavatele, subjekt,
  platnost (s tolerancí 60 s) a příjemce: token musí být vydaný **jen pro
  tohoto klienta** (jediná hodnota `aud`).
- Endpoint userinfo se použije, jen když ho poskytovatel zveřejňuje, a jen
  pro stejný subjekt; údaje z tokenu ID mají přednost.
- Konfigurační dokument se stahuje bez přesměrování s časovým limitem 5 s,
  drží se hodinu a při výpadku poskytovatele se použije poslední známá kopie
  (nejvýš 24 hodin stará). Všechny adresy v něm musí být `https://`.
- Endpoint pro přihlášení (authorization endpoint) s parametry v adrese
  (`?…`) není podporován.

## Diagnostika

V **Site Settings → System Diagnostics** je test **SSO (OpenID Connect)**,
který se spustí sám při otevření stránky. Vždy si stáhne čerstvý
konfigurační dokument a ověří:

- že jsou nastavené `OIDC_ISSUER`, `OIDC_CLIENT_ID` a `OIDC_CLIENT_SECRET`
  (nebo zkratka Entra ID);
- konfigurační dokument (chyba se ohlásí kódem, viz tabulka níže);
- podpisové klíče JWKS: endpoint musí odpovědět a obsahovat aspoň jeden klíč;
- že uložené Povolené skupiny a domény nejsou poškozené;
- že u Googlu je zadaná aspoň jedna povolená doména.

Úspěšný test vypíše poskytovatele, počet klíčů, zda poskytovatel nabízí
userinfo a odhlášení, a počet povolených skupin a domén („všechny“ = bez
omezení). Neúspěšný test skutečná přihlášení nijak neovlivní.

## Auditní záznamy

Neúspěšné přihlášení vidí uživatel vždy jen jako obecnou hlášku. Důvod najdete
v administraci pod **Audit Events**. Záznamy obsahují jen adresu poskytovatele
a pevný kód důvodu, nikdy obsah tokenu ani text chyby.

**SSO Login Failed** (pole `reason`):

| Důvod | Co se stalo |
|---|---|
| `discovery_unavailable` | Konfigurační dokument poskytovatele nešel načíst nebo je neplatný. Spusťte diagnostiku. Se stejným důvodem končí i relace, u které je kontrola na řadě a dokument je nedostupný déle než 60 minut od poslední úspěšné kontroly. |
| `provider_http_error` | Poskytovatel neodpověděl, odpověděl chybou serveru (5xx), omezil počet požadavků (429) nebo poslal odpověď, která není JSON (například stránku o údržbě). Výpadek, ne odmítnutí. |
| `token_invalid` | Poskytovatel odmítl výměnu kódu (chybný nebo prošlý tajný klíč, neplatný kód) nebo token ID neprošel kontrolou (podpis, vydavatel, příjemce, platnost, jiný subjekt v userinfo). Log aplikace uvádí, která kontrola selhala (`check=aud`, `iss`, `sub`, `azp`, `exp`, `userinfo`). |
| `not_allowed` | Přihlášení proběhlo, ale aplikace uživatele nepustila: není v povolené skupině nebo doméně, chybí mu použitelný e-mail, účet je deaktivovaný, je vypnuté automatické zakládání účtů nebo nelze navázat existující účet. Přesný důvod je v logu aplikace (viz níže) nebo v záznamu **SSO Link Refused**. |
| `subject_changed` | Tichá kontrola relace se vrátila s jiným uživatelem, než který byl přihlášen (v prohlížeči se u poskytovatele přihlásil někdo jiný). Relace byla ukončena. |
| `session_expired` | Relace byla ukončena, protože překročila horní mez `OIDC_MAX_UNCHECKED_SECONDS` bez úspěšné kontroly. |

**SSO Link Refused** (identita se nenavázala na účet):

| Důvod | Co se stalo |
|---|---|
| `no_email` | V tokenu chybí použitelná (u Googlu ověřená) e-mailová adresa. |
| `link_not_allowed` | Účet s touto adresou existuje, ale navázání nebylo povoleno (`sso_link_allowed`), nebo je účet deaktivovaný. |
| `ambiguous_email` | Tuto adresu mají dva nebo více účtů. |
| `username_taken` | Jiný účet používá tuto adresu jako uživatelské jméno. |

Další události: **SSO Login Success** (s e-mailem účtu), **SSO Identity
Linked** (účet byl navázán na identitu).

V logu aplikace (`inkscriptio.log`) najdete u důvodu `not_allowed` varování
`SSO sign-in refused: <důvod>` (u vypnutého zakládání účtů
`SSO auto-create disabled, new user refused`):

| Důvod v logu | Co se stalo |
|---|---|
| `group_not_allowed` | Žádná ze skupin uživatele není v Povolených skupinách. |
| `domain_not_allowed` | Doména e-mailu není v Povolených doménách (nebo e-mail chybí či není ověřený). |
| `hd_not_allowed` | Google: claim `hd` chybí (soukromý účet) nebo není mezi povolenými doménami. |
| `shared_issuer_needs_domain` | Google bez jediné povolené domény. |
| `policy_invalid` | Uložené Povolené skupiny nebo domény jsou poškozené; dokud je neopravíte, nepřihlásí se nikdo. |
| `SSO is disabled in Site Settings` | Přepínač `sso_enabled` je vypnutý. |
| `ID token of another tenant` | Entra ID: token z jiného tenantu, než je `AZURE_SSO_TENANT_ID`. |
| `SSO auto-create disabled, new user refused` | Uživatel nemá účet a `sso_auto_create_users` je vypnuté. |
| `inactive account` | Účet je deaktivovaný. |
| `ID token without issuer or subject` | Token ID nemá vydavatele (`iss`) nebo subjekt (`sub`). |

## Řešení potíží

| Projev | Příčina a řešení |
|---|---|
| Na přihlašovací stránce chybí tlačítko SSO | Chybí `OIDC_ISSUER`, `OIDC_CLIENT_ID` nebo `OIDC_CLIENT_SECRET` (nebo `AZURE_SSO_*`), aplikace nebyla restartována, nebo je vypnuté `sso_enabled`. |
| Poskytovatel hlásí nesoulad redirect URI (u Microsoftu `AADSTS50011`) | U poskytovatele musí být přesně `https://<vase-domena>/oidc/callback/`, s lomítkem na konci. |
| Diagnostika: `not_configured` | `OIDC_ISSUER` není platná adresa (chybí `https://` nebo název serveru). |
| Diagnostika: `unreachable` | Server nedosáhne na `<issuer>/.well-known/openid-configuration` nebo ta adresa neodpoví stavem 200 (přesměrování se nesleduje). Zkontrolujte adresu vydavatele, DNS, firewall a odchozí HTTPS ze serveru. |
| Diagnostika: `invalid_document` | Dokument není platný konfigurační dokument OpenID Connect: chybí v něm povinná adresa, některá adresa je neplatná, nebo má endpoint pro přihlášení parametry v adrese. |
| Diagnostika: `issuer_mismatch` | Hodnota `issuer` v dokumentu se liší od `OIDC_ISSUER`. Opište ji přesně z dokumentu. U Entra ID: `AZURE_SSO_TENANT_ID` musí být GUID, ne název domény ani `common`. |
| Diagnostika: `insecure_endpoint` | Vydavatel nebo některá adresa v dokumentu používá `http://`. V provozu je nutné HTTPS. |
| Diagnostika: JWKS bez klíčů nebo nedostupné | Poskytovatel nezveřejňuje podpisové klíče, nebo na ně server nedosáhne. |
| „SSO sign-in failed due to a configuration error“ | V auditu `discovery_unavailable` nebo `provider_http_error`: poskytovatel je nedostupný nebo špatně nastavený. Spusťte diagnostiku. |
| Uživatel je odmítnut s obecnou hláškou | Podívejte se do auditu a do logu (tabulky výše). Nejčastěji chybí skupiny v tokenu (u Entra ID nepřiřazená skupina, u Keycloaku mapper bez **Add to ID token**), skupina je zapsaná jinak, než ji poskytovatel posílá, nebo e-mail v tokenu chybí či není ověřený. |
| Entra ID: v auditu `no_email` | Uživatel nemá v Entra ID vyplněný e-mail, nebo ho token neobsahuje. V **Token configuration** přidejte volitelný claim `email` pro token ID. |
| `token_invalid` hned po přihlášení u poskytovatele | Chybný nebo prošlý tajný klíč, token vydaný pro více příjemců, jiný algoritmus podpisu než `OIDC_SIGN_ALGO`, nebo špatně jdoucí hodiny serveru. |
| Uživatelé jsou odhlášeni uprostřed práce | Poskytovatel tichou kontrolu odmítl (například skončila jeho relace u poskytovatele), poskytovatel byl déle než 60 minut nedostupný, nebo relace překročila `OIDC_MAX_UNCHECKED_SECONDS`. V auditu hledejte `session_expired` a `subject_changed`. |
| Stránka s chybou 429 při přihlášení | Více než 30 pokusů o přihlášení přes SSO za minutu z jedné IP adresy. Za reverzní proxy ověřte, že aplikace vidí skutečné adresy klientů. |
