"""Společné pomůcky testů, hlavně kontrola rozpisů nezávislá na kódu aplikace."""
import json
import sys
import threading
from itertools import combinations, product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from octomed.hospital_octopus import hospitalOctopus  # noqa: E402
from octomed.problem import Problem  # noqa: E402

ONE_PER_DAY = {"type": "count", "doctors": ["*"], "max": 1, "per": "day"}
REST = {"type": "sequence", "doctors": ["*"], "first": "night", "then": "day"}


def med_plan(names, days, rules=(), count=1, start="2027-01-04"):
    return {"start_date": start, "days": days, "doctors": [{"name": name} for name in names],
            "staffing": [{"shift": "any", "min": count, "max": count}], "rules": list(rules)}


def med_example(name):
    return json.loads((ROOT / "config" / "plans" / f"{name}.json").read_text(encoding="utf-8"))


def med_all_solutions(problem):
    """Všechna řešení jedním procesem."""
    schedules = [()]
    for _ in problem.slots:
        schedules = [done + (team,) for done in schedules for team in problem.med_options(done)]
    return schedules


def med_brute_force(plan, slots):
    """Vyzkouší úplně všechny kombinace lékařů a nechá jen ty bez porušení."""
    names = [doctor["name"] for doctor in plan["doctors"]]
    size = plan["staffing"][0]["min"]
    found = product([set(team) for team in combinations(names, size)], repeat=len(slots))
    return [schedule for schedule in found if med_is_valid(plan, slots, schedule)]


def med_is_valid(plan, slots, schedule):
    """Kontrola přímo podle textu pravidel; `schedule` je seznam množin jmen."""
    return all(_rule_holds(rule, [d["name"] for d in plan["doctors"]], plan["doctors"], slots, schedule)
               for rule in plan["rules"])


def _fits(slot, when):
    return ("weekdays" not in when or slot.weekday in when["weekdays"]) \
        and ("weeks" not in when or slot.week in when["weeks"]) \
        and ("days" not in when or slot.day in when["days"]) \
        and not ("except" in when and _fits(slot, when["except"]))


def _rule_holds(rule, names, doctors, slots, schedule):
    def _names(items):
        return {d["name"] for d in doctors for item in items
                if item in ("*", d["name"]) or item[1:] in d.get("qualifications", []) and item[0] == "@"}
    who, shift = _names(rule["doctors"]), rule.get("shift", "any")
    used = [(slot, team) for slot, team in zip(slots, schedule)
            if shift in ("any", slot.shift) and _fits(slot, rule.get("when", {}))]
    kind = rule["type"]
    if kind == "unavailable":
        return not any(team & who for _, team in used)
    if kind == "never_together":
        return all(len(team & who) < 2 for _, team in used)
    if kind == "only_with":
        return all(not team & who or team & _names(rule["partners"]) for _, team in used)
    if kind == "count":
        groups = {}
        for slot, team in used:
            groups.setdefault({"day": slot.day, "week": slot.week, "period": 0}[rule["per"]], []).append(team)
        return all(rule.get("min", 0) <= sum(name in team for team in teams) <= rule.get("max", 999)
                   for teams in groups.values() for name in who)
    if kind == "consecutive":
        for name in who:
            days = {slot.day for slot, team in used if name in team}
            if any(all(day + more in days for more in range(rule["max"] + 1)) for day in days):
                return False
    if kind == "sequence":
        return not any(a & b & who and s.shift == rule["first"] and rule["then"] in ("any", t.shift)
                       and 1 <= t.day - s.day <= rule.get("days", 1)
                       for s, a in zip(slots, schedule) for t, b in zip(slots, schedule))
    return True


class Run:
    """Jeden paralelní výpočet, na jehož konec umí test počkat."""

    def __init__(self, folder):
        self.finished = threading.Event()
        self.octopus = hospitalOctopus(Path(folder), self.finished.set)

    def med_start(self, plan, mode="BEZ OMEZENI", processes=3, limit=10, timeout=30):
        self.finished.clear()
        self.octopus.med_start(Problem(plan), {"processes": processes, "PEN_GUINE_MODE": mode,
                                               "limit": limit, "timeout_seconds": timeout})
        return self.octopus

    def med_wait(self, seconds=60):
        assert self.finished.wait(seconds), "výpočet neskončil včas"
        return self.octopus.shared.nocturnalCounter.value
