"""Pravidla plánování (návrhový vzor Strategy).

Tým na směně je celé číslo: bit i = 1 znamená, že slouží lékař číslo i.
Každé pravidlo může použít dvě metody:
  med_filter - vyřadí tým předem, bez znalosti ostatních směn,
  med_masks  - během hledání vrátí (zakázaní, povinní) lékaři na směně.
"""
from .period import PlanError, med_check_when, med_matches


class Rule:
    """Společný předek: ve výchozím stavu nic nezakazuje."""
    fields = ("doctors", "shift", "when")

    def __init__(self, data, doctors):
        unknown = set(data) - {"type", *self.fields}
        if unknown:
            raise PlanError(f"Pravidlo '{data['type']}' nezná položku {unknown}.")
        self.shift, self.when = data.get("shift", "any"), data.get("when", {})
        med_check_when(self.when, self.shift)
        self.mask = med_doctor_mask(data["doctors"], doctors)

    def med_prepare(self, slots, teams):
        """Předpočítá pomocné údaje; vrátí indexy směn, kde je třeba volat med_masks."""
        return []

    def med_filter(self, slot, team):
        return True

    def med_masks(self, schedule, slot):
        return 0, 0

    def _applies(self, slot):
        return med_matches(slot, self.when, self.shift)


class UnavailableRule(Rule):
    """Lékař nemůže sloužit."""

    def med_filter(self, slot, team):
        return not (team & self.mask and self._applies(slot))


class NeverTogetherRule(Rule):
    """Na směně smí být nejvýše jeden z uvedených lékařů."""

    def med_filter(self, slot, team):
        return (team & self.mask).bit_count() <= 1 or not self._applies(slot)


class OnlyWithRule(Rule):
    """Lékař smí sloužit jen společně s někým z `partners`."""
    fields = ("doctors", "partners", "shift", "when")

    def __init__(self, data, doctors):
        super().__init__(data, doctors)
        self.partners = med_doctor_mask(data["partners"], doctors)

    def med_filter(self, slot, team):
        return not team & self.mask or team & self.partners or not self._applies(slot)


class CountRule(Rule):
    """Nejméně `min` a nejvýše `max` služeb každého lékaře za den, týden či období."""
    fields = ("doctors", "min", "max", "per", "shift", "when")

    def __init__(self, data, doctors):
        super().__init__(data, doctors)
        self.per = data["per"]
        if self.per not in ("day", "week", "period"):
            raise PlanError("Položka 'per' musí být day, week nebo period.")
        self.min = med_number(data, "min", 0)
        self.max = med_number(data, "max", 1000)     # 1000 = prakticky neomezeno
        self.bits = [1 << i for i in range(len(doctors)) if self.mask >> i & 1]

    def med_prepare(self, slots, teams):
        self.groups = {}   # den/týden/období -> indexy směn, které se sčítají
        for slot in slots:
            if self._applies(slot):
                key = {"day": slot.day, "week": slot.week, "period": 0}[self.per]
                self.groups.setdefault(key, []).append(slot.index)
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
        if self.max == 1 and self.min == 0:           # častý případ: zakáže všechny, kdo už sloužili
            for index in self.earlier[slot]:
                blocked |= schedule[index]
            return blocked & self.mask, 0
        for bit in self.bits:
            worked = sum(1 for index in self.earlier[slot] if schedule[index] & bit)
            if worked >= self.max:
                blocked |= bit
            missing = self.min - worked
            if missing > self.later[slot, bit]:
                required |= bit                       # později už minimum nedožene
            if missing > self.later[slot, bit] + 1:
                blocked |= bit                        # nestačí ani dnešní služba -> slepá větev
        return blocked, required


class ConsecutiveRule(Rule):
    """Nejvýše `max` dnů se službou po sobě (případně jen s denní či noční)."""
    fields = ("doctors", "max", "shift")

    def __init__(self, data, doctors):
        super().__init__(data, doctors)
        self.max = med_number(data, "max")

    def med_prepare(self, slots, teams):
        return [slot.index for slot in slots if slot.day > self.max and self._applies(slot)]

    def med_masks(self, schedule, slot):
        blocked = self.mask                           # zůstane, kdo sloužil všechny minulé dny
        for day in range(slot // 2 - self.max, slot // 2):
            first, second = schedule[2 * day], schedule[2 * day + 1]
            blocked &= {"day": first, "night": second, "any": first | second}[self.shift]
        return blocked, 0


class SequenceRule(Rule):
    """Po službě `first` nesmí `days` následujících dnů nastoupit na službu `then`."""
    fields = ("doctors", "first", "then", "days")

    def __init__(self, data, doctors):
        super().__init__(data, doctors)
        self.first, self.then, self.days = data["first"], data["then"], med_number(data, "days", 1)
        med_check_when({}, self.then)
        if self.first not in ("day", "night"):
            raise PlanError("Položka 'first' musí být day nebo night.")

    def med_prepare(self, slots, teams):
        return [slot.index for slot in slots if slot.day > 1 and med_matches(slot, {}, self.then)]

    def med_masks(self, schedule, slot):
        blocked, today = 0, slot // 2
        for day in range(max(0, today - self.days), today):
            blocked |= schedule[2 * day + (self.first == "night")]
        return blocked & self.mask, 0


class PreferRule(Rule):
    """Nezávazné přání: nic nezakazuje, jen určuje, které týmy se zkusí dřív."""

    def med_score(self, slot, team):
        count = (team & self.mask).bit_count()
        return count if self._applies(slot) else -count


RULE_TYPES = {"unavailable": UnavailableRule, "count": CountRule, "consecutive": ConsecutiveRule,
              "sequence": SequenceRule, "never_together": NeverTogetherRule,
              "only_with": OnlyWithRule, "prefer": PreferRule}


def med_create_rule(data, doctors):
    """Tovární funkce: podle položky 'type' vytvoří objekt správné třídy."""
    if data.get("type") not in RULE_TYPES:
        raise PlanError(f"Neznámý typ pravidla '{data.get('type')}'. Povolené: {', '.join(RULE_TYPES)}.")
    return RULE_TYPES[data["type"]](data, doctors)


def med_doctor_mask(names, doctors):
    """Převede jména na bity. '*' jsou všichni, '@chirurgie' všichni s kvalifikací."""
    mask = 0
    for name in names:
        found = sum(1 << index for index, doctor in enumerate(doctors)
                    if name in ("*", doctor["name"]) or name in [f"@{q}" for q in doctor["qualifications"]])
        if not found:
            raise PlanError(f"Neznámý lékař nebo kvalifikace '{name}'.")
        mask |= found
    return mask


def med_number(data, key, default=None):
    """Nezáporné celé číslo ze zadání."""
    value = data.get(key, default)
    if type(value) is not int or value < 0:
        raise PlanError(f"Položka '{key}' musí být celé číslo od 0.")
    return value
