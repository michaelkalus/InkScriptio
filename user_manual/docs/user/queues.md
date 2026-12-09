# Fronty zpracování

InkScriptio zpracovává přepisy a shrnutí na pozadí pomocí pracovních front. Server neobslouží všechny požadavky najednou — úlohy se řadí do front a zpracovávají postupně. Tato stránka vysvětluje, jak fronty fungují a kde v aplikaci zjistíte jejich aktuální stav.

---

## Jak fronty fungují

Aplikace používá **tři oddělené fronty**:

| Fronta | Úloha | Souběžnost | Popis |
|---|---|---|---|
| **Lokální přepis** | Přepis nahrávek pomocí Whisper | 1 najednou | Zpracovává se vždy jeden soubor. Ostatní čekají ve frontě. |
| **Cloud přepis** | Přepis přes OpenAI, Google, ElevenLabs, Deepgram | 4 najednou | Odesílá se ke cloudovému poskytovateli — obvykle rychlejší, fronta se zaplní málokdy. |
| **Lokální sumarizace** | Generování shrnutí pomocí lokální AI (Ollama) | 1 najednou | Shrnutí se generují postupně. Neblokují přepisy a naopak. |

!!! tip "Fronty se navzájem neblokují"
    Každá fronta funguje nezávisle. Pokud čekáte na lokální přepis, můžete mezitím generovat shrnutí — a naopak. Lokální sumarizace navíc běží na odděleném serveru, takže nezpomaluje přepis.

!!! info "Cloud přepis je obvykle rychlejší"
    Cloud fronta zvládne zpracovat až 4 soubory současně a zpracování probíhá na výkonných serverech poskytovatele. Pokud potřebujete rychlý výsledek a soukromí dat není kritické, zvažte cloudovou strategii. Viz [Modely a strategie](models.md).

---

## Kde vidíte stav front

### Nástěnka

Na **Nástěnce** je stav front v panelu **Zpracování** pod oblastí nového přepisu:

**Záhlaví panelu** — počet vašich úloh, které se zpracovávají a které čekají (např. *1 se zpracovává · 2 čekají*). Vpravo je **řádek fronty serveru**: kolik lokálních přepisů se zpracovává a kolik čeká (s odhadem doby), kolik úloh je v cloudové frontě a kolik shrnutí čeká na lokální model. Fronta serveru počítá úlohy všech uživatelů, proto je oddělená od vašeho seznamu. Je-li prázdná, řádek to řekne — nový přepis začne hned.

**Seznam vašich úloh**:

- Přepisy s aktuálním krokem (např. „Čeká ve frontě", „Přepisuji část 2/4...") a u běžících i s průběhem. U dlouhých nahrávek zpracovávaných po částech je průběh měřený, jinak je pruh jen orientační; odhad doby začíná slovem „asi". U čekajících přepisů je jen stav.
- Shrnutí ve stavu „Čeká ve frontě" nebo „Generuje se" — s názvem šablony a odkazem na detail přepisu.

Panel se automaticky obnovuje každé 3 sekundy; po dokončení poslední úlohy se stránka jednou obnoví, aby se přepis objevil v seznamu **Poslední přepisy**. Když nic neběží, panel ukazuje jen řádek *Žádné úlohy ve zpracování* a stav fronty serveru.

![Nástěnka — panel Zpracování s frontou serveru](../assets/screenshots/dashboard-queues.png)

### Stránka nového přepisu

Na stránce **Nový přepis** se nad formulářem zobrazí informační banner, pokud ve frontě čeká alespoň jedna úloha. Díky tomu před odesláním souboru vidíte, zda budete čekat.

![Banner stavu fronty na stránce nového přepisu](../assets/screenshots/upload-queue-banner.png)

### Detail přepisu

V sekci **Souhrn** v panelu vpravo se pod formulářem zobrazuje aktuální stav fronty sumarizace — kolik shrnutí se zpracovává a kolik čeká. Při generování shrnutí vidíte průběh:

- **„Čeká ve frontě na zpracování..."** — shrnutí čeká, než se uvolní kapacita.
- **Progress bar** — jakmile zpracování začne, uvidíte průběh s počtem vygenerovaných tokenů.

![Stav fronty sumarizace v detailu přepisu](../assets/screenshots/summary-queue-banner.png)

---

## Nejčastější dotazy k frontám

**Co se stane, když nahraji 5 souborů najednou?**
Všechny se zařadí do fronty. Lokální přepis je zpracuje postupně jeden po druhém. V panelu **Zpracování** na Nástěnce uvidíte, kolik souborů čeká a odhadovanou dobu.

**Musím čekat u obrazovky?**
Ne. Zpracování běží na serveru na pozadí. Můžete zavřít prohlížeč a vrátit se později — pokud máte zapnuté [e-mailové notifikace](settings.md#e-mailove-notifikace), dostanete upozornění.

**Proč je lokální přepis pomalejší?**
Lokální přepis běží na jednom GPU serveru a zpracovává jeden soubor najednou, aby nedošlo k vyčerpání paměti. Výhodou je, že vaše data nikdy neopouštějí server.

**Můžu zrušit čekající přepis?**
Ano — otevřete detail přepisu ve stavu „Čeká" a klikněte na **Zrušit přepis**. Soubor zůstane v sekci Soubory a přepis z něj můžete spustit znovu.
