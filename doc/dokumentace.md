# OctoMed – dokumentace

| | |
|---|---|
| Autor | Jáchym Tlučhoř, C4a |
| Kontakt | jachym.tluchor@gmail.com |
| Škola | SPŠE Ječná |
| Datum | 28. 12. 2026 |
| Verze | 1.0 |

Jedná se o školní projekt.

## 1. Požadavky

Aplikace hledá přípustné rozpisy denních a nočních 12hodinových služeb pro libovolnou nemocnici.

| Č. | Požadavek | Kde je splněn |
|---|---|---|
| P1 | různé počty lékařů, kvalifikace, období a pravidla | zadání v JSON, příkazy `nove`, `uprav` |
| P2 | skutečně paralelní výpočet, volitelný počet procesů | `worker.py`, nastavení `processes` |
| P3 | režimy BEZ OMEZENÍ, LIMIT N, TIMEOUT X | nastavení `PEN_GUINE_MODE` |
| P4 | ovládání během výpočtu: start, stav, pauza, resume, restart, konec | `console.py` |
| P5 | žádná práce dvakrát, žádné zaseknutí | `protocol.py`, kapitola 4 |
| P6 | záznam činnosti čitelný i po pádu | `journal.py`, příkaz `historie` |
| P7 | doložení správnosti a úplnosti | příkaz `kontrola`, testy |
| P8 | přehled lékaře a jistota jeho směn | příkaz `lekar` |

```mermaid
flowchart LR
    U((Uživatel)) --> A[Zadat nemocnici a pravidla]
    U --> B[Řídit výpočet]
    U --> C[Sledovat pracovníky]
    U --> D[Prohlížet rozpisy]
    U --> E[Zjistit služby lékaře]
    U --> F[Ověřit výsledky]
```

## 2. Architektura

```mermaid
flowchart TB
    subgraph main[Hlavní proces]
        console[console.py<br>hlavní vlákno] --> octopus[hospitalOctopus<br>koordinátor]
        watch[vlákno hlidac] --- octopus
        console --> form[plan_form.py]
        console --> report[report.py]
        octopus --> problem[problem.py + rules.py]
    end
    octopus -- fronta úkolů --> w1[_stethoscope_worker_1]
    octopus -- fronta úkolů --> w2[_stethoscope_worker_N]
    w1 -- fronta výsledků --> watch
    w2 -- fronta výsledků --> watch
    w1 & w2 <--> shared[(sdílená paměť<br>nocturnalCounter, stav)]
```

| Modul | Úkol |
|---|---|
| `period.py` | směny, kalendář, podmínka `when` |
| `rules.py` | jednotlivá pravidla |
| `problem.py` | načtení zadání, přípustné týmy pro každou směnu |
| `analysis.py` | proč rozpis neexistuje, upozornění, nezávislá kontrola |
| `protocol.py` | sdílená paměť a synchronizace (Parallel Hippocrates Protocol) |
| `worker.py` | výpočetní proces a backtracking |
| `hospital_octopus.py` | koordinátor |
| `journal.py` | záznam činnosti |
| `report.py`, `plan_form.py`, `console.py` | výstupy, formulář, ovládání |

**Návrhové vzory**

- **Strategy:** každé pravidlo je třída se stejnými metodami. Hledání neví, o jaké pravidlo jde.
- **Factory:** `med_create_rule` vytvoří podle položky `type` správnou třídu.
- **Producer–consumer:** koordinátor vkládá úkoly do fronty, pracovníci je odebírají.
- **Command:** slovník příkazů v konzoli spojuje slovo, nápovědu a metodu.

```mermaid
classDiagram
    class Rule {
        +med_prepare(slots, teams)
        +med_filter(slot, team)
        +med_masks(schedule, slot)
        +med_is_satisfied(schedule)
        +med_describe()
    }
    Rule <|-- UnavailableRule
    Rule <|-- CountRule
    Rule <|-- ConsecutiveRule
    Rule <|-- SequenceRule
    Rule <|-- NeverTogetherRule
    Rule <|-- OnlyWithRule
    Rule <|-- PreferRule
    Problem o-- Rule
    Problem o-- Slot
    hospitalOctopus --> Problem
    hospitalOctopus --> SharedState
    Search --> Problem
    Search --> SharedState
    Console --> hospitalOctopus
```

**Pojmenování:** vlastní veřejné funkce začínají `med_`, funkce zobrazení stavu `dem_`,
vnitřní funkce podtržítkem.

## 3. Jak funguje hledání

1. Období se převede na řadu směn: denní dne *d* má index `2d`, noční `2d + 1`.
2. Tým je celé číslo, bit *i* znamená, že slouží lékař *i*. Průnik týmů je pak jedna operace `&`.
3. Pro každou směnu se předem připraví seznam týmů, které splňují obsazení, kvalifikace, dostupnost
   a vztahy mezi lékaři.
   Seznam se promíchá, aby první nalezené rozpisy nezatěžovaly jen prvního lékaře, a týmy se splněným
   přáním jdou napřed. Na počet nalezených rozpisů to vliv nemá.
4. Směny se obsazují popořadě. Pravidla závislá na historii vrátí lékaře zakázané a povinné.
   Když žádný tým nevyhovuje, hledání se vrátí o směnu zpět (backtracking).
5. Každý rozpis má jen jednu cestu, jak vzniknout, a proto se žádný nenajde dvakrát.

Před výpočtem `analysis.py` ověří, zda v některém dni, týdnu nebo celém období není potřeba víc služeb,
než lékaři zvládnou. Neřešitelné zadání se tak často pozná hned a program vypíše důvod.

## 4. Paralelní zpracování a synchronizace

Procesy (ne vlákna) jsou zvoleny proto, že v běžném Pythonu počítá kvůli GIL v jednu chvíli jen jedno vlákno.

- **Dělení práce:** koordinátor vytvoří různé začátky rozpisů. Každý začátek je jeden úkol a je ve frontě jednou.
  Kdo dokončí svůj úkol, vezme si další, takže se zátěž sama vyrovnává.
- **Počítadlo `nocturnalCounter`:** mění se jen se zámkem. V režimu LIMIT se pod zámkem ověřuje i limit,
  proto je počet přesný. V ostatních režimech se přičítá po dávkách, aby se na zámek nečekalo.
- **Pauza a konec:** události `running` a `stop`. Pracovník je kontroluje každých 500 kroků.
- **Stav pracovníků:** každý zapisuje jen na své místo v poli, zámek není potřeba.
- **Proti zaseknutí:** nikdo nedrží dva zámky zároveň a pod zámkem se na nic nečeká. Když pracovník
  havaruje, koordinátor ukončí i ostatní, protože mrtvý proces mohl držet zámek.

```mermaid
sequenceDiagram
    actor U as Uživatel
    participant K as Konzole
    participant O as hospitalOctopus
    participant W as _stethoscope_worker
    U->>K: start
    K->>O: med_start
    O->>W: spuštění procesů, úkoly do fronty
    K-->>U: konzole přijímá další příkazy
    loop dokud jsou úkoly
        W->>W: hledání, med_commit
        W-->>O: rozpisy k uložení
    end
    U->>K: pauza
    K->>O: med_pause
    O->>W: running.clear()
    U->>K: resume
    O->>W: running.set()
    W-->>O: hotovo + počty směn lékařů
    O-->>U: souhrn, uložení CSV
```

```mermaid
stateDiagram-v2
    [*] --> připraveno
    připraveno --> běží: start
    běží --> pozastaveno: pauza
    pozastaveno --> běží: resume
    běží --> dokončeno: vše prohledáno / LIMIT
    běží --> předčasně: zastav / TIMEOUT
    pozastaveno --> předčasně: zastav
    běží --> chyba: pád pracovníka
    dokončeno --> běží: start
    předčasně --> běží: start
    chyba --> běží: restart
```

## 5. Přehled lékaře a jistota směn

Příkaz `lekar JMÉNO [číslo rozpisu]` vypíše služby lékaře ve vybraném rozpisu, jejich součet a **jistotu směn**:
v kolika procentech všech nalezených rozpisů lékař danou směnu má. 100 % znamená, že ho podle zadaných
pravidel nelze nahradit.

Pracovníci si během hledání počítají, kolik rozpisů obsahuje který tým na které směně, a na konci se počty
sečtou. Funguje to tedy i pro miliony rozpisů, které se neukládají. Slova „vždy“ a „nikdy“ se zobrazí jen
po prohledání všech možností.

## 6. Konfigurace

`config/settings.json`, mění se i příkazem `nastaveni`:

| Položka | Hodnoty | Význam |
|---|---|---|
| `processes` | `"auto"`, 1–60 | počet výpočetních procesů |
| `PEN_GUINE_MODE` | `"BEZ OMEZENI"`, `"LIMIT"`, `"TIMEOUT"` | režim výpočtu |
| `limit` | celé číslo ≥ 1 | počet rozpisů pro LIMIT |
| `timeout_seconds` | kladné číslo | čas pro TIMEOUT, pauza se nepočítá |
| `max_saved` | celé číslo ≥ 1 | kolik rozpisů nejvýše uložit, spočítají se všechny |
| `tasks_per_process` | celé číslo ≥ 1 | jak jemně se dělí práce |
| `plan` | cesta | naposledy otevřené zadání |

## 7. Formát zadání (import)

Soubory `config/plans/*.json`, kódování UTF-8. Povinné položky: `start_date` (RRRR-MM-DD), `days` (1–366),
`doctors`, `staffing`. Nepovinné: `name`, `rules`.

```json
{
  "name": "Ukázka", "start_date": "2027-01-04", "days": 7,
  "doctors": [{"name": "Adam", "qualifications": ["chirurgie"]}, {"name": "Eva"}],
  "staffing": [{"shift": "any", "min": 1, "max": 1}],
  "rules": [{"type": "unavailable", "doctors": ["Eva"], "when": {"weekdays": ["po"]}}]
}
```

**`staffing`:** `shift` (`day`, `night`, `any`), `min`, `max`, nepovinně `require` (`{"chirurgie": 1}`) a `when`.
Pro směnu platí **poslední** vyhovující řádek. Směna bez řádku zůstane neobsazená.

**`when`:** `weekdays` (`po ut st ct pa so ne`), `weeks` (kalendářní týdny období od 1), `days` (dny období od 1),
`except` (vnořená podmínka). Položky platí současně, chybějící `when` znamená celé období.

**`rules`:** `doctors` je seznam jmen, `*` jsou všichni, `@chirurgie` všichni s kvalifikací.

| `type` | Položky navíc | Význam |
|---|---|---|
| `unavailable` | `shift`, `when` | nemůže sloužit |
| `count` | `per` (`day`/`week`/`period`), `min`, `max`, `shift`, `when` | počet služeb každého z lékařů |
| `consecutive` | `max`, `shift` | nejvýše tolik dnů po sobě |
| `sequence` | `first`, `then`, `days` | po službě `first` nesmí `days` dnů na službu `then` |
| `never_together` | `shift`, `when` | nejvýše jeden z uvedených na směně |
| `only_with` | `partners`, `shift`, `when` | jen společně s někým z `partners` |
| `prefer` | `shift`, `when` | nezávazné přání, vyhovující týmy se zkoušejí napřed |

**Export:** `output/<běh>.csv`, oddělovač středník, UTF-8 s BOM.
Sloupce: rozpis, datum, den, služba, lékaři.

## 8. Instalace a spuštění

Viz [README](../README.md). Program `.exe` se sestaví skriptem `bin/build_exe.bat` (jednou předem
`py -3.13 -m pip install pyinstaller`).

## 9. Chybové stavy

| Situace | Chování | Řešení |
|---|---|---|
| chyba v JSON nebo v pravidle | vypíše místo a důvod, zadání se neotevře | opravit soubor nebo použít formulář |
| pravidlo neplatí pro žádnou směnu | chyba | opravit `when` nebo délku období |
| rozpis neexistuje | vypíše nalezený důvod | uvolnit pravidlo, přidat lékaře |
| pravidla dovolují 24 hodin služby nebo práci bez dne volna | upozornění, výpočet proběhne | přidat pravidlo `sequence` nebo `consecutive` |
| havárie pracovníka | stav „chyba“, ostatní se ukončí | `restart` |
| pád počítače | při dalším startu upozornění | `historie`, znovu `start` |
| CSV nelze uložit | hlášení, výsledky zůstanou v paměti | uvolnit místo nebo práva |

## 10. Záznam činnosti

Každý běh má složku `logs/<datum>_<PID>` a každý proces v ní vlastní soubor. Jeden řádek je jedna událost v JSON.
Zápis na disk se vynucuje nejvýše jednou za sekundu a vždy u důležitých událostí, takže při výpadku proudu
chybí nanejvýš poslední okamžiky. Díky složce s PID lze spustit dva programy najednou, záznamy i výsledky
se nesmíchají. Společné je jen nastavení, tam platí poslední uložená změna.

## 11. Testování

`python -m unittest discover -s test` – 26 testů, všechny prošly 28. 12. 2026 (Windows 11, Python 3.13).

| Co se ověřuje | Výsledek |
|---|---|
| VO1 má přesně 4 rozpisy, shoda s hrubou silou | splněno |
| 150 náhodných zadání se směsí pravidel: shoda s hrubou silou | splněno |
| výsledek nezávisí na počtu procesů, žádné duplicity | splněno |
| LIMIT vrátí přesně 1, 10 a 777 rozpisů | splněno |
| pauza zastaví všechny procesy, TIMEOUT ji nepočítá | splněno |
| násilně ukončený pracovník nezasekne aplikaci | splněno |
| poškozený záznam zůstane čitelný | splněno |

Výsledky ukázkových zadání:

| Zadání | Výsledek |
|---|---|
| VO1 | 4 rozpisy |
| VT2 | 4 066 278 rozpisů (potvrzeno samostatným výpočtem jinou metodou) |
| VU3 | nalezeno 10 rozpisů, kontrola bez chyb |
| O4V | nalezeno 10 rozpisů, kontrola bez chyb |
| R5X | neexistuje: v pátek jsou potřeba 4 služby, lékaři zvládnou nejvýše 2 |

Zrychlení na VT2 (počítač s 20 logickými jádry): 1 proces 10,0 s, 4 procesy 2,9 s, 12 procesů 1,8 s.

## 12. Známá omezení

- Miliardy rozpisů se počítají po jednom. Výpočet může trvat velmi dlouho, proto existují LIMIT a TIMEOUT.
- U zadání, která jsou řešitelná jen těsně, může trvat dlouho i nalezení prvního rozpisu.
- Důvod neexistence se hledá jen mezi běžnými příčinami. Jinak program ohlásí jen to, že rozpis není.
- Po pádu počítače se výpočet spouští znovu, nepokračuje z místa přerušení.
- Služby před začátkem období program nezná. Lze je zadat jako nedostupnost prvního dne.
- Pravidla jsou modelová a nehlídají zákoník práce.

## 13. Závislosti a právní informace

Aplikace používá pouze standardní knihovnu Pythonu (licence PSF), v projektu nejsou knihovny třetích stran.
Soubor `.exe` sestavuje PyInstaller (GPL s výjimkou, která dovoluje šířit sestavené programy pod jinou licencí).
Aplikace nepoužívá databázi, síť ani externí služby. Projekt vznikl pro výuku na SPŠE Ječná. Jména lékařů
v ukázkách jsou smyšlená; při skutečném použití by zadání obsahovala osobní údaje a musela by se chránit.

## 14. Verze

| Verze | Datum | Změny |
|---|---|---|
| 1.0 | 28. 12. 2026 | první úplná verze |
