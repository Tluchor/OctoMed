"""Pravidla plánování (návrhový vzor Strategy).

Tým na směně je celé číslo: bit i = 1 znamená, že slouží lékař číslo i.
Každé pravidlo může použít dvě metody:
  med_filter - vyřadí tým předem, bez znalosti ostatních směn,
  med_masks  - během hledání vrátí (zakázaní, povinní) lékaři na směně.
Metoda med_is_satisfied kontroluje hotový rozpis nezávisle na hledání.
"""
from .period import (SHIFT_NAMES, PlanError, med_check_when, med_describe_when,
                     med_matches)


class Rule:
    """Společný předek: ve výchozím stavu nic nezakazuje."""
    title = ""
    fields = ("doctors", "shift", "when")
    required = ("doctors",)

    def __init__(self, data, doctors):
        unknown = set(data) - set(self.fields) - {"type"}
        if unknown:
            raise PlanError(f"Pravidlo '{data['type']}' nezná položku: {', '.join(sorted(unknown))}.")
        for field in self.required:
            if field not in data:
                raise PlanError(f"Pravidlu '{data['type']}' chybí položka '{field}'.")
        self.data = data
        self.shift = data.get("shift", "any")
        if self.shift not in ("day", "night", "any"):
            raise PlanError("Směna musí být day, night nebo any.")
        self.when = data.get("when", {})
        med_check_when(self.when)
        self.mask = med_doctor_mask(data["doctors"], doctors)

    def med_prepare(self, slots, teams):
        """Předpočítá pomocné údaje; vrátí indexy směn, kde je třeba med_masks."""
        self.slots = slots
        return []

    def med_filter(self, slot, team):
        return True

    def med_masks(self, schedule, slot):
        return 0, 0

    def med_is_satisfied(self, schedule):
        return all(self.med_filter(slot, schedule[slot.index]) for slot in self.slots)

    def med_describe(self):
        text = f"{self.title}: {', '.join(self.data['doctors'])}"
        if self.shift != "any":
            text += f" | jen {SHIFT_NAMES[self.shift]}"
        return text + (f" | {med_describe_when(self.when)}" if self.when else "")

    def _applies(self, slot):
        return med_matches(slot, self.when, self.shift)


class UnavailableRule(Rule):
    title = "Nemůže sloužit"

    def med_filter(self, slot, team):
        return not (team & self.mask and self._applies(slot))


class NeverTogetherRule(Rule):
    title = "Nesmějí sloužit společně"

    def med_filter(self, slot, team):
        return (team & self.mask).bit_count() <= 1 or not self._applies(slot)


class OnlyWithRule(Rule):
    title = "Smí sloužit pouze s někým z"
    fields = ("doctors", "partners", "shift", "when")
    required = ("doctors", "partners")

    def __init__(self, data, doctors):
        super().__init__(data, doctors)
        self.partners = med_doctor_mask(data["partners"], doctors)

    def med_filter(self, slot, team):
        return not team & self.mask or bool(team & self.partners) or not self._applies(slot)

    def med_describe(self):
        return super().med_describe() + f" | s kým: {', '.join(self.data['partners'])}"


class CountRule(Rule):
    """Nejméně `min` a nejvýše `max` služeb každého lékaře za den, týden či období."""
    title = "Počet služeb"
    fields = ("doctors", "min", "max", "per", "shift", "when")
    required = ("doctors", "per")

    def __init__(self, data, doctors):
        super().__init__(data, doctors)
        self.min, self.max, self.per = data.get("min", 0), data.get("max"), data["per"]
        if self.per not in ("day", "week", "period"):
            raise PlanError("Položka 'per' musí být day, week nebo period.")
        if type(self.min) is not int or self.min < 0:
            raise PlanError("Minimum služeb musí být celé číslo od 0.")
        if self.max is not None and (type(self.max) is not int or self.max < self.min):
            raise PlanError("Maximum služeb musí být celé číslo a nesmí být menší než minimum.")
        if self.max is None and self.min == 0:
            raise PlanError("Pravidlo počtu služeb potřebuje minimum nebo maximum.")
        self.bits = [1 << i for i in range(len(doctors)) if self.mask >> i & 1]

    def med_prepare(self, slots, teams):
        self.slots = slots
        self.groups = {}   # den/týden/období -> indexy směn, které se sčítají
        for slot in slots:
            if self._applies(slot):
                key = {"day": slot.day, "week": slot.week, "period": 0}[self.per]
                self.groups.setdefault(key, []).append(slot.index)
        if not self.groups:
            raise PlanError(f"Pravidlo neplatí pro žádnou směnu období: {self.med_describe()}")
        self.earlier = {}  # směna -> dřívější směny téže skupiny
        self.later = {}    # (směna, lékař) -> kolik pozdějších směn skupiny ještě může sloužit
        for group in self.groups.values():
            for position, index in enumerate(group):
                self.earlier[index] = group[:position]
                for bit in self.bits:
                    self.later[index, bit] = sum(
                        any(team & bit for team in teams[other]) for other in group[position + 1:])
        return list(self.earlier)

    def med_masks(self, schedule, slot):
        blocked = required = 0
        if self.max == 1 and self.min == 0:   # častý případ, stačí sjednotit dřívější týmy
            for index in self.earlier[slot]:
                blocked |= schedule[index]
            return blocked & self.mask, 0
        for bit in self.bits:
            worked = sum(1 for index in self.earlier[slot] if schedule[index] & bit)
            if self.max is not None and worked >= self.max:
                blocked |= bit
            missing = self.min - worked
            if missing > self.later[slot, bit]:
                required |= bit               # později už minimum nedožene
                if missing > self.later[slot, bit] + 1:
                    blocked |= bit            # nestačí ani dnešní služba -> slepá větev
        return blocked, required

    def med_is_satisfied(self, schedule):
        for group in self.groups.values():
            for bit in self.bits:
                worked = sum(1 for index in group if schedule[index] & bit)
                if worked < self.min or (self.max is not None and worked > self.max):
                    return False
        return True

    def med_describe(self):
        limits = [f"nejméně {self.min}"] if self.min else []
        limits += [f"nejvýše {self.max}"] if self.max is not None else []
        per = {"day": "za den", "week": "za týden", "period": "za celé období"}[self.per]
        return super().med_describe() + f" | {', '.join(limits)} {per}"


class ConsecutiveRule(Rule):
    """Nejvýše `max` dnů se službou po sobě (případně jen s denní či noční)."""
    title = "Dny po sobě"
    fields = ("doctors", "max", "shift")
    required = ("doctors", "max")

    def __init__(self, data, doctors):
        super().__init__(data, doctors)
        self.max = data["max"]
        if type(self.max) is not int or self.max < 1:
            raise PlanError("Počet dnů po sobě musí být celé číslo od 1.")

    def med_prepare(self, slots, teams):
        self.slots = slots
        return [slot.index for slot in slots if slot.day > self.max and self._applies(slot)]

    def _worked(self, schedule, day):
        """Kdo měl v den číslo `day` (od 0) službu sledovaného druhu."""
        first, second = schedule[2 * day], schedule[2 * day + 1]
        return {"day": first, "night": second, "any": first | second}[self.shift]

    def med_masks(self, schedule, slot):
        blocked = self.mask
        for back in range(1, self.max + 1):
            blocked &= self._worked(schedule, slot // 2 - back)
        return blocked, 0

    def med_is_satisfied(self, schedule):
        for first in range(len(schedule) // 2 - self.max):
            whole = self.mask
            for day in range(first, first + self.max + 1):
                whole &= self._worked(schedule, day)
            if whole:
                return False
        return True

    def med_describe(self):
        return super().med_describe() + f" | nejvýše {self.max} po sobě"


class SequenceRule(Rule):
    """Po službě `first` nesmí `days` následujících dnů nastoupit na službu `then`."""
    title = "Odpočinek po službě"
    fields = ("doctors", "first", "then", "days")
    required = ("doctors", "first", "then")

    def __init__(self, data, doctors):
        super().__init__(data, doctors)
        self.first, self.then, self.days = data["first"], data["then"], data.get("days", 1)
        if self.first not in ("day", "night") or self.then not in ("day", "night", "any"):
            raise PlanError("Odpočinek: 'first' je day/night, 'then' je day/night/any.")
        if type(self.days) is not int or self.days < 1:
            raise PlanError("Délka odpočinku musí být celé číslo od 1.")

    def med_prepare(self, slots, teams):
        self.slots = slots
        return [slot.index for slot in slots if slot.day > 1 and med_matches(slot, {}, self.then)]

    def med_masks(self, schedule, slot):
        blocked, today = 0, slot // 2
        for day in range(max(0, today - self.days), today):
            blocked |= schedule[2 * day + (self.first == "night")]
        return blocked & self.mask, 0

    def med_is_satisfied(self, schedule):
        for early in self.slots:
            for late in self.slots:
                if (early.shift == self.first and self.then in ("any", late.shift)
                        and 1 <= late.day - early.day <= self.days
                        and schedule[early.index] & schedule[late.index] & self.mask):
                    return False
        return True

    def med_describe(self):
        then = "žádnou" if self.then == "any" else SHIFT_NAMES[self.then]
        return (super().med_describe() + f" | po službě {SHIFT_NAMES[self.first]} "
                f"nesmí {self.days} dnů na {then}")


class PreferRule(Rule):
    """Nezávazné přání: nic nezakazuje, jen ovlivňuje pořadí rozpisů."""
    title = "Preferuje (nezávazně)"

    def med_score(self, slot, team):
        count = (team & self.mask).bit_count()
        return count if self._applies(slot) else -count


RULE_TYPES = {
    "unavailable": UnavailableRule,
    "count": CountRule,
    "consecutive": ConsecutiveRule,
    "sequence": SequenceRule,
    "never_together": NeverTogetherRule,
    "only_with": OnlyWithRule,
    "prefer": PreferRule,
}


def med_doctor_mask(names, doctors):
    """Převede jména na bity. '*' jsou všichni, '@chirurgie' všichni s kvalifikací."""
    if not isinstance(names, list) or not names:
        raise PlanError("Seznam lékařů v pravidle nesmí být prázdný.")
    mask = 0
    for name in names:
        found = 0
        for index, doctor in enumerate(doctors):
            qualified = [f"@{name}" for name in doctor.get("qualifications", [])]
            if name in ("*", doctor["name"], *qualified):
                found |= 1 << index
        if not found:
            raise PlanError(f"Pravidlo zmiňuje neznámého lékaře nebo kvalifikaci '{name}'.")
        mask |= found
    return mask


def med_create_rule(data, doctors):
    """Tovární funkce: podle položky 'type' vytvoří objekt správné třídy."""
    if not isinstance(data, dict) or data.get("type") not in RULE_TYPES:
        raise PlanError(f"Neznámý typ pravidla. Povolené: {', '.join(RULE_TYPES)}.")
    return RULE_TYPES[data["type"]](data, doctors)
