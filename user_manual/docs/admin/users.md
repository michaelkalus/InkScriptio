# Uživatelé

Účty se spravují v administraci Django v části **Users**

![Seznam uživatelů v administraci](../assets/screenshots/admin-users.png)
(`/admin/auth/user/`). Seznam ukazuje, jak se který účet přihlašuje (sloupec
**Auth**: `Local` nebo `SSO`), a lze podle toho filtrovat.

Aplikace nemá samoobslužnou registraci ani odkaz „zapomenuté heslo“ na
přihlašovací stránce. Každý lokální účet zakládá administrátor a ztracené heslo
nahradí odkaz, který administrátor pošle.

## Založení lokálního účtu

1. **Users → Add user**. Zadejte uživatelské jméno, e-mailovou adresu a heslo.
2. Uložte. Profil s nastavením uživatele se vytvoří automaticky.

Pokud funguje pošta, dostane uživatel uvítací zprávu s odkazem na nastavení
vlastního hesla. Odkaz platí 3 dny. Stránka po uložení oznámí, zda byla zpráva
zařazena k odeslání, a pokud ne, tak proč:

- účet nemá e-mailovou adresu;
- **Email Notifications** jsou vypnuté v
  [Site Settings](site-settings.md#email-notifications);
- není nastaven `EMAIL_HOST`;
- neběží žádný worker; zpráva se pak odešle, až některý nastartuje.

Bez pošty předejte uživateli zadané heslo jinou cestou.

Uživatelské jméno je to, co uživatel píše na přihlašovací stránce. Účty
vytvořené přes SSO mají jako uživatelské jméno e-mailovou adresu.

## Odeslání nového odkazu na heslo

Otevřete stránku uživatele. Panel **Password Reset** pošle na e-mailovou adresu
uživatele odkaz pro nastavení nového hesla. Panel se zobrazuje jen u účtů,
které mají e-mailovou adresu a lokální heslo; u účtů SSO se nenabízí a akce
je u nich odmítnuta.

## Účty vytvořené přes jednotné přihlášení

Je-li zapnuté SSO (nastavení popisuje kapitola
[Jednotné přihlášení (SSO)](sso.md)) a povoleno **`sso_auto_create_users`**,
účet vznikne při prvním přihlášení přes SSO, pokud uživatel splní povolené
skupiny a domény:

- uživatelské jméno i e-mail jsou adresa od poskytovatele identity (claim
  `OIDC_EMAIL_CLAIM`, výchozí `email`);
- účet nemá lokální heslo a je označen `is_sso_user`;
- jméno a příjmení se při každém přihlášení aktualizují podle poskytovatele
  identity;
- uživatel dostane uvítací zprávu bez odkazu na heslo a každý superuživatel
  dostane oznámení o novém účtu (pokud není vypnuto
  `sso_admin_notification_enabled`).

Každý účet, který se přihlásí přes SSO, je navázán na jednu identitu
u poskytovatele (**Identity SSO** v nabídce administrace). Účet se hledá podle
této identity, takže změna e-mailové adresy nezaloží druhý účet a stejná
e-mailová adresa u jiné identity účet neotevře. Účty přihlášené přes SSO jsou
také zařazeny do **organizace** instalace.

### Navázání existujícího účtu na SSO

Kdo už má účet se stejnou e-mailovou adresou (lokální účet, nebo účet SSO,
jehož identita se změnila, například po nové registraci aplikace), se do něj
automaticky **nepřihlásí**. Přihlášení je odmítnuto a auditní log zaznamená
`SSO Link Refused`. Jak ho pustit dovnitř:

1. Otevřete stránku uživatele, **Profile & Settings → Admin Controls**.
2. Zaškrtněte **`sso_link_allowed`** a uložte.
3. Požádejte uživatele, aby se přihlásil přes SSO. Účet se naváže na jeho
   identitu, přepínač se sám vypne a auditní log zaznamená
   `SSO Identity Linked`.

Navázáním účet **ztrácí lokální heslo**: od té chvíle se přihlašuje jen přes
SSO, na přihlašovací stránce i v `/admin/`, a to i superuživatel. Heslo mu nelze
nastavit ani na stránce uživatele. Účtům navázaným před touto změnou se heslo
odstraní při jejich příštím přihlášení přes SSO.

**Nouzový účet.** Ponechte alespoň jednoho lokálního administrátora, který
není navázán na SSO; musí existovat dřív, než aktualizaci nasadíte. Bez něj se
do administrace nedostanete, když poskytovatel identity nefunguje.

**Odvázání.** Smažte řádek účtu v **Identity SSO** a potom na stránce uživatele
(**Change password**) nastavte dočasné heslo. Samotný e-mail s odkazem na obnovu
nestačí, protože účet nemá použitelné heslo.

Přepínač zaškrtněte jen tehdy, když víte, že osoba u poskytovatele je
majitelem účtu. Smazáním řádku v **Identity SSO** účet zase odvážete.

Účtům vytvořeným přes SSO před touto verzí přepínač zaškrtne aktualizace,
jejich příští přihlášení je tedy naváže bez dalšího zásahu.

## Profile & Settings

Pod standardními poli účtu je na stránce uživatele část **Profile & Settings**.

### User Preferences

Hodnoty, které si uživatel může změnit i sám v **Nastavení**: výchozí model
a strategie, retence souborů a přepisů, mazání souboru po přepisu, e-mailové
notifikace a jeho vlastní přepínače secure mode. Prázdné znamená „použít
výchozí hodnotu organizace“.

### Admin Controls

Hodnoty, které může nastavit jen administrátor. Skupina je ve výchozím stavu
sbalená.

| Pole | Význam |
|---|---|
| `secure_mode_transcription_enforced` | Cloudový přepis je pro tento účet vypnutý a uživatel ho nemůže znovu zapnout. |
| `secure_mode_summarization_enforced` | Totéž pro cloudová shrnutí. |
| `max_retention_files_days` | Nejdelší retence souborů, jakou tento uživatel může mít. Prázdné znamená, že platí maximum organizace. |
| `max_retention_transcriptions_days` | Totéž pro přepisy. |
| `organization` | Organizace účtu. U účtů SSO se nastavuje sama při každém přihlášení. Lokální účty žádnou nemají, dokud ji nevyberete; účet bez organizace se nemůže účastnit sdílení. |
| `is_sso_user` | Jen pro čtení: účet vznikl přes SSO. |
| `sso_link_allowed` | Povolí, aby se příští přihlášení přes SSO s e-mailovou adresou tohoto účtu k němu navázalo; viz [Navázání existujícího účtu na SSO](#navazani-existujiciho-uctu-na-sso). |

- Platí přísnější z maxima pro uživatele a maxima organizace. Viz
  [Jak se retence určuje](site-settings.md#jak-se-retence-urcuje).
- Hodnota, kterou si uživatel dříve uložil nad nové maximum, se nepřepíše, ale
  od té chvíle platí maximum.
- Na superuživatele se secure mode nevztahuje, ani když je vynucen zde.

## Oprávnění

| Příznak | Účinek |
|---|---|
| **Active** | Účet se může přihlásit. |
| **Staff status** | Účet může otevřít `/admin/`. Co tam smí, záleží na jeho oprávněních a skupinách. |
| **Superuser status** | Plný přístup do administrace včetně panelů na stránce Site Settings, přehledu využití a demo odkazů. Nevztahuje se na něj secure mode. |

Běžní uživatelé nepotřebují staff ani superuser. V samotné aplikaci vidí každý
uživatel jen své vlastní soubory, přepisy, shrnutí a šablony, bez ohledu na
oprávnění v administraci.

## Deaktivace a smazání účtu

Při odchodu uživatele účet nemažte, ale **zrušte zaškrtnutí Active**:

- uživatel se už nepřihlásí, heslem ani přes SSO, a dosud otevřená relace
  přestane fungovat s dalším požadavkem;
- API klíče účtu přestanou fungovat;
- soubory a přepisy zůstanou na místě a dál je odstraňuje retence.

**Smazáním** uživatele se smažou i jeho soubory (také z disku), přepisy,
shrnutí, štítky, vlastní šablony a API klíče. Nelze to vrátit. Audit zaznamená
smazání s počtem odstraněných souborů.

Odebrání osoby z adresáře nedeaktivuje její účet v InkScriptiu ani její API
klíče. Deaktivujte účet zde jako součást odchodu uživatele. U přihlášení přes
SSO navíc může už otevřená relace po zablokování u poskytovatele běžet ještě
až 8 hodin (viz [Odchod uživatele](sso.md#odchod-uzivatele)); deaktivace ji
ukončí hned. Klíče pro čtení
navíc přestanou číst samy, jakmile se vlastník déle než
`api_read_sign_in_max_age_days` (výchozí 30 dní) nepřihlásí do webu; nahrávací
klíče (`upload`) dál fungují až do deaktivace.

Stejný limit se vztahuje na odchozí kroky automatizací: e-mail se souhrnem a
cloudový souhrn spuštěný automatizací (režim Cloud) vyžadují, aby se vlastník
v limitu přihlásil. Jinak se e-mail neodešle a cloudový souhrn selže (ani jedno
se později nedoručí ani nevytvoří) a vlastník dostane jedno upozornění bez obsahu
na každé období bez přihlášení (pokud se ho nepodaří doručit, neopakuje se); v režimu Automaticky vzniká souhrn v lokálním
modelu, nic se nepřeskočí a upozornění nepřijde
(`Automation Skip Notice` v auditu). Upozornění si sleduje sloupec
`automation_skip_notified_at` v profilu.

## API klíče

Uživatelé si klíče vytvářejí a ruší sami v **Nastavení → API klíče**.
Administrátoři vidí všechny klíče v administraci v části **API Keys** (název,
vlastník, prefix, zda je aktivní, poslední použití):

- klíč zablokujete zrušením zaškrtnutí **Is active**;
- **Scopes** určují, co klíč smí: `read` (výpis, hledání a čtení přepisů) a
  `upload` (nahrávání a dotazy na vlastní úlohy), nebo samostatně `automation`
  (čtení jen vlastních přepisů uživatele, které oznámil signál webhooku, po
  dobu 7 dní od signálu; viz [Přístup přes API](../user/api.md#automation-key)).
  Klíče z doby před API v1 mají `upload`. Klíč, který kombinuje `automation`
  s jiným oprávněním, se odmítne;
- klíč vytvořený v administraci se zobrazí jednou, na stránce se seznamem hned
  po uložení. Ukládá se jen jeho otisk, takže ho nelze zobrazit znovu.
  Také **Uložit a přidat další položku** a **Uložit a pokračovat v úpravách** vedou na
  tento seznam, takže druhý klíč nikdy nenahradí první dřív, než jste ho viděli;
- **owner** a **scopes** existujícího klíče nelze změnit (klíč nesmí potichu
  přejít na jiného člověka ani získat oprávnění). Chcete-li je změnit, zrušte
  zaškrtnutí **Is active** a vytvořte nový klíč.

**Klíče pro automatizace.** Ve výchozím stavu klíče `automation` vytváří jen
administrátor: přidejte zde klíč s uživatelem jako **owner** a oprávněním
**Číst přepisy oznámené webhookem** a klíč předejte uživateli, který ho vloží
do scénáře (Make, Power Automate…). Předejte ho cestou, kterou byste použili
pro heslo. Uživatel klíč vidí v **Nastavení → API klíče** a může ho zrušit.
Když je zapnuté `automation_keys_self_service`
([Nastavení webu → API](site-settings.md#api)), vytvářejí si uživatelé takové
klíče sami, kromě uživatelů v zabezpečeném režimu pro souhrny. Pozdější vypnutí
existující klíče nezruší; u těch, které chcete zastavit, zrušte zaškrtnutí
**Is active**. Uživatel, který má krok s webhookem, ale žádný aktivní klíč
`automation` (a není v zabezpečeném režimu pro souhrny), uvidí na stránce API
klíčů radu požádat administrátora.

Vytvoření klíče v administraci zapíše `API Key Created` s jednajícím
administrátorem jako uživatelem a s údaji `key_id`, `name`, `key_prefix`,
`scopes`, `owner_id` a `created_by_admin` (nikdy klíč samotný), ve stejné
transakci jako klíč: když se záznam auditu nepodaří zapsat, klíč nevznikne a nic
se nezobrazí.

Klíče, které si uživatelé vytvoří nebo zruší v nastavení, se zapisují do auditu
(`API Key Created`, `API Key Revoked`). Použití klíče zapisují události
`API Upload`, `API Read` a `API Search` (jen identifikátory, bez textu).
