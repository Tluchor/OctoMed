"""Rozbor zadání před výpočtem a nezávislá kontrola výsledků po něm."""
from itertools import combinations, product
from math import comb

from .rules import ConsecutiveRule, CountRule

WINDOW_NODES = 20_000      # kolik kroků smí stát zkouška jedné dvojice dnů
BRUTE_FORCE_MAX = 300_000  # největší prostor, který se ještě zkouší hrubou silou


def med_capacity(problem, bit, scope):
    """Horní odhad, kolik směn z množiny `scope` může lékař `bit` odsloužit."""
    available = {index for index in scope if any(team & bit for team in problem.teams[index])}
    capacity = len(available)
    for rule in problem.rules:
        if isinstance(rule, CountRule) and rule.mask & bit and rule.max is not None:
            limited = [len(available.intersection(group)) for group in rule.groups.values()]
            unlimited = len(available) - sum(limited)
            capacity = min(capacity, unlimited + sum(min(rule.max, count) for count in limited))
    return capacity


def med_find_obstacles(problem):
    """Vrátí důvody, proč rozpis určitě neexistuje. Prázdný seznam = důvod se nenašel."""
    empty = [f"{slot}: nelze sestavit žádný přípustný tým" for slot in problem.slots
             if not problem.teams[slot.index]]
    return empty or _minimum_obstacles(problem) or _capacity_obstacles(problem) or _window_obstacles(problem)


def med_find_warnings(problem):
    """Upozorní na eticky sporné zadání: 24 hodin v kuse a práce bez dnů volna."""
    everyone, at_risk = (1 << len(problem.names)) - 1, 0
    for slot in range(1, len(problem.slots)):
        schedule = [0] * (slot - 1) + [everyone]   # "co kdyby na minulé směně byli všichni"
        free = everyone
        for rule in problem.active[slot]:
            free &= ~rule.med_masks(schedule, slot)[0]
        for index in (slot - 1, slot):
            free &= _union(problem.teams[index])
        at_risk |= free
    warnings = []
    if at_risk:
        warnings.append("Pravidla dovolují dvě služby těsně po sobě (24 hodin): "
                        + ", ".join(problem.med_team_names(at_risk)))
    unlimited = everyone
    for rule in problem.rules:
        if (isinstance(rule, ConsecutiveRule) and rule.shift == "any"
                or isinstance(rule, CountRule) and rule.max is not None and rule.per != "day"):
            unlimited &= ~rule.mask
    if unlimited and len(problem.slots) > 2 * 6:   # u období do 6 dnů nemá smysl
        warnings.append("Žádné pravidlo neomezuje práci bez dne volna: "
                        + ", ".join(problem.med_team_names(unlimited)))
    return warnings


def med_verify(problem, schedules):
    """Zkontroluje hotové rozpisy jinou cestou, než jakou vznikly. Vrátí nalezené chyby."""
    errors = [] if len(set(schedules)) == len(schedules) else ["Některé rozpisy se opakují."]
    for number, schedule in enumerate(schedules, 1):
        if not _is_valid(problem, schedule):
            errors.append(f"Rozpis č. {number} porušuje zadání.")
    return errors


def med_brute_force(problem):
    """Spočítá řešení vyzkoušením úplně všech kombinací; None = prostor je příliš velký."""
    size, doctors = 1, len(problem.names)
    for need in problem.staffing:
        size *= sum(comb(doctors, count) for count in range(need["min"], need["max"] + 1))
        if size > BRUTE_FORCE_MAX:
            return None
    bits = [1 << index for index in range(doctors)]
    choices = [[sum(team) for count in range(need["min"], need["max"] + 1)
                for team in combinations(bits, count)] for need in problem.staffing]
    return sum(1 for schedule in product(*choices) if _is_valid(problem, schedule))


def _is_valid(problem, schedule):
    for need, team in zip(problem.staffing, schedule):
        if not need["min"] <= team.bit_count() <= need["max"]:
            return False
        for name, count in need.get("require", {}).items():
            if (team & problem.med_qualified(name)).bit_count() < count:
                return False
    return all(rule.med_is_satisfied(schedule) for rule in problem.rules)


def _union(teams):
    result = 0
    for team in teams:
        result |= team
    return result


def _minimum_obstacles(problem):
    """Lékař má předepsané minimum, které nemůže splnit."""
    reasons = []
    for rule in problem.rules:
        if isinstance(rule, CountRule):
            for group in rule.groups.values():
                for bit in rule.bits:
                    capacity = med_capacity(problem, bit, group)
                    if capacity < rule.min:
                        name = problem.med_team_names(bit)[0]
                        reasons.append(f"{name} má mít nejméně {rule.min} služeb, může jen {capacity} "
                                       f"({rule.med_describe()})")
    return reasons


def _capacity_obstacles(problem):
    """V některém dni, týdnu nebo celém období je potřeba víc služeb, než lékaři zvládnou."""
    scopes = {}
    for slot in problem.slots:
        for label in (f"{slot.weekday} {slot.date:%d.%m.}", f"{slot.week}. týden", "celé období"):
            scopes.setdefault(label, []).append(slot.index)
    groups = {"lékařů": (1 << len(problem.names)) - 1}
    for doctor in problem.doctors:
        for name in doctor["qualifications"]:
            groups[f"lékařů s kvalifikací {name}"] = problem.med_qualified(name)
    reasons = []
    for label, scope in scopes.items():
        for who, mask in groups.items():
            demand = sum(min((team & mask).bit_count() for team in problem.teams[index]) for index in scope)
            supply = sum(med_capacity(problem, 1 << index, scope)
                         for index in range(len(problem.names)) if mask >> index & 1)
            if demand > supply:
                reasons.append(f"{label}: je potřeba {demand} služeb {who}, k dispozici je nejvýše {supply}")
    return reasons


def _window_obstacles(problem):
    """Dva sousední dny nelze obsadit ani samostatně (např. kvůli odpočinku po noční)."""
    for start in range(0, len(problem.slots), 2):
        end = min(start + 4, len(problem.slots))
        if not _window_may_work(problem, start, end):
            return [f"Směny od {problem.slots[start]} do {problem.slots[end - 1]} "
                    "nelze obsadit bez porušení pravidel"]
    return []


def _window_may_work(problem, start, end):
    """False jen tehdy, když jsou prokazatelně vyzkoušeny všechny možnosti okna."""
    stack, nodes = [[0] * start], 0
    while stack:
        schedule = stack.pop()
        nodes += 1
        if len(schedule) == end or nodes > WINDOW_NODES:
            return True
        stack += [schedule + [team] for team in problem.med_options(schedule, use_minimums=False)]
    return False
