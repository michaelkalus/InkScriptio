# AI Shrnutí

InkScriptio umí z dokončeného přepisu automaticky vygenerovat strukturované shrnutí. Hodí se zejména pro dlouhé schůzky, přednášky nebo rozhovory, kde potřebujete rychle zachytit klíčové body bez čtení celého textu.

## Jak vygenerovat shrnutí

![Souhrn v detailu přepisu](../assets/screenshots/transcription-summary.png)

1. Otevřete detail dokončeného přepisu.
2. V panelu vpravo najděte sekci **Souhrn** (na telefonu pod přepisem, odkaz **Souhrn ↓** u záložek). Pokud už přepis nějaký souhrn má, rozbalte **Vytvořit další souhrn**.
3. Vyberte **šablonu** — každá šablona určuje, co a jak má AI vypsat (viz níže).
4. Klikněte na **Generovat**.
5. Vyčkejte — pod formulářem uvidíte, zda shrnutí čeká ve frontě, nebo se generuje. Zpracování trvá obvykle 20–180 sekund podle délky nahrávky; po dokončení se stránka obnoví a otevře záložku **Souhrn**.

Hotový souhrn má v detailu vlastní záložku **Souhrn** s celým textem; v panelu vpravo je jeho začátek a odkaz **Celý souhrn**.

**Lokální, nebo cloudové shrnutí.** Pokud administrátor povolil cloudovou sumarizaci, je nad výběrem šablony přepínač **Lokální** / **Cloud**. Lokální shrnutí vytvoří model na vašem serveru (Ollama), cloudové pošle text přepisu poskytovateli (Claude). Pod formulářem je vždy uvedeno, která varianta se použije. Je-li zapnutý secure mode pro sumarizaci nebo cloudová sumarizace povolena není, přepínač se nezobrazí a shrnutí vzniká vždy lokálně.

!!! info "Dostupnost funkce"
    Shrnutí je dostupné pouze pokud administrátor nakonfiguroval AI model. Pokud v sekci **Souhrn** chybí formulář nebo generování hlásí nedostupný model, obraťte se na správce systému.

    **Aktuálně dostupné modely pro shrnutí:**

    - **Lokální — Qwen3:8B** (Ollama): data neopouštějí server, zpracování probíhá přímo na serveru organizace.
    - **Cloud — Claude Haiku** (Anthropic): vyšší rychlost a kapacita pro velmi dlouhé přepisy; data jsou odeslána do cloudu Anthropic. *(Momentálně vypnuto administrátorem.)* Před použitím zkontrolujte podmínky Anthropic — viz [Bezpečnost a soukromí](privacy.md).

## Šablony shrnutí

![Správa šablon shrnutí](../assets/screenshots/summary-templates.png)

Šablona říká AI, jakým způsobem má přepis zpracovat. InkScriptio nabízí předdefinované šablony a možnost vytvořit vlastní.

### Předdefinované šablony

- **Klíčové body a akce** — hlavní rozhodnutí, úkoly a následné kroky
- **Komplexní shrnutí** — podrobný přehled zachovávající strukturu a kontext
- **Rychlý brief** — 3–5 vět pro rychlý přehled

### Vlastní šablony

Pokud vám předdefinované šablony nevyhovují, vytvořte si vlastní:

1. Přejděte do **Nastavení → Šablony shrnutí**.
2. Klikněte na **Nová šablona**.
3. Zadejte název a instrukci pro AI.
4. Uložte.

Vlastní šablona se zobrazí při každém dalším generování shrnutí.

Na stránce šablon (odkaz **Spravovat šablony** pod formulářem shrnutí) jsou dva seznamy:

- **Moje šablony** — vaše vlastní šablony. Tlačítkem **Upravit** změníte název i instrukci přímo v seznamu, tlačítkem **Smazat** šablonu odstraníte.
- **Globální šablony** — šablony dostupné všem uživatelům. Upravit ani smazat je nelze; tlačítkem **Duplikovat** si ale vytvoříte vlastní kopii (s příponou *(copy)* v názvu), kterou si pak upravíte podle sebe.

**Tip pro psaní instrukcí:** Strukturujte instrukci do tří částí:

```
ROLE: Jsi asistent pro [oblast, např. obchodní jednání].

ÚKOL: Zpracuj tento přepis a vypiš:
- Hlavní témata diskuze
- Přijatá rozhodnutí
- Úkoly a jejich zodpovědné osoby

FORMÁT: Používej odrážky. Buď stručný, ale konkrétní. Uváděj jména, čísla a termíny.
```

## Správa shrnutí

- **Historie**: Všechna shrnutí pro jeden přepis jsou uložena — každé vygenerování vytvoří nový záznam. Má-li přepis více souhrnů, přepínáte mezi nimi tlačítky nad textem v záložce **Souhrn**.
- **Kopírovat**: Kliknutím na **Kopírovat** zkopírujete text do schránky.
- **Smazat**: Jednotlivá shrnutí lze smazat tlačítkem **Smazat**.
- **Nové shrnutí**: Kdykoli lze vygenerovat další shrnutí s jinou šablonou (**Vytvořit další souhrn** v panelu vpravo).

## Export shrnutí

Shrnutí lze exportovat ve formátech **TXT**, **PDF** a **DOCX** — stejně jako přepisy. Viz [Export](export.md).

## Délka nahrávky a limity

Lokální AI zpracuje nahrávky až do délky přibližně **5–6 hodin**. Delší přepisy mohou být zkráceny. Zpracování neblokuje ostatní přepisy — shrnutí probíhají ve vlastní frontě. Podrobnosti o fungování front viz [Fronty zpracování](queues.md).
