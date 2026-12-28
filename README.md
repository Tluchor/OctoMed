# OctoMed – plánovač služeb lékařů

Konzolová aplikace, která paralelně hledá přípustné rozpisy 12hodinových denních a nočních služeb.
Školní projekt, SPŠE Ječná. Autor: Jáchym Tlučhoř, C4a.

Úplná dokumentace: [doc/dokumentace.md](doc/dokumentace.md)

## Spuštění

- **Bez Pythonu:** `bin\OctoMed.exe` (Windows 10/11). Vedle složky `bin` musí být složka `config`.
- **S Pythonem 3.10+:** `bin\OctoMed.bat` nebo `python src\main.py`. Žádné knihovny nejsou potřeba.

## První výpočet

```
OctoMed> otevri 3        otevře zadání číslo 3
OctoMed> zadani          vypíše ho česky ke kontrole
OctoMed> start           spustí hledání
OctoMed> stav            činnost jednotlivých pracovníků
OctoMed> pauza           pozastaví, 'resume' pokračuje
OctoMed> rozpisy         tabulky výsledků
OctoMed> lekar Adam      přehled služeb jednoho lékaře a jejich jistota
OctoMed> kontrola        nezávislé ověření výsledků
OctoMed> konec           okamžitě ukončí aplikaci
```

Vlastní zadání vytvoří `nove`, změní `uprav`. Všechny příkazy vypíše `pomoc`.

## Počet procesů a režim

Příkaz `nastaveni`, nebo soubor `config/settings.json`:

```json
{ "processes": 4, "PEN_GUINE_MODE": "LIMIT", "limit": 10 }
```

`"processes": "auto"` použije tolik procesů, kolik má počítač logických jader.

## Složky

| Složka | Obsah |
|---|---|
| `src` | zdrojový kód |
| `test` | testy, spuštění: `python -m unittest discover -s test` |
| `config` | nastavení a zadání |
| `doc` | dokumentace |
| `bin` | program a skripty |
| `output` | nalezené rozpisy v CSV (vznikne za běhu) |
| `logs` | záznam činnosti procesů (vznikne za běhu) |
