"""Textové ovládání. Běží v hlavním vlákně, a proto reaguje i během výpočtu."""
from .hospital_octopus import PAUSED, RUNNING, hospitalOctopus
from .journal import med_read_run
from .period import PlanError
from .problem import Problem
from .settings import ROOT, med_load_json, med_load_settings

HELP = """Příkazy:
  start ZADANI    spustí hledání pro config/plans/ZADANI.json
  stav            co dělá výpočet a jednotliví pracovníci
  pauza, resume   pozastaví výpočet a pokračuje v něm
  restart         načte znovu nastavení i zadání a začne od začátku
  rozpisy [N]     zobrazí N-tý nalezený rozpis
  lekar JMENO [N] služby lékaře v N-tém rozpisu a jistota jeho směn
  historie        záznam činnosti procesů v posledním běhu
  konec           okamžitě ukončí aplikaci"""


class Console:
    def __init__(self):
        self.octopus = hospitalOctopus(ROOT / "logs", self._announce)
        self.plan_name = ""
        self.commands = {
            "start": self.med_start, "stav": self.dem_status, "pauza": self.med_pause,
            "resume": self.med_resume, "restart": self.med_restart, "rozpisy": self.med_schedule,
            "lekar": self.med_doctor, "historie": self.med_history}

    def med_run(self):
        """Hlavní smyčka: přečte příkaz, provede ho a čeká na další."""
        print("OctoMed - plánovač služeb lékařů\n" + HELP)
        try:
            while (words := input("\nOctoMed> ").split() or [""])[0] != "konec":
                try:
                    if words[0] in self.commands:
                        self.commands[words[0]](*words[1:])
                    else:
                        print(HELP)
                except KeyError as error:
                    print(f"Chyba: v zadání nebo nastavení chybí položka {error}")
                except (ValueError, TypeError, AttributeError, OSError) as error:
                    print(f"Chyba: {error}")    # chyba uživatele nesmí shodit program
        except (KeyboardInterrupt, EOFError):
            print("Ukončuji.")
        finally:
            self.octopus.med_quit()

    # ----- řízení výpočtu -----

    def med_start(self, name=""):
        if self.octopus.state in (RUNNING, PAUSED):
            raise PlanError("Výpočet už běží, použijte restart.")
        self.plan_name = name or self.plan_name
        if not self.plan_name:
            names = ", ".join(path.stem for path in (ROOT / "config" / "plans").glob("*.json"))
            raise PlanError(f"Napište název zadání: start ZADANI. K dispozici: {names}")
        problem, settings = self._load()
        self.octopus.med_start(problem, settings)
        print(f"Spuštěno: {self.plan_name}, režim {settings['PEN_GUINE_MODE']}, procesů {settings['processes']}")

    def dem_status(self):
        print(self.octopus.dem_status())

    def med_pause(self):
        print("Pozastaveno." if self.octopus.med_pause() else "Není co pozastavit.")

    def med_resume(self):
        print("Výpočet pokračuje." if self.octopus.med_resume() else "Výpočet není pozastavený.")

    def med_restart(self):
        self._load()                # chyba v upraveném souboru nesmí zrušit běžící výpočet
        self.octopus.med_stop()
        self.med_start()

    def _load(self):
        """Čte soubory vždy znovu, takže se projeví změny provedené za běhu."""
        settings = med_load_settings(med_load_json(ROOT / "config" / "settings.json"))
        return Problem(med_load_json(ROOT / "config" / "plans" / f"{self.plan_name}.json")), settings

    def _announce(self):
        """Volá hlídací vlákno po skončení výpočtu."""
        octopus = self.octopus
        print(f"\n*** Výpočet skončil za {octopus.elapsed:.1f} s: {octopus.reason}. "
              f"Nalezeno rozpisů: {octopus.shared.nocturnalCounter.value}")
        if octopus.obstacle:
            print(f"Rozpis neexistuje. {octopus.obstacle}.")
        print("OctoMed> ", end="", flush=True)

    # ----- výsledky -----

    def med_schedule(self, number="1"):
        """Tabulka jednoho rozpisu: řádek = den, sloupce = denní a noční služba."""
        problem, schedule = self.octopus.problem, self._pick(number)
        cells = [problem.med_team_names(team) for team in schedule]
        width = max(map(len, cells)) + 2
        print(f"Rozpis {number} z {len(self.octopus.schedules)} uložených\n{'':<11}{'Denní':<{width}}Noční")
        for slot, day, night in zip(problem.slots[::2], cells[::2], cells[1::2]):
            print(f"{slot.weekday} {slot.date:%d.%m.}  {day:<{width}}{night}")

    def med_doctor(self, *words):
        """Služby lékaře a jistota: v kolika % nalezených rozpisů danou směnu má."""
        number = words[-1] if words and words[-1].isdecimal() else "1"
        name = " ".join(word for word in words if not word.isdecimal())   # jméno smí mít víc slov
        octopus, schedule = self.octopus, self._pick(number)
        if octopus.state in (RUNNING, PAUSED):
            raise PlanError("Přehled lékaře bude dostupný po skončení výpočtu.")
        if name not in octopus.problem.names:
            raise PlanError(f"Lékaře neznám. Lékaři: {', '.join(octopus.problem.names)}")
        bit = 1 << octopus.problem.names.index(name)
        total = sum(octopus.tally[0].values())
        print(f"{name}: rozpis {number} a jistota směn z {total} rozpisů")
        for slot, team, tally in zip(octopus.problem.slots, schedule, octopus.tally):
            served = sum(count for other, count in tally.items() if other & bit)
            print(f"  {str(slot):<16} {'SLOUŽÍ' if team & bit else '-':<8}{100 * served / total:6.1f} %")
        shifts = [slot.shift for slot, team in zip(octopus.problem.slots, schedule) if team & bit]
        print(f"Celkem služeb: {len(shifts)} ({12 * len(shifts)} hodin), z toho nočních: {shifts.count('night')}")
        if not octopus.med_is_complete():
            print("Pozor: neprošly se všechny možnosti, jde jen o podíl v nalezených rozpisech.")

    def med_history(self):
        """Poslední běh podle názvu složky; funguje i po pádu a novém spuštění aplikace."""
        runs = sorted((ROOT / "logs").glob("*"))
        if not runs:
            raise PlanError("Zatím není žádný záznam.")
        lines = med_read_run(runs[-1])
        print("\n".join(lines[-40:]) + f"\nPosledních {min(40, len(lines))} z {len(lines)} událostí: {runs[-1]}")
        if not any("konec výpočtu" in line for line in lines):
            print("Výpočet nebyl řádně ukončen: buď ještě běží, nebo spadl.")

    def _pick(self, number):
        """Rozpis podle čísla, které zadal uživatel."""
        schedules = self.octopus.schedules
        if not number.isdecimal() or not 1 <= int(number) <= len(schedules):
            raise PlanError(f"Zadejte číslo rozpisu od 1 do {len(schedules)}." if schedules
                            else "Zatím není nalezen žádný rozpis.")
        return schedules[int(number) - 1]
