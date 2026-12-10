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
které mají e-mailovou adresu a lokální heslo; u účtů SSO se nenabízí.

## Účty vytvořené přes jednotné přihlášení

Je-li zapnuté SSO a povoleno **`sso_auto_create_users`**, účet vznikne při
prvním přihlášení přes SSO:

- uživatelské jméno i e-mail jsou adresa od poskytovatele identity;
- účet nemá lokální heslo a je označen `is_sso_user`;
- jméno a příjmení se při každém přihlášení aktualizují podle poskytovatele
  identity;
- uživatel dostane uvítací zprávu bez odkazu na heslo a každý superuživatel
  dostane oznámení o novém účtu (pokud není vypnuto
  `sso_admin_notification_enabled`).

Kdo už má lokální účet se stejnou e-mailovou adresou, přihlásí se do něj.
Důsledky popisuje oddíl
[Jednotné přihlášení](configuration.md#jednotne-prihlaseni-microsoft-entra-id).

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
| `is_sso_user` | Jen pro čtení: účet vznikl přes SSO. |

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
klíče. Deaktivujte účet zde jako součást odchodu uživatele.

## API klíče

Uživatelé si klíče vytvářejí a ruší sami v **Nastavení → API klíče**.
Administrátoři vidí všechny klíče v administraci v části **API Keys** (název,
vlastník, prefix, zda je aktivní, poslední použití):

- klíč zablokujete zrušením zaškrtnutí **Is active**;
- klíč vytvořený v administraci se zobrazí jednou, na stránce se seznamem hned
  po uložení. Ukládá se jen jeho otisk, takže ho nelze zobrazit znovu.

Klíče, které si uživatelé vytvoří nebo zruší v nastavení, se zapisují do auditu
(`API Key Created`, `API Key Revoked`).
