# OctoMed – plánovač služeb lékařů

Konzolová aplikace, která paralelně hledá přípustné rozpisy 12hodinových denních a nočních služeb.
Školní projekt, SPŠE Ječná. Autor: Jáchym Tlučhoř, C4a.

Úplná dokumentace: [doc/dokumentace.md](doc/dokumentace.md)

## Spuštění

- **Bez Pythonu:** `bin\OctoMed.exe` (Windows 10/11). Vedle složky `bin` musí být složka `config`.
- **S Pythonem 3.10+:** `bin\OctoMed.bat` nebo `python src\main.py`. Žádné knihovny nejsou potřeba.

## První výpočet

```
OctoMed> start VO1       spustí hledání pro config/plans/VO1.json
OctoMed> stav            činnost jednotlivých pracovníků
OctoMed> pauza           pozastaví, 'resume' pokračuje
OctoMed> rozpisy 2       zobrazí druhý nalezený rozpis
OctoMed> lekar Adam      služby lékaře a jistota jeho směn
OctoMed> restart         načte znovu soubory a začne od začátku
OctoMed> historie        záznam činnosti procesů
OctoMed> konec           okamžitě ukončí aplikaci
```

## Vlastní zadání a nastavení

1. Zkopírujte `config/plans/VZOR.json` (je v něm každý druh pravidla), přejmenujte a upravte v Poznámkovém bloku.
2. V `config/settings.json` nastavte režim a počet procesů (`"auto"` = podle počítače).
3. Napište `start NAZEV`. Po změně souborů za běhu stačí `restart`.

## Složky

| Složka | Obsah |
|---|---|
| `src` | zdrojový kód |
| `test` | testy, spuštění: `python -m unittest discover -s test` |
| `config` | nastavení a zadání |
| `doc` | dokumentace |
| `bin` | program a skripty |
| `logs` | záznam činnosti procesů (vznikne za běhu) |
