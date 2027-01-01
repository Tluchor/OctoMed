"""Kalendář: převod období na očíslované směny a výběr směn podle podmínky."""
from dataclasses import dataclass
from datetime import date, timedelta

WEEKDAYS = ("po", "ut", "st", "ct", "pa", "so", "ne")


class PlanError(ValueError):
    """Chyba v zadání nebo nastavení, kterou má opravit uživatel."""


@dataclass
class Slot:
    """Jedna směna. Denní směna dne d má index 2*d, noční 2*d + 1."""
    index: int
    date: date
    day: int      # pořadí dne v období, od 1
    week: int     # pořadí kalendářního týdne (po-ne) v období, od 1
    weekday: str
    shift: str    # "day" nebo "night"

    def __str__(self):
        return f"{self.weekday} {self.date:%d.%m.} {'denní' if self.shift == 'day' else 'noční'}"


def med_build_slots(start, days):
    """Vytvoří denní a noční směnu pro každý den období, seřazené podle času."""
    slots = []
    for offset in range(days):
        current = start + timedelta(days=offset)
        week = (start.weekday() + offset) // 7 + 1
        for shift in ("day", "night"):
            slots.append(Slot(len(slots), current, offset + 1, week, WEEKDAYS[current.weekday()], shift))
    return slots


def med_matches(slot, when, shift="any"):
    """Vyhovuje směna druhu směny a všem částem podmínky `when`?"""
    if shift != "any" and slot.shift != shift:
        return False
    if (slot.weekday not in when.get("weekdays", WEEKDAYS) or slot.week not in when.get("weeks", [slot.week])
            or slot.day not in when.get("days", [slot.day])):
        return False
    return not ("except" in when and med_matches(slot, when["except"]))


def med_check_when(when, shift):
    """Ohlásí překlep, který by jinak potichu změnil význam pravidla."""
    if shift not in ("day", "night", "any"):
        raise PlanError(f"Neznámá směna '{shift}', povolené jsou day, night, any.")
    if set(when) - {"weekdays", "weeks", "days", "except"} or set(when.get("weekdays", [])) - set(WEEKDAYS):
        raise PlanError(f"Chybná podmínka when: {when}")
    if "except" in when:
        med_check_when(when["except"], "any")
