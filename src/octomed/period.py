"""Kalendář: převod období na očíslované směny a výběr směn podle podmínky."""
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta

WEEKDAYS = ("po", "ut", "st", "ct", "pa", "so", "ne")
SHIFTS = ("day", "night")
SHIFT_NAMES = {"day": "denní", "night": "noční"}


class PlanError(ValueError):
    """Chyba v zadání, kterou má opravit uživatel."""


@dataclass(frozen=True)
class Slot:
    """Jedna směna. Denní směna dne d má index 2*d, noční 2*d + 1."""
    index: int
    date: date
    day: int      # pořadí dne v období, od 1
    week: int     # pořadí kalendářního týdne (po-ne) v období, od 1
    weekday: str
    shift: str

    def __str__(self):
        return f"{self.weekday} {self.date:%d.%m.} {SHIFT_NAMES[self.shift]}"


def med_plain(text):
    """Odstraní diakritiku, velká písmena a okrajové mezery: ' Út' -> 'ut'."""
    decomposed = unicodedata.normalize("NFD", text.strip().lower())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def med_build_slots(start, days):
    """Vytvoří denní a noční směnu pro každý den období, seřazené podle času."""
    slots = []
    for offset in range(days):
        current = start + timedelta(days=offset)
        week = (start.weekday() + offset) // 7 + 1
        for shift in SHIFTS:
            slots.append(Slot(len(slots), current, offset + 1, week,
                              WEEKDAYS[current.weekday()], shift))
    return slots


def med_matches(slot, when, shift="any"):
    """Vyhovuje směna druhu směny a všem částem podmínky `when`?"""
    if shift != "any" and slot.shift != shift:
        return False
    if "weekdays" in when and slot.weekday not in when["weekdays"]:
        return False
    if "weeks" in when and slot.week not in when["weeks"]:
        return False
    if "days" in when and slot.day not in when["days"]:
        return False
    return not ("except" in when and med_matches(slot, when["except"]))


def med_check_when(when):
    """Ohlásí překlep v podmínce, který by jinak pravidlo potichu změnil."""
    if not isinstance(when, dict):
        raise PlanError("Podmínka 'when' musí být objekt {...}.")
    for key, value in when.items():
        if key == "except":
            med_check_when(value)
            if not value:
                raise PlanError("Výjimka 'except' nesmí být prázdná.")
        elif key not in ("weekdays", "weeks", "days"):
            raise PlanError(f"Neznámá podmínka '{key}'.")
        elif not isinstance(value, list) or not value:
            raise PlanError(f"Podmínka '{key}' musí být neprázdný seznam.")
        elif key == "weekdays" and any(day not in WEEKDAYS for day in value):
            raise PlanError(f"Dny v týdnu musí být z {', '.join(WEEKDAYS)}.")
        elif key != "weekdays" and any(type(n) is not int or n < 1 for n in value):
            raise PlanError(f"Podmínka '{key}' smí obsahovat jen čísla od 1.")


def med_describe_when(when):
    """Popíše podmínku česky, aby ji šlo porovnat se slovním zadáním."""
    parts = []
    if "weekdays" in when:
        parts.append("dny " + ", ".join(when["weekdays"]))
    if "weeks" in when:
        parts.append("týdny " + ", ".join(map(str, when["weeks"])))
    if "days" in when:
        parts.append("dny období č. " + ", ".join(map(str, when["days"])))
    text = " a zároveň ".join(parts) or "celé období"
    return text + (f" KROMĚ ({med_describe_when(when['except'])})" if "except" in when else "")
