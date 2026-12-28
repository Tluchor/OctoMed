"""Textové ovládání. Běží v hlavním vlákně, a proto reaguje i během výpočtu."""
from dataclasses import replace
from pathlib import Path

from .analysis import med_brute_force, med_find_warnings, med_verify
from .hospital_octopus import ACTIVE, FAILED, hospitalOctopus
from .journal import med_list_runs, med_read_run, med_run_ended
from .period import PlanError, med_plain
from .plan_form import med_describe_plan, med_edit_plan, med_new_plan
from .problem import med_build_problem, med_load_plan, med_save_plan
from .report import dem_format_status, med_export_csv, med_format_doctor, med_format_schedule
from .settings import MODES, ROOT, med_load_settings, med_save_settings

SETTINGS_PATH = ROOT / "config" / "settings.json"
PLANS = ROOT / "config" / "plans"
SHOWN = 3   # kolik rozpisů se vypíše bez zadání čísla


class Console:
    def __init__(self):
        self.settings = med_load_settings(SETTINGS_PATH)
        self.octopus = hospitalOctopus(ROOT / "logs", self._announce)
        self.plan = self.problem = None
        self.commands = {   # příkaz -> (popis, metoda); zároveň slouží jako nápověda
            "start": ("spustit hledání rozpisů", self.med_start),
            "stav": ("co právě dělá výpočet a jednotliví pracovníci", self.dem_status),
            "pauza": ("pozastavit výpočet", self.med_pause),
            "resume": ("pokračovat po pauze", self.med_resume),
            "restart": ("začít znovu od začátku s aktuálním zadáním", self.med_restart),
            "zastav": ("zastavit výpočet a ponechat nalezené rozpisy", self.med_stop),
            "rozpisy": ("zobrazit výsledky; 'rozpisy 5' ukáže pátý", self.med_results),
            "lekar": ("přehled služeb lékaře; 'lekar Adam' nebo 'lekar Adam 2'", self.med_doctor),
            "kontrola": ("nezávisle ověřit správnost výsledků", self.med_check),
            "zadani": ("zobrazit zadání", self.med_show_plan),
            "uprav": ("upravit zadání (jde i během výpočtu)", self.med_edit),
            "nove": ("vytvořit nové zadání", self.med_new),
            "otevri": ("otevřít uložené zadání", self.med_open),
            "nastaveni": ("procesy, režim, limit, čas", self.med_settings),
            "historie": ("záznam činnosti procesů; 'historie 2' ukáže druhý běh", self.med_history),
            "pomoc": ("tento seznam", self.med_help),
            "konec": ("okamžitě ukončit aplikaci", None),
        }

    def med_run(self):
        """Hlavní smyčka: přečte příkaz, provede ho a čeká na další."""
        print("OctoMed - plánovač služeb lékařů")
        try:
            self._load(ROOT / self.settings.plan)
        except PlanError as error:
            print(f"Zadání se nepodařilo otevřít: {error}")
        self._warn_about_crash()
        self.med_help("")
        try:
            while True:
                word, _, argument = input("\nOctoMed> ").strip().partition(" ")
                if med_plain(word) == "konec":
                    break
                self._execute(med_plain(word), argument.strip())
        except (KeyboardInterrupt, EOFError):
            print("\nUkončuji.")
        finally:
            self.octopus.med_quit()

    def _execute(self, word, argument):
        if not word:
            return
        if word not in self.commands:
            print("Neznámý příkaz. Seznam vypíše 'pomoc'.")
            return
        try:
            self.commands[word][1](argument)
        except (PlanError, OSError) as error:   # chyba uživatele nesmí shodit program
            print(f"Chyba: {error}")

    # ----- řízení výpočtu -----

    def med_start(self, _):
        if self.octopus.state in ACTIVE:
            print("Výpočet už běží. Použijte 'restart', 'pauza' nebo 'zastav'.")
            return
        self._require_plan()
        for warning in med_find_warnings(self.problem):
            print(f"UPOZORNĚNÍ: {warning}")
        print(f"Spouštím: {self.settings.med_describe_mode()}, procesů: {self.settings.med_process_count()}")
        self.octopus.med_start(self.problem, self.settings)

    def dem_status(self, _):
        if self.octopus.shared is None:
            print("Stav: připraveno, výpočet ještě nebyl spuštěn.")
        else:
            print(dem_format_status(self.octopus.dem_snapshot()))

    def med_pause(self, _):
        print("Pozastaveno. Pokračujte příkazem 'resume'." if self.octopus.med_pause()
              else "Není co pozastavit.")

    def med_resume(self, _):
        print("Výpočet pokračuje." if self.octopus.med_resume() else "Výpočet není pozastavený.")

    def med_restart(self, _):
        self.octopus.med_stop("restart")
        self.med_start("")

    def med_stop(self, _):
        if self.octopus.state in ACTIVE:
            self.octopus.med_stop()
        else:
            print("Žádný výpočet neběží.")

    def _announce(self):
        """Volá hlídací vlákno po skončení výpočtu."""
        octopus = self.octopus
        found = octopus.shared.nocturnalCounter.value
        print(f"\n*** Výpočet: {octopus.state} ({octopus.reason}) za {octopus.elapsed:.1f} s. "
              f"Nalezeno rozpisů: {found}")
        if octopus.state == FAILED:
            print(f"Výsledky nejsou úplné. Spusťte 'restart'. Podrobnosti: {octopus.error.strip()}")
        for obstacle in octopus.obstacles[:10]:
            print(f"  Proč to nejde: {obstacle}")
        if not found and octopus.med_is_complete():
            print("Přípustný rozpis neexistuje. Uvolněte některé pravidlo nebo přidejte lékaře.")
        if octopus.schedules:
            path = ROOT / "output" / f"{octopus.run_id}.csv"
            try:
                med_export_csv(path, octopus.problem, octopus.schedules)
                print(f"Uloženo {len(octopus.schedules)} rozpisů do {path}. Zobrazí je příkaz 'rozpisy'.")
            except OSError as error:
                print(f"Rozpisy se nepodařilo uložit: {error}")
        print("OctoMed> ", end="", flush=True)

    # ----- výsledky -----

    def med_results(self, argument):
        schedules = self._require_results()
        if argument:
            number = _number(argument, len(schedules))
            print(med_format_schedule(self.octopus.problem, schedules[number - 1], number))
            return
        for number, schedule in enumerate(schedules[:SHOWN], 1):
            print(med_format_schedule(self.octopus.problem, schedule, number) + "\n")
        print(f"Zobrazeno {min(SHOWN, len(schedules))} z {len(schedules)} uložených rozpisů. "
              f"Další: 'rozpisy ČÍSLO' (1 až {len(schedules)}).")

    def med_doctor(self, argument):
        schedules = self._require_results()
        if self.octopus.state in ACTIVE:
            raise PlanError("Přehled lékaře bude dostupný po skončení výpočtu (nebo po 'zastav').")
        problem = self.octopus.problem
        argument = argument or input("  Jméno lékaře (případně i číslo rozpisu): ").strip()
        name, _, last = argument.rpartition(" ")
        if not (name and last.isdecimal()):   # číslo rozpisu nebylo zadáno
            name, last = argument, "1"
        number = _number(last, len(schedules))
        known = [med_plain(doctor) for doctor in problem.names]
        if med_plain(name) not in known:
            raise PlanError(f"Lékaře '{name}' neznám. Lékaři: {', '.join(problem.names)}.")
        print(f"Vybraný rozpis č. {number}")
        print(med_format_doctor(problem, schedules[number - 1], self.octopus.tally,
                                1 << known.index(med_plain(name)), self.octopus.med_is_complete()))

    def med_check(self, _):
        """Doloží správnost (pravidla znovu, jinou cestou) a u malých zadání i úplnost."""
        if self.octopus.shared is None or self.octopus.state in ACTIVE:
            raise PlanError("Kontrola je možná až po skončení výpočtu.")
        octopus, problem = self.octopus, self.octopus.problem
        found = octopus.shared.nocturnalCounter.value
        errors = med_verify(problem, octopus.schedules)
        print(f"Správnost: zkontrolováno {len(octopus.schedules)} uložených rozpisů, chyb: {len(errors)}")
        for error in errors[:10]:
            print(f"  {error}")
        complete = octopus.med_is_complete()
        print("Úplnost: " + (f"dokončeny všechny úkoly ({octopus.task_count})" if complete
                             else "výpočet neprošel všechny možnosti, další rozpisy mohou existovat"))
        total = med_brute_force(problem) if complete else None
        if total is not None:
            print(f"Hrubá síla: {total} rozpisů, výpočet: {found} -> "
                  + ("SHODA" if total == found else "NESHODA"))
        elif complete:
            print("Hrubá síla: zadání je na ni příliš velké.")

    # ----- zadání a nastavení -----

    def med_show_plan(self, _):
        self._require_plan()
        print(med_describe_plan(self.plan))

    def med_edit(self, _):
        self._require_plan()
        self._store(med_edit_plan(self.plan), ROOT / self.settings.plan)

    def med_new(self, _):
        plan = med_new_plan()
        name = "".join(char if char.isalnum() else "_" for char in med_plain(plan["name"]))
        path, number = PLANS / f"{name}.json", 2
        while path.exists():                       # cizí zadání se nesmí přepsat
            path, number = PLANS / f"{name}_{number}.json", number + 1
        self._store(plan, path)

    def med_open(self, argument):
        paths = sorted(PLANS.glob("*.json"))
        for number, path in enumerate(paths, 1):
            print(f"  {number}. {path.stem}")
        number = _number(argument or input("  Číslo zadání: "), len(paths))
        self._load(paths[number - 1])
        self._offer_restart()

    def med_settings(self, _):
        current = self.settings
        print("Enter ponechá původní hodnotu.")
        for number, mode in enumerate(MODES, 1):
            print(f"  {number} = {mode}")
        mode = input(f"  PEN_GUINE_MODE [{current.PEN_GUINE_MODE}]: ").strip()
        changes = {"PEN_GUINE_MODE": MODES[_number(mode, len(MODES)) - 1]} if mode else {}
        for field, text in (("processes", "Počet procesů nebo auto"), ("limit", "Počet rozpisů pro LIMIT"),
                            ("timeout_seconds", "Sekundy pro TIMEOUT"), ("max_saved", "Nejvýše uložit rozpisů")):
            answer = input(f"  {text} [{getattr(current, field)}]: ").strip().replace(",", ".")
            if answer:
                changes[field] = _setting_value(answer)
        changed = replace(current, **changes)
        changed.med_validate()
        self.settings = changed
        med_save_settings(SETTINGS_PATH, changed)
        print(f"Uloženo: {changed.med_describe_mode()}, procesů: {changed.med_process_count()}")
        self._offer_restart()

    def _load(self, path):
        plan = med_load_plan(path)
        self.problem = med_build_problem(plan)
        self.plan = plan
        self._remember(path)
        print(f"Otevřeno zadání: {self.problem.name}")

    def _store(self, plan, path):
        self.problem = med_build_problem(plan)
        self.plan = plan
        path.parent.mkdir(parents=True, exist_ok=True)
        med_save_plan(path, plan)
        self._remember(path)
        print(f"Zadání uloženo do {path}")
        self._offer_restart()

    def _remember(self, path):
        relative = Path(path).relative_to(ROOT).as_posix()
        if relative != self.settings.plan:
            self.settings = replace(self.settings, plan=relative)
            med_save_settings(SETTINGS_PATH, self.settings)

    def _offer_restart(self):
        """Rozběhnutý výpočet používá staré zadání, dokud ho uživatel nerestartuje."""
        if self.octopus.state in ACTIVE:
            answer = input("Výpočet běží s původním zadáním. Restartovat s novým? [A/n]: ")
            if med_plain(answer) not in ("n", "ne"):
                self.med_restart("")

    # ----- historie a nápověda -----

    def med_history(self, argument):
        runs = med_list_runs(ROOT / "logs")
        if not runs:
            print("Zatím není žádný záznam.")
            return
        number = _number(argument or "1", len(runs))
        records = med_read_run(runs[number - 1])
        print(f"Běh {number} z {len(runs)}: {runs[number - 1]}")
        for record in records[-40:]:
            details = " ".join(f"{key}={value}" for key, value in record.items()
                               if key not in ("time", "process", "event", "pid"))
            print(f"  {record['time'][11:]} {record['process']:<24}{record['event']:<16}{details}")
        print(f"Zobrazeno posledních {min(40, len(records))} z {len(records)} událostí. "
              + ("Výpočet byl řádně uzavřen." if med_run_ended(records)
                 else "Výpočet NEBYL řádně uzavřen (pád, nebo ještě běží)."))

    def med_help(self, _):
        print("Příkazy:")
        for word, (text, _) in self.commands.items():
            print(f"  {word:<10} {text}")

    def _warn_about_crash(self):
        runs = med_list_runs(ROOT / "logs")
        if runs and not med_run_ended(med_read_run(runs[0])):
            print("UPOZORNĚNÍ: poslední výpočet nebyl řádně ukončen (pád počítače, nebo běží "
                  "v jiném okně). Podrobnosti ukáže 'historie'.")

    def _require_plan(self):
        if self.problem is None:
            raise PlanError("Není otevřené žádné zadání. Použijte 'otevri' nebo 'nove'.")

    def _require_results(self):
        schedules = list(self.octopus.schedules) if self.octopus.shared else []
        if not schedules:
            raise PlanError("Zatím nejsou žádné rozpisy.")
        return schedules


def _number(text, high):
    """Číslo od 1 do `high`, jinak srozumitelná chyba."""
    if not text.strip().isdecimal() or not 1 <= int(text) <= high:
        raise PlanError(f"Zadejte číslo od 1 do {high}.")
    return int(text)


def _setting_value(text):
    """'4' -> 4, '2.5' -> 2.5, 'auto' -> 'auto' (platnost ověří med_validate)."""
    for convert in (int, float):
        try:
            return convert(text)
        except ValueError:
            pass
    return text
