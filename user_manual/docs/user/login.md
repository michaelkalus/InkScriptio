# Přihlášení do aplikace

Do aplikace InkScriptio se můžete přihlásit dvěma způsoby, v závislosti na konfiguraci vaší organizace.

![Přihlašovací stránka](../assets/screenshots/login.png)

## Klasické přihlášení (uživatelské jméno a heslo)

Tato metoda je určena pro uživatele, kterým administrátor vytvořil účet přímo v aplikaci.

1. Přejděte na přihlašovací stránku.
2. Zadejte své **Uživatelské jméno** a heslo. Uživatelské jméno vám sdělí administrátor; nemusí být stejné jako váš e-mail.
3. Klikněte na tlačítko **Přihlásit se**.

### První heslo a zapomenuté heslo

Když vám administrátor založí účet, přijde vám uvítací e-mail s odkazem **Nastavte si heslo**. Platnost odkazu je omezená (ve výchozím nastavení 3 dny); pokud vyprší, požádejte administrátora o nový.

Na přihlašovací stránce není odkaz pro zapomenuté heslo — heslo si sami obnovit nemůžete. Obraťte se na administrátora, který vám nechá poslat e-mail s odkazem **Obnovit heslo**.

## Jednotné přihlášení (SSO)

Pokud vaše organizace používá poskytovatele identity (například Microsoft 365,
Google Workspace nebo Keycloak), můžete se přihlásit jedním kliknutím bez
samostatného hesla pro InkScriptio.

1. Na přihlašovací stránce klikněte na tlačítko **Sign in with …** (například
   **Sign in with Microsoft**; název nastavuje administrátor).
2. Pokud nejste v prohlížeči přihlášeni u svého poskytovatele, budete k tomu
   vyzváni.
3. Po úspěšném ověření vás systém automaticky přesměruje do aplikace
   InkScriptio.

!!! tip "První přihlášení"
    Pokud se přihlašujete poprvé a administrátor váš přístup povolil (například vaši skupinu nebo doménu), systém vám automaticky vytvoří účet. Uvítací e-mail pak místo odkazu na nastavení hesla obsahuje odkaz na přihlášení. Máte-li už v aplikaci účet se stejnou e-mailovou adresou, musí jeho propojení s přihlášením přes SSO nejdřív povolit administrátor.

Během práce aplikace vaše přihlášení zhruba každých 15 minut nenápadně ověří
u poskytovatele. Pokud vám poskytovatel přístup mezitím odebral, budete
odhlášeni.

## Odhlášení

Pro odhlášení z aplikace klikněte na své jméno v horním pravém rohu (navigační lišta) a vyberte možnost **Odhlásit se**.

Při přihlášení přes SSO vás tím aplikace odhlásí jen ze sebe; u poskytovatele identity zůstanete přihlášeni, takže další klik na tlačítko SSO vás přihlásí bez hesla. Na sdíleném počítači se proto odhlaste i u poskytovatele.
