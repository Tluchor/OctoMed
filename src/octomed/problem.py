"""Zadání nemocnice převedené do podoby, se kterou umí pracovat hledání."""
import json
import random
from datetime import date
from itertools import combinations
from math import comb

from .period import (PlanError, med_build_slots, med_check_when,
                     med_describe_when, med_matches)
from .rules import PreferRule, UnavailableRule, med_create_rule

MAX_TEAMS = 200_000   # pojistka proti zaplnění paměti u nesmyslně velkých týmů


class Problem:
    """Směny, přípustné týmy pro každou směnu a pravidla hlídaná během hledání."""

    def __init__(self, plan):
        self.name = plan.get("name", "Bez názvu")
        self.doctors = _check_doctors(plan["doctors"])
        self.names = [doctor["name"] for doctor in self.doctors]
        if type(plan["days"]) is not int or not 1 <= plan["days"] <= 366:
            raise PlanError("Počet dnů musí být celé číslo od 1 do 366.")
        try:
            start = date.fromisoformat(plan["start_date"])
        except (TypeError, ValueError):
            raise PlanError("Začátek období musí být datum ve tvaru RRRR-MM-DD.") from None
        self.slots = med_build_slots(start, plan["days"])
        self.staffing = self._assign_staffing(plan["staffing"])
        self.rules = [med_create_rule(data, self.doctors) for data in plan.get("rules", [])]
        self.preferences = [rule for rule in self.rules if isinstance(rule, PreferRule)]
        self.teams = [self._build_teams(slot) for slot in self.slots]
        self.active = [[] for _ in self.slots]   # směna -> pravidla závislá na historii
        for rule in self.rules:
            for index in rule.med_prepare(self.slots, self.teams):
                self.active[index].append(rule)

    def med_options(self, schedule, use_minimums=True):
        """Týmy, které smí obsadit další směnu, když předchozí obsadil `schedule`."""
        slot = len(schedule)
        blocked = required = 0
        for rule in self.active[slot]:
            rule_blocked, rule_required = rule.med_masks(schedule, slot)
            blocked |= rule_blocked
            required |= rule_required
        if not use_minimums:
            required = 0
        return [team for team in self.teams[slot]
                if not team & blocked and team & required == required]

    def med_score(self, schedule):
        """Součet splněných mínus nesplněných přání."""
        return sum(self._team_score(slot, schedule[slot.index]) for slot in self.slots)

    def _team_score(self, slot, team):
        return sum(rule.med_score(slot, team) for rule in self.preferences)

    def med_team_names(self, team):
        return [name for index, name in enumerate(self.names) if team >> index & 1]

    def med_qualified(self, qualification):
        """Maska lékařů s danou kvalifikací."""
        return sum(1 << index for index, doctor in enumerate(self.doctors)
                   if qualification in doctor["qualifications"])

    def _assign_staffing(self, entries):
        """Každé směně přiřadí POSLEDNÍ vyhovující požadavek (obecné první, výjimky za ním)."""
        for entry in entries:
            _check_staffing(entry, self.doctors)
        result = []
        for slot in self.slots:
            fitting = [entry for entry in entries
                       if med_matches(slot, entry.get("when", {}), entry["shift"])]
            result.append(fitting[-1] if fitting else {"min": 0, "max": 0})
        return result

    def _build_teams(self, slot):
        need = self.staffing[slot.index]
        absences = [rule for rule in self.rules if isinstance(rule, UnavailableRule)]
        available = [1 << index for index in range(len(self.doctors))
                     if all(rule.med_filter(slot, 1 << index) for rule in absences)]
        sizes = range(need["min"], need["max"] + 1)
        if sum(comb(len(available), size) for size in sizes) > MAX_TEAMS:
            raise PlanError(f"Směna {slot} má příliš mnoho možných týmů. Zmenšete tým nebo počet lékařů.")
        qualified = [(self.med_qualified(name), count)
                     for name, count in need.get("require", {}).items()]
        teams = []
        for size in sizes:
            for members in combinations(available, size):
                team = sum(members)
                if (all((team & mask).bit_count() >= count for mask, count in qualified)
                        and all(rule.med_filter(slot, team) for rule in self.rules)):
                    teams.append(team)
        # Promíchání rozdělí služby mezi lékaře (jinak by se první zkoušel vždy Adam).
        # Pevné číslo směny zaručí stejné pořadí při každém spuštění.
        random.Random(slot.index).shuffle(teams)
        teams.sort(key=lambda team: self._team_score(slot, team), reverse=True)   # přání napřed
        return teams


def _check_doctors(doctors):
    if not isinstance(doctors, list) or not doctors:
        raise PlanError("Zadání musí obsahovat alespoň jednoho lékaře.")
    result = [{"name": doctor["name"], "qualifications": doctor.get("qualifications", [])}
              for doctor in doctors]
    names = [doctor["name"] for doctor in result]
    if any(not isinstance(name, str) or not name.strip() or name[0] in "*@" for name in names):
        raise PlanError("Jméno lékaře nesmí být prázdné ani začínat znakem * nebo @.")
    if len(set(names)) != len(names):
        raise PlanError("Jména lékařů se nesmí opakovat.")
    return result


def _check_staffing(entry, doctors):
    unknown = set(entry) - {"shift", "min", "max", "require", "when"}
    if unknown:
        raise PlanError(f"Obsazení nezná položku: {', '.join(sorted(unknown))}.")
    if entry["shift"] not in ("day", "night", "any"):
        raise PlanError("Směna v obsazení musí být day, night nebo any.")
    if any(type(entry[key]) is not int for key in ("min", "max")) or not 0 <= entry["min"] <= entry["max"]:
        raise PlanError("Obsazení směny: musí platit 0 <= min <= max.")
    med_check_when(entry.get("when", {}))
    known = {name for doctor in doctors for name in doctor["qualifications"]}
    for name, count in entry.get("require", {}).items():
        if name not in known:
            raise PlanError(f"Kvalifikaci '{name}' nemá žádný lékař.")
        if type(count) is not int or count < 1:
            raise PlanError("Počet lékařů s kvalifikací musí být celé číslo od 1.")


def med_describe_staffing(entry):
    shift = {"day": "denní", "night": "noční", "any": "denní i noční"}[entry["shift"]]
    count = str(entry["min"]) if entry["min"] == entry["max"] else f"{entry['min']}-{entry['max']}"
    text = f"{shift}: {count} lékařů"
    for name, needed in entry.get("require", {}).items():
        text += f", z toho aspoň {needed}x {name}"
    return text + (f" | {med_describe_when(entry['when'])}" if entry.get("when") else "")


def med_build_problem(plan):
    """Sestaví Problem; jakoukoli chybu ve struktuře dat ohlásí jako PlanError."""
    try:
        return Problem(plan)
    except KeyError as error:
        raise PlanError(f"V zadání chybí položka {error}.") from error
    except (TypeError, AttributeError) as error:
        raise PlanError(f"Zadání má špatnou strukturu: {error}") from error


def med_load_plan(path):
    try:
        with open(path, encoding="utf-8-sig") as file:
            return json.load(file)
    except json.JSONDecodeError as error:
        raise PlanError(f"{path}: chyba JSON na řádku {error.lineno}: {error.msg}") from error
    except (OSError, UnicodeDecodeError) as error:
        raise PlanError(f"Soubor {path} nelze načíst: {error}") from error


def med_save_plan(path, plan):
    with open(path, "w", encoding="utf-8") as file:
        json.dump(plan, file, ensure_ascii=False, indent=2)
