"""Zadání nemocnice převedené do podoby, se kterou umí pracovat hledání."""
import random
from datetime import date
from itertools import combinations

from .period import PlanError, med_build_slots, med_check_when, med_matches
from .rules import CountRule, PreferRule, UnavailableRule, med_create_rule, med_number

WINDOW_NODES = 20_000   # kolik kroků smí stát zkouška jedné dvojice dnů


class Problem:
    """Směny, přípustné týmy pro každou směnu a pravidla hlídaná během hledání."""

    def __init__(self, plan):
        self.doctors = [{"qualifications": [], **doctor} for doctor in plan["doctors"]]
        self.names = [doctor["name"] for doctor in self.doctors]
        if len(set(self.names)) != len(self.names):
            raise PlanError("Jména lékařů se nesmí opakovat.")
        self.slots = med_build_slots(date.fromisoformat(plan["start_date"]), med_number(plan, "days"))
        self.staffing = plan["staffing"]
        for need in self.staffing:
            med_check_when(need.get("when", {}), need["shift"])
            if set(need) - {"shift", "min", "max", "require", "when"} \
                    or med_number(need, "min") > med_number(need, "max"):
                raise PlanError(f"Chybné obsazení: {need}")
        self.rules = [med_create_rule(data, self.doctors) for data in plan.get("rules", [])]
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

    def med_team_names(self, team):
        return ", ".join(name for index, name in enumerate(self.names) if team >> index & 1) or "-"

    def med_find_obstacle(self):
        """Důvod, proč rozpis určitě neexistuje, nebo None. Ušetří marné hledání."""
        scopes = {}   # den, týden a celé období -> jejich směny
        for slot in self.slots:
            for label in (f"{slot.weekday} {slot.date:%d.%m.}", f"{slot.week}. týden", "celé období"):
                scopes.setdefault(label, []).append(slot.index)
        for label, scope in scopes.items():
            if any(not self.teams[index] for index in scope):
                return f"{label}: některou službu nemá kdo obsadit"
            demand = sum(min(team.bit_count() for team in self.teams[index]) for index in scope)
            supply = sum(self._capacity(1 << index, scope) for index in range(len(self.names)))
            if demand > supply:
                return f"{label}: je potřeba {demand} služeb, lékaři zvládnou nejvýše {supply}"
        for start in range(0, len(self.slots), 2):
            if not self._window_may_work(start, min(start + 4, len(self.slots))):
                return f"{self.slots[start]} a následující tři služby nelze obsadit bez porušení pravidel"
        return None

    def _capacity(self, bit, scope):
        """Horní odhad, kolik směn z množiny `scope` může lékař odsloužit."""
        available = {index for index in scope if any(team & bit for team in self.teams[index])}
        capacity = len(available)
        for rule in self.rules:
            if isinstance(rule, CountRule) and rule.mask & bit:
                counts = [len(available.intersection(group)) for group in rule.groups.values()]
                unlimited = len(available) - sum(counts)
                capacity = min(capacity, unlimited + sum(min(rule.max, count) for count in counts))
        return capacity

    def _window_may_work(self, start, end):
        """False jen tehdy, když jsou vyzkoušeny všechny možnosti směn start až end."""
        stack, nodes = [[0] * start], 0
        while stack:
            schedule = stack.pop()
            nodes += 1
            if len(schedule) == end or nodes > WINDOW_NODES:
                return True
            stack += [schedule + [team] for team in self.med_options(schedule, use_minimums=False)]
        return False

    def _build_teams(self, slot):
        """Všechny týmy, které splňují obsazení, kvalifikace, dostupnost a vztahy lékařů."""
        need = {"min": 0, "max": 0}
        for entry in self.staffing:   # platí poslední vyhovující řádek (výjimky se píší na konec)
            if med_matches(slot, entry.get("when", {}), entry["shift"]):
                need = entry
        absences = [rule for rule in self.rules if isinstance(rule, UnavailableRule)]
        available = [1 << index for index in range(len(self.names))
                     if all(rule.med_filter(slot, 1 << index) for rule in absences)]
        teams = [sum(members) for size in range(need["min"], need["max"] + 1)
                 for members in combinations(available, size)]
        for name, count in need.get("require", {}).items():
            qualified = sum(1 << index for index, doctor in enumerate(self.doctors)
                            if name in doctor["qualifications"])
            teams = [team for team in teams if (team & qualified).bit_count() >= count]
        teams = [team for team in teams if all(rule.med_filter(slot, team) for rule in self.rules)]
        # Promíchání rozdělí služby mezi lékaře (jinak by se první zkoušel vždy Adam).
        # Pevné číslo směny zaručí stejné pořadí při každém spuštění. Splněná přání jdou napřed.
        random.Random(slot.index).shuffle(teams)
        wishes = [rule for rule in self.rules if isinstance(rule, PreferRule)]
        teams.sort(key=lambda team: sum(rule.med_score(slot, team) for rule in wishes), reverse=True)
        return teams
